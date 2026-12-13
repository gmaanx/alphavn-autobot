from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
import math
from typing import Literal

from backend.core.models import (
    Exchange,
    ExecutionCostBreakdown,
    FrictionConfig,
    MarketSession,
    OrderRequest,
    OrderSide,
    PriceLimits,
    RuleCheckResult,
    SettlementLot,
    SettlementStage,
    TickerHoldingBreakdown,
)

BOARD_LOT_SIZE: int = 100

ICT_TZ = timezone(timedelta(hours=7), name="Asia/Ho_Chi_Minh")

EXCHANGE_PRICE_BANDS: dict[Exchange, Decimal] = {
    Exchange.HOSE: Decimal("0.07"),
    Exchange.HNX: Decimal("0.10"),
    Exchange.UPCOM: Decimal("0.15"),
}


def to_ict(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=ICT_TZ)
    return ts.astimezone(ICT_TZ)


def is_covered_warrant_symbol(symbol: str) -> bool:
    s = symbol.upper().strip()
    return len(s) == 8 and s.startswith("C") and s[4:].isdigit()


def get_tick_size(price_vnd: float, exchange: Exchange, is_cw: bool = False) -> int:
    if is_cw:
        return 10
    if exchange == Exchange.HOSE:
        if price_vnd < 10_000.0:
            return 10
        if price_vnd < 50_000.0:
            return 50
        return 100
    return 100


def compute_dynamic_roundtrip_friction(
    price_vnd: float,
    exchange: Exchange = Exchange.HOSE,
    is_cw: bool = False,
    order_value_vnd: float = 0.0,
    adtv20_vnd: float = 30_000_000_000.0,
) -> float:
    safe_px = max(10.0, float(price_vnd))
    tick_sz = float(get_tick_size(safe_px, exchange, is_cw=is_cw))
    impact = 0.15 * math.sqrt(max(0.0, float(order_value_vnd)) / max(float(adtv20_vnd), 1.0))
    return 0.0016 + 2.0 * (tick_sz / safe_px) + impact


def calculate_upcom_reference_price(
    prev_value_vnd: float,
    prev_volume: float,
    prev_high_vnd: float,
    prev_low_vnd: float,
    prev_close_vnd: float,
) -> float:
    if prev_value_vnd > 0.0 and prev_volume > 0.0:
        raw_vwap = float(prev_value_vnd) / float(prev_volume)
        if 0.0 < raw_vwap < 500.0 and prev_close_vnd >= 500.0:
            raw_vwap *= 1000.0
    else:
        raw_vwap = (float(prev_high_vnd) + float(prev_low_vnd) + float(prev_close_vnd)) / 3.0
    return round_price_to_tick(max(100.0, raw_vwap), Exchange.UPCOM, direction="nearest")


