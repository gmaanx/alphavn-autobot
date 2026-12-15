from collections import deque
from datetime import datetime
import time
from typing import Any, Literal

from pydantic import BaseModel

from backend.core.models import (
    Exchange,
    MarketSession,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    TickerHoldingBreakdown,
)
from backend.core.vn_rules import ICT_TZ, detect_hose_session, is_covered_warrant_symbol, round_price_to_tick, to_ict


class HoldingPulseItem(BaseModel):
    symbol: str
    exchange: str
    total_qty: int
    sellable_qty: int
    avg_cost_vnd: float
    live_price_vnd: float
    session_high_vnd: float
    vwap_vnd: float
    pnl_pct: float
    peak_pnl_pct: float
    giveback_from_peak_pct: float
    vel_10s_pct: float
    vel_60s_pct: float
    bid_ask_ratio: float
    trajectory_state: Literal["ACCELERATING_UP", "HOLDING_FIRM", "STALLING", "DROPPING_REVERSAL"]
    action_recommendation: Literal["HOLD", "PROTECT_PROFIT_SELL_NOW", "FAST_CUT_LOSS_NOW"]
    summary_vi: str


def evaluate_holding_live_trajectory(
    holding: TickerHoldingBreakdown,
    snap: dict[str, Any] | None,
    tick_history: deque[tuple[float, float]],
    peak_price_seen: float,
) -> HoldingPulseItem:
    sym = holding.symbol.upper()
    s = snap or {}
    cur_px = float(s.get("price_vnd") or holding.market_price_vnd or holding.avg_cost_vnd)
    hi_px = max(cur_px, peak_price_seen, float(s.get("high_vnd") or cur_px))
    vwap_px = float(s.get("vwap_vnd") or cur_px)
    bid1_v = float(s.get("best_bid_1_vol") or 1.0)
    ask1_v = float(s.get("best_ask_1_vol") or 1.0)
    ba_ratio = round(bid1_v / max(1.0, ask1_v), 2)

    avg_c = max(1.0, float(holding.avg_cost_vnd))
    pnl_pct = ((cur_px - avg_c) / avg_c) * 100.0
    peak_pnl_pct = max(pnl_pct, ((hi_px - avg_c) / avg_c) * 100.0)
    giveback_ratio = ((peak_pnl_pct - pnl_pct) / max(0.01, peak_pnl_pct)) if peak_pnl_pct > 0 else 0.0

    now_s = tick_history[-1][0] if tick_history else time.time()
    px_10s = cur_px
    px_60s = cur_px
    for t_pt, p_pt in reversed(tick_history):
        if now_s - t_pt >= 10.0 and px_10s == cur_px:
            px_10s = p_pt
        if now_s - t_pt >= 55.0:
            px_60s = p_pt
            break
    vel_10s = ((cur_px - px_10s) / max(1.0, px_10s)) * 100.0
    vel_60s = ((cur_px - px_60s) / max(1.0, px_60s)) * 100.0

    is_cw = is_covered_warrant_symbol(sym)
    min_peak_arm = 9.5 if is_cw else 3.2
    below_vwap = bool(vwap_px > 0 and cur_px < vwap_px * 0.996)
    heavy_ask_dump = bool(ba_ratio <= 0.36 and (vel_10s <= -0.25 or vel_60s <= -0.55))
    price_drop_from_peak_pct = ((hi_px - cur_px) / max(1.0, hi_px)) * 100.0
    tight_surge_drop_limit = 1.00 if peak_pnl_pct >= 8.50 else 1.15
    tight_surge_break = bool(
        not is_cw
        and peak_pnl_pct >= 5.20
        and pnl_pct >= 3.50
        and (
            price_drop_from_peak_pct >= tight_surge_drop_limit
            or (below_vwap and price_drop_from_peak_pct >= 0.80)
        )
    )

    if vel_60s >= 0.35 and ba_ratio >= 1.15 and not below_vwap and not tight_surge_break:
        traj: Literal["ACCELERATING_UP", "HOLDING_FIRM", "STALLING", "DROPPING_REVERSAL"] = "ACCELERATING_UP"
    elif tight_surge_break or (giveback_ratio >= 0.36 and (below_vwap or heavy_ask_dump)) or vel_60s <= -0.80:
        traj = "DROPPING_REVERSAL"
    elif vel_60s < -0.15 or ba_ratio < 0.75:
        traj = "STALLING"
    else:
        traj = "HOLDING_FIRM"

    act: Literal["HOLD", "PROTECT_PROFIT_SELL_NOW", "FAST_CUT_LOSS_NOW"] = "HOLD"
    if holding.sellable_qty > 0:
        if tight_surge_break or (
            peak_pnl_pct >= min_peak_arm
            and pnl_pct >= (2.0 if is_cw else 1.0)
            and giveback_ratio >= 0.38
            and (below_vwap or heavy_ask_dump)
        ):
            act = "PROTECT_PROFIT_SELL_NOW"
        elif pnl_pct <= (-8.5 if is_cw else -4.2) and below_vwap and heavy_ask_dump:
            act = "FAST_CUT_LOSS_NOW"

    traj_vi = {
        "ACCELERATING_UP": "ĐANG TĂNG TỐC MẠNH",
        "HOLDING_FIRM": "GIỮ NỀN VỮNG",
        "STALLING": "CHỮNG ĐÀ NGẮN HẠN",
        "DROPPING_REVERSAL": "SUY YẾU / QUAY ĐẦU GIẢM",
    }[traj]
    sum_vi = (
        f"[LIVE 2s · {sym}] Giá {cur_px:,.0f}đ ({pnl_pct:+.2f}% · Đỉnh {peak_pnl_pct:+.2f}%) · "
        f"Xung lực 10s/60s: {vel_10s:+.2f}%/{vel_60s:+.2f}% · Mua/Bán={ba_ratio:.2f}x -> {traj_vi}"
    )
    return HoldingPulseItem(
        symbol=sym,
        exchange=holding.exchange.value if isinstance(holding.exchange, Exchange) else str(holding.exchange),
        total_qty=holding.total_qty,
        sellable_qty=holding.sellable_qty,
        avg_cost_vnd=holding.avg_cost_vnd,
        live_price_vnd=cur_px,
        session_high_vnd=hi_px,
        vwap_vnd=vwap_px,
        pnl_pct=round(pnl_pct, 2),
        peak_pnl_pct=round(peak_pnl_pct, 2),
        giveback_from_peak_pct=round(giveback_ratio * 100.0, 1),
        vel_10s_pct=round(vel_10s, 3),
        vel_60s_pct=round(vel_60s, 3),
        bid_ask_ratio=ba_ratio,
        trajectory_state=traj,
        action_recommendation=act,
        summary_vi=sum_vi,
    )


