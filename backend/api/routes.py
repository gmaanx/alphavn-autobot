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


class IngestRequest(BaseModel):
    symbols: list[str] = Field(default_factory=lambda: ["FPT", "VCB", "SSI", "HPG", "MWG", "TCB"])
    timeframe: str = "1D"
    lookback_days: int = Field(default=750, ge=60, le=2000)


class RiskSettingsUpdate(BaseModel):
    execution_mode: ExecutionMode | None = None
    risk_per_trade_pct: float | None = Field(default=None, gt=0.0, le=0.10)
    max_single_position_weight_pct: float | None = Field(default=None, gt=0.0, le=1.0)
    max_total_exposure_pct: float | None = Field(default=None, gt=0.0, le=1.0)
    daily_drawdown_kill_pct: float | None = Field(default=None, gt=0.0, le=0.25)
    ai_veto_blocks_auto_execution: bool | None = None
    allow_ato_atc_automation: bool | None = None
    allow_odd_lot: bool | None = None
    ntfy_topic_url: str | None = None


class KillSwitchAction(BaseModel):
    active: bool
    reason: str = "Manual Emergency Kill Switch"


class ReplayControlRequest(BaseModel):
    action: Literal["start", "pause", "resume", "stop", "step", "speed", "load", "jump_wave"]
    symbol: str | None = None
    timeframe: str | None = None
    speed_multiplier: float | None = None


class ManualOrderPayload(BaseModel):
    symbol: str
    side: OrderSide
    quantity: int = Field(gt=0)
    price_vnd: float = Field(gt=0)
    stop_loss_vnd: float | None = None
    take_profit_vnd: float | None = None
    bypass_session_filter: bool = True
    allow_odd_lot: bool = False


class AccountResetPayload(BaseModel):
    initial_cash_vnd: float | None = Field(default=None, gt=0)
    allow_odd_lot: bool | None = None


class BudgetAdvisorRequest(BaseModel):
    symbol: str = "HPG"
    budget_vnd: float = Field(default=500_000.0, gt=0)
    risk_profile: Literal[
        "AN_TOAN",
        "CAN_BANG",
        "TAP_TRUNG_VON_NHO",
        "BAN_TIA_XAC_SUAT_CAO",
        "SAN_SONG_MANH_BAO",
    ] = "CAN_BANG"
    allow_odd_lot: bool = True
    timeframe: str = "1D"


class AutopilotRequest(BaseModel):
    budget_vnd: float = Field(default=500_000.0, gt=0)
    risk_profile: Literal[
        "AN_TOAN",
        "CAN_BANG",
        "TAP_TRUNG_VON_NHO",
        "BAN_TIA_XAC_SUAT_CAO",
        "SAN_SONG_MANH_BAO",
    ] = "CAN_BANG"
    allow_odd_lot: bool = True


class SellCheckRequest(BaseModel):
    symbol: str
    buy_price_vnd: float = Field(gt=0)
    quantity: int = Field(default=10, gt=0)
    days_held: int = Field(default=3, ge=0)


class DNSEVerifyOtpRequest(BaseModel):
    passcode: str = Field(min_length=4, max_length=12)
    otp_type: Literal["smart_otp", "email_otp"] = "smart_otp"


class BrokerModeSwitchRequest(BaseModel):
    mode: Literal["DNSE_LIGHTSPEED_V2", "PAPER"]


