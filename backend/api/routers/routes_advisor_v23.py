import asyncio
from datetime import datetime
from typing import Any, Literal

import pandas as pd
from fastapi import APIRouter, Body, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from backend.ai.analyst import AIAnalystService
from backend.alerts.ntfy_client import NtfyAlertClient
from backend.alerts.telegram_bot import TelegramControllerBot
from backend.api.ws_hub import WebSocketHub
from backend.brokers.base import BrokerAdapter
from backend.brokers.dnse_adapter import DNSELightSpeedAdapter
from backend.brokers.live_auto_bot import LiveAutoTradingBot
from backend.brokers.paper_broker import PaperBroker
from backend.brokers.replay_engine import MarketReplayEngine
from backend.config import Settings
from backend.core.auth import (
    SESSION_COOKIE_NAME,
    build_session_token,
    extract_request_token,
    extract_ws_token,
    verify_access_password,
    verify_session_token,
)
from backend.core.database import DuckDBStore, SQLiteStateStore
from backend.core.models import (
    ExecutionMode,
    FrictionConfig,
    OrderRecord,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    PortfolioSummary,
)
from backend.core.vn_rules import ICT_TZ, to_ict
from backend.data.macro_event_tape_service import GLOBAL_MACRO_EVENT_TAPE
from backend.data.market_intel_service import MarketIntelligenceService
from backend.data.vnstock_service import (
    KNOWN_SYMBOL_METADATA,
    VNStockDataService,
    get_symbol_metadata,
    resolve_symbol_exchange,
)
from backend.quant.apex_omniscient_engine import GLOBAL_APEX_ENGINE
from backend.quant.autonomous_wealth_maximizer import (
    AutonomousGoalMode,
    GOAL_LABELS_VI,
)
from backend.quant.backtester import BacktestConfig, WalkForwardBacktester
from backend.quant.barbell_65_35_engine import build_barbell_dual_sleeve_plan
from backend.quant.deep_brain import DeepMarketBrain
from backend.quant.derivatives_sniper import VN30FuturesSniperEngine
from backend.quant.evolution_monte_carlo import GLOBAL_BANDIT_MEMORY
from backend.quant.features import compute_causal_indicators
from backend.quant.million_vnd_campaign import build_million_vnd_campaign_plan
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER
from backend.quant.signals import AlphaSignal, EnsembleSignalEngine
from backend.quant.t25_thousand_case_advisor import GLOBAL_T25_TOPUP_ADVISOR
from backend.quant.world_knowledge import evaluate_when_to_sell_position
from backend.risk.manager import HardRiskManager, RiskConfig

from backend.api.routers.container import TerminalContainer
from backend.api.routers.schemas import (
    AccountResetPayload,
    AutoBotConfigRequest,
    AutoBotGoalRequest,
    AutopilotRequest,
    BrokerModeSwitchRequest,
    BudgetAdvisorRequest,
    DNSEStopOrderRequest,
    DNSEVerifyOtpRequest,
    DerivativeOrderPayload,
    IngestRequest,
    KillSwitchAction,
    LoginPasswordRequest,
    ManualOrderPayload,
    ReplayControlRequest,
    RiskSettingsUpdate,
    SellCheckRequest,
)


