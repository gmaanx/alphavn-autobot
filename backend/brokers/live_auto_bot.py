import asyncio
from datetime import datetime, timedelta
import json
from typing import Any

import pandas as pd
from pydantic import BaseModel

from backend.ai.analyst import AIAnalystService
from backend.alerts.ntfy_client import NtfyAlertClient
from backend.api.ws_hub import WebSocketHub
from backend.brokers.dnse_adapter import DNSELightSpeedAdapter
from backend.config import Settings
from backend.core.database import DuckDBStore, SQLiteStateStore
from backend.core.models import (
    Exchange,
    MarketSession,
    OrderRecord,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
)
from backend.core.vn_rules import ICT_TZ, detect_hose_session, is_covered_warrant_symbol, round_price_to_tick, to_ict
from backend.data.market_intel_service import MarketIntelligenceService
from backend.data.vnstock_service import (
    KNOWN_SYMBOL_METADATA,
    VNStockDataService,
    get_symbol_metadata,
    resolve_symbol_exchange,
)
from backend.quant.barbell_65_35_engine import SleeveCode, load_holding_sleeve_map, save_holding_sleeve
from backend.quant.deep_brain import DeepMarketBrain, RiskProfileType
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER
from backend.quant.signals import EnsembleSignalEngine
from backend.risk.manager import HardRiskManager

SESSION_LABELS_VI: dict[MarketSession, str] = {
    MarketSession.PRE_OPEN: "Trước giờ mở cửa (Chờ 09:15 Sáng)",
    MarketSession.ATO: "Phiên khớp lệnh mở cửa ATO (09:00–09:15)",
    MarketSession.MORNING_CONTINUOUS: "ĐANG KHỚP LỆNH LIÊN TỤC SÁNG (09:15–11:30)",
    MarketSession.LUNCH_BREAK: "Nghỉ trưa (Chờ 13:00 Chiều)",
    MarketSession.AFTERNOON_CONTINUOUS: "ĐANG KHỚP LỆNH LIÊN TỤC CHIỀU (13:00–14:30)",
    MarketSession.ATC: "Phiên khớp lệnh đóng cửa ATC (14:30–14:45)",
    MarketSession.POST_CLOSE: "Sàn đã đóng cửa nghỉ chiều (Chờ 09:15 phiên tới)",
    MarketSession.WEEKEND: "Nghỉ cuối tuần Thứ 7 – Chủ Nhật (Chờ 09:15 Thứ 2)",
}


class LiveAutoBotStatus(BaseModel):
    enabled: bool
    loop_running: bool
    interval_seconds: int
    in_trading_session: bool
    session_code: str
    session_label_vi: str
    scan_count: int
    auto_orders_placed: int
    last_scan_at: datetime | None = None
    next_scan_at: datetime | None = None
    last_best_symbol: str = ""
    last_best_score: float = 0.0
    last_market_badge_vi: str = ""
    last_action_vi: str = "Robot AI đã sẵn sàng trực chiến 24/7."


