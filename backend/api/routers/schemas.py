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
