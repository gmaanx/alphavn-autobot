import asyncio
from datetime import datetime, timedelta
import json
from typing import Any, Callable

import pandas as pd
from pydantic import BaseModel

from backend.ai.analyst import AIAnalystService
from backend.ai.sovereign_blackboard import GLOBAL_SOVEREIGN_BLACKBOARD
from backend.alerts.ntfy_client import NtfyAlertClient
from backend.api.ws_hub import WebSocketHub
from backend.brokers.dnse.odd_lot_exit import (
    ClientOddLotExitEngine,
    enforce_g1_new_buy_quantity,
    split_sellable_quantities,
)
from backend.brokers.dnse_adapter import DNSELightSpeedAdapter
from backend.config import Settings
from backend.core.database import DuckDBStore, SQLiteStateStore, is_micro_capital_odd_lot_enabled
from backend.brokers.dnse.bot_buy_mixin import AutoBotBuyExecutionMixin
from backend.brokers.dnse.bot_vault_news_mixin import AutoBotVaultNewsMixin
from backend.brokers.dnse.live_holding_watcher import LiveHoldingPulseWatcher
from backend.brokers.dnse.withdrawal_vault import evaluate_withdrawal_vault_plan, load_withdrawal_vault
from backend.core.distributed_lock import DistributedHeartbeatLock
from backend.core.models import (
    Exchange,
    ExecutionMode,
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
from backend.quant.pillars.fast_velocity_sniper import (
    evaluate_trailing_peak_surge_harvest,
    should_fast_recycle_stagnant_t3_holding,
)
from backend.quant.signals import EnsembleSignalEngine
from backend.quant.t25_thousand_case_advisor import GLOBAL_T25_TOPUP_ADVISOR
from backend.quant.vn_shadow_paper_arena import VNShadowPaperArena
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
    shadow_paper_summary: dict[str, Any] | None = None



class LiveAutoTradingBot(AutoBotBuyExecutionMixin, AutoBotVaultNewsMixin):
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
        is_live_active_fn: Callable[[], bool] | None = None,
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
        self._is_live_active_fn = is_live_active_fn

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
        self.odd_lot_exit_engine = ClientOddLotExitEngine()
        self.live_holding_watcher = LiveHoldingPulseWatcher()
        self.shadow_paper = VNShadowPaperArena(state_store=state_store)
        self._pulse_task: asyncio.Task[None] | None = None
        self._last_corp_action_sync_date: str = ""
        self._last_observed_cash_vnd: float | None = None
        self._notified_filled_ids: set[str] = set()
        self._notified_t25_unlock_date: str = ""
        self.distributed_lock = DistributedHeartbeatLock(settings)
        self._last_action_vi: str = (
            f"Đang bật Siêu Lõi Tối Giản Tối Cường v23.0 [{GOAL_LABELS_VI[self._goal_mode]}] — Khóa Lô Lẻ G4 + Cổng Chế Độ & Kelly Conformal 90%!"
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
            shadow_paper_summary=self.shadow_paper.build_compact_status_summary(),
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
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop_worker())
        if self._pulse_task is None or self._pulse_task.done():
            self._pulse_task = asyncio.create_task(self._live_holding_pulse_worker())

    async def stop_background_loop(self) -> None:
        for t_ref in (self._task, self._pulse_task):
            if t_ref is not None and not t_ref.done():
                t_ref.cancel()
                try:
                    await t_ref
                except asyncio.CancelledError:
                    pass
        self._task = None
        self._pulse_task = None

    def _is_live_execution_authorized(self) -> bool:
        if not self.settings.live_trading_enabled:
            return False
        if self._is_live_active_fn is not None and not self._is_live_active_fn():
            return False
        return True

    async def _live_holding_pulse_worker(self) -> None:
        await asyncio.sleep(1.5)
        while True:
            try:
                now_ict = datetime.now(tz=ICT_TZ)
                sess = detect_hose_session(now_ict)
                in_cont = sess in (MarketSession.MORNING_CONTINUOUS, MarketSession.AFTERNOON_CONTINUOUS)
                if self._enabled and self.dnse_adapter.has_credentials():
                    await self.live_holding_watcher.run_pulse_tick(
                        dnse_adapter=self.dnse_adapter,
                        ws_hub=self.ws_hub,
                        live_trading_enabled=bool(self._is_live_execution_authorized() and in_cont),
                        now_override=now_ict,
                    )
                await asyncio.sleep(2.0 if in_cont else 15.0)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(3.0)

    async def _loop_worker(self) -> None:
        await asyncio.sleep(2.0)
        while True:
            try:
                if self._enabled and self._is_live_execution_authorized() and self.dnse_adapter.has_credentials():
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
                self.deep_brain._symbol_cache.clear()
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

            if self.distributed_lock.is_configured:
                raw_exp = getattr(self.dnse_adapter, "_trading_token_expires_at", None)
                if isinstance(raw_exp, datetime):
                    exp_epoch = float(raw_exp.timestamp())
                elif isinstance(raw_exp, (int, float)):
                    exp_epoch = float(raw_exp)
                else:
                    exp_epoch = 0.0
                await self.distributed_lock.acquire_or_refresh_primary_lock(
                    ttl_seconds=90,
                    trading_token=getattr(self.dnse_adapter, "_trading_token", "") or "",
                    trading_token_expires_epoch=exp_epoch,
                )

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
                today_ts = pd.Timestamp(now_ict.date())
                is_live_mkt_day = now_ict.weekday() < 5 and (now_ict.hour, now_ict.minute) >= (9, 0)
                for sym_rt, snap_rt in rt_snaps.items():
                    df_rt = bars_by_sym.get(sym_rt)
                    px_rt = float(snap_rt.get("price_vnd") or 0.0)
                    if df_rt is None or len(df_rt) == 0 or px_rt <= 0.0:
                        continue
                    vol_rt = float(snap_rt.get("volume_today") or 0.0)
                    hi_rt = max(float(snap_rt.get("high_vnd") or px_rt), px_rt)
                    lo_rt = min(float(snap_rt.get("low_vnd") or px_rt) if float(snap_rt.get("low_vnd") or 0.0) > 0 else px_rt, px_rt)
                    op_rt = float(snap_rt.get("open_vnd") or snap_rt.get("ref_vnd") or px_rt)
                    last_bar_d = pd.to_datetime(df_rt["ts"].iloc[-1]).date()
                    if is_live_mkt_day and last_bar_d < now_ict.date() and vol_rt > 0.0:
                        new_row = df_rt.iloc[[-1]].copy()
                        r_idx = new_row.index[0]
                        new_row.at[r_idx, "ts"] = today_ts
                        new_row.at[r_idx, "open"] = op_rt
                        new_row.at[r_idx, "high"] = max(op_rt, hi_rt, px_rt)
                        new_row.at[r_idx, "low"] = min(op_rt, lo_rt, px_rt)
                        new_row.at[r_idx, "close"] = px_rt
                        new_row.at[r_idx, "volume"] = vol_rt
                        if "value" in new_row.columns:
                            new_row.at[r_idx, "value"] = px_rt * vol_rt
                        df_patched = pd.concat([df_rt, new_row], ignore_index=True)
                    else:
                        df_patched = df_rt.copy()
                        last_i = df_patched.index[-1]
                        df_patched.at[last_i, "close"] = px_rt
                        df_patched.at[last_i, "high"] = max(float(df_patched.at[last_i, "high"]), hi_rt)
                        df_patched.at[last_i, "low"] = min(float(df_patched.at[last_i, "low"]), lo_rt)
                        if vol_rt > 0.0:
                            df_patched.at[last_i, "volume"] = max(float(df_patched.at[last_i, "volume"]), vol_rt)
                    bars_by_sym[sym_rt] = df_patched
                    self.dnse_adapter.update_market_price(sym_rt, px_rt)

            if (
                now_ict.weekday() < 5
                and (now_ict.hour, now_ict.minute) < (8, 45)
                and self._last_corp_action_sync_date != now_ict.date().isoformat()
                and rt_snaps
            ):
                self._last_corp_action_sync_date = now_ict.date().isoformat()
                ref_map = {k: float(v.get("ref_vnd") or 0.0) for k, v in rt_snaps.items() if float(v.get("ref_vnd") or 0.0) > 0}
                try:
                    reloaded_syms = await self.data_service.reconcile_corporate_actions_and_reload_history(
                        list(bars_by_sym.keys())[:60],
                        live_ref_prices=ref_map,
                    )
                    for r_sym in reloaded_syms:
                        fresh_df = self.duckdb_store.load_bars_df(r_sym, timeframe="1D")
                        if len(fresh_df) >= 40:
                            bars_by_sym[r_sym] = fresh_df
                except Exception:
                    pass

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
            micro_odd_on = is_micro_capital_odd_lot_enabled(self.state_store, liquid_pool_today, portfolio.nav_vnd)
            if liquid_pool_today >= 80_000_000.0:
                daily_slice = max(30_000_000.0, liquid_pool_today * 0.42)
                deployable_cash_today = max(0.0, min(portfolio.cash_vnd, daily_slice - today_bought_vnd))
                pacing_mode_vi = f"Tên Lửa v26.0 Tầng 3 Mua Nhà (42% vốn/ngày · Đã mua {today_bought_vnd:,.0f}đ, còn {deployable_cash_today:,.0f}đ)"
            elif liquid_pool_today >= 28_000_000.0:
                daily_slice = max(15_000_000.0, liquid_pool_today * 0.58)
                deployable_cash_today = max(0.0, min(portfolio.cash_vnd, daily_slice - today_bought_vnd))
                pacing_mode_vi = f"Tên Lửa v26.0 Tầng 2 Cận Phái Sinh T+0 (58% vốn/ngày · Đã mua {today_bought_vnd:,.0f}đ, còn {deployable_cash_today:,.0f}đ)"
            elif micro_odd_on:
                deployable_cash_today = portfolio.cash_vnd
                pacing_mode_vi = f"Tên Lửa Lãi Kép v26.0 — Dồn 100% Sức Mua ({portfolio.cash_vnd:,.0f}đ; tự nâng lên Lô G1 + CW A+ khi >= 1,35tr)"
            else:
                deployable_cash_today = portfolio.cash_vnd
                pacing_mode_vi = f"Tên Lửa Lãi Kép v26.0 Tầng 1 — Dồn 100% Công Suất Lô G1 + Tên Lửa CW A+ ({portfolio.cash_vnd:,.0f}đ)"

            vault_plan, deployable_cash_today, pacing_mode_vi = await self._process_v24_cash_events_and_vault(
                portfolio=portfolio,
                live_orders=live_orders,
                bars_by_sym=bars_by_sym,
                today_bought_vnd=today_bought_vnd,
                deployable_cash_today=deployable_cash_today,
                pacing_mode_vi=pacing_mode_vi,
                now_ict=now_ict,
            )

            for lo in live_orders:
                if lo.status == OrderStatus.FILLED and lo.order_id not in self._notified_filled_ids:
                    self._notified_filled_ids.add(lo.order_id)
                    if self._scan_count >= 1 and to_ict(lo.created_at).date() == now_ict.date():
                        px_f = lo.fill_price_vnd or lo.requested_price_vnd
                        await self.alert_client.send_raw(
                            title=f"✅ ĐÃ KHỚP THÀNH CÔNG TRÊN SÀN: {lo.side.value} {lo.quantity} {lo.symbol}",
                            body=(
                                f"• Mã lệnh #{lo.order_id}: {lo.side.value} {lo.quantity:,} cp {lo.symbol} @ {px_f:,.0f} đ\n"
                                f"• Tổng giá trị khớp: {lo.quantity * px_f:,.0f} đ · Robot tiếp tục tự động canh STOP & đảo vòng T+2.5!"
                            ),
                            priority="default",
                            tags=["white_check_mark", lo.symbol.lower()],
                            category="ORDER_FILLED_AUTO",
                        )

            today_iso = now_ict.date().isoformat()
            if (
                sess == MarketSession.AFTERNOON_CONTINUOUS
                and self._notified_t25_unlock_date != today_iso
                and any(h.sellable_qty > 0 for h in portfolio.holdings)
            ):
                self._notified_t25_unlock_date = today_iso
                settled_list = ", ".join(f"{h.symbol} ({h.sellable_qty} cp)" for h in portfolio.holdings if h.sellable_qty > 0)
                await self.alert_client.send_raw(
                    title="🔓 HÀNG T+2.5 ĐÃ VỀ VÍ 13:00 — ROBOT TỰ ĐỘNG QUẢN TRỊ",
                    body=(
                        f"• Cổ phiếu đã mở khóa bán: {settled_list}\n"
                        f"• Robot v23.0 đang tự động gài STOP server cho lô chẵn G1, xử lý lô lẻ G4 qua ClientOddLotExitEngine và xoay vòng vốn khép kín!"
                    ),
                    priority="default",
                    tags=["unlock", "shield"],
                    category="T25_AUTO_SETTLED",
                )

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
            await self._poll_v24_news_radar_and_alert(
                portfolio=portfolio,
                candidate_syms={c.symbol.upper() for c in auto_rep.execution_queue[:4]},
                known_syms=set(bars_by_sym.keys()),
                sess=sess,
                bars_by_sym=bars_by_sym,
                vni_df=vni_df,
                rt_snaps=rt_snaps,
            )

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
            elif not self._is_live_execution_authorized():
                self._last_action_vi = (
                    "Chế độ PAPER / khóa giao dịch thật đang bật — Robot chỉ quan sát dữ liệu, không gửi lệnh sang Entrade X."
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
                    elif (
                        ord_item.status == OrderStatus.PENDING
                        and ord_item.side == OrderSide.SELL
                        and ord_item.quantity >= 100
                    ):
                        age_sell_s = (now_ict - to_ict(ord_item.created_at)).total_seconds()
                        sn_pend = rt_snaps.get(ord_item.symbol.upper()) or {}
                        live_b1 = float(sn_pend.get("best_bid_1_vnd") or sn_pend.get("price_vnd") or 0.0)
                        if age_sell_s >= 90.0 and live_b1 > 0.0 and ord_item.requested_price_vnd > live_b1 * 1.006:
                            try:
                                await self.dnse_adapter.cancel_order(ord_item.order_id)
                                cancelled_stale_ids.add(ord_item.order_id)
                            except Exception:
                                pass
                    elif (
                        ord_item.status == OrderStatus.PENDING
                        and ord_item.side == OrderSide.SELL
                        and 1 <= ord_item.quantity < 100
                        and self.odd_lot_exit_engine.should_cancel_unfilled_eod(now_ict, ord_item.exchange)
                    ):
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
                    for o in (live_orders + self.state_store.list_orders(limit=30))
                    if o.status in (OrderStatus.PENDING, OrderStatus.UNKNOWN) and o.order_id not in cancelled_stale_ids and to_ict(o.created_at).date() == now_ict.date()
                }
                existing_stops = await self.dnse_adapter.fetch_stop_orders()
                grouped_stops: dict[str, list[Any]] = {}
                for s in existing_stops:
                    if (
                        s.side == OrderSide.SELL
                        and s.condition_operator == "<="
                        and s.status.lower() in ("new", "pending", "pendingnew")
                    ):
                        grouped_stops.setdefault(s.symbol.upper(), []).append(s)
                active_stop_by_sym = {}
                for sym_st, st_list in grouped_stops.items():
                    st_list.sort(key=lambda item: (float(item.stop_price_vnd), item.created_at), reverse=True)
                    active_stop_by_sym[sym_st] = st_list[0]
                    for dup_st in st_list[1:]:
                        try:
                            await self.dnse_adapter.cancel_stop_order(dup_st.order_id)
                        except Exception:
                            pass

                await self._execute_v24_vault_liquidation_legs(vault_plan, rt_snaps, bars_by_sym, pending_syms, executed_orders, now_ict, portfolio)

                defer_tp_window = bool(
                    auto_rep.apex_telemetry is not None
                    and auto_rep.apex_telemetry.intraday_clock.defer_soft_take_profit
                )
                top_cand_vel = auto_rep.execution_queue[0] if auto_rep.execution_queue else None
                for adv in plan.holding_sell_advices:
                    sym = adv.symbol.upper()
                    if not adv.settled_t25 or sym in pending_syms:
                        continue
                    hold_obj = next((h for h in portfolio.holdings if h.symbol == sym), None)
                    if hold_obj is None or hold_obj.sellable_qty <= 0:
                        continue

                    sov_pos = GLOBAL_SOVEREIGN_BLACKBOARD.get_position_directive(sym, self.state_store)
                    deadline_reached = False
                    if sov_pos is not None and sov_pos.max_hold_until_iso:
                        try:
                            dl_dt = datetime.fromisoformat(sov_pos.max_hold_until_iso)
                            if dl_dt.tzinfo is None:
                                dl_dt = dl_dt.replace(tzinfo=ICT_TZ)
                            deadline_reached = now_ict >= dl_dt
                        except Exception:
                            deadline_reached = False
                    is_cw_hold = is_covered_warrant_symbol(sym)
                    exch_hold = Exchange.HOSE if is_cw_hold else resolve_symbol_exchange(sym)
                    peak_kv_hold = f"v272_peak_px:{sym}"
                    saved_pk_hold = float(self.state_store.get_kv(peak_kv_hold) or 0.0)
                    surge_dec = evaluate_trailing_peak_surge_harvest(
                        symbol=sym,
                        exchange=exch_hold,
                        avg_cost_vnd=hold_obj.avg_cost_vnd,
                        current_price_vnd=adv.current_price_vnd,
                        saved_peak_price_vnd=saved_pk_hold,
                        rt_snap=rt_snaps.get(sym),
                        target_harvest_price_vnd=float(sov_pos.target_harvest_price_vnd) if sov_pos is not None else 0.0,
                        min_harvest_price_vnd=float(sov_pos.min_harvest_price_vnd) if sov_pos is not None else 0.0,
                        adv_action_code=str(adv.action_code),
                        deadline_reached=deadline_reached,
                    )
                    if not is_cw_hold and surge_dec.updated_peak_price_vnd > 0.0:
                        self.state_store.set_kv(peak_kv_hold, f"{surge_dec.updated_peak_price_vnd:.2f}")

                    target_sell_qty = 0
                    sell_reason_vi = ""
                    if sov_pos is not None and sov_pos.action == "EMERGENCY_EXIT":
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"ANTIGRAVITY_EMERGENCY_EXIT: {sov_pos.reason_vi or 'Thoát khẩn cấp bảo toàn vốn'}"
                    elif sov_pos is not None and sov_pos.action == "ROTATE_ON_SETTLEMENT":
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"ANTIGRAVITY_ROTATE_T25: {sov_pos.reason_vi or 'Đảo vốn ngay khi hàng về sang siêu sóng mới'}"
                    elif adv.action_code == "CAT_LO_NGAY":
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"Robot tự động CẮT LỖ bảo vệ vốn ({adv.gross_pnl_pct:+.2f}%)"
                    elif (
                        sov_pos is not None
                        and sov_pos.action in ("HARVEST_INTO_STRENGTH", "TIGHTEN_STOP")
                        and sov_pos.ratchet_stop_vnd > 0.0
                        and adv.current_price_vnd <= sov_pos.ratchet_stop_vnd
                    ):
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"KHÓA LÃI SÀN BẢO VỆ ({adv.gross_pnl_pct:+.2f}% @ {adv.current_price_vnd:,.0f}đ <= {sov_pos.ratchet_stop_vnd:,.0f}đ)"
                    elif not is_cw_hold and surge_dec.harvest_armed:
                        if surge_dec.should_sell_now:
                            target_sell_qty = hold_obj.sellable_qty
                            sell_reason_vi = surge_dec.reason_vi
                    elif (
                        sov_pos is not None
                        and sov_pos.target_harvest_price_vnd > 0.0
                        and adv.current_price_vnd >= sov_pos.target_harvest_price_vnd
                    ):
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"CHỐT LỜI ĐẠT ĐÍCH MỤC TIÊU ({adv.gross_pnl_pct:+.2f}% @ {adv.current_price_vnd:,.0f}đ)"
                    elif deadline_reached and (is_cw_hold or adv.gross_pnl_pct >= 0.40):
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = (
                            f"TẤT TOÁN CW ĐÚNG HẠN KỶ LUẬT ({adv.gross_pnl_pct:+.2f}% · Dọn sạch CW thu tiền gộp Lô chẵn G1)"
                            if is_cw_hold
                            else f"RÚT LỜI ĐÚNG THỜI HẠN KỶ LUẬT ({adv.gross_pnl_pct:+.2f}% · Thu tiền tươi xoay vòng)"
                        )
                    elif (
                        sov_pos is not None
                        and sov_pos.action == "HARVEST_INTO_STRENGTH"
                        and (sov_pos.min_harvest_price_vnd <= 0.0 or adv.current_price_vnd >= sov_pos.min_harvest_price_vnd)
                    ):
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"ANTIGRAVITY_HARVEST_PEAK ({adv.gross_pnl_pct:+.2f}%): {sov_pos.reason_vi or 'Chốt đỉnh khóa lãi'}"
                    elif (
                        sov_pos is not None
                        and sov_pos.action == "HARVEST_HALF"
                        and hold_obj.sellable_qty >= 200
                        and (sov_pos.min_harvest_price_vnd <= 0.0 or adv.current_price_vnd >= sov_pos.min_harvest_price_vnd)
                    ):
                        target_sell_qty = ((hold_obj.sellable_qty // 2) // 100) * 100
                        sell_reason_vi = f"ANTIGRAVITY_HARVEST_HALF ({adv.gross_pnl_pct:+.2f}%): {sov_pos.reason_vi or 'Chốt 1/2 giữ nửa gồng đại sóng'}"
                    elif adv.action_code == "SELL_NOW" and (deadline_reached or sov_pos is None or sov_pos.action != "HOLD_RUNNER"):
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"TIME_STOP_DEAD_MONEY thu hồi sức mua ({adv.gross_pnl_pct:+.2f}%)"
                    elif (
                        adv.action_code == "CHOT_LOI_TOAN_BO"
                        and not (defer_tp_window and adv.gross_pnl_pct < 9.0)
                        and (
                            sov_pos is None
                            or sov_pos.action != "HOLD_RUNNER"
                            or (getattr(adv, "exit_rule_code", "") == "T25_EXHAUSTION_WICK_HARVEST" and adv.gross_pnl_pct >= 5.0)
                        )
                    ):
                        target_sell_qty = hold_obj.sellable_qty
                        sell_reason_vi = f"Robot tự động CHỐT LỜI toàn bộ ({adv.gross_pnl_pct:+.2f}%)"
                    elif adv.action_code == "CHOT_LOI_MOT_NUA" and hold_obj.sellable_qty >= 200 and not (defer_tp_window and adv.gross_pnl_pct < 9.0):
                        target_sell_qty = ((hold_obj.sellable_qty // 2) // 100) * 100
                        sell_reason_vi = f"Robot tự động CHỐT LỜI 1/2 lô chẵn G1 ({adv.gross_pnl_pct:+.2f}%)"
                    elif (
                        top_cand_vel is not None
                        and top_cand_vel.symbol.upper() != sym
                        and (sov_pos is None or sov_pos.action != "HOLD_RUNNER")
                    ):
                        rec_ok, rec_reason = should_fast_recycle_stagnant_t3_holding(
                            days_held=int(getattr(adv, "days_held", 3) or 3),
                            unrealized_pnl_pct_frac=hold_obj.unrealized_pnl_pct,
                            df=bars_by_sym.get(sym),
                            top_candidate_g_star_pct=top_cand_vel.kelly_log_growth_g_star_pct,
                            top_candidate_burst_active=top_cand_vel.fast_burst_active,
                        )
                        if rec_ok:
                            target_sell_qty = hold_obj.sellable_qty
                            sell_reason_vi = rec_reason

                    if target_sell_qty >= 1:
                        snap_live_s = rt_snaps.get(sym) or {}
                        live_bid_s = float(snap_live_s.get("best_bid_1_vnd") or 0.0)
                        live_mkt_s = float(
                            snap_live_s.get("price_vnd")
                            or (hold_obj.market_price_vnd if hold_obj.market_price_vnd > 0 else 0.0)
                            or adv.current_price_vnd
                        )
                        live_ref_s = float(snap_live_s.get("ref_vnd") or live_mkt_s or adv.current_price_vnd)
                        if is_covered_warrant_symbol(sym):
                            exch = Exchange.HOSE
                            cw_sell_qty = (target_sell_qty // 100) * 100
                            if cw_sell_qty >= 100:
                                raw_cw_s = live_bid_s if live_bid_s > 0 else (live_mkt_s * 0.992)
                                sell_px = max(10.0, round(raw_cw_s / 10.0) * 10.0)
                                sell_req = OrderRequest(
                                    symbol=sym,
                                    exchange=exch,
                                    side=OrderSide.SELL,
                                    order_type=OrderType.LO,
                                    quantity=cw_sell_qty,
                                    price_vnd=sell_px,
                                    reference_price_vnd=live_ref_s,
                                    bypass_session_filter=True,
                                    allow_odd_lot=False,
                                    timestamp=now_ict,
                                    reason=sell_reason_vi,
                                )
                                sell_rec = await self.dnse_adapter.submit_order(sell_req)
                                if sell_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                                    executed_orders.append(sell_rec)
                                    pending_syms.add(sym)
                                    self._auto_orders_placed += 1
                                    old_cw_st = active_stop_by_sym.pop(sym, None)
                                    if old_cw_st is not None and cw_sell_qty >= ((hold_obj.total_qty // 100) * 100):
                                        try:
                                            await self.dnse_adapter.cancel_stop_order(old_cw_st.order_id)
                                        except Exception:
                                            pass
                                    self._last_action_vi = f"ĐÃ TỰ ĐỘNG ĐẶT BÁN {cw_sell_qty} CW {sym} @ {sell_px:,.0f}đ ({sell_reason_vi})!"
                        else:
                            exch = resolve_symbol_exchange(sym)
                            g1_sell_q, g4_sell_q = split_sellable_quantities(target_sell_qty)
                            if g1_sell_q >= 100:
                                raw_eq_s = live_bid_s if live_bid_s > 0 else (live_mkt_s * 0.996)
                                sell_px = round_price_to_tick(raw_eq_s, exch, direction="down")
                                sell_req = OrderRequest(
                                    symbol=sym,
                                    exchange=exch,
                                    side=OrderSide.SELL,
                                    order_type=OrderType.LO,
                                    quantity=g1_sell_q,
                                    price_vnd=sell_px,
                                    reference_price_vnd=live_ref_s,
                                    bypass_session_filter=True,
                                    allow_odd_lot=False,
                                    timestamp=now_ict,
                                    reason=sell_reason_vi,
                                )
                                sell_rec = await self.dnse_adapter.submit_order(sell_req)
                                if sell_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                                    executed_orders.append(sell_rec)
                                    pending_syms.add(sym)
                                    self._auto_orders_placed += 1
                                    if g1_sell_q >= ((hold_obj.total_qty // 100) * 100):
                                        self.state_store.set_kv(peak_kv_hold, "0")
                                        old_eq_st = active_stop_by_sym.pop(sym, None)
                                        if old_eq_st is not None:
                                            try:
                                                await self.dnse_adapter.cancel_stop_order(old_eq_st.order_id)
                                            except Exception:
                                                pass
                                    self._last_action_vi = f"ĐÃ TỰ ĐỘNG ĐẶT BÁN LÔ CHẴN G1 {g1_sell_q} cp {sym} @ {sell_px:,.0f}đ ({sell_reason_vi})!"
                            if g4_sell_q > 0:
                                snap_sym = rt_snaps.get(sym) or {}
                                sym_df_h = bars_by_sym.get(sym)
                                ema20_h = float(sym_df_h["close"].ewm(span=20, adjust=False).mean().iloc[-1]) if sym_df_h is not None and len(sym_df_h) >= 5 else adv.current_price_vnd
                                odd_dec = self.odd_lot_exit_engine.evaluate_odd_lot_exit(
                                    symbol=sym,
                                    exchange=exch,
                                    g4_odd_qty=g4_sell_q,
                                    now_ts=now_ict,
                                    avg_cost_vnd=hold_obj.avg_cost_vnd,
                                    g1_last_price_vnd=adv.current_price_vnd,
                                    floor_price_vnd=float(snap_sym.get("floor_vnd") or 0.0),
                                    ceiling_price_vnd=float(snap_sym.get("ceiling_vnd") or 0.0),
                                    g4_bid_1_vnd=float(snap_sym.get("g4_bid_1_vnd") or 0.0),
                                    g4_ask_1_vnd=float(snap_sym.get("g4_ask_1_vnd") or 0.0),
                                    ema20_vnd=ema20_h,
                                    stop_loss_vnd=adv.hard_stop_vnd,
                                    drain_legacy_odd_lots=bool(self.settings.drain_legacy_odd_lots and not micro_odd_on),
                                    force_exit_signal=True,
                                )
                                if odd_dec.should_submit_sell:
                                    odd_req = self.odd_lot_exit_engine.build_odd_lot_sell_request(odd_dec, adv.current_price_vnd, now_ict)
                                    odd_rec = await self.dnse_adapter.submit_order(odd_req)
                                    if odd_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                                        executed_orders.append(odd_rec)
                                        pending_syms.add(sym)
                                        self._auto_orders_placed += 1
                    elif is_covered_warrant_symbol(sym):
                        cw_g1_qty = (hold_obj.sellable_qty // 100) * 100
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
                        if cw_g1_qty >= 100 and (need_new_stop or need_ratchet_up) and 10.0 <= cw_stop < adv.current_price_vnd - 10.0:
                            try:
                                if curr_stop is not None and need_ratchet_up:
                                    await self.dnse_adapter.cancel_stop_order(curr_stop.order_id)
                                sl_limit = max(10.0, round((cw_stop * 0.985) / 10.0) * 10.0)
                                new_st = await self.dnse_adapter.submit_stop_order(
                                    symbol=sym,
                                    side=OrderSide.SELL,
                                    quantity=cw_g1_qty,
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
                        peak_kv = f"v272_peak_px:{sym}"
                        saved_pk = float(self.state_store.get_kv(peak_kv) or 0.0)
                        rt_hi = float((rt_snaps.get(sym) or {}).get("high_vnd") or 0.0)
                        peak_px = max(saved_pk, adv.current_price_vnd, rt_hi, hold_obj.avg_cost_vnd)
                        self.state_store.set_kv(peak_kv, f"{peak_px:.2f}")
                        eff_pnl_pct = max(pnl_pct, ((peak_px - hold_obj.avg_cost_vnd) / max(1.0, hold_obj.avg_cost_vnd)) * 100.0)
                        if h_sleeve == "INCOME_RESERVE":
                            if eff_pnl_pct >= 2.2:
                                desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.008, exch, direction="up")
                                stop_reason = "STOP_DUPHONG_HOA_VON"
                            else:
                                desired_stop = max(
                                    adv.hard_stop_vnd,
                                    round_price_to_tick(hold_obj.avg_cost_vnd * 0.960, exch, direction="down"),
                                )
                                stop_reason = "STOP_DUPHONG_BAO_VE"
                        elif h_sleeve == "MOONSHOT_50_PLUS":
                            if eff_pnl_pct >= 38.0:
                                desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.250, exch, direction="up")
                                stop_reason = "STOP_MOON50_KHOA_25PCT"
                            elif eff_pnl_pct >= 22.0:
                                desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.120, exch, direction="up")
                                stop_reason = "STOP_MOON50_KHOA_12PCT"
                            elif eff_pnl_pct >= 8.0:
                                desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.018, exch, direction="up")
                                stop_reason = "STOP_MOON50_HOA_VON_GONG_50PCT"
                            else:
                                desired_stop = max(
                                    adv.hard_stop_vnd,
                                    round_price_to_tick(hold_obj.avg_cost_vnd * 0.925, exch, direction="down"),
                                )
                                stop_reason = "STOP_MOON50_BAO_VE"
                        elif eff_pnl_pct >= 10.5:
                            desired_stop = max(
                                round_price_to_tick(hold_obj.avg_cost_vnd * 1.070, exch, direction="up"),
                                adv.trailing_stop_vnd,
                                round_price_to_tick(peak_px * 0.976, exch, direction="down"),
                            )
                            stop_reason = "KHOA_LAI_BAC5_DAI_SONG"
                        elif eff_pnl_pct >= 7.2:
                            desired_stop = max(
                                round_price_to_tick(hold_obj.avg_cost_vnd * 1.050, exch, direction="up"),
                                round_price_to_tick(peak_px * 0.976, exch, direction="down"),
                            )
                            stop_reason = "KHOA_LAI_BAC4_5PCT"
                        elif eff_pnl_pct >= 5.0:
                            desired_stop = max(
                                round_price_to_tick(hold_obj.avg_cost_vnd * 1.036, exch, direction="up"),
                                round_price_to_tick(peak_px * 0.978, exch, direction="down"),
                            )
                            stop_reason = "KHOA_LAI_BAC3_3P8PCT"
                        elif eff_pnl_pct >= 2.6:
                            desired_stop = round_price_to_tick(hold_obj.avg_cost_vnd * 1.010, exch, direction="up")
                            stop_reason = "KHOA_LAI_BAC2_1PCT"
                        else:
                            desired_stop = max(adv.hard_stop_vnd, round_price_to_tick(hold_obj.avg_cost_vnd * 0.958, exch, direction="down"))
                            stop_reason = "STOP_BAC1_BAO_VE_VON"

                        if (
                            surge_dec.harvest_armed
                            and surge_dec.trail_floor_price_vnd > desired_stop
                            and surge_dec.trail_floor_price_vnd < adv.current_price_vnd * 0.996
                        ):
                            desired_stop = surge_dec.trail_floor_price_vnd
                            stop_reason = "KHOA_LAI_TRUOT_DINH_V281"

                        if (
                            sov_pos is not None
                            and sov_pos.ratchet_stop_vnd > desired_stop
                            and sov_pos.ratchet_stop_vnd < adv.current_price_vnd * 0.994
                        ):
                            desired_stop = round_price_to_tick(sov_pos.ratchet_stop_vnd, exch, direction="up")
                            stop_reason = "KHOA_LAI_ANTIGRAVITY_RATCHET"

                        g1_lot_qty, g4_odd_qty = split_sellable_quantities(hold_obj.sellable_qty)
                        curr_stop = active_stop_by_sym.get(sym)
                        need_new_stop = curr_stop is None
                        ratchet_step_mult = 1.0035 if surge_dec.harvest_armed else 1.006
                        max_stop_ratio = 0.996 if surge_dec.harvest_armed else 0.994
                        need_ratchet_up = (
                            curr_stop is not None and desired_stop >= curr_stop.stop_price_vnd * ratchet_step_mult
                        )
                        if g1_lot_qty >= 100 and (need_new_stop or need_ratchet_up) and 0 < desired_stop < adv.current_price_vnd * max_stop_ratio:
                            try:
                                if curr_stop is not None and need_ratchet_up:
                                    await self.dnse_adapter.cancel_stop_order(curr_stop.order_id)
                                sl_trigger = round_price_to_tick(desired_stop, exch, direction="down")
                                sl_limit = round_price_to_tick(sl_trigger * 0.9935, exch, direction="down")
                                new_st = await self.dnse_adapter.submit_stop_order(
                                    symbol=sym,
                                    side=OrderSide.SELL,
                                    quantity=g1_lot_qty,
                                    stop_price_vnd=sl_trigger,
                                    order_price_vnd=sl_limit,
                                    condition_operator="<=",
                                    valid_days=20,
                                    reason=stop_reason,
                                    avg_cost_vnd=hold_obj.avg_cost_vnd,
                                )
                                active_stop_by_sym[sym] = new_st
                            except Exception:
                                pass

                        if g4_odd_qty > 0 and sym not in pending_syms:
                            snap_sym = rt_snaps.get(sym) or {}
                            sym_df_h = bars_by_sym.get(sym)
                            ema20_h = float(sym_df_h["close"].ewm(span=20, adjust=False).mean().iloc[-1]) if sym_df_h is not None and len(sym_df_h) >= 5 else adv.current_price_vnd
                            odd_dec = self.odd_lot_exit_engine.evaluate_odd_lot_exit(
                                symbol=sym,
                                exchange=exch,
                                g4_odd_qty=g4_odd_qty,
                                now_ts=now_ict,
                                avg_cost_vnd=hold_obj.avg_cost_vnd,
                                g1_last_price_vnd=adv.current_price_vnd,
                                floor_price_vnd=float(snap_sym.get("floor_vnd") or 0.0),
                                ceiling_price_vnd=float(snap_sym.get("ceiling_vnd") or 0.0),
                                g4_bid_1_vnd=float(snap_sym.get("g4_bid_1_vnd") or 0.0),
                                g4_ask_1_vnd=float(snap_sym.get("g4_ask_1_vnd") or 0.0),
                                ema20_vnd=ema20_h,
                                stop_loss_vnd=desired_stop,
                                drain_legacy_odd_lots=bool(self.settings.drain_legacy_odd_lots and not micro_odd_on),
                                force_exit_signal=False,
                            )
                            if odd_dec.should_submit_sell:
                                odd_req = self.odd_lot_exit_engine.build_odd_lot_sell_request(odd_dec, adv.current_price_vnd, now_ict)
                                odd_rec = await self.dnse_adapter.submit_order(odd_req)
                                if odd_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                                    executed_orders.append(odd_rec)
                                    pending_syms.add(sym)
                                    self._auto_orders_placed += 1
                                    self._last_action_vi = f"ĐÃ ĐẶT BÁN LÔ LẺ TỒN ĐỌNG G4 {g4_odd_qty} cp {sym} @ {odd_dec.limit_price_vnd:,.0f}đ ({odd_dec.pricing_mode})!"

                sold_this_cycle = any(o.side == OrderSide.SELL for o in executed_orders)
                if sold_this_cycle:
                    await asyncio.sleep(1.2)
                    portfolio = await self.dnse_adapter.sync_live_state(force=True)
                    live_orders = self.dnse_adapter.get_orders(limit=50)
                    st_after = self.dnse_adapter.get_connection_status()
                    recv_after = max(0.0, float(st_after.total_cash_vnd or 0.0) - float(portfolio.cash_vnd or 0.0) - float(st_after.order_secured_vnd or 0.0)) + sum(
                        o.quantity * (o.requested_price_vnd or 0.0) * 0.996 for o in live_orders if o.status == OrderStatus.PENDING and o.side == OrderSide.SELL
                    )
                    v_after_sell = evaluate_withdrawal_vault_plan(
                        vault=load_withdrawal_vault(self.state_store),
                        available_cash_vnd=portfolio.cash_vnd,
                        nav_vnd=portfolio.nav_vnd,
                        holdings=portfolio.holdings,
                        bars_by_symbol=bars_by_sym,
                        pending_sell_proceeds_vnd=recv_after,
                        pending_syms=pending_syms,
                        now_ict=now_ict,
                    )
                    deployable_cash_today = min(
                        max(deployable_cash_today, portfolio.cash_vnd),
                        v_after_sell.deployable_cash_after_vault_vnd,
                    )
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
                if sold_this_cycle or bool(cancelled_stale_ids) or bool(pending_syms):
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

                deployable_cash_today = await self._execute_autonomous_buy_queue(
                    auto_rep=auto_rep,
                    portfolio=portfolio,
                    live_orders=live_orders,
                    deployable_cash_today=deployable_cash_today,
                    pending_syms=pending_syms,
                    held_now_set=held_now_set,
                    bars_by_sym=bars_by_sym,
                    vni_df=vni_df,
                    now_ict=now_ict,
                    executed_orders=executed_orders,
                )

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
            self._last_observed_cash_vnd = updated_port.cash_vnd
            self.shadow_paper.submit_cycle_nonblocking(
                now_ict=now_ict,
                sess=sess,
                bars_by_sym=bars_by_sym,
                rt_snaps=rt_snaps,
                execution_queue=auto_rep.execution_queue,
                best_pick=plan.best_pick,
                market_badge_vi=plan.market_status_badge_vi,
                topup_bundle=self._last_topup_bundle,
                live_holdings=updated_port.holdings,
                executed_orders=executed_orders,
                trading_token_active=self.dnse_adapter.has_valid_trading_token(),
                cash_vnd=updated_port.cash_vnd,
            )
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