class AutoBotConfigRequest(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = Field(default=None, ge=15, le=600)
    goal_mode: AutonomousGoalMode | None = None


class AutoBotGoalRequest(BaseModel):
    goal_mode: AutonomousGoalMode = "AUTO_MAX_COMPOUND_NEXUS"


class LoginPasswordRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class DNSEStopOrderRequest(BaseModel):
    symbol: str
    side: OrderSide
    quantity: int = Field(gt=0)
    stop_price_vnd: float = Field(gt=0)
    order_price_vnd: float = Field(gt=0)
    condition_operator: Literal["<=", ">="] = "<="
    valid_days: int = Field(default=20, ge=1, le=30)


class DerivativeOrderPayload(BaseModel):
    symbol: str = "41I1GC000"
    side: Literal["LONG", "SHORT"] = "LONG"
    quantity: int = Field(default=1, ge=1, le=50)
    price_points: float = Field(gt=0)
    order_type: Literal["LO", "MTL"] = "LO"


class TerminalContainer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.duckdb_store = DuckDBStore(settings.resolved_duckdb_path())
        self.state_store = SQLiteStateStore(
            settings.resolved_sqlite_path(),
            initial_cash_vnd=settings.initial_cash_vnd,
        )
        self.data_service = VNStockDataService(self.duckdb_store)
        self.friction = FrictionConfig(
            buy_fee_pct=settings.buy_fee_pct,
            sell_fee_pct=settings.sell_fee_pct,
            sell_tax_pct=settings.sell_tax_pct,
            slippage_bps=settings.default_slippage_bps,
        )
        live_default_ready = bool(
            settings.live_trading_enabled
            and settings.dnse_api_key.strip()
            and settings.dnse_api_secret.strip()
        )
        self.risk_manager = HardRiskManager(
            config=RiskConfig(
                risk_per_trade_pct=settings.default_risk_per_trade_pct,
                max_single_position_weight_pct=settings.max_single_position_weight_pct,
                max_total_exposure_pct=settings.max_total_exposure_pct,
                daily_drawdown_kill_pct=(
                    max(settings.daily_drawdown_kill_pct, 0.10)
                    if live_default_ready
                    else settings.daily_drawdown_kill_pct
                ),
                min_conviction_score=52.0 if live_default_ready else 62.0,
                execution_mode=ExecutionMode(settings.execution_mode),
                ai_veto_blocks_auto_execution=settings.ai_veto_blocks_auto_execution,
                allow_ato_atc_automation=settings.allow_ato_atc_automation,
                allow_odd_lot=live_default_ready,
            ),
            friction=self.friction,
        )
        self.alert_client = NtfyAlertClient(
            topic_url=settings.ntfy_topic_url,
            state_store=self.state_store,
        )
        self.paper_broker = PaperBroker(
            state_store=self.state_store,
            risk_manager=self.risk_manager,
            friction=self.friction,
            alert_client=self.alert_client,
        )
        self.dnse_adapter = DNSELightSpeedAdapter(
            settings=settings,
            state_store=self.state_store,
            risk_manager=self.risk_manager,
            friction=self.friction,
            alert_client=self.alert_client,
        )
        self.active_broker_mode: Literal["DNSE_LIGHTSPEED_V2", "PAPER"] = (
            "DNSE_LIGHTSPEED_V2" if live_default_ready else "PAPER"
        )
        self.signal_engine = EnsembleSignalEngine(
            horizon_bars=7,
            round_trip_friction_pct=self.friction.round_trip_cost_pct,
            buy_threshold=62.0,
        )
        self.ai_analyst = AIAnalystService(
            settings=settings,
            state_store=self.state_store,
            data_service=self.data_service,
        )
        self.deep_brain = DeepMarketBrain(horizon_bars=7)
        self.market_intel = MarketIntelligenceService(state_store=self.state_store)
        self.futures_sniper = VN30FuturesSniperEngine()
        self.backtester = WalkForwardBacktester()
        self.ws_hub = WebSocketHub()
        self.replay_engine = MarketReplayEngine(
            duckdb_store=self.duckdb_store,
            state_store=self.state_store,
            data_service=self.data_service,
            paper_broker=self.paper_broker,
            risk_manager=self.risk_manager,
            ai_analyst=self.ai_analyst,
            alert_client=self.alert_client,
            ws_hub=self.ws_hub,
        )
        self.auto_bot = LiveAutoTradingBot(
            settings=settings,
            duckdb_store=self.duckdb_store,
            state_store=self.state_store,
            data_service=self.data_service,
            dnse_adapter=self.dnse_adapter,
            risk_manager=self.risk_manager,
            signal_engine=self.signal_engine,
            deep_brain=self.deep_brain,
            ai_analyst=self.ai_analyst,
            alert_client=self.alert_client,
            ws_hub=self.ws_hub,
            market_intel=self.market_intel,
        )
        self.telegram_bot = TelegramControllerBot(
            settings=settings,
            state_store=self.state_store,
            dnse_adapter=self.dnse_adapter,
            auto_bot=self.auto_bot,
            risk_manager=self.risk_manager,
            duckdb_store=self.duckdb_store,
            data_service=self.data_service,
            deep_brain=self.deep_brain,
            market_intel=self.market_intel,
        )
        self.alert_client.set_telegram_mirror(self.telegram_bot.mirror_alert)

    def is_live_broker_active(self) -> bool:
        return (
            self.active_broker_mode == "DNSE_LIGHTSPEED_V2"
            and self.settings.live_trading_enabled
            and self.dnse_adapter.has_credentials()
        )

    def current_broker(self) -> BrokerAdapter:
        rep = self.replay_engine.status()
        if rep.running or rep.paused:
            return self.paper_broker
        return self.dnse_adapter if self.is_live_broker_active() else self.paper_broker

    async def get_active_portfolio(
        self,
        force_sync: bool = False,
        market_prices: dict[str, float] | None = None,
        as_of: datetime | None = None,
    ) -> PortfolioSummary:
        rep = self.replay_engine.status()
        if not (rep.running or rep.paused) and self.is_live_broker_active():
            return await self.dnse_adapter.sync_live_state(force=force_sync, market_prices=market_prices)
        return self.paper_broker.get_portfolio_summary(market_prices=market_prices, as_of=as_of)

    async def get_active_orders(self, limit: int = 100, force_sync: bool = False) -> list[OrderRecord]:
        rep = self.replay_engine.status()
        if not (rep.running or rep.paused) and self.is_live_broker_active():
            if force_sync or self.dnse_adapter._last_sync_at is None:
                await self.dnse_adapter.sync_live_state(force=force_sync)
            dnse_orders = self.dnse_adapter.get_orders(limit=limit)
            seen_ids = {o.order_id for o in dnse_orders}
            local_live = [
                o
                for o in self.state_store.list_orders(limit=40)
                if o.mode == "DNSE_LIGHTSPEED_V2" and o.order_id not in seen_ids
            ]
            merged = sorted(dnse_orders + local_live, key=lambda x: x.created_at, reverse=True)
            return merged[:limit]
        return self.paper_broker.get_orders(limit=limit)

    def scan_opportunities(self, symbols: list[str] | None = None, timeframe: str = "1D") -> list[dict[str, Any]]:
        bulk_map: dict[str, pd.DataFrame] = {}
        if symbols is None:
            loaded = self.duckdb_store.load_all_bars_by_symbol(timeframe=timeframe, limit_per_symbol=260, min_bars=35)
            ranked_syms: list[tuple[float, str]] = []
            for s_k, df_k in loaded.items():
                if s_k == "VNINDEX":
                    continue
                ret_abs = (
                    abs(float(df_k["close"].iloc[-1]) / max(1.0, float(df_k["close"].iloc[-2])) - 1.0)
                    if len(df_k) >= 2
                    else 0.0
                )
                val_last = float(df_k["value"].iloc[-1])
                ranked_syms.append((ret_abs * 100.0 + (1.0 if val_last > 5_000_000_000 else 0.0), s_k))
            ranked_syms.sort(key=lambda x: x[0], reverse=True)
            top_movers = [s for _, s in ranked_syms[:48]]
            universe = list(dict.fromkeys(self.settings.default_universe + top_movers))
            bulk_map = loaded
        else:
            universe = symbols

        items: list[dict[str, Any]] = []
        for raw_sym in universe:
            sym = raw_sym.upper().strip()
            if sym == "VNINDEX":
                continue
            df = bulk_map.get(sym)
            if df is None or len(df) < 35:
                df = self.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=60)
            if len(df) < 35:
                continue
            exch = resolve_symbol_exchange(sym)
            sig = self.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
            if sig is None:
                continue
            self.paper_broker.update_market_price(sym, sig.entry_price_vnd)
            self.dnse_adapter.update_market_price(sym, sig.entry_price_vnd)
            prev_close = float(df["close"].iloc[-2]) if len(df) >= 2 else sig.entry_price_vnd
            change_pct = ((sig.entry_price_vnd - prev_close) / prev_close) * 100.0 if prev_close > 0 else 0.0
            cached_ai = self.ai_analyst.get_cached_for_signal(sig)
            meta = get_symbol_metadata(sym)
            items.append(
                {
                    **sig.model_dump(mode="json"),
                    "company_name": meta[1],
                    "sector": meta[2],
                    "change_pct": round(change_pct, 2),
                    "ai_analysis": cached_ai.model_dump(mode="json") if cached_ai else None,
                }
            )
        items.sort(key=lambda x: float(x["conviction_score"]), reverse=True)
        return items


