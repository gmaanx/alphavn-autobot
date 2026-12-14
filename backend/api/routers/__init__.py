from fastapi import APIRouter

from backend.api.routers.container import TerminalContainer
from backend.api.routers.routes_advisor_v23 import register_advisor_and_v23_routes
from backend.api.routers.routes_auth_dnse import register_auth_and_dnse_routes
from backend.api.routers.routes_market_quant import register_market_and_quant_routes
from backend.api.routers.routes_orders_risk_ws import register_orders_risk_and_ws_routes
from backend.api.routers.routes_setup_profile import register_setup_and_profile_routes
from backend.api.routers.routes_v24_vault_news import register_v24_vault_and_news_routes
from backend.api.routers.routes_v27_sovereign import register_v27_sovereign_routes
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


def build_api_router(container: TerminalContainer) -> APIRouter:
    router = APIRouter()
    register_auth_and_dnse_routes(router, container)
    register_market_and_quant_routes(router, container)
    register_advisor_and_v23_routes(router, container)
    register_orders_risk_and_ws_routes(router, container)
    register_setup_and_profile_routes(router, container)
    register_v24_vault_and_news_routes(router, container)
    register_v27_sovereign_routes(router, container)
    return router


__all__ = [
    "AccountResetPayload",
    "AutoBotConfigRequest",
    "AutoBotGoalRequest",
    "AutopilotRequest",
    "BrokerModeSwitchRequest",
    "BudgetAdvisorRequest",
    "DNSEStopOrderRequest",
    "DNSEVerifyOtpRequest",
    "DerivativeOrderPayload",
    "IngestRequest",
    "KillSwitchAction",
    "LoginPasswordRequest",
    "ManualOrderPayload",
    "ReplayControlRequest",
    "RiskSettingsUpdate",
    "SellCheckRequest",
    "TerminalContainer",
    "build_api_router",
]