def register_advisor_and_v23_routes(router: APIRouter, container: TerminalContainer) -> None:
    @router.post("/api/advisor/decide")
    async def run_budget_advisor(req: BudgetAdvisorRequest) -> dict[str, Any]:
        sym = req.symbol.upper().strip()
        bulk_loaded = container.duckdb_store.load_all_bars_by_symbol(
            timeframe=req.timeframe,
            limit_per_symbol=260,
            min_bars=40,
        )
        bars_by_sym: dict[str, pd.DataFrame] = {}
        meta_by_sym = dict(KNOWN_SYMBOL_METADATA)

        for sym_k, df_k in bulk_loaded.items():
            if sym_k == "VNINDEX":
                continue
            bars_by_sym[sym_k] = df_k
            meta_by_sym[sym_k] = get_symbol_metadata(sym_k)

        must_have = list(dict.fromkeys([sym] + container.settings.default_universe))
        for u_sym in must_have:
            if u_sym == "VNINDEX" or u_sym in bars_by_sym:
                continue
            df = container.data_service.ensure_symbol_history(u_sym, timeframe=req.timeframe, min_bars=60)
            if len(df) >= 40:
                bars_by_sym[u_sym] = df
                meta_by_sym[u_sym] = get_symbol_metadata(u_sym)

        if sym not in bars_by_sym:
            raise HTTPException(status_code=404, detail=f"Không có đủ dữ liệu cho mã {sym}")

        replay_st = container.replay_engine.status()
        if replay_st.symbol == sym and replay_st.timeframe == req.timeframe and (replay_st.running or replay_st.paused):
            bars_by_sym[sym] = bars_by_sym[sym].iloc[: max(40, replay_st.cursor_index + 1)].copy()

        vni_df = bulk_loaded.get("VNINDEX") if req.timeframe == "1D" else None
        if vni_df is None or len(vni_df) < 40:
            vni_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=60)
        exch = resolve_symbol_exchange(sym)
        sig = container.signal_engine.generate_latest_signal(bars_by_sym[sym], symbol=sym, exchange=exch)
        cached_ai = container.ai_analyst.get_cached_for_signal(sig) if sig else None
        ai_dec = cached_ai.verdict.decision if cached_ai else None

        live_intel_on = container.is_live_broker_active() and not (replay_st.running or replay_st.paused)
        decision = await asyncio.to_thread(
            container.deep_brain.analyze_symbol_and_budget,
            target_symbol=sym,
            budget_vnd=req.budget_vnd,
            bars_by_symbol=bars_by_sym,
            meta_by_symbol=meta_by_sym,
            vnindex_df=vni_df,
            risk_profile=req.risk_profile,
            allow_odd_lot=req.allow_odd_lot,
            ai_committee_decision=ai_dec,
            market_intel=container.market_intel,
            enable_live_intel=live_intel_on,
        )
        return {"decision": decision.model_dump(mode="json")}

    @router.post("/api/advisor/autopilot")
    async def run_beginner_autopilot(req: AutopilotRequest) -> dict[str, Any]:
        replay_st = container.replay_engine.status()
        replay_cutoff: datetime | None = None
        if (replay_st.running or replay_st.paused) and replay_st.current_timestamp:
            replay_cutoff = pd.Timestamp(replay_st.current_timestamp).to_pydatetime()

        bulk_loaded = container.duckdb_store.load_all_bars_by_symbol(
            timeframe="1D",
            limit_per_symbol=260,
            min_bars=40,
        )
        bars_by_sym: dict[str, pd.DataFrame] = {}
        meta_by_sym = dict(KNOWN_SYMBOL_METADATA)
        latest_px_map: dict[str, float] = {}

        for u_sym, raw_df in bulk_loaded.items():
            if u_sym == "VNINDEX":
                continue
            df = raw_df
            if replay_cutoff is not None and not df.empty:
                cutoff_naive = replay_cutoff.replace(tzinfo=None)
                sliced = df[df["ts"] <= cutoff_naive]
                if len(sliced) >= 45:
                    df = sliced.copy()
            if len(df) >= 40:
                bars_by_sym[u_sym] = df
                latest_px_map[u_sym] = float(df["close"].iloc[-1])
                meta_by_sym[u_sym] = get_symbol_metadata(u_sym)

        for u_sym in container.settings.default_universe:
            if u_sym == "VNINDEX" or u_sym in bars_by_sym:
                continue
            df = container.data_service.ensure_symbol_history(u_sym, timeframe="1D", min_bars=60)
            if replay_cutoff is not None and not df.empty:
                cutoff_naive = replay_cutoff.replace(tzinfo=None)
                sliced = df[df["ts"] <= cutoff_naive]
                if len(sliced) >= 45:
                    df = sliced.copy()
            if len(df) >= 40:
                bars_by_sym[u_sym] = df
                latest_px_map[u_sym] = float(df["close"].iloc[-1])
                meta_by_sym[u_sym] = get_symbol_metadata(u_sym)

        vni_df = bulk_loaded.get("VNINDEX")
        if vni_df is None or len(vni_df) < 40:
            vni_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=60)
        if replay_cutoff is not None and not vni_df.empty:
            vni_sliced = vni_df[vni_df["ts"] <= replay_cutoff.replace(tzinfo=None)]
            if len(vni_sliced) >= 30:
                vni_df = vni_sliced.copy()

        as_of_eval = to_ict(replay_cutoff) if replay_cutoff is not None else None
        port_summary = await container.get_active_portfolio(
            market_prices=latest_px_map,
            as_of=as_of_eval,
        )

        live_intel_on = container.is_live_broker_active() and replay_cutoff is None
        pacing_label = (
            "Gối đầu 2 nhịp T+2.5 (55% vốn/ngày)"
            if req.budget_vnd >= 350_000.0
            else "Đánh gọn 1 nhịp (<350K)"
        )
        plan = await asyncio.to_thread(
            container.deep_brain.build_beginner_autopilot_plan,
            budget_vnd=req.budget_vnd,
            bars_by_symbol=bars_by_sym,
            meta_by_symbol=meta_by_sym,
            vnindex_df=vni_df,
            current_holdings=port_summary.holdings,
            risk_profile=req.risk_profile,
            allow_odd_lot=req.allow_odd_lot,
            market_intel=container.market_intel,
            enable_live_intel=live_intel_on,
            capital_pacing_mode_vi=pacing_label,
        )
        return {
            "plan": plan.model_dump(mode="json"),
            "portfolio": port_summary.model_dump(mode="json"),
        }

    @router.post("/api/advisor/sell-check")
    async def run_sell_position_check(req: SellCheckRequest) -> dict[str, Any]:
        sym = req.symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe="1D", min_bars=60)
        if len(df) < 40:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy dữ liệu lịch sử cho mã {sym}")

        replay_st = container.replay_engine.status()
        if (replay_st.running or replay_st.paused) and replay_st.current_timestamp:
            cutoff_naive = pd.Timestamp(replay_st.current_timestamp).to_pydatetime().replace(tzinfo=None)
            sliced = df[df["ts"] <= cutoff_naive]
            if len(sliced) >= 40:
                df = sliced.copy()

        advice = evaluate_when_to_sell_position(
            symbol=sym,
            df=df,
            buy_price_vnd=req.buy_price_vnd,
            quantity=req.quantity,
            days_held=req.days_held,
        )
        return {"advice": advice.model_dump(mode="json")}


    @router.get("/api/v14/barbell")
    async def get_v14_barbell_dual_sleeve(
        budget_vnd: float = Query(default=200_000.0, ge=10_000.0),
    ) -> dict[str, Any]:
        portfolio = await container.get_active_portfolio()
        bulk_loaded = container.duckdb_store.load_all_bars_by_symbol(
            timeframe="1D",
            limit_per_symbol=260,
            min_bars=40,
        )
        bars_by_sym: dict[str, pd.DataFrame] = {}
        meta_by_sym = dict(KNOWN_SYMBOL_METADATA)
        for sym_k, df_k in bulk_loaded.items():
            if sym_k == "VNINDEX":
                continue
            bars_by_sym[sym_k] = df_k
            meta_by_sym[sym_k] = get_symbol_metadata(sym_k)
        for u_sym in container.settings.default_universe:
            if u_sym == "VNINDEX" or u_sym in bars_by_sym:
                continue
            df_u = container.data_service.ensure_symbol_history(u_sym, timeframe="1D", min_bars=60)
            if len(df_u) >= 40:
                bars_by_sym[u_sym] = df_u
                meta_by_sym[u_sym] = get_symbol_metadata(u_sym)
        vni_df = bulk_loaded.get("VNINDEX")
        if vni_df is None or len(vni_df) < 40:
            vni_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=60)
        eff_nav = portfolio.nav_vnd if container.is_live_broker_active() and portfolio.nav_vnd >= 10_000.0 else budget_vnd
        eff_cash = portfolio.cash_vnd if container.is_live_broker_active() else budget_vnd
        barbell = await asyncio.to_thread(
            build_barbell_dual_sleeve_plan,
            eff_nav,
            eff_cash,
            bars_by_sym,
            meta_by_sym,
            vni_df,
            portfolio.holdings,
            container.state_store,
            container.market_intel if container.is_live_broker_active() else None,
        )
        return {"barbell": barbell.model_dump(mode="json")}

    @router.get("/api/v16/campaign")
    async def get_v16_million_vnd_campaign(
        budget_vnd: float = Query(default=300_000.0, ge=10_000.0),
        allow_network_cw: bool | None = Query(default=None),
    ) -> dict[str, Any]:
        portfolio = await container.get_active_portfolio()
        bulk_loaded = container.duckdb_store.load_all_bars_by_symbol(
            timeframe="1D",
            limit_per_symbol=260,
            min_bars=40,
        )
        bars_by_sym: dict[str, pd.DataFrame] = {}
        meta_by_sym = dict(KNOWN_SYMBOL_METADATA)
        for sym_k, df_k in bulk_loaded.items():
            if sym_k == "VNINDEX":
                continue
            bars_by_sym[sym_k] = df_k
            meta_by_sym[sym_k] = get_symbol_metadata(sym_k)
        for u_sym in container.settings.default_universe:
            if u_sym == "VNINDEX" or u_sym in bars_by_sym:
                continue
            df_u = container.data_service.ensure_symbol_history(u_sym, timeframe="1D", min_bars=60)
            if len(df_u) >= 40:
                bars_by_sym[u_sym] = df_u
                meta_by_sym[u_sym] = get_symbol_metadata(u_sym)
        vni_df = bulk_loaded.get("VNINDEX")
        if vni_df is None or len(vni_df) < 40:
            vni_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=60)
        is_live = container.is_live_broker_active()
        eff_nav = portfolio.nav_vnd if is_live and portfolio.nav_vnd >= 10_000.0 else budget_vnd
        eff_cash = portfolio.cash_vnd if is_live else budget_vnd
        use_net_cw = is_live if allow_network_cw is None else allow_network_cw
        campaign = await asyncio.to_thread(
            build_million_vnd_campaign_plan,
            eff_nav,
            eff_cash,
            bars_by_sym,
            meta_by_sym,
            vni_df,
            portfolio.holdings,
            container.state_store,
            use_net_cw,
        )
        return {"campaign": campaign.model_dump(mode="json")}
