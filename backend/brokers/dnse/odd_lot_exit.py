from datetime import datetime, time

from pydantic import BaseModel

from backend.core.models import Exchange, OrderRecord, OrderRequest, OrderSide, OrderStatus, OrderType
from backend.core.vn_rules import (
    BOARD_LOT_SIZE,
    get_tick_size,
    is_continuous_matching_for_odd_lot_sell,
    round_price_to_tick,
    to_ict,
)


def enforce_g1_new_buy_quantity(raw_qty: int, allow_odd_lot_new_buy: bool = False) -> int:
    q = int(raw_qty)
    if q <= 0:
        return 0
    if allow_odd_lot_new_buy:
        return q
    if q < BOARD_LOT_SIZE:
        return 0
    return (q // BOARD_LOT_SIZE) * BOARD_LOT_SIZE


def split_sellable_quantities(sellable_qty: int) -> tuple[int, int]:
    clean_qty = max(0, int(sellable_qty))
    g1_lot_qty = (clean_qty // BOARD_LOT_SIZE) * BOARD_LOT_SIZE
    g4_odd_qty = clean_qty % BOARD_LOT_SIZE
    return g1_lot_qty, g4_odd_qty


class ClientOddLotExitDecision(BaseModel):
    symbol: str
    exchange: Exchange
    g4_odd_qty: int
    should_submit_sell: bool
    should_cancel_eod: bool = False
    limit_price_vnd: float = 0.0
    pricing_mode: str = "NONE"
    reason_vi: str = ""

    @property
    def quantity(self) -> int:
        return self.g4_odd_qty


class ClientOddLotExitEngine:
    def __init__(self, requote_interval_seconds: float = 60.0) -> None:
        self.requote_interval_seconds = requote_interval_seconds
        self._last_quote_epoch_by_sym: dict[str, float] = {}

    def should_cancel_unfilled_eod(self, now_ts: datetime, exchange: Exchange) -> bool:
        ict = to_ict(now_ts)
        if ict.weekday() >= 5:
            return False
        cur_t = ict.time()
        if exchange == Exchange.UPCOM:
            return cur_t >= time(14, 59, 30)
        return cur_t >= time(14, 29, 30)

    def evaluate_odd_lot_exit(
        self,
        symbol: str,
        exchange: Exchange,
        g4_odd_qty: int,
        now_ts: datetime,
        avg_cost_vnd: float,
        g1_last_price_vnd: float,
        floor_price_vnd: float,
        ceiling_price_vnd: float,
        g4_bid_1_vnd: float,
        g4_ask_1_vnd: float,
        ema20_vnd: float,
        stop_loss_vnd: float,
        drain_legacy_odd_lots: bool = True,
        force_exit_signal: bool = False,
    ) -> ClientOddLotExitDecision:
        sym = symbol.upper().strip()
        ict = to_ict(now_ts)
        if g4_odd_qty <= 0 or g4_odd_qty >= BOARD_LOT_SIZE:
            return ClientOddLotExitDecision(
                symbol=sym,
                exchange=exchange,
                g4_odd_qty=max(0, g4_odd_qty),
                should_submit_sell=False,
                reason_vi="Không có cổ phiếu lẻ G4 cần xử lý.",
            )

        if self.should_cancel_unfilled_eod(ict, exchange):
            return ClientOddLotExitDecision(
                symbol=sym,
                exchange=exchange,
                g4_odd_qty=g4_odd_qty,
                should_submit_sell=False,
                should_cancel_eod=True,
                pricing_mode="CANCEL_EOD_142930",
                reason_vi="14:29:30 hủy sạch lệnh bán lô lẻ G4 treo chưa khớp cuối ngày.",
            )

        if not is_continuous_matching_for_odd_lot_sell(ict, exchange):
            return ClientOddLotExitDecision(
                symbol=sym,
                exchange=exchange,
                g4_odd_qty=g4_odd_qty,
                should_submit_sell=False,
                pricing_mode="BLOCKED_NON_CONTINUOUS",
                reason_vi="Chặn đặt lệnh lô lẻ G4 ngoài khung khớp lệnh liên tục (ATO/ATC/PLO).",
            )

        ref_mkt = g1_last_price_vnd if g1_last_price_vnd > 0 else avg_cost_vnd
        eff_floor = floor_price_vnd if floor_price_vnd > 0 else round_price_to_tick(ref_mkt * 0.93, exchange, direction="up")
        eff_ceil = ceiling_price_vnd if ceiling_price_vnd > 0 else round_price_to_tick(ref_mkt * 1.07, exchange, direction="down")

        stop_violated = bool(stop_loss_vnd > 0 and ref_mkt <= stop_loss_vnd)
        net_pnl_pct = ((ref_mkt * 0.9984) - (avg_cost_vnd * 1.0003)) / max(1.0, avg_cost_vnd) * 100.0 if avg_cost_vnd > 0 else 0.0
        below_ema20 = bool(ema20_vnd > 0 and ref_mkt < ema20_vnd)
        legacy_drain_hit = bool(drain_legacy_odd_lots and (net_pnl_pct <= 0.5 or below_ema20))

        if not (force_exit_signal or stop_violated or legacy_drain_hit):
            return ClientOddLotExitDecision(
                symbol=sym,
                exchange=exchange,
                g4_odd_qty=g4_odd_qty,
                should_submit_sell=False,
                pricing_mode="HOLDING_STRONG_ABOVE_EMA20",
                reason_vi="Lô lẻ đang lãi khỏe trên EMA20 và chưa chạm điểm dừng lỗ.",
            )

        now_ep = ict.timestamp()
        last_ep = self._last_quote_epoch_by_sym.get(sym, 0.0)
        if not stop_violated and (now_ep - last_ep) < self.requote_interval_seconds:
            return ClientOddLotExitDecision(
                symbol=sym,
                exchange=exchange,
                g4_odd_qty=g4_odd_qty,
                should_submit_sell=False,
                pricing_mode="COOLDOWN_60S",
                reason_vi="Đang chờ chu kỳ 60s cập nhật giá đặt bán lô lẻ G4.",
            )

        discount_ratio = (
            (ref_mkt - g4_bid_1_vnd) / max(1.0, ref_mkt)
            if (g4_bid_1_vnd > 0 and ref_mkt > 0)
            else 1.0
        )

        if g4_bid_1_vnd > 0 and discount_ratio <= 0.045 and g4_bid_1_vnd >= eff_floor:
            px_out = min(eff_ceil, max(eff_floor, round_price_to_tick(g4_bid_1_vnd, exchange, direction="down")))
            mode = "HIT_G4_BID1"
            rsn = f"ClientOddLotExitEngine: Khớp thẳng G4 Bid1 {px_out:,.0f}đ (chiết khấu {discount_ratio * 100:.2f}% <= 4.5%)."
        else:
            anchor_ask = g4_ask_1_vnd if g4_ask_1_vnd > 0 else ref_mkt
            tick = float(get_tick_size(anchor_ask, exchange))
            undercut = max(eff_floor, anchor_ask - tick)
            px_out = min(eff_ceil, max(eff_floor, round_price_to_tick(undercut, exchange, direction="down")))
            mode = "UNDERCUT_G4_ASK1_1TICK"
            rsn = f"ClientOddLotExitEngine: Bảng G4 trắng cầu/chiết khấu >4.5% — treo bán LO {px_out:,.0f}đ thấp hơn G4 Ask1 đúng 1 bước giá (cập nhật 60s)."

        self._last_quote_epoch_by_sym[sym] = now_ep
        return ClientOddLotExitDecision(
            symbol=sym,
            exchange=exchange,
            g4_odd_qty=g4_odd_qty,
            should_submit_sell=True,
            limit_price_vnd=px_out,
            pricing_mode=mode,
            reason_vi=rsn,
        )

    def build_odd_lot_sell_request(
        self,
        decision: ClientOddLotExitDecision,
        reference_price_vnd: float,
        now_ts: datetime,
    ) -> OrderRequest:
        return OrderRequest(
            symbol=decision.symbol,
            exchange=decision.exchange,
            side=OrderSide.SELL,
            order_type=OrderType.LO,
            quantity=decision.g4_odd_qty,
            price_vnd=decision.limit_price_vnd,
            reference_price_vnd=reference_price_vnd,
            bypass_session_filter=True,
            allow_odd_lot=True,
            timestamp=to_ict(now_ts),
            reason=decision.reason_vi,
        )

    def find_pending_odd_lot_sells(self, live_orders: list[OrderRecord], symbol: str | None = None) -> list[OrderRecord]:
        sym_u = symbol.upper().strip() if symbol else None
        out: list[OrderRecord] = []
        for o in live_orders:
            if o.status == OrderStatus.PENDING and o.side == OrderSide.SELL and 1 <= o.quantity < BOARD_LOT_SIZE:
                if sym_u is None or o.symbol.upper() == sym_u:
                    out.append(o)
        return out
