from datetime import datetime
import json
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange, OrderSide, OrderStatus, TickerHoldingBreakdown
from backend.core.vn_rules import BOARD_LOT_SIZE, ICT_TZ, round_lot_quantity, round_price_to_tick, to_ict
from backend.data.market_intel_service import MarketIntelligenceService
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER


SleeveCode = Literal["ROCKET_10_25", "INCOME_RESERVE"]


class BarbellSleeveRecommendation(BaseModel):
    sleeve_code: SleeveCode
    sleeve_title_vi: str
    allocation_pct: float
    allocated_budget_vnd: float
    symbol: str
    company_name: str
    exchange: Exchange
    sector: str
    actionable: bool
    recommended_shares: int
    entry_price_vnd: float
    stop_loss_vnd: float
    take_profit_target_vnd: float
    expected_gain_pct: float
    daily_atr_pct: float
    super_surge_10pct_prob_pct: float
    calibrated_win_prob_pct: float
    exit_rule_vi: str
    rationale_vi: str


class BarbellDualSleevePlan(BaseModel):
    total_nav_or_budget_vnd: float
    available_cash_vnd: float
    rocket_target_pct: float = 68.0
    reserve_target_pct: float = 32.0
    rocket_current_deployed_vnd: float = 0.0
    reserve_current_deployed_vnd: float = 0.0
    rocket_remaining_budget_vnd: float = 0.0
    reserve_remaining_budget_vnd: float = 0.0
    next_priority_sleeve: SleeveCode = "ROCKET_10_25"
    rocket_sleeve: BarbellSleeveRecommendation
    reserve_sleeve: BarbellSleeveRecommendation
    strategy_summary_vi: str


def load_holding_sleeve_map(state_store: SQLiteStateStore | None) -> dict[str, SleeveCode]:
    if state_store is None:
        return {}
    raw = state_store.get_kv("v14_holding_sleeve_map")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            out: dict[str, SleeveCode] = {}
            for k, v in parsed.items():
                out[str(k).upper()] = "INCOME_RESERVE" if str(v) == "INCOME_RESERVE" else "ROCKET_10_25"
            return out
    except Exception:
        return {}
    return {}


def save_holding_sleeve(state_store: SQLiteStateStore | None, symbol: str, sleeve: SleeveCode) -> None:
    if state_store is None:
        return
    cur = load_holding_sleeve_map(state_store)
    cur[symbol.upper().strip()] = sleeve
    state_store.set_kv("v14_holding_sleeve_map", json.dumps(cur))


def estimate_business_days_held(
    state_store: SQLiteStateStore | None,
    symbol: str,
    settled_flag: bool,
    pending_t2: int = 0,
    pending_t1: int = 0,
) -> int:
    if not settled_flag:
        return 2 if pending_t2 > 0 else (1 if pending_t1 > 0 else 0)
    if state_store is None:
        return 3
    sym_u = symbol.upper().strip()
    try:
        recent = state_store.list_orders(limit=100)
        for ord_rec in recent:
            if (
                ord_rec.symbol.upper() == sym_u
                and ord_rec.side == OrderSide.BUY
                and ord_rec.status in (OrderStatus.FILLED, OrderStatus.PENDING)
            ):
                buy_d = to_ict(ord_rec.created_at).date()
                now_d = datetime.now(tz=ICT_TZ).date()
                if now_d > buy_d:
                    bus_d = int(np.busday_count(buy_d.isoformat(), now_d.isoformat()))
                    return max(3, bus_d)
    except Exception:
        pass
    return 3


