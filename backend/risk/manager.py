from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from backend.core.models import (
    Exchange,
    ExecutionMode,
    FrictionConfig,
    OrderRequest,
    OrderSide,
    OrderType,
)
from backend.core.vn_rules import (
    BOARD_LOT_SIZE,
    ICT_TZ,
    SettlementBook,
    is_covered_warrant_symbol,
    round_lot_quantity,
    to_ict,
    validate_order_against_vn_rules,
)
from backend.quant.capital_tiers import resolve_capital_tier
from backend.quant.signals import AlphaSignal


class RiskConfig(BaseModel):
    risk_per_trade_pct: float = Field(default=0.015, gt=0.0, le=0.10)
    max_single_position_weight_pct: float = Field(default=0.20, gt=0.0, le=1.0)
    max_total_exposure_pct: float = Field(default=0.85, gt=0.0, le=1.0)
    daily_drawdown_kill_pct: float = Field(default=0.03, gt=0.0, le=0.25)
    auto_scale_risk_by_tier: bool = False
    min_conviction_score: float = Field(default=65.0, ge=0.0, le=100.0)
    execution_mode: ExecutionMode = ExecutionMode.SEMI_AUTO
    ai_veto_blocks_auto_execution: bool = True
    allow_ato_atc_automation: bool = False
    allow_odd_lot: bool = False


class PositionSizingDecision(BaseModel):
    approved_quantity: int = Field(ge=0)
    risk_budget_vnd: float = Field(ge=0.0)
    per_share_risk_vnd: float = Field(ge=0.0)
    estimated_notional_vnd: float = Field(ge=0.0)
    post_trade_symbol_weight_pct: float = Field(ge=0.0)
    post_trade_total_exposure_pct: float = Field(ge=0.0)
    limiting_factor: str


class RiskGateEvaluation(BaseModel):
    allowed: bool
    disposition: Literal[
        "AUTO_EXECUTE",
        "QUEUE_PROPOSAL",
        "QUEUE_DOWNGRADED_PROPOSAL",
        "BLOCKED_BY_KILL_SWITCH",
        "BLOCKED_BY_AI_VETO",
        "BLOCKED_BY_VN_RULES",
        "BLOCKED_BY_EXPOSURE_OR_CASH",
        "BLOCKED_BY_LOW_CONVICTION",
    ]
    reason: str
    sizing: PositionSizingDecision | None = None
    order_request: OrderRequest | None = None


