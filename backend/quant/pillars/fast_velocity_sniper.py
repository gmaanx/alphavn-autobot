from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.core.vn_rules import BOARD_LOT_SIZE, is_covered_warrant_symbol, round_price_to_tick


class FastT25VelocityProfile(BaseModel):
    symbol: str
    burst_active: bool = False
    t0_cushion_eligible: bool = False
    t0_sellable_inventory_qty: int = 0
    rel_volume_20d: float = 1.0
    close_range_pos: float = 0.5
    squeeze_breakout: bool = False
    foreign_flow_positive: bool = False
    expected_turnaround_days: float = 2.5
    daily_velocity_pct: float = 0.0
    velocity_kelly_mult: float = 1.0
    badge_vi: str = ""


class IntradayT0CushionSignal(BaseModel):
    symbol: str
    exchange: Exchange
    should_buy_dip_t0: bool = False
    should_harvest_t0_spike: bool = False
    cushion_qty: int = 0
    dip_entry_price_vnd: float = 0.0
    intraday_harvest_price_vnd: float = 0.0
    expected_same_day_net_pct: float = 0.0
    reason_vi: str = ""


class TrailingPeakSurgeHarvestDecision(BaseModel):
    harvest_armed: bool = False
    should_sell_now: bool = False
    should_hold_surge: bool = False
    updated_peak_price_vnd: float = 0.0
    trail_floor_price_vnd: float = 0.0
    peak_pnl_pct: float = 0.0
    reason_vi: str = ""