def calculate_cw_price_limits(
    cw_ref_price_vnd: float,
    underlying_ref_price_vnd: float,
    conversion_ratio: float,
    underlying_exchange: Exchange = Exchange.HOSE,
) -> PriceLimits:
    safe_cw_ref = max(10.0, float(cw_ref_price_vnd))
    safe_u_ref = max(100.0, float(underlying_ref_price_vnd))
    safe_k = max(0.01, float(conversion_ratio))
    u_limits = calculate_price_limits(safe_u_ref, underlying_exchange)
    raw_ceil = safe_cw_ref + (u_limits.ceiling_price - safe_u_ref) / safe_k
    raw_floor = safe_cw_ref - (safe_u_ref - u_limits.floor_price) / safe_k
    ceil_px = float(int(Decimal(str(max(10.0, raw_ceil))) // Decimal("10")) * 10)
    floor_units = Decimal(str(max(10.0, raw_floor))) / Decimal("10")
    flr_px = max(10.0, float(floor_units.to_integral_value(rounding=ROUND_CEILING) * Decimal("10")))
    if ceil_px < flr_px:
        ceil_px = flr_px
    band_eff = (ceil_px - safe_cw_ref) / safe_cw_ref if safe_cw_ref > 0 else 0.5
    return PriceLimits(
        exchange=Exchange.HOSE,
        reference_price=safe_cw_ref,
        ceiling_price=ceil_px,
        floor_price=flr_px,
        band_pct=round(max(0.01, band_eff), 4),
        tick_size=10,
    )


def is_continuous_matching_for_odd_lot_sell(ts: datetime, exchange: Exchange) -> bool:
    ict = to_ict(ts)
    if ict.weekday() >= 5:
        return False
    cur_t = ict.time()
    if exchange == Exchange.UPCOM:
        return (time(9, 0, 0) <= cur_t <= time(11, 29, 30)) or (time(13, 0, 0) <= cur_t <= time(14, 59, 30))
    return (time(9, 15, 0) <= cur_t <= time(11, 29, 30)) or (time(13, 0, 0) <= cur_t <= time(14, 29, 30))


def round_price_to_tick(
    price_vnd: float,
    exchange: Exchange,
    direction: Literal["nearest", "down", "up"] = "nearest",
    is_cw: bool = False,
) -> float:
    if price_vnd <= 0:
        raise ValueError("price_vnd must be positive")
    tick = Decimal(str(get_tick_size(price_vnd, exchange, is_cw=is_cw)))
    dec_price = Decimal(str(price_vnd))
    quotient = dec_price / tick
    if direction == "down":
        units = quotient.to_integral_value(rounding=ROUND_FLOOR)
    elif direction == "up":
        units = quotient.to_integral_value(rounding=ROUND_CEILING)
    else:
        units = quotient.to_integral_value(rounding=ROUND_HALF_UP)
    rounded = float(units * tick)
    rechecked_tick = Decimal(str(get_tick_size(rounded, exchange, is_cw=is_cw)))
    if rechecked_tick != tick:
        quotient_rechecked = dec_price / rechecked_tick
        if direction == "down":
            units = quotient_rechecked.to_integral_value(rounding=ROUND_FLOOR)
        elif direction == "up":
            units = quotient_rechecked.to_integral_value(rounding=ROUND_CEILING)
        else:
            units = quotient_rechecked.to_integral_value(rounding=ROUND_HALF_UP)
        rounded = float(units * rechecked_tick)
    return max(float(rechecked_tick), rounded)


def calculate_price_limits(reference_price_vnd: float, exchange: Exchange) -> PriceLimits:
    if reference_price_vnd <= 0:
        raise ValueError("reference_price_vnd must be positive")
    band = EXCHANGE_PRICE_BANDS[exchange]
    ref_dec = Decimal(str(reference_price_vnd))
    raw_ceiling = float(ref_dec * (Decimal("1") + band))
    raw_floor = float(ref_dec * (Decimal("1") - band))
    ceiling_price = round_price_to_tick(raw_ceiling, exchange, direction="down")
    floor_price = round_price_to_tick(raw_floor, exchange, direction="up")
    return PriceLimits(
        exchange=exchange,
        reference_price=float(ref_dec),
        ceiling_price=ceiling_price,
        floor_price=floor_price,
        band_pct=float(band),
        tick_size=get_tick_size(reference_price_vnd, exchange),
    )


def validate_price_within_bands(
    order_price_vnd: float,
    reference_price_vnd: float,
    exchange: Exchange,
) -> RuleCheckResult:
    limits = calculate_price_limits(reference_price_vnd, exchange)
    if order_price_vnd < limits.floor_price - 1e-6 or order_price_vnd > limits.ceiling_price + 1e-6:
        return RuleCheckResult(
            allowed=False,
            code="PRICE_OUTSIDE_DAILY_BAND",
            message=(
                f"Order price {order_price_vnd:,.0f} VND violates {exchange.value} band "
                f"[{limits.floor_price:,.0f}, {limits.ceiling_price:,.0f}]"
            ),
            details=limits.model_dump(),
        )
    nearest_tick_price = round_price_to_tick(order_price_vnd, exchange, direction="nearest")
    if abs(nearest_tick_price - order_price_vnd) > 1e-6:
        return RuleCheckResult(
            allowed=False,
            code="INVALID_TICK_INCREMENT",
            message=(
                f"Order price {order_price_vnd:,.2f} VND is not aligned to valid tick "
                f"{get_tick_size(order_price_vnd, exchange)} VND"
            ),
            details={"nearest_valid_price": nearest_tick_price},
        )
    return RuleCheckResult(
        allowed=True,
        code="PRICE_VALID",
        message="Order price within exchange limits and tick rules",
        details=limits.model_dump(),
    )


def round_lot_quantity(raw_quantity: float | int, lot_size: int = BOARD_LOT_SIZE) -> int:
    if lot_size <= 0:
        raise ValueError("lot_size must be positive")
    if raw_quantity < lot_size:
        return 0
    return (int(raw_quantity) // lot_size) * lot_size


def validate_lot_quantity(
    quantity: int,
    lot_size: int = BOARD_LOT_SIZE,
    allow_odd_lot: bool = False,
) -> RuleCheckResult:
    if quantity <= 0:
        return RuleCheckResult(
            allowed=False,
            code="NON_POSITIVE_QTY",
            message="Order quantity must be positive",
            details={"quantity": quantity},
        )
    if allow_odd_lot and 1 <= quantity < lot_size:
        return RuleCheckResult(
            allowed=True,
            code="ODD_LOT_VALID",
            message=f"Odd-lot order quantity ({quantity} shares) valid for Entrade X odd-lot board",
            details={"quantity": quantity, "lot_type": "ODD_LOT"},
        )
    if quantity < lot_size:
        return RuleCheckResult(
            allowed=False,
            code="BELOW_BOARD_LOT",
            message=f"Order quantity {quantity} is below minimum board lot of {lot_size} shares",
            details={"quantity": quantity, "lot_size": lot_size},
        )
    if quantity % lot_size != 0:
        if allow_odd_lot:
            return RuleCheckResult(
                allowed=True,
                code="MIXED_LOT_VALID",
                message=f"Flexible micro-budget quantity ({quantity} shares) permitted",
                details={"quantity": quantity, "lot_type": "MIXED_LOT"},
            )
        return RuleCheckResult(
            allowed=False,
            code="ODD_LOT_REJECTED",
            message=f"Order quantity {quantity} must be an exact multiple of {lot_size} shares",
            details={"quantity": quantity, "rounded_quantity": round_lot_quantity(quantity, lot_size)},
        )
    return RuleCheckResult(
        allowed=True,
        code="LOT_VALID",
        message="Standard board lot quantity valid",
        details={"quantity": quantity, "lot_size": lot_size},
    )


def detect_hose_session(ts: datetime) -> MarketSession:
    ict = to_ict(ts)
    if ict.weekday() >= 5:
        return MarketSession.WEEKEND
    current_time = ict.time()
    if current_time < time(9, 0):
        return MarketSession.PRE_OPEN
    if time(9, 0) <= current_time < time(9, 15):
        return MarketSession.ATO
    if time(9, 15) <= current_time < time(11, 30):
        return MarketSession.MORNING_CONTINUOUS
    if time(11, 30) <= current_time < time(13, 0):
        return MarketSession.LUNCH_BREAK
    if time(13, 0) <= current_time < time(14, 30):
        return MarketSession.AFTERNOON_CONTINUOUS
    if time(14, 30) <= current_time < time(14, 45):
        return MarketSession.ATC
    return MarketSession.POST_CLOSE


def validate_session_for_entry(
    ts: datetime,
    allow_auction_override: bool = False,
    bypass_session_filter: bool = False,
) -> RuleCheckResult:
    session = detect_hose_session(ts)
    if bypass_session_filter:
        return RuleCheckResult(
            allowed=True,
            code="SESSION_BYPASSED",
            message=f"Session filter explicitly bypassed during {session.value}",
            details={"session": session.value},
        )
    if session in (MarketSession.MORNING_CONTINUOUS, MarketSession.AFTERNOON_CONTINUOUS):
        return RuleCheckResult(
            allowed=True,
            code="SESSION_CONTINUOUS_ACTIVE",
            message=f"Automated execution permitted in {session.value}",
            details={"session": session.value},
        )
    if session in (MarketSession.ATO, MarketSession.ATC):
        if allow_auction_override:
            return RuleCheckResult(
                allowed=True,
                code="SESSION_AUCTION_OVERRIDDEN",
                message=f"Auction session {session.value} permitted via explicit override",
                details={"session": session.value},
            )
        return RuleCheckResult(
            allowed=False,
            code="SESSION_AUCTION_BLOCKED",
            message=f"Automated entries blocked during {session.value} periodic call auction",
            details={"session": session.value},
        )
    return RuleCheckResult(
        allowed=False,
        code="SESSION_MARKET_CLOSED",
        message=f"Market is non-matching ({session.value}); automated order blocked",
        details={"session": session.value},
    )


def count_vn_business_days(
    start_date: date,
    end_date: date,
    holidays: set[date] | None = None,
) -> int:
    if end_date <= start_date:
        return 0
    holiday_set = holidays or set()
    business_days = 0
    cursor = start_date + timedelta(days=1)
    while cursor <= end_date:
        if cursor.weekday() < 5 and cursor not in holiday_set:
            business_days += 1
        cursor += timedelta(days=1)
    return business_days


def add_vn_business_days(
    start_date: date,
    num_days: int,
    holidays: set[date] | None = None,
) -> date:
    if num_days <= 0:
        return start_date
    holiday_set = holidays or set()
    added = 0
    cursor = start_date
    while added < num_days:
        cursor += timedelta(days=1)
        if cursor.weekday() < 5 and cursor not in holiday_set:
            added += 1
    return cursor


def format_t25_unlock_eta_vi(
    trade_date: date,
    as_of: datetime | None = None,
    holidays: set[date] | None = None,
) -> str:
    now_ict = to_ict(as_of or datetime.now(tz=ICT_TZ))
    stage = classify_lot_settlement(trade_date, now_ict, holidays=holidays)
    if stage == SettlementStage.SELLABLE:
        return "Đã về ví (Bán / Gài STOP được ngay)"
    unlock_date = add_vn_business_days(trade_date, 2, holidays=holidays)
    weekday_map = {
        0: "Thứ 2",
        1: "Thứ 3",
        2: "Thứ 4",
        3: "Thứ 5",
        4: "Thứ 6",
        5: "Thứ 7",
        6: "Chủ Nhật",
    }
    w_label = weekday_map.get(unlock_date.weekday(), "")
    return f"13:00 {w_label} ({unlock_date.strftime('%d/%m/%Y')})"


def classify_lot_settlement(
    trade_date: date,
    as_of: datetime,
    holidays: set[date] | None = None,
) -> SettlementStage:
    ict_now = to_ict(as_of)
    elapsed_bdays = count_vn_business_days(trade_date, ict_now.date(), holidays=holidays)
    if elapsed_bdays <= 0:
        return SettlementStage.PENDING_T0
    if elapsed_bdays == 1:
        return SettlementStage.PENDING_T1
    if elapsed_bdays == 2:
        if (ict_now.hour, ict_now.minute) >= (13, 0):
            return SettlementStage.SELLABLE
        return SettlementStage.PENDING_T2
    return SettlementStage.SELLABLE


def compute_execution_costs(
    side: OrderSide,
    raw_price_vnd: float,
    quantity: int,
    exchange: Exchange = Exchange.HOSE,
    friction: FrictionConfig | None = None,
    reference_price_vnd: float | None = None,
) -> ExecutionCostBreakdown:
    if raw_price_vnd <= 0:
        raise ValueError("raw_price_vnd must be positive")
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    cfg = friction or FrictionConfig()
    slippage_factor = cfg.slippage_bps / 10_000.0
    if side == OrderSide.BUY:
        slipped = raw_price_vnd * (1.0 + slippage_factor)
        effective_price = round_price_to_tick(slipped, exchange, direction="up")
    else:
        slipped = raw_price_vnd * max(0.01, 1.0 - slippage_factor)
        effective_price = round_price_to_tick(slipped, exchange, direction="down")

    if reference_price_vnd is not None and reference_price_vnd > 0:
        limits = calculate_price_limits(reference_price_vnd, exchange)
        effective_price = min(limits.ceiling_price, max(limits.floor_price, effective_price))

    gross_notional = effective_price * quantity
    slippage_vnd = abs(effective_price - raw_price_vnd) * quantity

    if side == OrderSide.BUY:
        fee_vnd = gross_notional * cfg.buy_fee_pct
        tax_vnd = 0.0
        net_cash_flow = -(gross_notional + fee_vnd)
    else:
        fee_vnd = gross_notional * cfg.sell_fee_pct
        tax_vnd = gross_notional * cfg.sell_tax_pct
        net_cash_flow = gross_notional - fee_vnd - tax_vnd

    return ExecutionCostBreakdown(
        side=side,
        quantity=quantity,
        raw_price_vnd=raw_price_vnd,
        effective_price_vnd=effective_price,
        gross_notional_vnd=gross_notional,
        fee_vnd=fee_vnd,
        tax_vnd=tax_vnd,
        slippage_vnd=slippage_vnd,
        net_cash_flow_vnd=net_cash_flow,
    )


class SettlementBook:
    def __init__(
        self,
        lots: list[SettlementLot] | None = None,
        holidays: set[date] | None = None,
    ) -> None:
        self._lots_by_symbol: dict[str, list[SettlementLot]] = {}
        self._holidays: set[date] = holidays or set()
        if lots:
            for lot in lots:
                if lot.quantity_remaining > 0:
                    self.add_buy_lot(lot)

    def add_buy_lot(self, lot: SettlementLot) -> None:
        symbol = lot.symbol.upper()
        bucket = self._lots_by_symbol.setdefault(symbol, [])
        bucket.append(lot.model_copy(deep=True))
        bucket.sort(key=lambda item: (item.trade_date, item.buy_timestamp, item.lot_id))

    def all_open_lots(self, symbol: str | None = None) -> list[SettlementLot]:
        if symbol is not None:
            return [
                lot.model_copy(deep=True)
                for lot in self._lots_by_symbol.get(symbol.upper(), [])
                if lot.quantity_remaining > 0
            ]
        result: list[SettlementLot] = []
        for sym in sorted(self._lots_by_symbol.keys()):
            for lot in self._lots_by_symbol[sym]:
                if lot.quantity_remaining > 0:
                    result.append(lot.model_copy(deep=True))
        return result

    def symbols(self) -> list[str]:
        return [
            sym
            for sym, lots in sorted(self._lots_by_symbol.items())
            if any(lot.quantity_remaining > 0 for lot in lots)
        ]

    def get_holding_breakdown(
        self,
        symbol: str,
        as_of: datetime,
        market_price_vnd: float = 0.0,
        exchange: Exchange | None = None,
    ) -> TickerHoldingBreakdown:
        sym = symbol.upper()
        lots = [lot for lot in self._lots_by_symbol.get(sym, []) if lot.quantity_remaining > 0]
        if not lots:
            return TickerHoldingBreakdown(
                symbol=sym,
                exchange=exchange or Exchange.HOSE,
                market_price_vnd=market_price_vnd,
            )

        pending_t0 = 0
        pending_t1 = 0
        pending_t2 = 0
        sellable_qty = 0
        total_cost = 0.0
        stop_candidates: list[float] = []
        tp_candidates: list[float] = []
        resolved_exchange = exchange or lots[0].exchange

        for lot in lots:
            stage = classify_lot_settlement(lot.trade_date, as_of, holidays=self._holidays)
            qty = lot.quantity_remaining
            total_cost += qty * lot.buy_price_vnd
            if stage == SettlementStage.PENDING_T0:
                pending_t0 += qty
            elif stage == SettlementStage.PENDING_T1:
                pending_t1 += qty
            elif stage == SettlementStage.PENDING_T2:
                pending_t2 += qty
            else:
                sellable_qty += qty
            if lot.stop_loss_vnd is not None and lot.stop_loss_vnd > 0:
                stop_candidates.append(lot.stop_loss_vnd)
            if lot.trailing_tp_vnd is not None and lot.trailing_tp_vnd > 0:
                tp_candidates.append(lot.trailing_tp_vnd)

        total_qty = pending_t0 + pending_t1 + pending_t2 + sellable_qty
        avg_cost = total_cost / total_qty if total_qty > 0 else 0.0
        eff_mkt_price = market_price_vnd if market_price_vnd > 0 else avg_cost
        market_value = total_qty * eff_mkt_price
        unrealized_pnl = market_value - total_cost
        unrealized_pct = (unrealized_pnl / total_cost) if total_cost > 0 else 0.0

        return TickerHoldingBreakdown(
            symbol=sym,
            exchange=resolved_exchange,
            pending_t0=pending_t0,
            pending_t1=pending_t1,
            pending_t2=pending_t2,
            sellable_qty=sellable_qty,
            total_qty=total_qty,
            avg_cost_vnd=avg_cost,
            market_price_vnd=eff_mkt_price,
            market_value_vnd=market_value,
            unrealized_pnl_vnd=unrealized_pnl,
            unrealized_pnl_pct=unrealized_pct,
            active_stop_loss_vnd=max(stop_candidates) if stop_candidates else None,
            active_take_profit_vnd=max(tp_candidates) if tp_candidates else None,
        )

    def validate_sell_quantity(
        self,
        symbol: str,
        requested_qty: int,
        as_of: datetime,
        lot_size: int = BOARD_LOT_SIZE,
        allow_odd_lot: bool = False,
    ) -> RuleCheckResult:
        lot_check = validate_lot_quantity(requested_qty, lot_size=lot_size, allow_odd_lot=allow_odd_lot)
        if not lot_check.allowed:
            return lot_check
        holding = self.get_holding_breakdown(symbol, as_of=as_of)
        if requested_qty > holding.sellable_qty:
            return RuleCheckResult(
                allowed=False,
                code="T25_UNSETTLED_SHARES",
                message=(
                    f"Cannot sell {requested_qty} {symbol.upper()}: only {holding.sellable_qty} settled shares "
                    f"(T0={holding.pending_t0}, T1={holding.pending_t1}, T2={holding.pending_t2})"
                ),
                details={
                    "requested_qty": requested_qty,
                    "sellable_qty": holding.sellable_qty,
                    "pending_t0": holding.pending_t0,
                    "pending_t1": holding.pending_t1,
                    "pending_t2": holding.pending_t2,
                },
            )
        return RuleCheckResult(
            allowed=True,
            code="SELL_SETTLEMENT_VALID",
            message=f"{requested_qty} {symbol.upper()} settled and available for sale",
            details={"sellable_qty": holding.sellable_qty},
        )

    def consume_sell_lots_fifo(
        self,
        symbol: str,
        sell_qty: int,
        as_of: datetime,
        lot_size: int = BOARD_LOT_SIZE,
        allow_odd_lot: bool = False,
    ) -> list[tuple[str, int, float]]:
        check = self.validate_sell_quantity(
            symbol,
            sell_qty,
            as_of=as_of,
            lot_size=lot_size,
            allow_odd_lot=allow_odd_lot,
        )
        if not check.allowed:
            raise ValueError(check.message)
        sym = symbol.upper()
        remaining_to_sell = sell_qty
        consumed: list[tuple[str, int, float]] = []
        for lot in self._lots_by_symbol.get(sym, []):
            if remaining_to_sell <= 0:
                break
            if lot.quantity_remaining <= 0:
                continue
            stage = classify_lot_settlement(lot.trade_date, as_of, holidays=self._holidays)
            if stage != SettlementStage.SELLABLE:
                continue
            take_qty = min(lot.quantity_remaining, remaining_to_sell)
            lot.quantity_remaining -= take_qty
            remaining_to_sell -= take_qty
            consumed.append((lot.lot_id, take_qty, lot.buy_price_vnd))
        if remaining_to_sell != 0:
            raise RuntimeError(f"Unexpected settlement depletion shortfall for {sym}")
        return consumed

    def update_stops(
        self,
        symbol: str,
        stop_loss_vnd: float | None = None,
        trailing_tp_vnd: float | None = None,
    ) -> None:
        sym = symbol.upper()
        for lot in self._lots_by_symbol.get(sym, []):
            if lot.quantity_remaining > 0:
                if stop_loss_vnd is not None:
                    lot.stop_loss_vnd = stop_loss_vnd
                if trailing_tp_vnd is not None:
                    lot.trailing_tp_vnd = trailing_tp_vnd


def validate_order_against_vn_rules(
    order: OrderRequest,
    settlement_book: SettlementBook,
    as_of: datetime | None = None,
) -> RuleCheckResult:
    eval_ts = to_ict(as_of or order.timestamp or datetime.now(tz=ICT_TZ))
    session_check = validate_session_for_entry(
        eval_ts,
        allow_auction_override=order.allow_auction_override,
        bypass_session_filter=order.bypass_session_filter,
    )
    if not session_check.allowed and order.side == OrderSide.BUY:
        return session_check
    if not order.bypass_session_filter and detect_hose_session(eval_ts) in (
        MarketSession.PRE_OPEN,
        MarketSession.LUNCH_BREAK,
        MarketSession.POST_CLOSE,
        MarketSession.WEEKEND,
    ):
        return session_check

    lot_check = validate_lot_quantity(order.quantity, allow_odd_lot=order.allow_odd_lot)
    if not lot_check.allowed:
        return lot_check

    if is_covered_warrant_symbol(order.symbol):
        nearest_cw = round(order.price_vnd / 10.0) * 10.0
        if order.price_vnd < 10.0 or abs(nearest_cw - order.price_vnd) > 1e-6:
            return RuleCheckResult(
                allowed=False,
                code="INVALID_CW_TICK",
                message=f"Covered Warrant {order.symbol} price {order.price_vnd:,.0f} VND must align to 10 VND tick",
                details={"nearest_valid_price": max(10.0, nearest_cw)},
            )
    elif order.reference_price_vnd is not None and order.reference_price_vnd > 0:
        band_check = validate_price_within_bands(
            order.price_vnd,
            order.reference_price_vnd,
            order.exchange,
        )
        if not band_check.allowed:
            return band_check

    if order.side == OrderSide.SELL:
        sell_check = settlement_book.validate_sell_quantity(
            order.symbol,
            order.quantity,
            as_of=eval_ts,
            allow_odd_lot=order.allow_odd_lot,
        )
        if not sell_check.allowed:
            return sell_check

    return RuleCheckResult(
        allowed=True,
        code="VN_RULES_PASSED",
        message="Order satisfies Vietnam exchange lot, band, session, and T+2.5 rules",
    )