class HardRiskManager:
    def __init__(
        self,
        config: RiskConfig | None = None,
        friction: FrictionConfig | None = None,
    ) -> None:
        self.config = config or RiskConfig()
        self.friction = friction or FrictionConfig()
        self._kill_switch_active: bool = False
        self._kill_switch_reason: str = ""
        self._current_day: date | None = None
        self._day_high_nav_vnd: float = 0.0
        self._latest_drawdown_pct: float = 0.0

    @property
    def kill_switch_active(self) -> bool:
        return self._kill_switch_active

    @property
    def kill_switch_reason(self) -> str:
        return self._kill_switch_reason

    @property
    def daily_drawdown_pct(self) -> float:
        return self._latest_drawdown_pct

    @property
    def day_high_nav_vnd(self) -> float:
        return self._day_high_nav_vnd

    def set_execution_mode(self, mode: ExecutionMode) -> None:
        self.config.execution_mode = mode

    def set_ai_veto_block(self, enabled: bool) -> None:
        self.config.ai_veto_blocks_auto_execution = enabled

    def trigger_kill_switch(self, reason: str = "Manual Emergency Kill Switch activated") -> None:
        self._kill_switch_active = True
        self._kill_switch_reason = reason

    def reset_kill_switch(self, current_nav_vnd: float | None = None) -> None:
        self._kill_switch_active = False
        self._kill_switch_reason = ""
        if current_nav_vnd is not None and current_nav_vnd > 0:
            self._day_high_nav_vnd = current_nav_vnd
            self._latest_drawdown_pct = 0.0

    def resolve_effective_caps(self, nav_vnd: float) -> tuple[float, float, float]:
        if not self.config.auto_scale_risk_by_tier or nav_vnd <= 0.0:
            return (
                self.config.max_single_position_weight_pct,
                self.config.max_total_exposure_pct,
                self.config.daily_drawdown_kill_pct,
            )
        tier = resolve_capital_tier(nav_vnd)
        total_by_tier = {
            "MICRO_STARTER": 1.0,
            "RETAIL_STANDARD": 0.98,
            "GROWTH_ACTIVE": 0.92,
            "CORE_PORTFOLIO": 0.88,
            "HIGH_NAV": 0.85,
        }
        dd_by_tier = {
            "MICRO_STARTER": 0.07,
            "RETAIL_STANDARD": 0.06,
            "GROWTH_ACTIVE": 0.05,
            "CORE_PORTFOLIO": 0.04,
            "HIGH_NAV": 0.03,
        }
        return (
            float(tier.max_single_position_weight_pct),
            float(total_by_tier.get(tier.tier_code, 0.85)),
            float(dd_by_tier.get(tier.tier_code, 0.03)),
        )

    def update_intraday_nav(self, nav_vnd: float, as_of: datetime | None = None) -> tuple[float, bool]:
        ict_now = to_ict(as_of or datetime.now(tz=ICT_TZ))
        trading_day = ict_now.date()
        if self._current_day != trading_day:
            self._current_day = trading_day
            self._day_high_nav_vnd = nav_vnd
        elif nav_vnd > self._day_high_nav_vnd:
            self._day_high_nav_vnd = nav_vnd

        if self._day_high_nav_vnd <= 0:
            self._latest_drawdown_pct = 0.0
            return 0.0, False

        _, _, effective_dd_kill = self.resolve_effective_caps(max(nav_vnd, self._day_high_nav_vnd))
        dd_pct = max(0.0, (self._day_high_nav_vnd - nav_vnd) / self._day_high_nav_vnd)
        self._latest_drawdown_pct = dd_pct
        newly_tripped = False
        if dd_pct >= effective_dd_kill and not self._kill_switch_active:
            self._kill_switch_active = True
            self._kill_switch_reason = (
                f"Intraday equity drawdown {dd_pct * 100:.2f}% breached limit "
                f"{effective_dd_kill * 100:.2f}%"
            )
            newly_tripped = True
        return dd_pct, newly_tripped

    def size_position(
        self,
        nav_vnd: float,
        cash_vnd: float,
        current_total_market_value_vnd: float,
        current_symbol_market_value_vnd: float,
        entry_price_vnd: float,
        stop_loss_vnd: float,
    ) -> PositionSizingDecision:
        if nav_vnd <= 0 or cash_vnd <= 0 or entry_price_vnd <= 0:
            return PositionSizingDecision(
                approved_quantity=0,
                risk_budget_vnd=0.0,
                per_share_risk_vnd=0.0,
                estimated_notional_vnd=0.0,
                post_trade_symbol_weight_pct=0.0,
                post_trade_total_exposure_pct=0.0,
                limiting_factor="ZERO_CAPITAL",
            )

        risk_budget = nav_vnd * self.config.risk_per_trade_pct
        stop_distance = max(entry_price_vnd - stop_loss_vnd, entry_price_vnd * 0.015)
        friction_buffer = entry_price_vnd * (self.friction.round_trip_cost_pct + 2.0 * self.friction.slippage_bps / 10_000.0)
        per_share_risk = stop_distance + friction_buffer

        qty_by_risk = int(risk_budget // per_share_risk)

        eff_single_cap, eff_total_cap, _ = self.resolve_effective_caps(nav_vnd)
        max_symbol_notional = max(0.0, nav_vnd * eff_single_cap - current_symbol_market_value_vnd)
        qty_by_symbol_cap = int(max_symbol_notional // entry_price_vnd)

        max_portfolio_notional = max(0.0, nav_vnd * eff_total_cap - current_total_market_value_vnd)
        qty_by_portfolio_cap = int(max_portfolio_notional // entry_price_vnd)

        unit_cash_cost = entry_price_vnd * (1.0 + self.friction.buy_fee_pct + self.friction.slippage_bps / 10_000.0)
        qty_by_cash = int(cash_vnd // unit_cash_cost)

        candidates = {
            "VOLATILITY_FRACTIONAL_RISK": qty_by_risk,
            "SINGLE_POSITION_WEIGHT_CAP": qty_by_symbol_cap,
            "TOTAL_EXPOSURE_CAP": qty_by_portfolio_cap,
            "AVAILABLE_CASH": qty_by_cash,
        }
        limiting_factor = min(candidates, key=lambda k: candidates[k])
        raw_min_qty = max(0, candidates[limiting_factor])
        if self.config.allow_odd_lot and 1 <= raw_min_qty < BOARD_LOT_SIZE:
            rounded_qty = int(raw_min_qty)
        else:
            rounded_qty = round_lot_quantity(raw_min_qty, lot_size=BOARD_LOT_SIZE)
        if rounded_qty == 0 and raw_min_qty > 0:
            limiting_factor = f"{limiting_factor}_BELOW_100_LOT"

        notional = rounded_qty * entry_price_vnd
        post_sym_wt = (current_symbol_market_value_vnd + notional) / nav_vnd
        post_tot_wt = (current_total_market_value_vnd + notional) / nav_vnd

        return PositionSizingDecision(
            approved_quantity=rounded_qty,
            risk_budget_vnd=round(risk_budget, 2),
            per_share_risk_vnd=round(per_share_risk, 2),
            estimated_notional_vnd=round(notional, 2),
            post_trade_symbol_weight_pct=round(post_sym_wt, 4),
            post_trade_total_exposure_pct=round(post_tot_wt, 4),
            limiting_factor=limiting_factor,
        )

    def evaluate_signal_entry(
        self,
        signal: AlphaSignal,
        nav_vnd: float,
        cash_vnd: float,
        current_total_market_value_vnd: float,
        current_symbol_market_value_vnd: float,
        settlement_book: SettlementBook,
        ai_decision: str | None = None,
        bypass_session_filter: bool = False,
        as_of: datetime | None = None,
    ) -> RiskGateEvaluation:
        eval_ts = to_ict(as_of or signal.as_of)
        self.update_intraday_nav(nav_vnd, as_of=eval_ts)

        if self._kill_switch_active:
            return RiskGateEvaluation(
                allowed=False,
                disposition="BLOCKED_BY_KILL_SWITCH",
                reason=self._kill_switch_reason or "Daily Drawdown Kill Switch is active",
            )

        if signal.conviction_score < self.config.min_conviction_score or signal.action != "BUY":
            return RiskGateEvaluation(
                allowed=False,
                disposition="BLOCKED_BY_LOW_CONVICTION",
                reason=(
                    f"Signal conviction {signal.conviction_score:.1f} below threshold "
                    f"{self.config.min_conviction_score:.1f} or action={signal.action}"
                ),
            )

        sizing = self.size_position(
            nav_vnd=nav_vnd,
            cash_vnd=cash_vnd,
            current_total_market_value_vnd=current_total_market_value_vnd,
            current_symbol_market_value_vnd=current_symbol_market_value_vnd,
            entry_price_vnd=signal.entry_price_vnd,
            stop_loss_vnd=signal.stop_loss_vnd,
        )
        min_required_qty = 1 if self.config.allow_odd_lot else BOARD_LOT_SIZE
        if sizing.approved_quantity < min_required_qty:
            return RiskGateEvaluation(
                allowed=False,
                disposition="BLOCKED_BY_EXPOSURE_OR_CASH",
                reason=f"Position sizing constrained to 0 shares ({sizing.limiting_factor})",
                sizing=sizing,
            )

        order_req = OrderRequest(
            symbol=signal.symbol,
            exchange=signal.exchange,
            side=OrderSide.BUY,
            order_type=OrderType.LO,
            quantity=sizing.approved_quantity,
            price_vnd=signal.entry_price_vnd,
            reference_price_vnd=signal.entry_price_vnd,
            stop_loss_vnd=signal.stop_loss_vnd,
            take_profit_vnd=signal.take_profit_vnd,
            conviction_score=signal.conviction_score,
            ai_decision=ai_decision,
            allow_auction_override=self.config.allow_ato_atc_automation,
            bypass_session_filter=bypass_session_filter,
            allow_odd_lot=self.config.allow_odd_lot or sizing.approved_quantity < BOARD_LOT_SIZE,
            timestamp=eval_ts,
            reason="QUANT_SIGNAL",
        )

        vn_check = validate_order_against_vn_rules(order_req, settlement_book=settlement_book, as_of=eval_ts)
        if not vn_check.allowed:
            return RiskGateEvaluation(
                allowed=False,
                disposition="BLOCKED_BY_VN_RULES",
                reason=vn_check.message,
                sizing=sizing,
            )

        normalized_ai = (ai_decision or "").upper()
        if normalized_ai == "VETO":
            if self.config.execution_mode == ExecutionMode.SEMI_AUTO:
                return RiskGateEvaluation(
                    allowed=True,
                    disposition="QUEUE_DOWNGRADED_PROPOSAL",
                    reason="AI Risk Committee issued VETO; proposal downgraded with warning badge",
                    sizing=sizing,
                    order_request=order_req,
                )
            if self.config.ai_veto_blocks_auto_execution:
                return RiskGateEvaluation(
                    allowed=False,
                    disposition="BLOCKED_BY_AI_VETO",
                    reason="Full-Auto entry blocked by AI Risk Committee VETO",
                    sizing=sizing,
                    order_request=order_req,
                )

        if self.config.execution_mode == ExecutionMode.SEMI_AUTO:
            return RiskGateEvaluation(
                allowed=True,
                disposition="QUEUE_PROPOSAL",
                reason="Risk checks passed; awaiting Semi-Auto operator approval",
                sizing=sizing,
                order_request=order_req,
            )

        return RiskGateEvaluation(
            allowed=True,
            disposition="AUTO_EXECUTE",
            reason="Risk checks passed; approved for Full-Auto execution",
            sizing=sizing,
            order_request=order_req,
        )

    def validate_direct_order(
        self,
        order: OrderRequest,
        nav_vnd: float,
        cash_vnd: float,
        current_total_market_value_vnd: float,
        current_symbol_market_value_vnd: float,
        settlement_book: SettlementBook,
        as_of: datetime | None = None,
    ) -> RiskGateEvaluation:
        eval_ts = to_ict(as_of or order.timestamp or datetime.now(tz=ICT_TZ))
        self.update_intraday_nav(nav_vnd, as_of=eval_ts)

        if order.side == OrderSide.BUY and self._kill_switch_active:
            return RiskGateEvaluation(
                allowed=False,
                disposition="BLOCKED_BY_KILL_SWITCH",
                reason=self._kill_switch_reason or "Kill Switch active: BUY orders halted",
            )

        vn_check = validate_order_against_vn_rules(order, settlement_book=settlement_book, as_of=eval_ts)
        if not vn_check.allowed:
            return RiskGateEvaluation(
                allowed=False,
                disposition="BLOCKED_BY_VN_RULES",
                reason=vn_check.message,
            )

        if order.side == OrderSide.BUY:
            notional = order.quantity * order.price_vnd
            required_cash = notional * (1.0 + self.friction.buy_fee_pct + self.friction.slippage_bps / 10_000.0)
            if required_cash > cash_vnd:
                return RiskGateEvaluation(
                    allowed=False,
                    disposition="BLOCKED_BY_EXPOSURE_OR_CASH",
                    reason=f"Insufficient cash: requires {required_cash:,.0f} VND, available {cash_vnd:,.0f} VND",
                )
            if nav_vnd > 0:
                effective_single_cap, effective_total_cap, _ = self.resolve_effective_caps(nav_vnd)
                if (current_symbol_market_value_vnd + notional) / nav_vnd > effective_single_cap + 1e-6:
                    return RiskGateEvaluation(
                        allowed=False,
                        disposition="BLOCKED_BY_EXPOSURE_OR_CASH",
                        reason=f"Order exceeds max single position cap ({effective_single_cap * 100:.1f}%)",
                    )
                if (current_total_market_value_vnd + notional) / nav_vnd > effective_total_cap + 1e-6:
                    return RiskGateEvaluation(
                        allowed=False,
                        disposition="BLOCKED_BY_EXPOSURE_OR_CASH",
                        reason=f"Order exceeds max portfolio exposure cap ({effective_total_cap * 100:.1f}%)",
                    )

        return RiskGateEvaluation(
            allowed=True,
            disposition="AUTO_EXECUTE",
            reason="Direct order passed Hard Risk Manager and Vietnam exchange rules",
            order_request=order,
        )
