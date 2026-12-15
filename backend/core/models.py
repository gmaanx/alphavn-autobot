from datetime import date, datetime
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, Field


class Exchange(str, Enum):
    HOSE = "HOSE"
    HNX = "HNX"
    UPCOM = "UPCOM"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    LO = "LO"
    MP = "MP"
    ATO = "ATO"
    ATC = "ATC"


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"


class ExecutionMode(str, Enum):
    SEMI_AUTO = "SEMI_AUTO"
    FULL_AUTO = "FULL_AUTO"


class MarketSession(str, Enum):
    PRE_OPEN = "PRE_OPEN"
    ATO = "ATO"
    MORNING_CONTINUOUS = "MORNING_CONTINUOUS"
    LUNCH_BREAK = "LUNCH_BREAK"
    AFTERNOON_CONTINUOUS = "AFTERNOON_CONTINUOUS"
    ATC = "ATC"
    POST_CLOSE = "POST_CLOSE"
    WEEKEND = "WEEKEND"


class SettlementStage(str, Enum):
    PENDING_T0 = "PENDING_T0"
    PENDING_T1 = "PENDING_T1"
    PENDING_T2 = "PENDING_T2"
    SELLABLE = "SELLABLE"


class OHLCVBar(BaseModel):
    symbol: str
    exchange: Exchange = Exchange.HOSE
    timeframe: str = "1D"
    ts: datetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(ge=0)
    value: float = Field(default=0.0, ge=0)
    source: str = "vnstock"


class PriceLimits(BaseModel):
    exchange: Exchange
    reference_price: float = Field(gt=0)
    ceiling_price: float = Field(gt=0)
    floor_price: float = Field(gt=0)
    band_pct: float = Field(gt=0)
    tick_size: int = Field(gt=0)


class FrictionConfig(BaseModel):
    buy_fee_pct: float = Field(default=0.0003, ge=0)
    sell_fee_pct: float = Field(default=0.0003, ge=0)
    sell_tax_pct: float = Field(default=0.0010, ge=0)
    slippage_bps: float = Field(default=5.0, ge=0)

    @property
    def round_trip_cost_pct(self) -> float:
        return self.buy_fee_pct + self.sell_fee_pct + self.sell_tax_pct

    @classmethod
    def from_round_trip(
        cls,
        round_trip_cost_pct: float = 0.0016,
        sell_tax_pct: float = 0.0010,
        slippage_bps: float = 5.0,
    ) -> "FrictionConfig":
        exchange_fee_total = max(0.0, round_trip_cost_pct - sell_tax_pct)
        half_fee = exchange_fee_total / 2.0
        return cls(
            buy_fee_pct=half_fee,
            sell_fee_pct=half_fee,
            sell_tax_pct=sell_tax_pct,
            slippage_bps=slippage_bps,
        )


class ExecutionCostBreakdown(BaseModel):
    side: OrderSide
    quantity: int = Field(gt=0)
    raw_price_vnd: float = Field(gt=0)
    effective_price_vnd: float = Field(gt=0)
    gross_notional_vnd: float = Field(gt=0)
    fee_vnd: float = Field(ge=0)
    tax_vnd: float = Field(ge=0)
    slippage_vnd: float = Field(ge=0)
    net_cash_flow_vnd: float


class RuleCheckResult(BaseModel):
    allowed: bool
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class SettlementLot(BaseModel):
    lot_id: str
    symbol: str
    exchange: Exchange = Exchange.HOSE
    buy_order_id: str
    quantity_initial: int = Field(gt=0)
    quantity_remaining: int = Field(ge=0)
    buy_price_vnd: float = Field(gt=0)
    trade_date: date
    buy_timestamp: datetime
    stop_loss_vnd: float | None = None
    trailing_tp_vnd: float | None = None


class TickerHoldingBreakdown(BaseModel):
    symbol: str
    exchange: Exchange = Exchange.HOSE
    pending_t0: int = 0
    pending_t1: int = 0
    pending_t2: int = 0
    sellable_qty: int = 0
    total_qty: int = 0
    avg_cost_vnd: float = 0.0
    market_price_vnd: float = 0.0
    market_value_vnd: float = 0.0
    unrealized_pnl_vnd: float = 0.0
    unrealized_pnl_pct: float = 0.0
    active_stop_loss_vnd: float | None = None
    active_take_profit_vnd: float | None = None


class OrderRequest(BaseModel):
    symbol: str
    exchange: Exchange = Exchange.HOSE
    side: OrderSide
    order_type: OrderType = OrderType.LO
    quantity: int = Field(gt=0)
    price_vnd: float = Field(gt=0)
    reference_price_vnd: float | None = None
    stop_loss_vnd: float | None = None
    take_profit_vnd: float | None = None
    conviction_score: float | None = None
    ai_decision: str | None = None
    allow_auction_override: bool = False
    bypass_session_filter: bool = False
    allow_odd_lot: bool = False
    timestamp: datetime | None = None
    reason: str = "MANUAL"


class OrderRecord(BaseModel):
    order_id: str
    client_order_id: str
    symbol: str
    exchange: Exchange
    side: OrderSide
    order_type: OrderType
    quantity: int
    requested_price_vnd: float
    fill_price_vnd: float | None = None
    fee_vnd: float = 0.0
    tax_vnd: float = 0.0
    slippage_vnd: float = 0.0
    status: OrderStatus
    mode: str = "PAPER"
    conviction_score: float | None = None
    stop_loss_vnd: float | None = None
    take_profit_vnd: float | None = None
    ai_decision: str | None = None
    reason: str = ""
    created_at: datetime
    updated_at: datetime


class TradeProposal(BaseModel):
    proposal_id: str
    symbol: str
    exchange: Exchange
    side: OrderSide
    quantity: int
    entry_price_vnd: float
    stop_loss_vnd: float
    take_profit_vnd: float
    risk_reward: float
    conviction_score: float
    status: Literal[
        "PENDING",
        "APPROVED",
        "REJECTED",
        "EXECUTED",
        "VETOED_DOWNGRADED",
    ] = "PENDING"
    ai_verdict: dict[str, Any] | None = None
    signal_payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    decided_at: datetime | None = None


class PortfolioSummary(BaseModel):
    as_of: datetime
    nav_vnd: float
    cash_vnd: float
    market_value_vnd: float
    unrealized_pnl_vnd: float
    unrealized_pnl_pct: float
    daily_drawdown_pct: float
    high_water_nav_vnd: float
    total_exposure_pct: float
    execution_mode: ExecutionMode
    kill_switch_active: bool
    kill_switch_reason: str = ""
    holdings: list[TickerHoldingBreakdown] = Field(default_factory=list)