def evaluate_fast_t25_velocity_burst(
    symbol: str,
    exchange: Exchange,
    asset_kind: str,
    df: pd.DataFrame | None,
    rt_snap: dict[str, Any] | None = None,
    net_upside_pct: float = 6.0,
    holdings: list[TickerHoldingBreakdown] | None = None,
) -> FastT25VelocityProfile:
    sym_u = symbol.strip().upper()
    snap = rt_snap or {}
    sellable_inv = 0
    if holdings:
        for h in holdings:
            if h.symbol.upper() == sym_u and h.sellable_qty >= BOARD_LOT_SIZE and not is_covered_warrant_symbol(sym_u):
                sellable_inv = (int(h.sellable_qty) // BOARD_LOT_SIZE) * BOARD_LOT_SIZE
                break

    if df is None or len(df) < 22:
        cw_boost = 1.24 if asset_kind == "COVERED_WARRANT" else 1.0
        exp_days = 1.8 if asset_kind == "COVERED_WARRANT" else 2.5
        return FastT25VelocityProfile(
            symbol=sym_u,
            burst_active=bool(asset_kind == "COVERED_WARRANT"),
            t0_cushion_eligible=sellable_inv >= BOARD_LOT_SIZE,
            t0_sellable_inventory_qty=sellable_inv,
            expected_turnaround_days=exp_days,
            daily_velocity_pct=round(net_upside_pct / exp_days, 2),
            velocity_kelly_mult=round(cw_boost, 3),
            badge_vi="CW Đòn Bẩy Nhanh T+2" if asset_kind == "COVERED_WARRANT" else "",
        )

    closes = df["close"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    vols = df["volume"].to_numpy(dtype=float)

    rt_px = float(snap.get("price_vnd") or closes[-1])
    rt_hi = max(float(snap.get("high_vnd") or highs[-1]), rt_px)
    rt_lo = min(float(snap.get("low_vnd") or lows[-1]), rt_px)
    rt_vol = float(snap.get("total_volume") or vols[-1])
    f_net = float(snap.get("foreign_net_vnd") or 0.0)
    vwap_px = float(snap.get("vwap_vnd") or 0.0)

    vol_ma20 = max(1.0, float(np.mean(vols[-21:-1])))
    rel_vol = rt_vol / vol_ma20
    span = max(1e-6, rt_hi - rt_lo)
    close_pos = float(np.clip((rt_px - rt_lo) / span, 0.0, 1.0))

    c_win = closes[-20:]
    std20 = float(np.std(c_win))
    ema20 = float(pd.Series(closes[-30:]).ewm(span=20, adjust=False).mean().iloc[-1])
    atr14 = float(np.mean(np.maximum(highs[-14:] - lows[-14:], np.abs(closes[-14:] - closes[-15:-1]))))
    bb_width = (4.0 * std20) / max(1.0, ema20)
    kc_width = (3.0 * atr14) / max(1.0, ema20)
    prev_hi_10 = float(np.max(highs[-11:-1]))
    squeeze_brk = bool((bb_width <= kc_width * 1.08 or bb_width <= 0.095) and rt_px >= prev_hi_10 * 0.994 and rel_vol >= 1.35)
    above_vwap = bool(vwap_px <= 0.0 or rt_px >= vwap_px * 0.998)
    foreign_ok = bool(f_net >= 0.0)

    burst_active = bool(
        (rel_vol >= 1.45 and close_pos >= 0.72 and above_vwap and rt_px >= ema20)
        or squeeze_brk
        or (asset_kind == "COVERED_WARRANT" and rel_vol >= 1.20 and close_pos >= 0.65)
    )

    mult = 1.0
    if burst_active:
        mult += 0.22
    if squeeze_brk:
        mult += 0.12
    if foreign_ok and f_net > 2_000_000_000.0:
        mult += 0.08
    if exchange == Exchange.UPCOM and burst_active:
        mult += 0.10
    elif exchange == Exchange.HNX and burst_active:
        mult += 0.07
    if asset_kind == "COVERED_WARRANT":
        mult += 0.14
    if sellable_inv >= BOARD_LOT_SIZE:
        mult += 0.15

    exp_days = 0.5 if sellable_inv >= BOARD_LOT_SIZE else (2.0 if asset_kind == "COVERED_WARRANT" else (2.5 if burst_active else 4.5))
    daily_vel = net_upside_pct / max(0.5, exp_days)
    if daily_vel >= 3.0:
        mult += min(0.14, (daily_vel - 3.0) * 0.03)
    mult = float(np.clip(mult, 0.90, 1.62))

    tags: list[str] = []
    if sellable_inv >= BOARD_LOT_SIZE:
        tags.append(f"Lướt T+0 Kho Sẵn ({sellable_inv} cp)")
    if squeeze_brk:
        tags.append(f"Nổ Nén VCP Vol {rel_vol:.1f}x")
    elif burst_active:
        tags.append(f"Xung Lực T+2.5 Vol {rel_vol:.1f}x")
    if f_net > 2_000_000_000.0:
        tags.append("Khối Ngoại Gom")

    return FastT25VelocityProfile(
        symbol=sym_u,
        burst_active=burst_active,
        t0_cushion_eligible=sellable_inv >= BOARD_LOT_SIZE,
        t0_sellable_inventory_qty=sellable_inv,
        rel_volume_20d=round(rel_vol, 2),
        close_range_pos=round(close_pos, 3),
        squeeze_breakout=squeeze_brk,
        foreign_flow_positive=foreign_ok,
        expected_turnaround_days=exp_days,
        daily_velocity_pct=round(daily_vel, 2),
        velocity_kelly_mult=round(mult, 4),
        badge_vi=" · ".join(tags),
    )


def evaluate_intraday_t0_cushion_opportunity(
    holding: TickerHoldingBreakdown,
    df: pd.DataFrame | None,
    rt_snap: dict[str, Any] | None,
    available_cash_vnd: float,
    enable_override: bool = False,
) -> IntradayT0CushionSignal:
    sym = holding.symbol.upper()
    exch = holding.exchange
    sellable_lots = (int(holding.sellable_qty) // BOARD_LOT_SIZE) * BOARD_LOT_SIZE
    if sellable_lots < BOARD_LOT_SIZE or is_covered_warrant_symbol(sym):
        return IntradayT0CushionSignal(symbol=sym, exchange=exch)

    snap = rt_snap or {}
    cur_px = float(snap.get("price_vnd") or holding.market_price_vnd)
    ref_px = float(snap.get("ref_vnd") or cur_px)
    vwap_px = float(snap.get("vwap_vnd") or cur_px)
    hi_px = max(float(snap.get("high_vnd") or cur_px), cur_px)
    lo_px = min(float(snap.get("low_vnd") or cur_px), cur_px)
    bid1_vol = float(snap.get("best_bid_1_vol") or 0.0)
    ask1_vol = float(snap.get("best_ask_1_vol") or 0.0)

    ema20 = cur_px
    if df is not None and len(df) >= 20:
        ema20 = float(df["close"].astype(float).ewm(span=20, adjust=False).mean().iloc[-1])

    max_afford_lots = int(available_cash_vnd // max(1.0, cur_px * BOARD_LOT_SIZE * 1.0035)) * BOARD_LOT_SIZE
    cushion_qty = min(sellable_lots, max_afford_lots)

    intraday_dip_pct = ((cur_px - ref_px) / max(1.0, ref_px)) * 100.0
    bounce_from_low_pct = ((cur_px - lo_px) / max(1.0, lo_px)) * 100.0
    buyer_absorption = bool(bid1_vol >= ask1_vol * 1.15 or cur_px >= vwap_px * 0.997)

    should_buy_dip = bool(
        cushion_qty >= BOARD_LOT_SIZE
        and cur_px >= ema20 * 0.985
        and (-2.8 <= intraday_dip_pct <= -0.7 or enable_override)
        and bounce_from_low_pct >= 0.5
        and buyer_absorption
    )
    target_px = round_price_to_tick(cur_px * 1.028, exch, direction="up")
    intraday_spike_pct = ((cur_px - ref_px) / max(1.0, ref_px)) * 100.0
    upper_wick_reject = bool(hi_px > lo_px and ((hi_px - cur_px) / max(1.0, hi_px - lo_px)) >= 0.42)
    t0_qty_val = int(getattr(holding, "pending_t0", getattr(holding, "pending_t0_qty", 0)) or 0)
    should_harvest_spike = bool(
        intraday_spike_pct >= 3.2
        and t0_qty_val >= BOARD_LOT_SIZE
        and upper_wick_reject
    )

    return IntradayT0CushionSignal(
        symbol=sym,
        exchange=exch,
        should_buy_dip_t0=should_buy_dip,
        should_harvest_t0_spike=should_harvest_spike,
        cushion_qty=cushion_qty if should_buy_dip else min(sellable_lots, int(t0_qty_val // 100) * 100),
        dip_entry_price_vnd=round_price_to_tick(cur_px, exch, direction="down"),
        intraday_harvest_price_vnd=target_px,
        expected_same_day_net_pct=2.45,
        reason_vi=(
            f"Lướt T+0 trên kho sẵn {sellable_lots} cp {sym}: gom nhịp nhúng {cur_px:,.0f}đ, xả kho sẵn quanh {target_px:,.0f}đ thu tiền ngay trong phiên!"
            if should_buy_dip
            else ""
        ),
    )


def evaluate_trailing_peak_surge_harvest(
    symbol: str,
    exchange: Exchange,
    avg_cost_vnd: float,
    current_price_vnd: float,
    saved_peak_price_vnd: float = 0.0,
    rt_snap: dict[str, Any] | None = None,
    target_harvest_price_vnd: float = 0.0,
    min_harvest_price_vnd: float = 0.0,
    adv_action_code: str = "",
    deadline_reached: bool = False,
) -> TrailingPeakSurgeHarvestDecision:
    sym = symbol.upper()
    cur_px = float(current_price_vnd)
    avg_c = max(1.0, float(avg_cost_vnd))
    if is_covered_warrant_symbol(sym) or cur_px <= 0.0:
        return TrailingPeakSurgeHarvestDecision(
            updated_peak_price_vnd=max(float(saved_peak_price_vnd or 0.0), cur_px, avg_c),
        )

    snap = rt_snap or {}
    rt_hi = float(snap.get("high_vnd") or 0.0)
    vwap_px = float(snap.get("vwap_vnd") or 0.0)
    ceil_px = float(snap.get("ceiling_vnd") or 0.0)
    bid1_v = float(snap.get("best_bid_1_vol") or 1.0)
    ask1_v = float(snap.get("best_ask_1_vol") or 1.0)
    has_live_depth = ("best_bid_1_vol" in snap) or ("best_ask_1_vol" in snap)
    ba_ratio = bid1_v / max(1.0, ask1_v)

    peak_px = max(float(saved_peak_price_vnd or 0.0), cur_px, rt_hi, avg_c)
    pnl_pct = ((cur_px - avg_c) / avg_c) * 100.0
    peak_pnl_pct = ((peak_px - avg_c) / avg_c) * 100.0

    harvest_armed = bool(
        (target_harvest_price_vnd > 0.0 and peak_px >= target_harvest_price_vnd)
        or (min_harvest_price_vnd > 0.0 and peak_px >= min_harvest_price_vnd)
        or peak_pnl_pct >= 5.20
        or (adv_action_code == "CHOT_LOI_TOAN_BO" and peak_pnl_pct >= 4.50)
    )
    if not harvest_armed:
        return TrailingPeakSurgeHarvestDecision(
            harvest_armed=False,
            updated_peak_price_vnd=peak_px,
            peak_pnl_pct=round(peak_pnl_pct, 2),
        )

    trail_dist = 0.0100 if peak_pnl_pct >= 8.50 else 0.0115
    ref_target = target_harvest_price_vnd if target_harvest_price_vnd > 0.0 else min_harvest_price_vnd
    min_lock_raw = avg_c * 1.038
    if ref_target > 0.0 and peak_px >= ref_target * 1.012:
        min_lock_raw = max(min_lock_raw, ref_target * 0.998)
    trail_floor_px = round_price_to_tick(
        max(peak_px * (1.0 - trail_dist), min_lock_raw),
        exchange,
        direction="down",
    )

    hit_trail_floor = bool(cur_px <= trail_floor_px)
    vwap_reversal = bool(vwap_px > 0.0 and cur_px < vwap_px * 0.9965 and cur_px <= peak_px * 0.9925)
    heavy_dump_reversal = bool(has_live_depth and ba_ratio <= 0.36 and cur_px <= peak_px * 0.9930)
    weak_ceiling_touch = bool(
        has_live_depth and ceil_px > 0.0 and cur_px >= ceil_px and ask1_v <= 0.0 and bid1_v < 30_000.0
    )
    deadline_harvest = bool(deadline_reached and cur_px <= peak_px * 0.9960)

    if hit_trail_floor or vwap_reversal or heavy_dump_reversal or weak_ceiling_touch or deadline_harvest:
        return TrailingPeakSurgeHarvestDecision(
            harvest_armed=True,
            should_sell_now=True,
            should_hold_surge=False,
            updated_peak_price_vnd=peak_px,
            trail_floor_price_vnd=trail_floor_px,
            peak_pnl_pct=round(peak_pnl_pct, 2),
            reason_vi=(
                f"CHỐT TRƯỢT ĐỈNH KHÔNG TRẦN CỨNG ({pnl_pct:+.2f}% @ {cur_px:,.0f}đ · "
                f"Đỉnh {peak_px:,.0f}đ -> Khóa {trail_floor_px:,.0f}đ)"
            ),
        )

    return TrailingPeakSurgeHarvestDecision(
        harvest_armed=True,
        should_sell_now=False,
        should_hold_surge=True,
        updated_peak_price_vnd=peak_px,
        trail_floor_price_vnd=trail_floor_px,
        peak_pnl_pct=round(peak_pnl_pct, 2),
        reason_vi=(
            f"GỒNG SÓNG TRƯỢT ĐỈNH ({pnl_pct:+.2f}% · Đỉnh {peak_px:,.0f}đ · Sàn khóa {trail_floor_px:,.0f}đ)"
        ),
    )


def should_fast_recycle_stagnant_t3_holding(
    days_held: int,
    unrealized_pnl_pct_frac: float,
    df: pd.DataFrame | None,
    top_candidate_g_star_pct: float,
    top_candidate_burst_active: bool,
) -> tuple[bool, str]:
    if days_held < 3 or not top_candidate_burst_active or top_candidate_g_star_pct < 0.28:
        return False, ""
    pnl_pct = float(unrealized_pnl_pct_frac) * 100.0
    if not (-1.80 <= pnl_pct <= 1.80):
        return False, ""
    if df is not None and len(df) >= 20:
        vols = df["volume"].to_numpy(dtype=float)
        closes = df["close"].to_numpy(dtype=float)
        ema20 = float(pd.Series(closes).ewm(span=20, adjust=False).mean().iloc[-1])
        rel_v = float(vols[-1]) / max(1.0, float(np.mean(vols[-20:])))
        if rel_v >= 1.15 and float(closes[-1]) >= ema20 * 1.008:
            return False, ""
    return (
        True,
        f"FAST_T3_VELOCITY_RECYCLE: Ngâm {days_held} phiên đi ngang ({pnl_pct:+.2f}%), thu hồi vốn xoay sang siêu sóng nổ T+2.5 (g* +{top_candidate_g_star_pct:.2f}%)",
    )
