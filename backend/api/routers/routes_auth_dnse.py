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
def register_auth_and_dnse_routes(router: APIRouter, container: TerminalContainer) -> None:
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
        vni_df = bulk.get("VNINDEX")
        if vni_df is None or len(vni_df) < 40:
            vni_df = await asyncio.to_thread(container.data_service.ensure_symbol_history, "VNINDEX", "1D", 60)
        ex_map = {k: resolve_symbol_exchange(k) for k in bars_map}
        b_obj = await asyncio.to_thread(
            GLOBAL_T25_TOPUP_ADVISOR.build_topup_bundle,
            port.cash_vnd,
            port.nav_vnd,
            [],
            bars_map,
            ex_map,
            vni_df,
            container.state_store,
        )
        b_dump = b_obj.model_dump(mode="json")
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
            container.settings.live_trading_enabled = False
            await container.auto_bot.stop_background_loop()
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