def _size_shares_for_sleeve(budget_vnd: float, entry_px: float, allow_odd_lot: bool = True) -> int:
    if budget_vnd <= 0 or entry_px <= 0:
        return 0
    unit_cost = entry_px * 1.0022
    raw_qty = int((budget_vnd * 0.985) // unit_cost)
    if raw_qty >= BOARD_LOT_SIZE:
        return round_lot_quantity(raw_qty, BOARD_LOT_SIZE)
    if allow_odd_lot and raw_qty >= 1:
        return min(99, raw_qty)
    return 0


def build_barbell_dual_sleeve_plan(
    total_budget_vnd: float,
    available_cash_vnd: float,
    bars_by_symbol: dict[str, pd.DataFrame],
    meta_by_symbol: dict[str, tuple[Exchange, str, str]],
    vnindex_df: pd.DataFrame | None = None,
    current_holdings: list[TickerHoldingBreakdown] | None = None,
    state_store: SQLiteStateStore | None = None,
    market_intel: MarketIntelligenceService | None = None,
) -> BarbellDualSleevePlan:
    rocket_pct = 0.68
    reserve_pct = 0.32
    eff_total = max(total_budget_vnd, available_cash_vnd, 50_000.0)

    sleeve_map = load_holding_sleeve_map(state_store)
    holdings = current_holdings or []
    held_syms = {h.symbol.upper() for h in holdings if h.total_qty > 0}

    rocket_deployed = 0.0
    reserve_deployed = 0.0
    for h in holdings:
        if h.total_qty <= 0:
            continue
        assigned = sleeve_map.get(h.symbol.upper())
        if assigned is None:
            df_h = bars_by_symbol.get(h.symbol.upper())
            if df_h is not None and len(df_h) >= 20:
                hi_h = df_h["high"].tail(20).to_numpy(dtype=float)
                lo_h = df_h["low"].tail(20).to_numpy(dtype=float)
                cl_h = df_h["close"].tail(20).to_numpy(dtype=float)
                atr_h = float(np.mean((hi_h - lo_h) / np.maximum(1.0, cl_h)) * 100.0)
                assigned = "ROCKET_10_25" if atr_h >= 2.35 or h.exchange != Exchange.HOSE else "INCOME_RESERVE"
            else:
                assigned = "ROCKET_10_25"
        if assigned == "INCOME_RESERVE":
            reserve_deployed += h.market_value_vnd
        else:
            rocket_deployed += h.market_value_vnd

    rocket_cap_target = eff_total * rocket_pct
    reserve_cap_target = eff_total * reserve_pct

    rocket_gap = max(0.0, rocket_cap_target - rocket_deployed)
    reserve_gap = max(0.0, reserve_cap_target - reserve_deployed)
    gap_sum = rocket_gap + reserve_gap
    if gap_sum > 0 and available_cash_vnd > 0:
        rocket_rem = min(available_cash_vnd, available_cash_vnd * (rocket_gap / gap_sum))
        reserve_rem = max(0.0, available_cash_vnd - rocket_rem)
    else:
        rocket_rem = available_cash_vnd * rocket_pct
        reserve_rem = available_cash_vnd * reserve_pct

    rocket_sizing_ref = max(rocket_rem, rocket_cap_target if rocket_rem < 12_000.0 else rocket_rem)
    reserve_sizing_ref = max(reserve_rem, reserve_cap_target if reserve_rem < 12_000.0 else reserve_rem)

    exch_map = {
        sym: meta_by_symbol.get(sym, (Exchange.HOSE, sym, "Cổ phiếu VN"))[0]
        for sym in bars_by_symbol
        if sym != "VNINDEX"
    }
    preds = GLOBAL_PANEL_STACKER.predict_universe_batch(bars_by_symbol, exch_map, vnindex_df=vnindex_df)

    board_map = market_intel.fetch_live_price_board_sync(list(exch_map.keys())[:200]) if market_intel is not None else {}

    rocket_cands: list[tuple[float, str, float, float, float, float]] = []
    reserve_cands: list[tuple[float, str, float, float, float, float]] = []

    for sym, df in bars_by_symbol.items():
        if sym == "VNINDEX" or sym.upper() in held_syms or len(df) < 45:
            continue
        b_snap = board_map.get(sym)
        if b_snap is not None and b_snap.is_restricted_or_halted:
            continue
        if b_snap is not None and b_snap.whale_lot_asymmetry_ratio <= 0.50 and b_snap.order_book_imbalance_3lvl <= -0.22:
            continue

        c = df["close"].to_numpy(dtype=float)
        h = df["high"].to_numpy(dtype=float)
        l = df["low"].to_numpy(dtype=float)
        v = df["volume"].to_numpy(dtype=float)
        last_px = float(b_snap.match_price_vnd) if (b_snap and b_snap.match_price_vnd > 0) else float(c[-1])
        if last_px <= 0:
            continue

        exch, comp_name, sec_name = meta_by_symbol.get(sym, (Exchange.HOSE, sym, "Cổ phiếu VN"))
        p_ml = preds.get(sym)
        sup10_p = p_ml.super_surge_10pct_prob_pct if p_ml else 25.0
        cal_win = p_ml.calibrated_win_prob_pct if p_ml else 54.0
        atr_pct = p_ml.daily_atr_pct if p_ml else float(np.mean((h[-14:] - l[-14:]) / np.maximum(1.0, c[-14:])) * 100.0)

        ema20 = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(pd.Series(c).ewm(span=50, adjust=False).mean().iloc[-1])
        vol_ratio = float(v[-1] / (np.mean(v[-20:]) + 1.0))
        max_8d_hist = float(np.max((h[-35:] - c[-40:-5]) / np.maximum(1.0, c[-40:-5])) * 100.0) if len(c) >= 45 else 8.0

        exch_rocket_bonus = 8.5 if exch == Exchange.UPCOM else (5.5 if exch == Exchange.HNX else 0.0)
        high_beta_ok = atr_pct >= 2.25 or max_8d_hist >= 9.5 or exch != Exchange.HOSE
        afford_rocket = last_px * 1.01 <= rocket_sizing_ref * 0.98

        if high_beta_ok and afford_rocket and last_px >= ema50 * 0.94:
            r_score = (
                0.42 * sup10_p
                + 0.25 * cal_win
                + min(16.0, atr_pct * 3.2)
                + exch_rocket_bonus
                + (4.5 if vol_ratio >= 1.2 and c[-1] >= c[-2] else 0.0)
                + (3.0 if last_px >= ema20 else -2.0)
            )
            rocket_cands.append((r_score, sym, last_px, atr_pct, sup10_p, cal_win))

        afford_res = last_px * 1.01 <= reserve_sizing_ref * 0.98
        steady_ok = 1.35 <= atr_pct <= 3.6 and last_px >= ema20 * 0.97 and ema20 >= ema50 * 0.98
        if afford_res and steady_ok:
            s_score = (
                0.58 * cal_win
                + 0.22 * (p_ml.conformal_lower_90_pct if p_ml else 45.0)
                + (5.0 if 1.6 <= atr_pct <= 2.8 else 1.5)
                + (3.5 if b_snap and b_snap.whale_lot_asymmetry_ratio >= 1.15 else 0.0)
            )
            reserve_cands.append((s_score, sym, last_px, atr_pct, sup10_p, cal_win))

    rocket_cands.sort(key=lambda x: x[0], reverse=True)
    reserve_cands.sort(key=lambda x: x[0], reverse=True)

    if rocket_cands:
        _, r_sym, r_px, r_atr, r_sup10, r_win = rocket_cands[0]
    else:
        r_sym = next((s for s in exch_map if s not in held_syms), "SSI")
        r_px = float(bars_by_symbol[r_sym]["close"].iloc[-1]) if r_sym in bars_by_symbol else 20_000.0
        r_atr, r_sup10, r_win = 2.8, 35.0, 56.0

    r_exch, r_comp, r_sec = meta_by_symbol.get(r_sym, (Exchange.HOSE, r_sym, "Cổ phiếu Nhạy Sóng"))
    r_tp_mult = 1.22 if r_exch == Exchange.UPCOM else (1.165 if r_exch == Exchange.HNX else 1.135)
    r_tp = round_price_to_tick(r_px * r_tp_mult, r_exch, direction="up")
    r_sl = round_price_to_tick(r_px * 0.945, r_exch, direction="down")
    r_qty_live = _size_shares_for_sleeve(rocket_rem, r_px, allow_odd_lot=True)
    r_qty_ref = r_qty_live if r_qty_live > 0 else _size_shares_for_sleeve(rocket_sizing_ref, r_px, allow_odd_lot=True)
    r_gain_pct = ((r_tp - r_px) / max(1.0, r_px)) * 100.0

    res_filtered = [x for x in reserve_cands if x[1] != r_sym] or reserve_cands
    if res_filtered:
        _, s_sym, s_px, s_atr, s_sup10, s_win = res_filtered[0]
    else:
        s_sym = next((s for s in exch_map if s != r_sym and s not in held_syms), "MBB")
        s_px = float(bars_by_symbol[s_sym]["close"].iloc[-1]) if s_sym in bars_by_symbol else 18_000.0
        s_atr, s_sup10, s_win = 2.0, 22.0, 61.0

    s_exch, s_comp, s_sec = meta_by_symbol.get(s_sym, (Exchange.HOSE, s_sym, "Cổ phiếu Cơ Bản"))
    s_tp = round_price_to_tick(s_px * 1.045, s_exch, direction="up")
    s_sl = round_price_to_tick(s_px * 0.962, s_exch, direction="down")
    s_qty_live = _size_shares_for_sleeve(reserve_rem, s_px, allow_odd_lot=True)
    s_qty_ref = s_qty_live if s_qty_live > 0 else _size_shares_for_sleeve(reserve_sizing_ref, s_px, allow_odd_lot=True)
    s_gain_pct = ((s_tp - s_px) / max(1.0, s_px)) * 100.0

    next_prio: SleeveCode = "ROCKET_10_25" if rocket_gap >= reserve_gap else "INCOME_RESERVE"

    rocket_rec = BarbellSleeveRecommendation(
        sleeve_code="ROCKET_10_25",
        sleeve_title_vi="NGĂN 1 — MŨI GIÁO TÊN LỬA SĂN ĐẠI SÓNG >10%–25% (68% Vốn)",
        allocation_pct=68.0,
        allocated_budget_vnd=round(rocket_sizing_ref, 0),
        symbol=r_sym,
        company_name=r_comp,
        exchange=r_exch,
        sector=r_sec,
        actionable=bool(r_qty_live >= 1),
        recommended_shares=r_qty_ref,
        entry_price_vnd=round(r_px, 0),
        stop_loss_vnd=r_sl,
        take_profit_target_vnd=r_tp,
        expected_gain_pct=round(r_gain_pct, 1),
        daily_atr_pct=round(r_atr, 2),
        super_surge_10pct_prob_pct=round(r_sup10, 1),
        calibrated_win_prob_pct=round(r_win, 1),
        exit_rule_vi="Cấm bán non dưới +10%! Lãi +4.5% dời STOP về hòa vốn (+0.8%) gồng tới +13%..+22%; quá 5 phiên đi ngang < +3% trảm ngay (Time-Stop).",
        rationale_vi=(
            f"Sàn {r_exch.value} biên rộng · Độ nhạy ATR {r_atr:.2f}%/ngày · "
            f"AI dự báo xác suất nổ >=+10% đạt {r_sup10:.1f}% (Thắng T+2.5: {r_win:.1f}%)."
        ),
    )

    reserve_rec = BarbellSleeveRecommendation(
        sleeve_code="INCOME_RESERVE",
        sleeve_title_vi="NGĂN 2 — KHOẢN DỰ PHÒNG NUÔI QUÂN & ĂN LẮT NHẮT +3.6%..+5% (32% Vốn)",
        allocation_pct=32.0,
        allocated_budget_vnd=round(reserve_sizing_ref, 0),
        symbol=s_sym,
        company_name=s_comp,
        exchange=s_exch,
        sector=s_sec,
        actionable=bool(s_qty_live >= 1),
        recommended_shares=s_qty_ref,
        entry_price_vnd=round(s_px, 0),
        stop_loss_vnd=s_sl,
        take_profit_target_vnd=s_tp,
        expected_gain_pct=round(s_gain_pct, 1),
        daily_atr_pct=round(s_atr, 2),
        super_surge_10pct_prob_pct=round(s_sup10, 1),
        calibrated_win_prob_pct=round(s_win, 1),
        exit_rule_vi="Hàng về T+2.5 lãi chạm +3.6%..+5.0% là CHỐT LỜI ĐÚT TÚI NGAY LẬP TỨC & xoay vòng mới trong 60 giây (hoặc làm đạn bắt đáy khi thị trường hoảng loạn).",
        rationale_vi=(
            f"Cổ phiếu thanh khoản bền ({s_exch.value}) · Xác suất thắng T+2.5 cao {s_win:.1f}% · "
            f"Biên dao động êm {s_atr:.2f}%/ngày chuyên đánh nhanh thu tiền mặt đều đặn."
        ),
    )

    sum_vi = (
        f"Chiến lược Tạ Đôi v14.0: Chia {eff_total:,.0f}đ thành 68% Mũi Giáo Tên Lửa ({rocket_rec.symbol} săn +{rocket_rec.expected_gain_pct:.1f}%) "
        f"+ 32% Khoản Dự Phòng Nuôi Quân ({reserve_rec.symbol} ăn nhanh +{reserve_rec.expected_gain_pct:.1f}% đút túi xoay vòng liên tục)."
    )

    return BarbellDualSleevePlan(
        total_nav_or_budget_vnd=round(eff_total, 0),
        available_cash_vnd=round(available_cash_vnd, 0),
        rocket_target_pct=68.0,
        reserve_target_pct=32.0,
        rocket_current_deployed_vnd=round(rocket_deployed, 0),
        reserve_current_deployed_vnd=round(reserve_deployed, 0),
        rocket_remaining_budget_vnd=round(rocket_rem, 0),
        reserve_remaining_budget_vnd=round(reserve_rem, 0),
        next_priority_sleeve=next_prio,
        rocket_sleeve=rocket_rec,
        reserve_sleeve=reserve_rec,
        strategy_summary_vi=sum_vi,
    )
