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
from backend.quant.autonomous_wealth_maximizer import (
    AutonomousGoalMode,
    GOAL_LABELS_VI,
    build_autonomous_execution_queue,
    load_autonomous_goal_mode,
    save_autonomous_goal_mode,
)
from backend.quant.barbell_65_35_engine import SleeveCode, load_holding_sleeve_map, save_holding_sleeve
from backend.quant.deep_brain import DeepMarketBrain, RiskProfileType
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER
from backend.quant.signals import EnsembleSignalEngine
from backend.quant.t25_thousand_case_advisor import GLOBAL_T25_TOPUP_ADVISOR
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
    goal_mode: AutonomousGoalMode = "AUTO_MAX_COMPOUND_NEXUS"
    goal_title_vi: str = GOAL_LABELS_VI["AUTO_MAX_COMPOUND_NEXUS"]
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
    autonomous_queue_preview: list[dict[str, Any]] = []
    apex_telemetry: dict[str, Any] | None = None
    t25_topup_bundle: dict[str, Any] | None = None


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
        self._goal_mode: AutonomousGoalMode = load_autonomous_goal_mode(state_store)
        self._interval_seconds: int = 15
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
        self._last_queue_preview: list[dict[str, Any]] = []
        self._last_apex_telemetry: dict[str, Any] | None = None
        self._last_topup_bundle: dict[str, Any] | None = None
        self._last_action_vi: str = (
            f"Đang bật Siêu Lõi Tối Giản Tối Cường v22.0 [{GOAL_LABELS_VI[self._goal_mode]}] — Hiệu chuẩn 1.000 Case T+2.5 + Cố Vấn Nạp Min/Max!"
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
                self._interval_seconds = max(15, min(600, int(parsed["interval_seconds"])))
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
            goal_mode=self._goal_mode,
            goal_title_vi=GOAL_LABELS_VI.get(self._goal_mode, GOAL_LABELS_VI["AUTO_MAX_COMPOUND_NEXUS"]),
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
            autonomous_queue_preview=self._last_queue_preview,
            apex_telemetry=self._last_apex_telemetry,
            t25_topup_bundle=self._last_topup_bundle,
        )

    async def set_goal_mode(self, goal_mode: AutonomousGoalMode) -> LiveAutoBotStatus:
        self._goal_mode = save_autonomous_goal_mode(self.state_store, goal_mode)
        self._interval_seconds = 15 if self._goal_mode in ("AUTO_MAX_COMPOUND_NEXUS", "AUTO_TURBO_200PCT_MONTH1") else 25
        self._persist_config()
        self._last_action_vi = f"Đã chuyển Mục Tiêu Tự Trị sang: {GOAL_LABELS_VI[self._goal_mode]} — Phản xạ Keep-Alive {self._interval_seconds}s!"
        st = self.status()
        await self.ws_hub.broadcast("autobot_status", st.model_dump(mode="json"))
        return st

    async def configure(self, enabled: bool | None = None, interval_seconds: int | None = None) -> LiveAutoBotStatus:
        if enabled is not None:
            self._enabled = enabled
            if enabled:
                self.start_background_loop()
                self._last_action_vi = "Đã BẬT Robot AI Tự Động Sinh Lời — đang canh bảng trực tiếp!"
            else:
                self._last_action_vi = "Đã TẠM DỪNG Robot AI Tự Động theo yêu cầu của bạn."
        if interval_seconds is not None:
            self._interval_seconds = max(15, min(600, int(interval_seconds)))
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

            rt_snaps: dict[str, dict[str, float]] = {}
            board_lat_ms = 0.0
            if self.dnse_adapter.has_credentials() and bars_by_sym:
                rt_snaps = await self.dnse_adapter.fetch_realtime_board_snapshots(list(bars_by_sym.keys()))
                board_lat_ms = float(getattr(self.dnse_adapter, "_last_board_latency_ms", 0.0))
                for sym_rt, snap_rt in rt_snaps.items():
                    df_rt = bars_by_sym.get(sym_rt)
                    px_rt = float(snap_rt.get("price_vnd") or 0.0)
                    if df_rt is None or len(df_rt) == 0 or px_rt <= 0.0:
                        continue
                    df_patched = df_rt.copy()
                    last_i = df_patched.index[-1]
                    df_patched.at[last_i, "close"] = px_rt
                    df_patched.at[last_i, "high"] = max(float(df_patched.at[last_i, "high"]), float(snap_rt.get("high_vnd") or px_rt), px_rt)
                    df_patched.at[last_i, "low"] = min(float(df_patched.at[last_i, "low"]), float(snap_rt.get("low_vnd") or px_rt), px_rt)
                    vol_rt = float(snap_rt.get("volume_today") or 0.0)
                    if vol_rt > 0.0:
                        df_patched.at[last_i, "volume"] = max(float(df_patched.at[last_i, "volume"]), vol_rt)
                    bars_by_sym[sym_rt] = df_patched
                    self.dnse_adapter.update_market_price(sym_rt, px_rt)

            if sess == MarketSession.POST_CLOSE and now_ict.hour >= 15 and GLOBAL_PANEL_STACKER.needs_daily_retrain():
                ex_map = {k: meta_by_sym.get(k, (resolve_symbol_exchange(k), k, ""))[0] for k in bars_by_sym}
                await asyncio.to_thread(GLOBAL_PANEL_STACKER.train_on_panel, bars_by_sym, ex_map, vni_df)
                if GLOBAL_T25_TOPUP_ADVISOR.needs_recalibration():
                    await asyncio.to_thread(GLOBAL_T25_TOPUP_ADVISOR.run_1000_case_autotune, bars_by_sym, ex_map, vni_df, self.state_store)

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

            plan = await asyncio.to_thread(
                self.deep_brain.build_beginner_autopilot_plan,
                eff_budget,
                bars_by_sym,
                meta_by_sym,
                vni_df,
                portfolio.holdings,
                self._risk_profile,
                True,
                self.market_intel,
                True,
                pacing_mode_vi,
            )

            held_now_set = {h.symbol.upper() for h in portfolio.holdings if h.total_qty > 0}
            auto_rep = await asyncio.to_thread(
                build_autonomous_execution_queue,
                deployable_cash_today,
                portfolio.nav_vnd,
                self._goal_mode,
                plan.campaign_1m,
                plan.barbell_plan,
                plan.best_pick,
                held_now_set,
                bars_by_sym,
                vni_df,
                rt_snaps,
                self.state_store,
                portfolio.holdings,
                board_lat_ms,
                True,
            )
            self._last_queue_preview = [c.model_dump(mode="json") for c in auto_rep.execution_queue[:4]]
            self._last_apex_telemetry = auto_rep.apex_telemetry.model_dump(mode="json") if auto_rep.apex_telemetry else None
            self._last_topup_bundle = auto_rep.t25_topup_bundle.model_dump(mode="json") if auto_rep.t25_topup_bundle else None

            if (
                self.settings.live_trading_enabled
                and auto_rep.t25_topup_bundle is not None
                and auto_rep.t25_topup_bundle.topup_plan.should_topup_now
                and auto_rep.t25_topup_bundle.topup_plan.urgency_code == "DIAMOND_TOPUP_NOW"
                and sess in (MarketSession.PRE_OPEN, MarketSession.ATO, MarketSession.MORNING_CONTINUOUS, MarketSession.LUNCH_BREAK, MarketSession.AFTERNOON_CONTINUOUS)
            ):
                tp_pl = auto_rep.t25_topup_bundle.topup_plan
                kv_alert_k = f"v22_topup_alert_{tp_pl.target_symbol}"
                last_alert_raw = self.state_store.get_kv(kv_alert_k)
                last_alert_ts = float(last_alert_raw) if (last_alert_raw and last_alert_raw.replace(".", "", 1).isdigit()) else 0.0
                if (now_ict.timestamp() - last_alert_ts) >= 14_400.0:
                    self.state_store.set_kv(kv_alert_k, str(round(now_ict.timestamp(), 1)))
                    await self.alert_client.send_raw(
                        title=f"💎 TÍN HIỆU NẠP ĐÁNH LỚN T+2.5: #{tp_pl.target_symbol} ({tp_pl.empirical_t25_win_prob_pct:.1f}%)",
                        body=(
                            f"• Mã chuẩn KIM CƯƠNG S+ (đối chứng 1.000 case thực tế): {tp_pl.target_symbol} ({tp_pl.target_exchange}) @ {tp_pl.entry_price_vnd:,.0f} đ\n"
                            f"• Tiền mặt sẵn có: {tp_pl.current_cash_vnd:,.0f} đ (Chưa đủ mở trọn lô tối ưu)\n"
                            f"• NẠP TỐI THIỂU (Min): +{tp_pl.min_topup_vnd:,.0f} đ → Mua {tp_pl.min_total_qty} đv (Lãi T+2.5 kỳ vọng +{tp_pl.expected_t25_profit_min_vnd:,.0f} đ | Sóng lớn +{tp_pl.expected_wave_profit_min_vnd:,.0f} đ)\n"
                            f"• NẠP MỞ LÔ CHẴN 100 G1: +{tp_pl.optimal_lot100_topup_vnd:,.0f} đ (Khớp 1 giây bảng chính)\n"
                            f"• NẠP TỐI ĐA SINH LỜI CỰC ĐẠI (Max Kelly): +{tp_pl.max_topup_vnd:,.0f} đ → Mua {tp_pl.max_total_qty} đv (Lãi T+2.5 kỳ vọng +{tp_pl.expected_t25_profit_max_vnd:,.0f} đ | Sóng lớn +{tp_pl.expected_wave_profit_max_vnd:,.0f} đ | Dừng lỗ bảo vệ tối đa -{tp_pl.max_risk_loss_max_vnd:,.0f} đ)"
                        ),
                        priority="high",
                        tags=["gem", tp_pl.target_symbol.lower()],
                        category="SMART_TOPUP_ADVISOR",
                    )

            self._scan_count += 1
            self._last_scan_at = now_ict
            self._next_scan_at = now_ict + timedelta(seconds=self._interval_seconds)
            self._last_best_symbol = (
                auto_rep.execution_queue[0].symbol if auto_rep.execution_queue else plan.best_pick.symbol
            )
            self._last_best_score = plan.best_pick.master_score
            self._last_market_badge_vi = plan.market_status_badge_vi

            executed_orders: list[OrderRecord] = []

            if not in_continuous:
                top_q_txt = (
                    f"Hàng đợi Kelly g* số #1: #{auto_rep.execution_queue[0].symbol} (+{auto_rep.execution_queue[0].kelly_log_growth_g_star_pct:.2f}%/vòng · {auto_rep.execution_queue[0].source_engine})"
                    if auto_rep.execution_queue
                    else f"Mã dẫn đầu #{plan.best_pick.symbol}"
                )
                lat_badge = f" · Keep-Alive {board_lat_ms:.0f}ms" if board_lat_ms > 0 else ""
                self._last_action_vi = (
                    f"[{GOAL_LABELS_VI[self._goal_mode]}] Đã quét 8 Ngách ({now_ict.strftime('%H:%M:%S')}{lat_badge}): "
                    f"{top_q_txt} · {SESSION_LABELS_VI.get(sess, sess.value)} — "
                    f"Tự động thực thi ngay khi sàn vào giờ (09:15–11:30 & 13:00–14:30)!"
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

                defer_tp_window = bool(
                    auto_rep.apex_telemetry is not None
                    and auto_rep.apex_telemetry.intraday_clock.defer_soft_take_profit
                )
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
                    elif adv.action_code == "CHOT_LOI_TOAN_BO" and not (defer_tp_window and adv.gross_pnl_pct < 9.0):
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"Robot tự động CHỐT LỜI toàn bộ ({adv.gross_pnl_pct:+.2f}%)"
                    elif adv.action_code == "CHOT_LOI_MOT_NUA" and hold_obj.sellable_qty >= 2 and not (defer_tp_window and adv.gross_pnl_pct < 9.0):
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
                                f"ĐÃ TỰ ĐỘNG ĐẶT BÁN {target_sell_qty} đv {sym} @ {sell_px:,.0f}đ ({sell_reason_vi})!"
                            )
                    elif is_covered_warrant_symbol(sym):
                        pnl_pct = ((adv.current_price_vnd - hold_obj.avg_cost_vnd) / max(1.0, hold_obj.avg_cost_vnd)) * 100.0
                        if pnl_pct >= 40.0:
                            cw_stop = max(round((hold_obj.avg_cost_vnd * 1.30) / 10.0) * 10.0, round((adv.current_price_vnd * 0.91) / 10.0) * 10.0)
                            cw_st_reason = "STOP_CW_GONG_SIEU_SONG_40PCT"
                        elif pnl_pct >= 22.0:
                            cw_stop = max(round((hold_obj.avg_cost_vnd * 1.15) / 10.0) * 10.0, round((adv.current_price_vnd * 0.90) / 10.0) * 10.0)
                            cw_st_reason = "STOP_CW_KHOA_15PCT"
                        elif pnl_pct >= 9.0:
                            cw_stop = round((hold_obj.avg_cost_vnd * 1.03) / 10.0) * 10.0
                            cw_st_reason = "STOP_CW_HOA_VON"
                        else:
                            cw_stop = max(10.0, round((hold_obj.avg_cost_vnd * 0.885) / 10.0) * 10.0)
                            cw_st_reason = "STOP_CW_BAO_VE_VON"
                        curr_stop = active_stop_by_sym.get(sym)
                        need_new_stop = curr_stop is None
                        need_ratchet_up = curr_stop is not None and cw_stop >= curr_stop.stop_price_vnd + 10.0
                        if (need_new_stop or need_ratchet_up) and 10.0 <= cw_stop < adv.current_price_vnd - 10.0:
                            try:
                                if curr_stop is not None and need_ratchet_up:
                                    await self.dnse_adapter.cancel_stop_order(curr_stop.order_id)
                                sl_limit = max(10.0, round((cw_stop * 0.985) / 10.0) * 10.0)
                                new_st = await self.dnse_adapter.submit_stop_order(
                                    symbol=sym,
                                    side=OrderSide.SELL,
                                    quantity=hold_obj.sellable_qty,
                                    stop_price_vnd=cw_stop,
                                    order_price_vnd=sl_limit,
                                    condition_operator="<=",
                                    valid_days=20,
                                    reason=cw_st_reason,
                                )
                                active_stop_by_sym[sym] = new_st
                            except Exception:
                                pass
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
                        plan = await asyncio.to_thread(
                            self.deep_brain.build_beginner_autopilot_plan,
                            deployable_cash_today,
                            bars_by_sym,
                            meta_by_sym,
                            vni_df,
                            portfolio.holdings,
                            self._risk_profile,
                            True,
                            self.market_intel,
                            True,
                            "Đảo hàng liên hoàn 15s vừa chốt lời sang vũ khí Kelly g* mới",
                        )

                held_now_set = {h.symbol.upper() for h in portfolio.holdings if h.total_qty > 0}
                auto_rep = await asyncio.to_thread(
                    build_autonomous_execution_queue,
                    deployable_cash_today,
                    portfolio.nav_vnd,
                    self._goal_mode,
                    plan.campaign_1m,
                    plan.barbell_plan,
                    plan.best_pick,
                    held_now_set | pending_syms,
                    bars_by_sym,
                    vni_df,
                    rt_snaps,
                    self.state_store,
                    portfolio.holdings,
                    board_lat_ms,
                    True,
                )
                self._last_queue_preview = [c.model_dump(mode="json") for c in auto_rep.execution_queue[:4]]
                self._last_apex_telemetry = auto_rep.apex_telemetry.model_dump(mode="json") if auto_rep.apex_telemetry else None
                self._last_topup_bundle = auto_rep.t25_topup_bundle.model_dump(mode="json") if auto_rep.t25_topup_bundle else None

                has_pending_buy = any(
                    o.status == OrderStatus.PENDING and o.side == OrderSide.BUY for o in live_orders
                )
                held_cw_count = sum(
                    1 for h in portfolio.holdings if is_covered_warrant_symbol(h.symbol) and h.total_qty > 0
                )
                max_cw_positions = 2 if auto_rep.cw_cap_vnd >= 140_000.0 else 1

                if not has_pending_buy and deployable_cash_today >= 6_000.0:
                    for cand in auto_rep.execution_queue:
                        if not cand.affordable_now or cand.symbol in pending_syms or (cand.symbol in held_now_set and not cand.is_pyramid_addon):
                            continue

                        fresh_map = await self.dnse_adapter.fetch_realtime_board_snapshots([cand.symbol])
                        fresh_q = fresh_map.get(cand.symbol) or {}
                        rt_ask = float(fresh_q.get("best_ask_1_vnd") or 0.0)
                        rt_bid = float(fresh_q.get("best_bid_1_vnd") or 0.0)
                        rt_match = float(fresh_q.get("price_vnd") or 0.0)
                        check_px = rt_ask if rt_ask > 0 else rt_match
                        if check_px > 0:
                            if check_px > cand.entry_price_vnd * 1.032:
                                continue
                            if check_px <= cand.stop_loss_vnd * 1.008:
                                continue
                        if rt_ask > 0 and rt_bid > 0 and ((rt_ask - rt_bid) / rt_ask) > 0.048:
                            continue

                        if cand.asset_kind == "COVERED_WARRANT":
                            if not auto_rep.cw_allowed or held_cw_count >= max_cw_positions:
                                continue
                            cw_pool = min(deployable_cash_today, auto_rep.cw_cap_vnd)
                            base_cw_px = rt_ask if rt_ask > 0 else (rt_match if rt_match > 0 else cand.entry_price_vnd)
                            if cw_pool < base_cw_px * 100.0 * 1.002:
                                continue
                            cw_sec = await self.dnse_adapter.fetch_symbol_secdef_info(cand.symbol, odd_lot=False)
                            cw_admin = str((cw_sec or {}).get("symbolAdminStatusCode") or "NRM").upper()
                            cw_halt = str((cw_sec or {}).get("securityStatus") or "NO_HALT").upper()
                            if cw_admin in ("SUS", "DEL", "RES", "HALT") or cw_halt not in ("NO_HALT", "N", ""):
                                continue
                            cw_lim = await self.dnse_adapter.fetch_symbol_price_limits_vnd(cand.symbol, odd_lot=False)
                            cw_ref = base_cw_px
                            raw_cw_px = base_cw_px
                            if cw_lim is not None:
                                cw_ref, cw_flr, cw_ceil = cw_lim
                                raw_cw_px = min(max(raw_cw_px, cw_flr), cw_ceil)
                            cw_entry_px = max(10.0, round(raw_cw_px / 10.0) * 10.0)
                            cw_lots = min(max(1, cand.recommended_qty // 100), int(cw_pool // (cw_entry_px * 100.0 * 1.002)))
                            cw_qty = cw_lots * 100
                            if cw_qty < 100:
                                continue
                            cw_req = OrderRequest(
                                symbol=cand.symbol,
                                exchange=Exchange.HOSE,
                                side=OrderSide.BUY,
                                order_type=OrderType.LO,
                                quantity=cw_qty,
                                price_vnd=cw_entry_px,
                                reference_price_vnd=cw_ref,
                                stop_loss_vnd=cand.stop_loss_vnd,
                                take_profit_vnd=cand.take_profit_vnd,
                                conviction_score=min(98.0, 60.0 + cand.kelly_log_growth_g_star_pct * 4.0),
                                ai_decision="APPROVE",
                                bypass_session_filter=True,
                                allow_odd_lot=False,
                                timestamp=now_ict,
                                reason=f"V21_APEX_{cand.source_engine} ({cand.bullish_legends_count}/{cand.total_legends}L · g* +{cand.kelly_log_growth_g_star_pct:.2f}%)",
                            )
                            cw_rec = await self.dnse_adapter.submit_order(cw_req)
                            if cw_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                                executed_orders.append(cw_rec)
                                pending_syms.add(cand.symbol)
                                held_cw_count += 1
                                deployable_cash_today = max(0.0, deployable_cash_today - cw_qty * cw_entry_px * 1.002)
                                self._auto_orders_placed += 1
                                self._last_action_vi = (
                                    f"ĐÃ TỰ ĐỘNG BẮN TỈA 8 NGÁCH [{cand.source_engine}] {cw_qty} CW {cand.symbol} @ {cw_entry_px:,.0f}đ | "
                                    f"{cand.bullish_legends_count}/{cand.total_legends} Huyền thoại · Kelly g* = +{cand.kelly_log_growth_g_star_pct:.2f}%/vòng!"
                                )
                                if deployable_cash_today < 12_000.0:
                                    break
                        else:
                            sym_df = bars_by_sym.get(cand.symbol)
                            sig = (
                                self.signal_engine.generate_latest_signal(sym_df, symbol=cand.symbol, exchange=cand.exchange)
                                if sym_df is not None
                                else None
                            )
                            ai_dec = "APPROVE"
                            if sig is not None:
                                try:
                                    ai_env = await asyncio.wait_for(
                                        self.ai_analyst.evaluate_signal(sig, vnindex_df=vni_df),
                                        timeout=8.0,
                                    )
                                    if ai_env is not None:
                                        ai_dec = ai_env.verdict.decision
                                except Exception:
                                    ai_dec = "APPROVE"
                            if ai_dec == "VETO":
                                continue

                            is_odd = cand.recommended_qty < 100
                            sec_row = await self.dnse_adapter.fetch_symbol_secdef_info(cand.symbol, odd_lot=is_odd)
                            admin_st = str((sec_row or {}).get("symbolAdminStatusCode") or "NRM").upper()
                            sec_st = str((sec_row or {}).get("securityStatus") or "NO_HALT").upper()
                            method_st = str((sec_row or {}).get("symbolTradingMethodStatusCode") or "NRM").upper()
                            if (
                                admin_st in ("SUS", "DEL", "RES", "HALT")
                                or sec_st not in ("NO_HALT", "N", "")
                                or method_st not in ("NRM", "")
                            ):
                                continue

                            odd_vwap_rt = float(fresh_q.get("odd_lot_vwap_vnd") or 0.0)
                            if is_odd and cand.odd_lot_discount_pct >= 1.5 and odd_vwap_rt > 0:
                                raw_fast_px = odd_vwap_rt * 1.005
                            elif rt_ask > 0:
                                raw_fast_px = rt_ask * (1.004 if is_odd else 1.0)
                            else:
                                cushion_mult = 1.012 if is_odd else 1.005
                                raw_fast_px = (rt_match if rt_match > 0 else cand.entry_price_vnd) * cushion_mult
                            limits = await self.dnse_adapter.fetch_symbol_price_limits_vnd(cand.symbol, odd_lot=is_odd)
                            ref_px = rt_match if rt_match > 0 else cand.entry_price_vnd
                            if limits is not None:
                                ref_px, floor_px, ceil_px = limits
                                raw_fast_px = min(max(raw_fast_px, floor_px), ceil_px)
                            fast_entry_px = round_price_to_tick(raw_fast_px, cand.exchange, direction="down")
                            if limits is not None and fast_entry_px < limits[1]:
                                fast_entry_px = round_price_to_tick(limits[1], cand.exchange, direction="up")

                            unit_cost_est = fast_entry_px * (
                                1.0
                                + self.dnse_adapter.friction.buy_fee_pct
                                + self.dnse_adapter.friction.slippage_bps / 10_000.0
                                + 0.001
                            )
                            max_afford_qty = int(deployable_cash_today // max(1.0, unit_cost_est))
                            final_qty = min(cand.recommended_qty, max_afford_qty)
                            if not is_odd and final_qty >= 100:
                                final_qty = (final_qty // 100) * 100
                            if final_qty < 1:
                                continue

                            buy_req = OrderRequest(
                                symbol=cand.symbol,
                                exchange=cand.exchange,
                                side=OrderSide.BUY,
                                order_type=OrderType.LO,
                                quantity=final_qty,
                                price_vnd=fast_entry_px,
                                reference_price_vnd=ref_px,
                                stop_loss_vnd=cand.stop_loss_vnd,
                                take_profit_vnd=cand.take_profit_vnd,
                                conviction_score=min(98.0, 58.0 + cand.kelly_log_growth_g_star_pct * 4.0),
                                ai_decision=ai_dec,
                                bypass_session_filter=True,
                                allow_odd_lot=final_qty < 100,
                                timestamp=now_ict,
                                reason=f"V21_APEX_{cand.source_engine} ({cand.bullish_legends_count}/{cand.total_legends}L · g* +{cand.kelly_log_growth_g_star_pct:.2f}%)",
                            )
                            buy_rec = await self.dnse_adapter.submit_order(buy_req)
                            if buy_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                                save_holding_sleeve(self.state_store, cand.symbol, cand.sleeve_tag)
                                executed_orders.append(buy_rec)
                                pending_syms.add(cand.symbol)
                                deployable_cash_today = max(0.0, deployable_cash_today - final_qty * unit_cost_est)
                                self._auto_orders_placed += 1
                                self._last_action_vi = (
                                    f"ĐÃ TỰ ĐỘNG MUA [{cand.source_engine}] {final_qty} cp {cand.symbol} ({cand.exchange.value}) @ {fast_entry_px:,.0f}đ | "
                                    f"Kelly g* = +{cand.kelly_log_growth_g_star_pct:.2f}%/vòng | Đích {cand.take_profit_vnd:,.0f}đ | SL {cand.stop_loss_vnd:,.0f}đ"
                                )
                                break

                if not executed_orders:
                    held_txt = (
                        ", ".join(f"{h.symbol} ({h.total_qty})" for h in portfolio.holdings if h.total_qty > 0)
                        if portfolio.holdings
                        else "Chưa giữ mã nào"
                    )
                    self._last_action_vi = (
                        f"[{GOAL_LABELS_VI[self._goal_mode]}] Vòng #{self._scan_count} ({now_ict.strftime('%H:%M:%S')}): "
                        f"Đang nắm giữ [{held_txt}] | {auto_rep.status_headline_vi}"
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