class LiveAutoTradingBot:
    def __init__(
        self,
        settings: Settings,
        duckdb_store: DuckDBStore,
        state_store: SQLiteStateStore,
        data_service: VNStockDataService,
        dnse_adapter: DNSELightSpeedAdapter,
        risk_manager: HardRiskManager,
        signal_engine: EnsembleSignalEngine,
        deep_brain: DeepMarketBrain,
        ai_analyst: AIAnalystService,
        alert_client: NtfyAlertClient,
        ws_hub: WebSocketHub,
        market_intel: MarketIntelligenceService | None = None,
    ) -> None:
        self.settings = settings
        self.duckdb_store = duckdb_store
        self.state_store = state_store
        self.data_service = data_service
        self.dnse_adapter = dnse_adapter
        self.risk_manager = risk_manager
        self.signal_engine = signal_engine
        self.deep_brain = deep_brain
        self.ai_analyst = ai_analyst
        self.alert_client = alert_client
        self.ws_hub = ws_hub
        self.market_intel = market_intel or MarketIntelligenceService(state_store=state_store)

        default_on = bool(settings.live_trading_enabled and dnse_adapter.has_credentials())
        self._enabled: bool = default_on
        self._interval_seconds: int = 60
        self._market_wide_seeded: bool = False
        self._risk_profile: RiskProfileType = "SAN_SONG_MANH_BAO"
        self._scan_count: int = 0
        self._auto_orders_placed: int = 0
        self._last_scan_at: datetime | None = None
        self._next_scan_at: datetime | None = None
        self._last_dnse_ohlc_sync_at: datetime | None = None
        self._last_otp_reminder_at: datetime | None = None
        self._last_best_symbol: str = ""
        self._last_best_score: float = 0.0
        self._last_market_badge_vi: str = ""
        self._last_action_vi: str = (
            "Đang bật Săn Sóng Xung Kích v12.0 (HOSE + HNX + UPCOM) — Quét 500 Tinh hoa Alpha RankIC + Stacking AI Conformal 90% mỗi 60 giây."
            if default_on
            else "Robot tự động đang tắt."
        )
        self._task: asyncio.Task[None] | None = None
        self._cycle_lock = asyncio.Lock()
        self._restore_saved_config(default_on=default_on)

    def _restore_saved_config(self, default_on: bool) -> None:
        raw = self.state_store.get_kv("live_auto_bot_config")
        if not raw:
            self._persist_config()
            return
        try:
            parsed = json.loads(raw)
            if "enabled" in parsed and isinstance(parsed["enabled"], bool):
                self._enabled = parsed["enabled"] if self.settings.live_trading_enabled else False
            else:
                self._enabled = default_on
            if "interval_seconds" in parsed:
                self._interval_seconds = max(30, min(600, int(parsed["interval_seconds"])))
        except Exception:
            self._enabled = default_on

    def _persist_config(self) -> None:
        self.state_store.set_kv(
            "live_auto_bot_config",
            json.dumps(
                {
                    "enabled": self._enabled,
                    "interval_seconds": self._interval_seconds,
                }
            ),
        )

    def status(self, now_override: datetime | None = None) -> LiveAutoBotStatus:
        now_ict = to_ict(now_override or datetime.now(tz=ICT_TZ))
        sess = detect_hose_session(now_ict)
        in_sess = sess in (MarketSession.MORNING_CONTINUOUS, MarketSession.AFTERNOON_CONTINUOUS)
        return LiveAutoBotStatus(
            enabled=self._enabled,
            loop_running=bool(self._task is not None and not self._task.done()),
            interval_seconds=self._interval_seconds,
            in_trading_session=in_sess,
            session_code=sess.value,
            session_label_vi=SESSION_LABELS_VI.get(sess, sess.value),
            scan_count=self._scan_count,
            auto_orders_placed=self._auto_orders_placed,
            last_scan_at=self._last_scan_at,
            next_scan_at=self._next_scan_at if self._enabled else None,
            last_best_symbol=self._last_best_symbol,
            last_best_score=self._last_best_score,
            last_market_badge_vi=self._last_market_badge_vi,
            last_action_vi=self._last_action_vi,
        )

    async def configure(self, enabled: bool | None = None, interval_seconds: int | None = None) -> LiveAutoBotStatus:
        if enabled is not None:
            self._enabled = enabled
            if enabled:
                self.start_background_loop()
                self._last_action_vi = "Đã BẬT Robot AI Tự Động Sinh Lời — đang canh bảng trực tiếp!"
            else:
                self._last_action_vi = "Đã TẠM DỪNG Robot AI Tự Động theo yêu cầu của bạn."
        if interval_seconds is not None:
            self._interval_seconds = max(30, min(600, int(interval_seconds)))
        self._persist_config()
        st = self.status()
        await self.ws_hub.broadcast("autobot_status", st.model_dump(mode="json"))
        return st

    def start_background_loop(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._task = asyncio.create_task(self._loop_worker())

    async def stop_background_loop(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _loop_worker(self) -> None:
        await asyncio.sleep(2.0)
        while True:
            try:
                if self._enabled and self.settings.live_trading_enabled and self.dnse_adapter.has_credentials():
                    await self.run_cycle(manual_trigger=False)
                now_ict = datetime.now(tz=ICT_TZ)
                self._next_scan_at = now_ict + timedelta(seconds=self._interval_seconds)
                await self.ws_hub.broadcast("autobot_status", self.status(now_ict).model_dump(mode="json"))
                await asyncio.sleep(float(self._interval_seconds))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._last_action_vi = f"Lỗi chu kỳ quét tự động: {exc}"
                await asyncio.sleep(float(self._interval_seconds))

    def _active_universe_symbols(self) -> list[str]:
        stored = [s for s in self.duckdb_store.list_symbols("1D") if s != "VNINDEX"]
        return list(dict.fromkeys(self.settings.default_universe + stored))

    async def refresh_live_dnse_bars(self, force: bool = False) -> int:
        if not self.dnse_adapter.has_credentials():
            return 0
        now_ict = datetime.now(tz=ICT_TZ)
        if not self._market_wide_seeded and self.settings.live_trading_enabled:
            self._market_wide_seeded = True
            try:
                if len(self.duckdb_store.list_symbols("1D")) < 80:
                    await self.data_service.discover_and_seed_all_market_liquid_funnel(target_count=220)
                else:
                    await asyncio.to_thread(self.data_service.load_all_exchange_directory)
            except Exception:
                pass

        if (
            not force
            and self._last_dnse_ohlc_sync_at is not None
            and (now_ict - self._last_dnse_ohlc_sync_at).total_seconds() < 50.0
        ):
            return 0

        active_syms = self._active_universe_symbols()
        updated_symbols = 0
        try:
            updated_symbols = await self.data_service.refresh_symbols_fast_async(active_syms, lookback_days=15)
            if updated_symbols > 0:
                self.deep_brain._eval_cache.clear()
        except Exception:
            updated_symbols = 0

        if updated_symbols == 0:
            targets = list(dict.fromkeys(self.settings.default_universe + ["VNINDEX"]))
            batch_size = 6
            for idx in range(0, len(targets), batch_size):
                chunk = targets[idx : idx + batch_size]
                results = await asyncio.gather(
                    *(self.dnse_adapter.fetch_live_ohlcv_bars(sym, lookback_days=10) for sym in chunk),
                    return_exceptions=True,
                )
                for bars in results:
                    if isinstance(bars, list) and bars:
                        self.duckdb_store.upsert_bars(bars)
                        self.deep_brain.invalidate_symbol(bars[0].symbol)
                        updated_symbols += 1

        self._last_dnse_ohlc_sync_at = now_ict
        return updated_symbols

    async def run_cycle(
        self,
        manual_trigger: bool = False,
        now_override: datetime | None = None,
    ) -> dict[str, Any]:
        async with self._cycle_lock:
            now_ict = to_ict(now_override or datetime.now(tz=ICT_TZ))
            sess = detect_hose_session(now_ict)
            in_continuous = sess in (MarketSession.MORNING_CONTINUOUS, MarketSession.AFTERNOON_CONTINUOUS)

            await self.refresh_live_dnse_bars(force=manual_trigger)
            portfolio = await self.dnse_adapter.sync_live_state(force=True)
            live_orders = self.dnse_adapter.get_orders(limit=50)

            bulk_loaded = self.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=260, min_bars=40)
            bars_by_sym: dict[str, pd.DataFrame] = {}
            meta_by_sym = dict(KNOWN_SYMBOL_METADATA)

            held_live_px = {h.symbol.upper(): h.market_price_vnd for h in portfolio.holdings if h.market_price_vnd > 0}
            for sym_k, df_k in bulk_loaded.items():
                if sym_k == "VNINDEX":
                    continue
                bars_by_sym[sym_k] = df_k
                meta_by_sym[sym_k] = get_symbol_metadata(sym_k)
                if sym_k.upper() not in held_live_px:
                    self.dnse_adapter.update_market_price(sym_k, float(df_k["close"].iloc[-1]))

            for u_sym in self.settings.default_universe:
                if u_sym == "VNINDEX" or u_sym in bars_by_sym:
                    continue
                df = self.data_service.ensure_symbol_history(u_sym, timeframe="1D", min_bars=60)
                if len(df) >= 40:
                    bars_by_sym[u_sym] = df
                    meta_by_sym[u_sym] = get_symbol_metadata(u_sym)

            vni_df = bulk_loaded.get("VNINDEX")
            if vni_df is None or len(vni_df) < 40:
                vni_df = self.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=60)

            if sess == MarketSession.POST_CLOSE and now_ict.hour >= 15 and GLOBAL_PANEL_STACKER.needs_daily_retrain():
                ex_map = {k: meta_by_sym.get(k, (resolve_symbol_exchange(k), k, ""))[0] for k in bars_by_sym}
                await asyncio.to_thread(GLOBAL_PANEL_STACKER.train_on_panel, bars_by_sym, ex_map, vni_df)

            seen_today_ids: set[str] = set()
            today_bought_vnd = 0.0
            for o_hist in (list(live_orders) + self.state_store.list_orders(limit=40)):
                if o_hist.order_id in seen_today_ids:
                    continue
                seen_today_ids.add(o_hist.order_id)
                if (
                    o_hist.mode == self.dnse_adapter.mode_name
                    and o_hist.side == OrderSide.BUY
                    and o_hist.status in (OrderStatus.FILLED, OrderStatus.PENDING)
                    and to_ict(o_hist.created_at).date() == now_ict.date()
                ):
                    px_used = o_hist.fill_price_vnd or o_hist.requested_price_vnd
                    today_bought_vnd += o_hist.quantity * px_used * 1.0005

            liquid_pool_today = portfolio.cash_vnd + today_bought_vnd
            if liquid_pool_today >= 350_000.0:
                deployable_cash_today = max(0.0, min(portfolio.cash_vnd, liquid_pool_today * 0.55 - today_bought_vnd))
                pacing_mode_vi = f"Gối đầu 2 nhịp T+2.5 (55% vốn/ngày · Nay đã mua {today_bought_vnd:,.0f}đ, còn hạn mức {deployable_cash_today:,.0f}đ)"
            else:
                deployable_cash_today = portfolio.cash_vnd
                pacing_mode_vi = "Đánh gọn 1 nhịp (<350K)"

            eff_budget = max(5_000.0, deployable_cash_today if deployable_cash_today >= 10_000.0 else portfolio.cash_vnd)

            plan = self.deep_brain.build_beginner_autopilot_plan(
                budget_vnd=eff_budget,
                bars_by_symbol=bars_by_sym,
                meta_by_symbol=meta_by_sym,
                vnindex_df=vni_df,
                current_holdings=portfolio.holdings,
                risk_profile=self._risk_profile,
                allow_odd_lot=True,
                market_intel=self.market_intel,
                enable_live_intel=True,
                capital_pacing_mode_vi=pacing_mode_vi,
            )

            self._scan_count += 1
            self._last_scan_at = now_ict
            self._next_scan_at = now_ict + timedelta(seconds=self._interval_seconds)
            self._last_best_symbol = plan.best_pick.symbol
            self._last_best_score = plan.best_pick.master_score
            self._last_market_badge_vi = plan.market_status_badge_vi

            executed_orders: list[OrderRecord] = []

            if not in_continuous:
                bp = plan.best_pick
                self._last_action_vi = (
                    f"Đã quét đa luồng 104 Huyền thoại + 108 Công thức Toán ({now_ict.strftime('%H:%M:%S')}): "
                    f"Mã dẫn đầu #{bp.symbol} ({bp.master_score:.1f}/100 · Hội tụ {bp.confluence_win_prob_pct:.1f}%) · {SESSION_LABELS_VI.get(sess, sess.value)} — "
                    f"Robot sẽ tự động khớp lệnh ngay khi sàn vào giờ (09:15–11:30 & 13:00–14:30)!"
                )
            elif self.risk_manager.kill_switch_active:
                self._last_action_vi = "Đang khóa bảo vệ khẩn cấp (Kill Switch) — Robot tạm ngừng mua mới."
            elif not self.dnse_adapter.has_valid_trading_token():
                self._last_action_vi = (
                    "Sàn đang mở cửa nhưng phiên OTP 8 tiếng chưa mở! "
                    "Hãy nhập 6 số Smart OTP ở đầu trang để Robot AI tự động mua/bán ngay."
                )
                should_remind = (
                    self._last_otp_reminder_at is None
                    or (now_ict - self._last_otp_reminder_at).total_seconds() >= 7200.0
                )
                if should_remind:
                    self._last_otp_reminder_at = now_ict
                    await self.alert_client.notify_otp_unlock_needed(portfolio.cash_vnd)
            else:
                cancelled_stale_ids: set[str] = set()
                for ord_item in live_orders:
                    if ord_item.status == OrderStatus.PENDING and ord_item.side == OrderSide.BUY:
                        age_seconds = (now_ict - to_ict(ord_item.created_at)).total_seconds()
                        if age_seconds >= 1500.0:
                            try:
                                await self.dnse_adapter.cancel_order(ord_item.order_id)
                                cancelled_stale_ids.add(ord_item.order_id)
                            except Exception:
                                pass
                if cancelled_stale_ids:
                    portfolio = await self.dnse_adapter.sync_live_state(force=True)
                    live_orders = [o for o in self.dnse_adapter.get_orders(limit=50) if o.order_id not in cancelled_stale_ids]

                pending_syms = {
                    o.symbol.upper()
                    for o in live_orders
                    if o.status == OrderStatus.PENDING and o.order_id not in cancelled_stale_ids
                }
                existing_stops = await self.dnse_adapter.fetch_stop_orders()
                active_stop_by_sym = {
                    s.symbol.upper(): s
                    for s in existing_stops
                    if s.side == OrderSide.SELL
                    and s.condition_operator == "<="
                    and s.status.lower() in ("new", "pending", "pendingnew")
                }

                for adv in plan.holding_sell_advices:
                    sym = adv.symbol.upper()
                    if not adv.settled_t25 or sym in pending_syms:
                        continue
                    hold_obj = next((h for h in portfolio.holdings if h.symbol == sym), None)
                    if hold_obj is None or hold_obj.sellable_qty <= 0:
                        continue

                    target_sell_qty = 0
                    sell_reason_vi = ""
                    if adv.action_code == "CAT_LO_NGAY":
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"Robot tự động CẮT LỖ bảo vệ vốn ({adv.gross_pnl_pct:+.2f}%)"
                    elif adv.action_code == "CHOT_LOI_TOAN_BO":
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"Robot tự động CHỐT LỜI toàn bộ ({adv.gross_pnl_pct:+.2f}%)"
                    elif adv.action_code == "CHOT_LOI_MOT_NUA" and hold_obj.sellable_qty >= 2:
                        target_sell_qty = max(1, hold_obj.sellable_qty // 2)
                        sell_reason_vi = f"Robot tự động CHỐT LỜI 1/2 khóa lãi ({adv.gross_pnl_pct:+.2f}%)"

                    if target_sell_qty >= 1:
                        if is_covered_warrant_symbol(sym):
                            exch = Exchange.HOSE
                            sell_px = max(10.0, round((adv.current_price_vnd * 0.992) / 10.0) * 10.0)
                        else:
                            exch = resolve_symbol_exchange(sym)
                            sell_px = round_price_to_tick(adv.current_price_vnd * 0.998, exch, direction="down")
                        sell_req = OrderRequest(
                            symbol=sym,
                            exchange=exch,
                            side=OrderSide.SELL,
                            order_type=OrderType.LO,
                            quantity=target_sell_qty,
                            price_vnd=sell_px,
                            reference_price_vnd=adv.current_price_vnd,
                            bypass_session_filter=True,
                            allow_odd_lot=target_sell_qty < 100,
                            timestamp=now_ict,
                            reason=sell_reason_vi,
                        )
                        sell_rec = await self.dnse_adapter.submit_order(sell_req)
                        if sell_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                            executed_orders.append(sell_rec)
                            pending_syms.add(sym)
                            self._auto_orders_placed += 1
                            self._last_action_vi = (
                                f"ĐÃ TỰ ĐỘNG ĐẶT BÁN {target_sell_qty} cp {sym} @ {sell_px:,.0f}đ ({sell_reason_vi})!"
                            )
                    else:
                        sleeve_map_now = load_holding_sleeve_map(self.state_store)
                        h_sleeve: SleeveCode = sleeve_map_now.get(sym, "ROCKET_10_25")
                        exch = resolve_symbol_exchange(sym)
                        pnl_pct = ((adv.current_price_vnd - hold_obj.avg_cost_vnd) / max(1.0, hold_obj.avg_cost_vnd)) * 100.0
                        if h_sleeve == "INCOME_RESERVE":
                            if pnl_pct >= 2.2:
                                desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.005, exch, direction="up")
                                stop_reason = "STOP_DUPHONG_HOA_VON"
                            else:
                                desired_stop = max(
                                    adv.hard_stop_vnd,
                                    round_price_to_tick(hold_obj.avg_cost_vnd * 0.960, exch, direction="down"),
                                )
                                stop_reason = "STOP_DUPHONG_BAO_VE"
                        elif h_sleeve == "MOONSHOT_50_PLUS":
                            if pnl_pct >= 38.0:
                                desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.250, exch, direction="up")
                                stop_reason = "STOP_MOON50_KHOA_25PCT"
                            elif pnl_pct >= 22.0:
                                desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.120, exch, direction="up")
                                stop_reason = "STOP_MOON50_KHOA_12PCT"
                            elif pnl_pct >= 8.0:
                                desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.018, exch, direction="up")
                                stop_reason = "STOP_MOON50_HOA_VON_GONG_50PCT"
                            else:
                                desired_stop = max(
                                    adv.hard_stop_vnd,
                                    round_price_to_tick(hold_obj.avg_cost_vnd * 0.925, exch, direction="down"),
                                )
                                stop_reason = "STOP_MOON50_BAO_VE"
                        elif pnl_pct >= 10.5:
                            desired_stop = max(
                                round_price_to_tick(hold_obj.avg_cost_vnd * 1.065, exch, direction="up"),
                                adv.trailing_stop_vnd,
                                round_price_to_tick(adv.current_price_vnd * 0.968, exch, direction="down"),
                            )
                            stop_reason = "STOP_BAC3_KHOA_DAI_SONG_10PCT"
                        elif pnl_pct >= 4.5:
                            desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.008, exch, direction="up")
                            stop_reason = "STOP_BAC2_HOA_VON_GONG_TEN_LUA"
                        else:
                            desired_stop = max(
                                adv.hard_stop_vnd,
                                round_price_to_tick(hold_obj.avg_cost_vnd * 0.940, exch, direction="down"),
                            )
                            stop_reason = "STOP_BAC1_BAO_VE_VON"

                        curr_stop = active_stop_by_sym.get(sym)
                        need_new_stop = curr_stop is None
                        need_ratchet_up = (
                            curr_stop is not None and desired_stop >= curr_stop.stop_price_vnd * 1.008
                        )
                        if (need_new_stop or need_ratchet_up) and 0 < desired_stop < adv.current_price_vnd * 0.994:
                            try:
                                if curr_stop is not None and need_ratchet_up:
                                    await self.dnse_adapter.cancel_stop_order(curr_stop.order_id)
                                sl_trigger = round_price_to_tick(desired_stop, exch, direction="down")
                                sl_limit = round_price_to_tick(sl_trigger * 0.992, exch, direction="down")
                                new_st = await self.dnse_adapter.submit_stop_order(
                                    symbol=sym,
                                    side=OrderSide.SELL,
                                    quantity=hold_obj.sellable_qty,
                                    stop_price_vnd=sl_trigger,
                                    order_price_vnd=sl_limit,
                                    condition_operator="<=",
                                    valid_days=20,
                                    reason=stop_reason,
                                )
                                active_stop_by_sym[sym] = new_st
                            except Exception:
                                pass

                sold_this_cycle = any(o.side == OrderSide.SELL for o in executed_orders)
                if sold_this_cycle:
                    await asyncio.sleep(1.2)
                    portfolio = await self.dnse_adapter.sync_live_state(force=True)
                    live_orders = self.dnse_adapter.get_orders(limit=50)
                    deployable_cash_today = max(deployable_cash_today, portfolio.cash_vnd)
                    if deployable_cash_today >= 6_000.0:
                        plan = self.deep_brain.build_beginner_autopilot_plan(
                            budget_vnd=deployable_cash_today,
                            bars_by_symbol=bars_by_sym,
                            meta_by_symbol=meta_by_sym,
                            vnindex_df=vni_df,
                            current_holdings=portfolio.holdings,
                            risk_profile=self._risk_profile,
                            allow_odd_lot=True,
                            market_intel=self.market_intel,
                            enable_live_intel=True,
                            capital_pacing_mode_vi="Đảo hàng liên hoàn 60s vừa chốt lời sang siêu cổ mới",
                        )

                has_pending_buy = any(
                    o.status == OrderStatus.PENDING and o.side == OrderSide.BUY for o in live_orders
                )
                camp = plan.campaign_1m
                held_any_cw = any(is_covered_warrant_symbol(h.symbol) and h.total_qty > 0 for h in portfolio.holdings)
                if (
                    not has_pending_buy
                    and not held_any_cw
                    and camp is not None
                    and camp.auto_cw_booster_authorized
                    and camp.cw_sniper_report.top_pick is not None
                    and camp.cw_sniper_report.top_pick.snipe_grade == "S_PLUS_SNIPE"
                    and camp.cw_sniper_report.top_pick.days_to_last_trading >= 40
                    and camp.cw_sniper_report.top_pick.cw_symbol not in pending_syms
                ):
                    top_cw = camp.cw_sniper_report.top_pick
                    cw_pool = min(deployable_cash_today, camp.cw_allocation_cap_vnd)
                    if cw_pool >= top_cw.cw_price_vnd * 100.0 * 1.003:
                        cw_sec = await self.dnse_adapter.fetch_symbol_secdef_info(top_cw.cw_symbol, odd_lot=False)
                        cw_admin = str((cw_sec or {}).get("symbolAdminStatusCode") or "NRM").upper()
                        cw_halt = str((cw_sec or {}).get("securityStatus") or "NO_HALT").upper()
                        if cw_admin not in ("SUS", "DEL", "RES", "HALT") and cw_halt in ("NO_HALT", "N", ""):
                            cw_lim = await self.dnse_adapter.fetch_symbol_price_limits_vnd(top_cw.cw_symbol, odd_lot=False)
                            cw_ref = top_cw.cw_price_vnd
                            raw_cw_px = top_cw.best_ask_vnd if top_cw.best_ask_vnd > 0 else top_cw.cw_price_vnd
                            if cw_lim is not None:
                                cw_ref, cw_flr, cw_ceil = cw_lim
                                raw_cw_px = min(max(raw_cw_px, cw_flr), cw_ceil)
                            cw_entry_px = max(10.0, round(raw_cw_px / 10.0) * 10.0)
                            cw_lots = min(top_cw.recommended_board_lots, int(cw_pool // (cw_entry_px * 100.0 * 1.002)))
                            cw_qty = cw_lots * 100
                            if cw_qty >= 100:
                                cw_req = OrderRequest(
                                    symbol=top_cw.cw_symbol,
                                    exchange=Exchange.HOSE,
                                    side=OrderSide.BUY,
                                    order_type=OrderType.LO,
                                    quantity=cw_qty,
                                    price_vnd=cw_entry_px,
                                    reference_price_vnd=cw_ref,
                                    stop_loss_vnd=top_cw.stop_loss_vnd,
                                    take_profit_vnd=top_cw.take_profit_target_vnd,
                                    conviction_score=top_cw.composite_score,
                                    ai_decision="APPROVE",
                                    bypass_session_filter=True,
                                    allow_odd_lot=False,
                                    timestamp=now_ict,
                                    reason=f"V16_MO_NO_RAN_NO_CW ({top_cw.effective_gearing:.1f}x · Mẹ {top_cw.underlying_symbol})",
                                )
                                cw_rec = await self.dnse_adapter.submit_order(cw_req)
                                if cw_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                                    executed_orders.append(cw_rec)
                                    has_pending_buy = True
                                    deployable_cash_today = max(0.0, deployable_cash_today - cw_qty * cw_entry_px * 1.002)
                                    self._auto_orders_placed += 1
                                    self._last_action_vi = (
                                        f"ĐÃ TỰ ĐỘNG BẮN TỈA LÔ CHẴN {cw_qty} CW {top_cw.cw_symbol} (Đòn bẩy {top_cw.effective_gearing:.1f}x · Mẹ {top_cw.underlying_symbol}) "
                                        f"@ {cw_entry_px:,.0f}đ | Mục tiêu: {top_cw.take_profit_target_vnd:,.0f}đ (+{top_cw.expected_cw_gain_pct:.1f}%) | Cắt lỗ: {top_cw.stop_loss_vnd:,.0f}đ"
                                    )

                bb = plan.barbell_plan
                opt_legs = bb.ai_residual_cash_plan.optimal_legs if bb is not None else []
                chosen_leg = opt_legs[0] if opt_legs else None
                target_sleeve: SleeveCode = (
                    chosen_leg.sleeve_code
                    if chosen_leg is not None
                    else (bb.next_priority_sleeve if bb is not None else "ROCKET_10_25")
                )
                bp = plan.best_pick
                if chosen_leg is not None and deployable_cash_today >= chosen_leg.entry_price_vnd * 1.003:
                    if bp.symbol != chosen_leg.symbol:
                        leg_profile: RiskProfileType = "CAN_BANG" if target_sleeve == "INCOME_RESERVE" else "SAN_SONG_MANH_BAO"
                        leg_dec = self.deep_brain.analyze_symbol_and_budget(
                            target_symbol=chosen_leg.symbol,
                            budget_vnd=max(chosen_leg.estimated_cost_vnd * 1.05, deployable_cash_today),
                            bars_by_symbol=bars_by_sym,
                            meta_by_symbol=meta_by_sym,
                            vnindex_df=vni_df,
                            risk_profile=leg_profile,
                            allow_odd_lot=True,
                            market_intel=self.market_intel,
                            enable_live_intel=True,
                        )
                        if leg_dec.should_place_order and leg_dec.recommended_shares >= 1:
                            bp = leg_dec

                already_held = any(h.symbol == bp.symbol and h.total_qty > 0 for h in portfolio.holdings)
                actionable_now = bool(bp.should_place_order and bp.recommended_shares >= 1)

                if (
                    not has_pending_buy
                    and not already_held
                    and bp.symbol not in pending_syms
                    and actionable_now
                    and deployable_cash_today >= bp.recommended_entry_vnd * 1.005
                ):
                    sym_df = bars_by_sym.get(bp.symbol)
                    sig = (
                        self.signal_engine.generate_latest_signal(sym_df, symbol=bp.symbol, exchange=bp.exchange)
                        if sym_df is not None
                        else None
                    )
                    ai_env = None
                    if sig is not None:
                        try:
                            ai_env = await asyncio.wait_for(
                                self.ai_analyst.evaluate_signal(sig, vnindex_df=vni_df),
                                timeout=10.0,
                            )
                        except Exception:
                            ai_env = None
                    ai_dec = ai_env.verdict.decision if ai_env else "APPROVE"

                    if ai_dec == "VETO":
                        self._last_action_vi = (
                            f"Hội đồng Huyền thoại & Toán học chọn {bp.symbol} nhưng AI Đọc Tin Tức phát hiện cờ đỏ (VETO) — "
                            f"Robot đã chặn mua để giữ an toàn tiền thật của bạn!"
                        )
                    else:
                        target_tp = bp.big_wave_target_vnd if bp.big_wave_target_vnd > 0 else bp.take_profit_vnd
                        is_odd = bp.recommended_shares < 100
                        sec_row = await self.dnse_adapter.fetch_symbol_secdef_info(bp.symbol, odd_lot=is_odd)
                        admin_st = str((sec_row or {}).get("symbolAdminStatusCode") or "NRM").upper()
                        sec_st = str((sec_row or {}).get("securityStatus") or "NO_HALT").upper()
                        method_st = str((sec_row or {}).get("symbolTradingMethodStatusCode") or "NRM").upper()
                        krx_blocked = (
                            admin_st in ("SUS", "DEL", "RES", "HALT")
                            or sec_st not in ("NO_HALT", "N", "")
                            or method_st not in ("NRM", "")
                        )
                        if krx_blocked:
                            self._last_action_vi = f"Đã chặn mua {bp.symbol} do mã thuộc diện hạn chế/đình chỉ trên KRX ({admin_st}/{sec_st})."
                            final_qty = 0
                            fast_entry_px = bp.recommended_entry_vnd
                            ref_px = bp.recommended_entry_vnd
                        else:
                            is_anti_fomo_vwap = bp.execution_tactic_vi.startswith("CHỐNG FOMO")
                            live_ask = bp.omni_intel.board.best_ask_1_vnd if bp.omni_intel is not None else 0.0
                            if is_anti_fomo_vwap:
                                raw_fast_px = bp.recommended_entry_vnd
                            elif live_ask > 0:
                                raw_fast_px = live_ask * (1.004 if is_odd else 1.0)
                            else:
                                cushion_mult = 1.012 if is_odd else 1.005
                                raw_fast_px = bp.recommended_entry_vnd * cushion_mult
                            limits = await self.dnse_adapter.fetch_symbol_price_limits_vnd(bp.symbol, odd_lot=is_odd)
                            ref_px = bp.recommended_entry_vnd
                            if limits is not None:
                                ref_px, floor_px, ceil_px = limits
                                raw_fast_px = min(max(raw_fast_px, floor_px), ceil_px)
                            fast_entry_px = round_price_to_tick(raw_fast_px, bp.exchange, direction="down")
                            if limits is not None and fast_entry_px < limits[1]:
                                fast_entry_px = round_price_to_tick(limits[1], bp.exchange, direction="up")

                            unit_cost_est = fast_entry_px * (
                                1.0
                                + self.dnse_adapter.friction.buy_fee_pct
                                + self.dnse_adapter.friction.slippage_bps / 10_000.0
                                + 0.001
                            )
                            max_afford_qty = int(deployable_cash_today // max(1.0, unit_cost_est))
                            if chosen_leg is not None and chosen_leg.symbol == bp.symbol and len(opt_legs) >= 2:
                                final_qty = min(chosen_leg.shares, max_afford_qty)
                            else:
                                final_qty = min(bp.recommended_shares, max_afford_qty)
                            if not is_odd and final_qty >= 100:
                                final_qty = (final_qty // 100) * 100

                        if target_sleeve == "INCOME_RESERVE":
                            target_tp = round_price_to_tick(fast_entry_px * 1.045, bp.exchange, direction="up")
                        elif target_sleeve == "MOONSHOT_50_PLUS":
                            m_mult = 1.68 if bp.exchange.value == "UPCOM" else (1.58 if bp.exchange.value == "HNX" else 1.52)
                            target_tp = round_price_to_tick(fast_entry_px * m_mult, bp.exchange, direction="up")
                        else:
                            target_tp = max(target_tp, round_price_to_tick(fast_entry_px * 1.135, bp.exchange, direction="up"))

                        if final_qty >= 1:
                            if target_sleeve == "MOONSHOT_50_PLUS":
                                sleeve_tag = "THAP3_MOONSHOT_50PCT"
                                sleeve_label_vi = "Nấc 3 Siêu Đột Biến (>50%)"
                            elif target_sleeve == "INCOME_RESERVE":
                                sleeve_tag = "THAP3_DUPHONG_4PCT"
                                sleeve_label_vi = "Nấc 1 Dự Phòng (+4.5%)"
                            else:
                                sleeve_tag = "THAP3_TENLUA_10PCT"
                                sleeve_label_vi = "Nấc 2 Tên Lửa (>10%)"
                            buy_req = OrderRequest(
                                symbol=bp.symbol,
                                exchange=bp.exchange,
                                side=OrderSide.BUY,
                                order_type=OrderType.LO,
                                quantity=final_qty,
                                price_vnd=fast_entry_px,
                                reference_price_vnd=ref_px,
                                stop_loss_vnd=bp.stop_loss_vnd,
                                take_profit_vnd=target_tp,
                                conviction_score=bp.master_score,
                                ai_decision=ai_dec,
                                bypass_session_filter=True,
                                allow_odd_lot=final_qty < 100,
                                timestamp=now_ict,
                                reason=f"{sleeve_tag} ({bp.master_score:.1f}/100 · {len(bars_by_sym)} mã)",
                            )
                            buy_rec = await self.dnse_adapter.submit_order(buy_req)
                            if buy_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                                save_holding_sleeve(self.state_store, bp.symbol, target_sleeve)
                                executed_orders.append(buy_rec)
                                self._auto_orders_placed += 1
                                self._last_action_vi = (
                                    f"ĐÃ TỰ ĐỘNG MUA [{sleeve_label_vi}] {final_qty} cp {bp.symbol} ({bp.exchange.value}) @ {fast_entry_px:,.0f}đ | "
                                    f"Mục tiêu: {target_tp:,.0f}đ | Cắt lỗ bảo vệ: {bp.stop_loss_vnd:,.0f}đ"
                                )
                            else:
                                self._last_action_vi = f"Thử đặt lệnh tự động {bp.symbol} chưa thành công: {buy_rec.reason}"
                        else:
                            self._last_action_vi = f"Số dư {portfolio.cash_vnd:,.0f}đ chưa đủ mua 1 cp {bp.symbol} @ {fast_entry_px:,.0f}đ."
                elif not executed_orders:
                    held_txt = (
                        ", ".join(f"{h.symbol} ({h.total_qty} cp)" for h in portfolio.holdings if h.total_qty > 0)
                        if portfolio.holdings
                        else "Chưa giữ mã nào"
                    )
                    self._last_action_vi = (
                        f"Tự động quét vòng #{self._scan_count} ({now_ict.strftime('%H:%M:%S')} · {len(bars_by_sym)} mã 3 sàn): "
                        f"Đang nắm giữ [{held_txt}] | Tiền mặt còn lại: {portfolio.cash_vnd:,.0f}đ — "
                        f"Ứng viên kế tiếp: {bp.symbol} ({bp.master_score:.1f}/100đ)."
                    )

            updated_port = await self.dnse_adapter.sync_live_state(force=bool(executed_orders))
            st_dump = self.status(now_ict).model_dump(mode="json")
            await self.ws_hub.broadcast("autobot_status", st_dump)
            if executed_orders:
                for eo in executed_orders:
                    await self.ws_hub.broadcast("order_event", eo.model_dump(mode="json"))
                await self.ws_hub.broadcast("portfolio_update", updated_port.model_dump(mode="json"))

            return {
                "autobot": st_dump,
                "plan": plan.model_dump(mode="json"),
                "portfolio": updated_port.model_dump(mode="json"),
                "executed_orders": [o.model_dump(mode="json") for o in executed_orders],
            }