def build_api_router(container: TerminalContainer) -> APIRouter:
    router = APIRouter()

    @router.get("/api/auth/status")
    async def get_auth_status(request: Request) -> dict[str, Any]:
        pwd = container.settings.app_access_password.strip()
        if not pwd:
            return {"auth_required": False, "authenticated": True}
        tok = extract_request_token(request)
        return {
            "auth_required": True,
            "authenticated": verify_session_token(tok, pwd),
        }

    @router.post("/api/auth/login")
    async def login_with_password(req: LoginPasswordRequest, response: Response) -> dict[str, Any]:
        pwd = container.settings.app_access_password.strip()
        if not pwd:
            return {"auth_required": False, "authenticated": True, "token": ""}
        if not verify_access_password(req.password, pwd):
            raise HTTPException(status_code=401, detail="Sai mật khẩu bảo vệ tài khoản AlphaVN.")
        token = build_session_token(pwd, ttl_hours=container.settings.auth_session_ttl_hours)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            max_age=container.settings.auth_session_ttl_hours * 3600,
        )
        return {"auth_required": True, "authenticated": True, "token": token}

    @router.post("/api/auth/logout")
    async def logout_session(response: Response) -> dict[str, Any]:
        response.delete_cookie(key=SESSION_COOKIE_NAME)
        return {"authenticated": False}

    @router.get("/api/health")
    async def get_health(request: Request) -> dict[str, Any]:
        pwd = container.settings.app_access_password.strip()
        if pwd and not verify_session_token(extract_request_token(request), pwd):
            return {
                "status": "ok",
                "app": container.settings.app_name,
                "auth_required": True,
            }
        return {
            "status": "ok",
            "app": container.settings.app_name,
            "auth_required": bool(pwd),
            "broker_mode": container.current_broker().mode_name,
            "active_broker_mode": container.active_broker_mode,
            "dnse_ready": container.dnse_adapter.has_credentials(),
            "dnse": container.dnse_adapter.get_connection_status().model_dump(mode="json"),
            "autobot": container.auto_bot.status().model_dump(mode="json"),
            "telegram": {
                "configured": container.telegram_bot.is_configured(),
                "owner_bound": bool(container.telegram_bot.resolved_owner_chat_id()),
            },
            "live_trading_enabled": container.settings.live_trading_enabled,
            "execution_mode": container.risk_manager.config.execution_mode.value,
            "kill_switch_active": container.risk_manager.kill_switch_active,
            "ai_providers_configured": {
                "gemini": bool(container.settings.gemini_api_key.strip()),
                "groq": bool(container.settings.groq_api_key.strip()),
                "openrouter": bool(container.settings.openrouter_api_key.strip()),
                "nvidia": bool(container.settings.nvidia_api_key.strip()),
            },
            "gemini_model": container.settings.gemini_model,
            "ws_clients": container.ws_hub.client_count,
            "replay": container.replay_engine.status().model_dump(),
        }

    @router.get("/api/dnse/status")
    async def get_dnse_status(force: bool = Query(default=False)) -> dict[str, Any]:
        if container.dnse_adapter.has_credentials():
            await container.dnse_adapter.sync_live_state(force=force)
        return {
            "broker_mode": container.current_broker().mode_name,
            "active_broker_mode": container.active_broker_mode,
            "dnse": container.dnse_adapter.get_connection_status().model_dump(mode="json"),
            "autobot": container.auto_bot.status().model_dump(mode="json"),
            "telegram": {
                "configured": container.telegram_bot.is_configured(),
                "owner_bound": bool(container.telegram_bot.resolved_owner_chat_id()),
            },
        }

    @router.get("/api/autobot/status")
    async def get_autobot_status() -> dict[str, Any]:
        return {"autobot": container.auto_bot.status().model_dump(mode="json")}

    @router.post("/api/autobot/config")
    async def configure_autobot(req: AutoBotConfigRequest) -> dict[str, Any]:
        if req.goal_mode is not None:
            await container.auto_bot.set_goal_mode(req.goal_mode)
        st = await container.auto_bot.configure(
            enabled=req.enabled,
            interval_seconds=req.interval_seconds,
        )
        return {"autobot": st.model_dump(mode="json")}

    @router.get("/api/autobot/goal")
    async def get_autobot_goal() -> dict[str, Any]:
        st = container.auto_bot.status()
        return {
            "goal_mode": st.goal_mode,
            "goal_title_vi": st.goal_title_vi,
            "available_goals": GOAL_LABELS_VI,
            "autobot": st.model_dump(mode="json"),
        }

    @router.post("/api/autobot/goal")
    async def set_autobot_goal(req: AutoBotGoalRequest) -> dict[str, Any]:
        st = await container.auto_bot.set_goal_mode(req.goal_mode)
        return {"autobot": st.model_dump(mode="json")}

    @router.post("/api/autobot/run-now")
    async def run_autobot_cycle_now() -> dict[str, Any]:
        return await container.auto_bot.run_cycle(manual_trigger=True)

    @router.get("/api/apex/telemetry")
    async def get_apex_telemetry(allow_network: bool = Query(default=False)) -> dict[str, Any]:
        st = container.auto_bot.status()
        tel = st.apex_telemetry
        if tel is None:
            port = await container.get_active_portfolio()
            bulk = container.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=120, min_bars=35)
            bars_map = {k: v for k, v in bulk.items() if k != "VNINDEX"}
            lat_ms = float(getattr(container.dnse_adapter, "_last_board_latency_ms", 0.0))
            tel_obj = await asyncio.to_thread(
                GLOBAL_APEX_ENGINE.record_heartbeat_and_summarize,
                container.state_store,
                None,
                port.holdings,
                bars_map,
                port.cash_vnd,
                lat_ms,
                allow_network and container.is_live_broker_active(),
            )
            tel = tel_obj.model_dump(mode="json")
            container.auto_bot._last_apex_telemetry = tel
        return {
            "autobot": container.auto_bot.status().model_dump(mode="json"),
            "apex_telemetry": tel,
        }

    @router.get("/api/v22/topup-advisor")
    async def get_v22_topup_advisor() -> dict[str, Any]:
        st = container.auto_bot.status()
        if st.t25_topup_bundle is not None:
            return {
                "autobot": st.model_dump(mode="json"),
                "bundle": st.t25_topup_bundle,
            }
        port = await container.get_active_portfolio()
        bulk = container.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=320, min_bars=40)
        bars_map = {k: v for k, v in bulk.items() if k != "VNINDEX"}
        for u_sym in container.settings.default_universe:
            if u_sym != "VNINDEX" and u_sym not in bars_map:
                df_u = container.data_service.ensure_symbol_history(u_sym, timeframe="1D", min_bars=60)
                if len(df_u) >= 40:
                    bars_map[u_sym] = df_u
        vni_df = bulk.get("VNINDEX")
        if vni_df is None or len(vni_df) < 40:
            vni_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=60)
        ex_map = {k: resolve_symbol_exchange(k) for k in bars_map}
        meta_map = {k: get_symbol_metadata(k) for k in bars_map}
        eff_b = max(200_000.0, port.cash_vnd)
        plan = await asyncio.to_thread(
            container.deep_brain.build_beginner_autopilot_plan,
            eff_b,
            bars_map,
            meta_map,
            vni_df,
            port.holdings,
            "SAN_SONG_MANH_BAO",
            True,
            container.market_intel if container.is_live_broker_active() else None,
            container.is_live_broker_active(),
            "Quét 1.000 Case T+2.5 & Cố Vấn Nạp Thêm",
        )
        from backend.quant.autonomous_wealth_maximizer import build_autonomous_execution_queue
        held_s = {h.symbol.upper() for h in port.holdings if h.total_qty > 0}
        auto_rep = await asyncio.to_thread(
            build_autonomous_execution_queue,
            port.cash_vnd,
            port.nav_vnd,
            st.goal_mode,
            plan.campaign_1m,
            plan.barbell_plan,
            plan.best_pick,
            held_s,
            bars_map,
            vni_df,
            None,
            container.state_store,
            port.holdings,
            0.0,
            False,
        )
        b_dump = (
            auto_rep.t25_topup_bundle.model_dump(mode="json")
            if auto_rep.t25_topup_bundle is not None
            else GLOBAL_T25_TOPUP_ADVISOR.build_topup_bundle(
                port.cash_vnd, port.nav_vnd, [], bars_map, ex_map, vni_df, container.state_store
            ).model_dump(mode="json")
        )
        container.auto_bot._last_topup_bundle = b_dump
        return {
            "autobot": container.auto_bot.status().model_dump(mode="json"),
            "bundle": b_dump,
        }

    @router.post("/api/v22/retune-1000-cases")
    async def retune_v22_thousand_cases() -> dict[str, Any]:
        bulk = container.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=520, min_bars=55)
        bars_map = {k: v for k, v in bulk.items() if k != "VNINDEX"}
        vni_df = bulk.get("VNINDEX")
        ex_map = {k: resolve_symbol_exchange(k) for k in bars_map}
        rep = await asyncio.to_thread(
            GLOBAL_T25_TOPUP_ADVISOR.run_1000_case_autotune,
            bars_map,
            ex_map,
            vni_df,
            container.state_store,
        )
        container.auto_bot._last_topup_bundle = None
        return {"calibration_1000": rep.model_dump(mode="json")}

    @router.get("/api/dnse/stop-orders")
    async def list_dnse_stop_orders() -> dict[str, Any]:
        stops = await container.dnse_adapter.fetch_stop_orders()
        return {"stop_orders": [s.model_dump(mode="json") for s in stops]}

    @router.post("/api/dnse/stop-orders")
    async def create_dnse_stop_order(req: DNSEStopOrderRequest) -> dict[str, Any]:
        try:
            rec = await container.dnse_adapter.submit_stop_order(
                symbol=req.symbol,
                side=req.side,
                quantity=req.quantity,
                stop_price_vnd=req.stop_price_vnd,
                order_price_vnd=req.order_price_vnd,
                condition_operator=req.condition_operator,
                valid_days=req.valid_days,
                reason="CAI_TAY_SERVER_DNSE",
            )
            stops = await container.dnse_adapter.fetch_stop_orders()
            return {
                "stop_order": rec.model_dump(mode="json"),
                "stop_orders": [s.model_dump(mode="json") for s in stops],
            }
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.delete("/api/dnse/stop-orders/{order_id}")
    async def delete_dnse_stop_order(order_id: str) -> dict[str, Any]:
        try:
            res = await container.dnse_adapter.cancel_stop_order(order_id)
            stops = await container.dnse_adapter.fetch_stop_orders()
            return {**res, "stop_orders": [s.model_dump(mode="json") for s in stops]}
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/dnse/otp/email")
    async def request_dnse_email_otp() -> dict[str, Any]:
        try:
            return await container.dnse_adapter.request_email_otp()
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/dnse/otp/handoff")
    async def request_dnse_smart_otp_handoff() -> dict[str, Any]:
        try:
            res = await container.dnse_adapter.request_smart_otp_handoff()
            if res.get("unlocked"):
                port = await container.get_active_portfolio(force_sync=False)
                await container.ws_hub.broadcast(
                    "dnse_status",
                    container.dnse_adapter.get_connection_status().model_dump(mode="json"),
                )
                await container.ws_hub.broadcast("portfolio_update", port.model_dump(mode="json"))
            return res
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/dnse/otp/verify")
    async def verify_dnse_otp(req: DNSEVerifyOtpRequest) -> dict[str, Any]:
        try:
            dnse_st = await container.dnse_adapter.verify_otp_for_trading_token(
                passcode=req.passcode,
                otp_type=req.otp_type,
            )
            if container.dnse_adapter.has_credentials():
                container.settings.live_trading_enabled = True
                container.active_broker_mode = "DNSE_LIGHTSPEED_V2"
                container.risk_manager.config.allow_odd_lot = True
            port = await container.get_active_portfolio(force_sync=False)
            await container.ws_hub.broadcast("dnse_status", dnse_st)
            await container.ws_hub.broadcast("portfolio_update", port.model_dump(mode="json"))
            return {
                "dnse": dnse_st,
                "broker_mode": container.current_broker().mode_name,
                "portfolio": port.model_dump(mode="json"),
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/broker/mode")
    async def switch_broker_mode(req: BrokerModeSwitchRequest) -> dict[str, Any]:
        if req.mode == "DNSE_LIGHTSPEED_V2":
            if not container.dnse_adapter.has_credentials():
                raise HTTPException(
                    status_code=400,
                    detail="Chưa có DNSE_API_KEY và DNSE_API_SECRET trong file .env",
                )
            await container.replay_engine.stop()
            container.settings.live_trading_enabled = True
            container.active_broker_mode = "DNSE_LIGHTSPEED_V2"
            container.risk_manager.config.allow_odd_lot = True
            port = await container.dnse_adapter.sync_live_state(force=True)
        else:
            container.active_broker_mode = "PAPER"
            port = container.paper_broker.get_portfolio_summary()

        await container.ws_hub.broadcast("portfolio_update", port.model_dump(mode="json"))
        await container.ws_hub.broadcast(
            "dnse_status",
            container.dnse_adapter.get_connection_status().model_dump(mode="json"),
        )
        return {
            "broker_mode": container.current_broker().mode_name,
            "active_broker_mode": container.active_broker_mode,
            "dnse": container.dnse_adapter.get_connection_status().model_dump(mode="json"),
            "portfolio": port.model_dump(mode="json"),
            "risk_config": container.risk_manager.config.model_dump(mode="json"),
        }

    @router.get("/api/symbols")
    async def list_symbols() -> dict[str, Any]:
        stored = set(container.duckdb_store.list_symbols("1D"))
        universe = list(dict.fromkeys(container.settings.default_universe + sorted(stored)))
        result = []
        for sym in universe:
            if sym == "VNINDEX":
                continue
            meta = get_symbol_metadata(sym)
            result.append(
                {
                    "symbol": sym,
                    "exchange": meta[0].value,
                    "company_name": meta[1],
                    "sector": meta[2],
                }
            )
        return {"symbols": result, "count": len(result)}

    @router.post("/api/market/sync-wide")
    async def sync_market_wide_funnel(target_count: int = Query(default=220, ge=50, le=500)) -> dict[str, Any]:
        res = await container.data_service.discover_and_seed_all_market_liquid_funnel(target_count=target_count)
        container.deep_brain._eval_cache.clear()
        return res

    @router.get("/api/v13/compass")
    async def get_v13_macro_and_bandit_compass(force: bool = Query(default=False)) -> dict[str, Any]:
        macro = await asyncio.to_thread(GLOBAL_MACRO_EVENT_TAPE.fetch_intermarket_macro_compass_sync, 0.0, 0.0, force)
        bulk = container.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=80, min_bars=35)
        vni = bulk.get("VNINDEX")
        bandit = await asyncio.to_thread(GLOBAL_BANDIT_MEMORY.evaluate_weekly_bandit, bulk, vni)
        return {
            "macro_compass": macro.model_dump(mode="json"),
            "bandit_memory": bandit.model_dump(mode="json"),
        }

    @router.get("/api/ml/panel-status")
    async def get_panel_ml_status() -> dict[str, Any]:
        return {
            "ready": GLOBAL_PANEL_STACKER.is_ready,
            "summary": GLOBAL_PANEL_STACKER.get_summary().model_dump(mode="json"),
        }

    @router.post("/api/ml/retrain")
    async def retrain_panel_ml() -> dict[str, Any]:
        bulk_loaded = container.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=560, min_bars=45)
        vni_df = bulk_loaded.get("VNINDEX")
        ex_map = {s: resolve_symbol_exchange(s) for s in bulk_loaded if s != "VNINDEX"}
        summary = await asyncio.to_thread(GLOBAL_PANEL_STACKER.train_on_panel, bulk_loaded, ex_map, vni_df)
        return {"summary": summary.model_dump(mode="json")}

    @router.get("/api/derivatives/signal")
    async def get_derivatives_tournament_signal(force: bool = Query(default=False)) -> dict[str, Any]:
        sig = await asyncio.to_thread(container.futures_sniper.analyze_live_futures, None, None, None, None, force)
        return {"signal": sig.model_dump(mode="json")}

    @router.post("/api/derivatives/order")
    async def submit_live_derivative_order(req: DerivativeOrderPayload) -> dict[str, Any]:
        try:
            return await container.dnse_adapter.submit_derivative_order(
                symbol=req.symbol,
                side=req.side,
                quantity=req.quantity,
                price_points=req.price_points,
                order_type=req.order_type,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/data/ingest")
    async def ingest_data(req: IngestRequest) -> dict[str, Any]:
        counts = container.data_service.ingest_universe(
            symbols=req.symbols,
            timeframe=req.timeframe,
            lookback_days=req.lookback_days,
            include_benchmark=(req.timeframe == "1D"),
        )
        return {"ingested": counts}

    @router.get("/api/chart/{symbol}")
    async def get_chart_series(
        symbol: str,
        timeframe: str = Query(default="1D"),
        limit: int = Query(default=240, ge=30, le=1000),
    ) -> dict[str, Any]:
        sym = symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=60)
        if df.empty:
            raise HTTPException(status_code=404, detail=f"No market data available for {sym}")

        replay_st = container.replay_engine.status()
        if replay_st.symbol == sym and replay_st.timeframe == timeframe and (replay_st.running or replay_st.paused):
            df = df.iloc[: max(35, replay_st.cursor_index + 1)].copy()

        ind = compute_causal_indicators(df)
        tail_ind = ind.tail(limit).reset_index(drop=True)
        exch = resolve_symbol_exchange(sym)
        sig = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)

        candles: list[dict[str, Any]] = []
        for _, row in tail_ind.iterrows():
            ts_dt = pd.Timestamp(row["ts"]).to_pydatetime()
            epoch_sec = int(to_ict(ts_dt).timestamp())
            date_str = ts_dt.strftime("%Y-%m-%d")
            time_val: str | int = date_str if timeframe == "1D" else epoch_sec
            atr_here = float(row["atr_14_raw"]) if pd.notna(row["atr_14_raw"]) else float(row["close"]) * 0.02
            ema20_val = float(row["ema_20_raw"]) if pd.notna(row["ema_20_raw"]) else None
            ema50_val = float(row["ema_50_raw"]) if pd.notna(row["ema_50_raw"]) else None
            candles.append(
                {
                    "time": time_val,
                    "open": round(float(row["open"]), 2),
                    "high": round(float(row["high"]), 2),
                    "low": round(float(row["low"]), 2),
                    "close": round(float(row["close"]), 2),
                    "volume": round(float(row["volume"]), 2),
                    "ema20": round(ema20_val, 2) if ema20_val is not None else None,
                    "ema50": round(ema50_val, 2) if ema50_val is not None else None,
                    "atrStopBand": round(float(row["close"]) - 2.0 * atr_here, 2),
                    "atrUpperBand": round(float(row["close"]) + 3.5 * atr_here, 2),
                }
            )

        active_orders = await container.get_active_orders(limit=200)
        orders = [
            o
            for o in active_orders
            if o.symbol == sym and o.status in (OrderStatus.FILLED, OrderStatus.PENDING)
        ]
        markers: list[dict[str, Any]] = []
        for ord_rec in reversed(orders):
            marker_time: str | int = (
                ord_rec.created_at.strftime("%Y-%m-%d")
                if timeframe == "1D"
                else int(to_ict(ord_rec.created_at).timestamp())
            )
            markers.append(
                {
                    "time": marker_time,
                    "position": "belowBar" if ord_rec.side == OrderSide.BUY else "aboveBar",
                    "color": "#10b981" if ord_rec.side == OrderSide.BUY else "#ef4444",
                    "shape": "arrowUp" if ord_rec.side == OrderSide.BUY else "arrowDown",
                    "text": f"{ord_rec.side.value} {ord_rec.quantity} @ {(ord_rec.fill_price_vnd or ord_rec.requested_price_vnd):,.0f}",
                }
            )

        cached_ai = container.ai_analyst.get_cached_for_signal(sig) if sig else None
        return {
            "symbol": sym,
            "exchange": exch.value,
            "timeframe": timeframe,
            "candles": candles,
            "markers": markers,
            "signal": sig.model_dump(mode="json") if sig else None,
            "ai_analysis": cached_ai.model_dump(mode="json") if cached_ai else None,
        }

    @router.get("/api/scanner")
    async def get_scanner(timeframe: str = Query(default="1D")) -> dict[str, Any]:
        opportunities = container.scan_opportunities(timeframe=timeframe)
        return {
            "as_of": datetime.now(tz=ICT_TZ).isoformat(),
            "count": len(opportunities),
            "opportunities": opportunities,
        }

    @router.get("/api/signals/{symbol}")
    async def get_signal_detail(symbol: str, timeframe: str = Query(default="1D")) -> dict[str, Any]:
        sym = symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=60)
        if len(df) < 35:
            raise HTTPException(status_code=404, detail=f"Insufficient bars for {sym}")
        exch = resolve_symbol_exchange(sym)
        sig = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
        if sig is None:
            raise HTTPException(status_code=404, detail=f"Unable to compute signal for {sym}")

        ai_env = container.ai_analyst.get_cached_for_signal(sig)
        if ai_env is None and sig.conviction_score >= container.settings.ai_conviction_threshold:
            vni_df = container.duckdb_store.load_bars_df("VNINDEX", timeframe="1D")
            ai_env = await container.ai_analyst.evaluate_signal(sig, vnindex_df=vni_df)

        return {
            "signal": sig.model_dump(mode="json"),
            "ai_analysis": ai_env.model_dump(mode="json") if ai_env else None,
        }

    @router.post("/api/ai/analyze/{symbol}")
    async def trigger_deep_ai_analysis(
        symbol: str,
        force_refresh: bool = Query(default=False),
        timeframe: str = Query(default="1D"),
    ) -> dict[str, Any]:
        sym = symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=60)
        if len(df) < 35:
            raise HTTPException(status_code=404, detail=f"Insufficient market history for {sym}")
        exch = resolve_symbol_exchange(sym)
        sig: AlphaSignal | None = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
        if sig is None:
            raise HTTPException(status_code=404, detail=f"Cannot score {sym}")

        vni_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=60)
        envelope = await container.ai_analyst.evaluate_signal(
            signal=sig,
            vnindex_df=vni_df,
            force_manual=True,
            force_refresh=force_refresh,
        )
        if envelope is None:
            raise HTTPException(status_code=500, detail="AI analysis returned empty result")

        await container.ws_hub.broadcast("ai_verdict", envelope.model_dump(mode="json"))
        return {"ai_analysis": envelope.model_dump(mode="json"), "signal": sig.model_dump(mode="json")}

    @router.post("/api/backtest/run")
    async def run_walk_forward_backtest(cfg: BacktestConfig) -> dict[str, Any]:
        bars_by_sym: dict[str, pd.DataFrame] = {}
        exch_by_sym = {}
        for raw_sym in cfg.symbols:
            sym = raw_sym.upper().strip()
            df = container.data_service.ensure_symbol_history(sym, timeframe="1D", min_bars=cfg.train_window_bars + 30)
            if not df.empty:
                bars_by_sym[sym] = df
                exch_by_sym[sym] = resolve_symbol_exchange(sym)

        bench_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=120)
        report = container.backtester.run(
            bars_by_symbol=bars_by_sym,
            exchange_by_symbol=exch_by_sym,
            benchmark_df=bench_df,
            config=cfg,
        )
        return report.model_dump(mode="json")

    @router.get("/api/portfolio")
    async def get_portfolio(force_sync: bool = Query(default=False)) -> dict[str, Any]:
        summary = await container.get_active_portfolio(force_sync=force_sync)
        return {
            "broker_mode": container.current_broker().mode_name,
            "active_broker_mode": container.active_broker_mode,
            "dnse": container.dnse_adapter.get_connection_status().model_dump(mode="json"),
            "portfolio": summary.model_dump(mode="json"),
            "risk_config": container.risk_manager.config.model_dump(mode="json"),
            "ntfy_configured": bool(container.alert_client.topic_url),
            "ntfy_topic_url": container.alert_client.topic_url,
        }

    @router.get("/api/orders")
    async def list_orders(
        limit: int = Query(default=100, ge=1, le=500),
        force_sync: bool = Query(default=False),
    ) -> dict[str, Any]:
        orders = await container.get_active_orders(limit=limit, force_sync=force_sync)
        return {
            "broker_mode": container.current_broker().mode_name,
            "orders": [o.model_dump(mode="json") for o in orders],
        }

    @router.delete("/api/orders/{order_id}")
    async def cancel_live_order(order_id: str) -> dict[str, Any]:
        try:
            res = await container.dnse_adapter.cancel_order(order_id)
            port = await container.get_active_portfolio(force_sync=False)
            orders = await container.get_active_orders(limit=100, force_sync=False)
            await container.ws_hub.broadcast("order_event", {"cancelled_order_id": order_id})
            await container.ws_hub.broadcast("portfolio_update", port.model_dump(mode="json"))
            return {
                **res,
                "portfolio": port.model_dump(mode="json"),
                "orders": [o.model_dump(mode="json") for o in orders],
            }
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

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
        decision = container.deep_brain.analyze_symbol_and_budget(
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
        plan = container.deep_brain.build_beginner_autopilot_plan(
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

    @router.post("/api/orders")
    async def place_manual_order(payload: ManualOrderPayload) -> dict[str, Any]:
        sym = payload.symbol.upper().strip()
        exch = resolve_symbol_exchange(sym)
        replay_st = container.replay_engine.status()
        order_ts: datetime | None = None
        if (replay_st.running or replay_st.paused) and replay_st.current_timestamp:
            raw_rep_dt = pd.Timestamp(replay_st.current_timestamp).to_pydatetime()
            order_ts = to_ict(raw_rep_dt.replace(hour=10, minute=15))

        req = OrderRequest(
            symbol=sym,
            exchange=exch,
            side=payload.side,
            order_type=OrderType.LO,
            quantity=payload.quantity,
            price_vnd=payload.price_vnd,
            reference_price_vnd=payload.price_vnd,
            stop_loss_vnd=payload.stop_loss_vnd,
            take_profit_vnd=payload.take_profit_vnd,
            bypass_session_filter=payload.bypass_session_filter,
            allow_odd_lot=payload.allow_odd_lot or payload.quantity < 100 or (payload.quantity % 100 != 0),
            timestamp=order_ts,
            reason="LENH_TAY_THEO_NGAN_SACH",
        )
        broker = container.current_broker()
        rec = await broker.submit_order(req)
        portfolio = await container.get_active_portfolio(as_of=order_ts)
        await container.ws_hub.broadcast("order_event", rec.model_dump(mode="json"))
        await container.ws_hub.broadcast("portfolio_update", portfolio.model_dump(mode="json"))
        return {
            "broker_mode": broker.mode_name,
            "order": rec.model_dump(mode="json"),
            "portfolio": portfolio.model_dump(mode="json"),
        }

    @router.post("/api/proposals/from-signal/{symbol}")
    async def create_proposal_from_signal(symbol: str) -> dict[str, Any]:
        sym = symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe="1D", min_bars=60)
        if len(df) < 35:
            raise HTTPException(status_code=404, detail=f"Insufficient bars for {sym}")
        exch = resolve_symbol_exchange(sym)
        sig = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
        if sig is None:
            raise HTTPException(status_code=400, detail=f"Unable to generate signal for {sym}")

        ai_env = container.ai_analyst.get_cached_for_signal(sig)
        if ai_env is None and sig.conviction_score >= container.settings.ai_conviction_threshold:
            vni_df = container.duckdb_store.load_bars_df("VNINDEX", timeframe="1D")
            ai_env = await container.ai_analyst.evaluate_signal(sig, vnindex_df=vni_df)

        broker = container.current_broker()
        portfolio = await container.get_active_portfolio()
        sym_hold = next((h for h in portfolio.holdings if h.symbol == sym), None)
        sym_val = sym_hold.market_value_vnd if sym_hold else 0.0

        sig_for_sizing = sig.model_copy(update={"action": "BUY", "conviction_score": max(sig.conviction_score, container.risk_manager.config.min_conviction_score)})
        gate = container.risk_manager.evaluate_signal_entry(
            signal=sig_for_sizing,
            nav_vnd=portfolio.nav_vnd,
            cash_vnd=portfolio.cash_vnd,
            current_total_market_value_vnd=portfolio.market_value_vnd,
            current_symbol_market_value_vnd=sym_val,
            settlement_book=broker.settlement_book,
            ai_decision=ai_env.verdict.decision if ai_env else None,
            bypass_session_filter=True,
        )
        if not gate.allowed or gate.order_request is None:
            raise HTTPException(status_code=400, detail=gate.reason)

        if gate.disposition == "AUTO_EXECUTE":
            filled = await broker.submit_order(gate.order_request)
            updated_port = await container.get_active_portfolio()
            await container.ws_hub.broadcast("order_event", filled.model_dump(mode="json"))
            await container.ws_hub.broadcast("portfolio_update", updated_port.model_dump(mode="json"))
            return {"executed_order": filled.model_dump(mode="json"), "portfolio": updated_port.model_dump(mode="json")}

        import uuid
        from backend.core.models import TradeProposal

        status_val: Literal["PENDING", "VETOED_DOWNGRADED"] = (
            "VETOED_DOWNGRADED" if gate.disposition == "QUEUE_DOWNGRADED_PROPOSAL" else "PENDING"
        )
        proposal = TradeProposal(
            proposal_id=f"PROP-{uuid.uuid4().hex[:8].upper()}",
            symbol=sym,
            exchange=exch,
            side=OrderSide.BUY,
            quantity=gate.order_request.quantity,
            entry_price_vnd=sig.entry_price_vnd,
            stop_loss_vnd=sig.stop_loss_vnd,
            take_profit_vnd=sig.take_profit_vnd,
            risk_reward=sig.risk_reward_ratio,
            conviction_score=sig.conviction_score,
            status=status_val,
            ai_verdict=ai_env.model_dump(mode="json") if ai_env else None,
            signal_payload=sig.model_dump(mode="json"),
            created_at=datetime.now(tz=ICT_TZ),
        )
        container.state_store.save_proposal(proposal)
        await container.ws_hub.broadcast("proposal_event", proposal.model_dump(mode="json"))
        return {"proposal": proposal.model_dump(mode="json")}

    @router.get("/api/proposals")
    async def list_proposals(status: str | None = Query(default=None)) -> dict[str, Any]:
        proposals = container.state_store.list_proposals(status=status, limit=50)
        return {"proposals": [p.model_dump(mode="json") for p in proposals]}

    @router.post("/api/proposals/{proposal_id}/approve")
    async def approve_proposal(proposal_id: str) -> dict[str, Any]:
        proposal = container.state_store.get_proposal(proposal_id)
        if proposal is None:
            raise HTTPException(status_code=404, detail="Proposal not found")
        if proposal.status not in ("PENDING", "VETOED_DOWNGRADED"):
            raise HTTPException(status_code=400, detail=f"Proposal already {proposal.status}")

        ai_dec = None
        if proposal.ai_verdict and isinstance(proposal.ai_verdict.get("verdict"), dict):
            ai_dec = proposal.ai_verdict["verdict"].get("decision")

        order_req = OrderRequest(
            symbol=proposal.symbol,
            exchange=proposal.exchange,
            side=proposal.side,
            order_type=OrderType.LO,
            quantity=proposal.quantity,
            price_vnd=proposal.entry_price_vnd,
            reference_price_vnd=proposal.entry_price_vnd,
            stop_loss_vnd=proposal.stop_loss_vnd,
            take_profit_vnd=proposal.take_profit_vnd,
            conviction_score=proposal.conviction_score,
            ai_decision=ai_dec,
            bypass_session_filter=True,
            reason=f"APPROVED_{proposal.proposal_id}",
        )
        broker = container.current_broker()
        order_rec = await broker.submit_order(order_req)
        new_status: Literal["EXECUTED", "REJECTED"] = (
            "EXECUTED" if order_rec.status in (OrderStatus.FILLED, OrderStatus.PENDING) else "REJECTED"
        )
        updated_prop = proposal.model_copy(
            update={"status": new_status, "decided_at": datetime.now(tz=ICT_TZ)}
        )
        container.state_store.save_proposal(updated_prop)
        portfolio = await container.get_active_portfolio()

        await container.ws_hub.broadcast("proposal_event", updated_prop.model_dump(mode="json"))
        await container.ws_hub.broadcast("order_event", order_rec.model_dump(mode="json"))
        await container.ws_hub.broadcast("portfolio_update", portfolio.model_dump(mode="json"))

        return {
            "proposal": updated_prop.model_dump(mode="json"),
            "order": order_rec.model_dump(mode="json"),
            "portfolio": portfolio.model_dump(mode="json"),
        }

    @router.post("/api/proposals/{proposal_id}/reject")
    async def reject_proposal(proposal_id: str) -> dict[str, Any]:
        proposal = container.state_store.get_proposal(proposal_id)
        if proposal is None:
            raise HTTPException(status_code=404, detail="Proposal not found")
        updated_prop = proposal.model_copy(
            update={"status": "REJECTED", "decided_at": datetime.now(tz=ICT_TZ)}
        )
        container.state_store.save_proposal(updated_prop)
        await container.ws_hub.broadcast("proposal_event", updated_prop.model_dump(mode="json"))
        return {"proposal": updated_prop.model_dump(mode="json")}

    @router.post("/api/risk/settings")
    async def update_risk_settings(req: RiskSettingsUpdate) -> dict[str, Any]:
        cfg = container.risk_manager.config
        if req.execution_mode is not None:
            cfg.execution_mode = req.execution_mode
        if req.risk_per_trade_pct is not None:
            cfg.risk_per_trade_pct = req.risk_per_trade_pct
        if req.max_single_position_weight_pct is not None:
            cfg.max_single_position_weight_pct = req.max_single_position_weight_pct
        if req.max_total_exposure_pct is not None:
            cfg.max_total_exposure_pct = req.max_total_exposure_pct
        if req.daily_drawdown_kill_pct is not None:
            cfg.daily_drawdown_kill_pct = req.daily_drawdown_kill_pct
        if req.ai_veto_blocks_auto_execution is not None:
            cfg.ai_veto_blocks_auto_execution = req.ai_veto_blocks_auto_execution
        if req.allow_ato_atc_automation is not None:
            cfg.allow_ato_atc_automation = req.allow_ato_atc_automation
        if req.allow_odd_lot is not None:
            cfg.allow_odd_lot = req.allow_odd_lot
        if req.ntfy_topic_url is not None:
            container.alert_client.topic_url = req.ntfy_topic_url.strip()

        portfolio = await container.get_active_portfolio()
        await container.ws_hub.broadcast("portfolio_update", portfolio.model_dump(mode="json"))
        return {
            "risk_config": cfg.model_dump(mode="json"),
            "ntfy_topic_url": container.alert_client.topic_url,
            "portfolio": portfolio.model_dump(mode="json"),
        }

    @router.post("/api/risk/kill-switch")
    async def toggle_kill_switch(action: KillSwitchAction) -> dict[str, Any]:
        if action.active:
            container.risk_manager.trigger_kill_switch(reason=action.reason)
            await container.replay_engine.pause()
            await container.alert_client.notify_kill_switch(
                reason=action.reason,
                drawdown_pct=container.risk_manager.daily_drawdown_pct,
            )
        else:
            current_nav = (await container.get_active_portfolio()).nav_vnd
            container.risk_manager.reset_kill_switch(current_nav_vnd=current_nav)

        portfolio = await container.get_active_portfolio()
        await container.ws_hub.broadcast(
            "kill_switch",
            {
                "active": container.risk_manager.kill_switch_active,
                "reason": container.risk_manager.kill_switch_reason,
            },
        )
        await container.ws_hub.broadcast("portfolio_update", portfolio.model_dump(mode="json"))
        return {"portfolio": portfolio.model_dump(mode="json")}

    @router.post("/api/account/reset")
    async def reset_paper_account(
        payload: AccountResetPayload | None = Body(default=None),
    ) -> dict[str, Any]:
        await container.replay_engine.stop()
        target_cash = payload.initial_cash_vnd if payload is not None else None
        if payload is not None and payload.allow_odd_lot is not None:
            container.risk_manager.config.allow_odd_lot = payload.allow_odd_lot
        elif target_cash is not None and target_cash < 10_000_000.0:
            container.risk_manager.config.allow_odd_lot = True
        summary = container.paper_broker.reset_account(initial_cash_vnd=target_cash)
        await container.ws_hub.broadcast("portfolio_update", summary.model_dump(mode="json"))
        return {
            "portfolio": summary.model_dump(mode="json"),
            "risk_config": container.risk_manager.config.model_dump(mode="json"),
        }

    @router.post("/api/replay/control")
    async def control_replay(req: ReplayControlRequest) -> dict[str, Any]:
        if req.action == "load":
            st = container.replay_engine.load_series(
                symbol=req.symbol or "FPT",
                timeframe=req.timeframe or "1D",
            )
            return {"replay": st.model_dump()}
        if req.action == "jump_wave":
            st = await container.replay_engine.jump_to_bull_wave(
                symbol=req.symbol or "HPG",
                timeframe=req.timeframe or "1D",
            )
            return {"replay": st.model_dump()}
        if req.action == "start":
            st = await container.replay_engine.start(
                symbol=req.symbol,
                timeframe=req.timeframe,
                speed_multiplier=req.speed_multiplier,
            )
            return {"replay": st.model_dump()}
        if req.action == "pause":
            st = await container.replay_engine.pause()
            return {"replay": st.model_dump()}
        if req.action == "resume":
            st = await container.replay_engine.resume()
            return {"replay": st.model_dump()}
        if req.action == "stop":
            st = await container.replay_engine.stop()
            return {"replay": st.model_dump()}
        if req.action == "speed":
            st = container.replay_engine.set_speed(req.speed_multiplier or 2.0)
            return {"replay": st.model_dump()}
        step_res = await container.replay_engine.step_once()
        return {"step": step_res, "replay": container.replay_engine.status().model_dump()}

    @router.get("/api/replay/status")
    async def get_replay_status() -> dict[str, Any]:
        return {"replay": container.replay_engine.status().model_dump()}

    @router.post("/api/alerts/test")
    async def test_ntfy_alert(topic_url: str | None = Query(default=None)) -> dict[str, Any]:
        if topic_url is not None and topic_url.strip():
            container.alert_client.topic_url = topic_url.strip()
        res = await container.alert_client.send_raw(
            title="[THỬ NGHIỆM] Robot AI AlphaVN — Mẫu Báo Lệnh Mua & Bán",
            body=(
                "• [MẪU KHI ROBOT MUA]: Đã đặt MUA 15 cổ phiếu SHB tại giá 11.200 đ/cp\n"
                "• Tổng tiền bỏ ra: ~168.050 đ (Số dư còn: 31.950 đ | Gói Tiền Mặt 100%)\n"
                "• [GIÁ BÁN CHỐT LỜI MỤC TIÊU]: Bán tại 12.900 đ/cp (Thu về ~193.250 đ | Lãi +25.200 đ)\n"
                "• [GIÁ BÁN CẮT LỖ BẢO VỆ]: Bán ngay nếu thủng 10.600 đ/cp (Rủi ro tối đa -9.000 đ)\n"
                "• Đồng thuận: 18/24 Huyền thoại Thế giới + 3 AI Định lượng"
            ),
            priority="default",
            tags=["robot", "moneybag"],
            category="TEST_ALERT",
        )
        return {"result": res.model_dump()}

    @router.get("/api/audit-logs")
    async def get_audit_logs(limit: int = Query(default=60, ge=1, le=300)) -> dict[str, Any]:
        return {"logs": container.state_store.list_audit_logs(limit=limit)}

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

    @router.websocket("/ws/stream")
    async def websocket_stream(websocket: WebSocket) -> None:
        pwd = container.settings.app_access_password.strip()
        if pwd and not verify_session_token(extract_ws_token(websocket), pwd):
            await websocket.close(code=4401)
            return
        await container.ws_hub.connect(websocket)
        try:
            snap_port = await container.get_active_portfolio()
            await container.ws_hub.send_personal(
                websocket,
                "snapshot",
                {
                    "broker_mode": container.current_broker().mode_name,
                    "dnse": container.dnse_adapter.get_connection_status().model_dump(mode="json"),
                    "autobot": container.auto_bot.status().model_dump(mode="json"),
                    "portfolio": snap_port.model_dump(mode="json"),
                    "replay": container.replay_engine.status().model_dump(),
                    "proposals": [p.model_dump(mode="json") for p in container.state_store.list_proposals(limit=25)],
                },
            )
            while True:
                msg = await websocket.receive_text()
                if msg.strip().lower() == "ping":
                    await container.ws_hub.send_personal(websocket, "pong", {"alive": True})
        except WebSocketDisconnect:
            await container.ws_hub.disconnect(websocket)
        except Exception:
            await container.ws_hub.disconnect(websocket)

    return router