class LiveHoldingPulseWatcher:
    def __init__(self) -> None:
        self._ticks: dict[str, deque[tuple[float, float]]] = {}
        self._peaks: dict[str, float] = {}
        self._pending_sell_ts: dict[str, datetime] = {}
        self.last_pulses: list[dict[str, Any]] = []
        self.last_updated_iso: str = ""

    async def run_pulse_tick(
        self,
        dnse_adapter: Any,
        ws_hub: Any,
        live_trading_enabled: bool,
        now_override: datetime | None = None,
    ) -> list[HoldingPulseItem]:
        now_ict = to_ict(now_override or datetime.now(tz=ICT_TZ))
        sess = detect_hose_session(now_ict)
        port = await dnse_adapter.sync_live_state(force=False)
        held = [h for h in port.holdings if h.total_qty > 0]
        held_syms = {h.symbol.upper() for h in held}
        for stale_sym in list(self._pending_sell_ts):
            if stale_sym not in held_syms:
                self._pending_sell_ts.pop(stale_sym, None)
        if not held:
            self.last_pulses = []
            self.last_updated_iso = now_ict.isoformat()
            return []

        open_sell_syms: set[str] = set()
        try:
            raw_orders = dnse_adapter.get_orders(limit=50)
            if isinstance(raw_orders, list):
                for ord_item in raw_orders:
                    if (
                        getattr(ord_item, "side", None) == OrderSide.SELL
                        and getattr(ord_item, "status", None) in (OrderStatus.PENDING, OrderStatus.UNKNOWN)
                    ):
                        open_sell_syms.add(str(getattr(ord_item, "symbol", "")).upper())
        except Exception:
            open_sell_syms = set()

        in_cont = sess in (MarketSession.MORNING_CONTINUOUS, MarketSession.AFTERNOON_CONTINUOUS)
        snaps: dict[str, dict[str, float]] = {}
        if in_cont:
            try:
                snaps = await dnse_adapter.fetch_realtime_board_snapshots([h.symbol.upper() for h in held])
            except Exception:
                snaps = {}

        now_s = time.time()
        results: list[HoldingPulseItem] = []
        for h in held:
            sym = h.symbol.upper()
            sn = snaps.get(sym) or {}
            px = float(sn.get("price_vnd") or h.market_price_vnd or h.avg_cost_vnd)
            dq = self._ticks.setdefault(sym, deque(maxlen=90))
            dq.append((now_s, px))
            pk = max(self._peaks.get(sym, px), px, float(sn.get("high_vnd") or px))
            self._peaks[sym] = pk

            item = evaluate_holding_live_trajectory(h, sn, dq, pk)
            results.append(item)

            last_sell_at = self._pending_sell_ts.get(sym)
            sell_in_flight = bool(
                sym in open_sell_syms
                or (last_sell_at is not None and (now_ict - last_sell_at).total_seconds() < 90.0)
            )
            if (
                in_cont
                and live_trading_enabled
                and not sell_in_flight
                and dnse_adapter.has_valid_trading_token()
                and item.action_recommendation in ("PROTECT_PROFIT_SELL_NOW", "FAST_CUT_LOSS_NOW")
                and h.sellable_qty >= 100
            ):
                lot_qty = (int(h.sellable_qty) // 100) * 100
                exch = h.exchange if isinstance(h.exchange, Exchange) else Exchange.HOSE
                sell_px = (
                    max(10.0, round((px * 0.992) / 10.0) * 10.0)
                    if is_covered_warrant_symbol(sym)
                    else round_price_to_tick(px * 0.997, exch, direction="down")
                )
                req = OrderRequest(
                    symbol=sym,
                    exchange=exch,
                    side=OrderSide.SELL,
                    order_type=OrderType.LO,
                    quantity=lot_qty,
                    price_vnd=sell_px,
                    reference_price_vnd=px,
                    bypass_session_filter=True,
                    allow_odd_lot=False,
                    timestamp=now_ict,
                    reason=f"LIVE_2S_{item.action_recommendation}: {item.summary_vi[:110]}",
                )
                rec = await dnse_adapter.submit_order(req)
                if rec.status in (OrderStatus.PENDING, OrderStatus.UNKNOWN):
                    self._pending_sell_ts[sym] = now_ict
                if rec.status in (OrderStatus.PENDING, OrderStatus.FILLED, OrderStatus.UNKNOWN):
                    self._peaks.pop(sym, None)

        self.last_pulses = [r.model_dump(mode="json") for r in results]
        self.last_updated_iso = now_ict.isoformat()
        if in_cont and ws_hub is not None:
            await ws_hub.broadcast("live_holding_pulse", {"updated_at": self.last_updated_iso, "items": self.last_pulses})
        return results
