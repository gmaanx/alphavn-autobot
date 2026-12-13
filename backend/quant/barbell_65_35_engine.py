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


SleeveCode = Literal["MOONSHOT_50_PLUS", "ROCKET_10_25", "INCOME_RESERVE"]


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
    moonshot_50pct_prob_pct: float = 16.0
    calibrated_win_prob_pct: float
    expected_ev_per_share_vnd: float = 0.0
    exit_rule_vi: str
    rationale_vi: str


class DynamicCashOrderLeg(BaseModel):
    sleeve_code: SleeveCode
    sleeve_badge_vi: str
    symbol: str
    exchange: Exchange
    shares: int
    entry_price_vnd: float
    estimated_cost_vnd: float
    share_of_available_cash_pct: float
    take_profit_target_vnd: float
    stop_loss_vnd: float
    target_gain_pct: float
    expected_profit_at_target_vnd: float
    risk_adjusted_ev_vnd: float


class DynamicResidualCashPlan(BaseModel):
    available_cash_vnd: float
    market_regime_mode_vi: str
    ai_moonshot_weight_pct: float
    ai_rocket_weight_pct: float
    ai_reserve_weight_pct: float
    optimal_legs: list[DynamicCashOrderLeg]
    total_deployed_from_cash_vnd: float
    cash_utilization_pct: float
    unallocated_crumbs_vnd: float
    total_expected_profit_at_targets_vnd: float
    total_risk_adjusted_ev_vnd: float
    min_cash_for_next_share_vnd: float
    cheapest_viable_symbol: str
    ai_explanation_vi: str


class BarbellDualSleevePlan(BaseModel):
    total_nav_or_budget_vnd: float
    available_cash_vnd: float
    moonshot_target_pct: float = 28.0
    rocket_target_pct: float = 42.0
    reserve_target_pct: float = 30.0
    moonshot_current_deployed_vnd: float = 0.0
    rocket_current_deployed_vnd: float = 0.0
    reserve_current_deployed_vnd: float = 0.0
    moonshot_remaining_budget_vnd: float = 0.0
    rocket_remaining_budget_vnd: float = 0.0
    reserve_remaining_budget_vnd: float = 0.0
    next_priority_sleeve: SleeveCode = "ROCKET_10_25"
    moonshot_sleeve: BarbellSleeveRecommendation
    rocket_sleeve: BarbellSleeveRecommendation
    reserve_sleeve: BarbellSleeveRecommendation
    ai_residual_cash_plan: DynamicResidualCashPlan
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
                val_s = str(v)
                if val_s == "MOONSHOT_50_PLUS":
                    out[str(k).upper()] = "MOONSHOT_50_PLUS"
                elif val_s == "INCOME_RESERVE":
                    out[str(k).upper()] = "INCOME_RESERVE"
                else:
                    out[str(k).upper()] = "ROCKET_10_25"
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


def _size_shares_for_sleeve(budget_vnd: float, entry_px: float, allow_odd_lot: bool = False) -> int:
    if budget_vnd <= 0 or entry_px <= 0:
        return 0
    unit_cost = entry_px * 1.0022
    raw_qty = int((budget_vnd * 0.992) // unit_cost)
    if raw_qty >= BOARD_LOT_SIZE:
        return round_lot_quantity(raw_qty, BOARD_LOT_SIZE)
    if allow_odd_lot and raw_qty >= 1:
        return min(99, raw_qty)
    return 0


def _compute_dynamic_ai_weights(
    vnindex_df: pd.DataFrame | None,
    top_moon_prob: float,
    top_sup10_prob: float,
    top_res_win: float,
) -> tuple[float, float, float, str]:
    vni_bull = True
    vni_mom_20 = 0.0
    if vnindex_df is not None and len(vnindex_df) >= 25:
        vc = vnindex_df["close"].to_numpy(dtype=float)
        ema20_v = float(pd.Series(vc).ewm(span=20, adjust=False).mean().iloc[-1])
        vni_bull = bool(vc[-1] >= ema20_v * 0.995)
        vni_mom_20 = float(vc[-1] / max(1.0, vc[-21]) - 1.0)

    u_moon = max(0.08, (top_moon_prob / 100.0) * 0.58 * (1.22 if vni_bull else 0.72) + max(0.0, vni_mom_20 * 1.5))
    u_rock = max(0.14, (top_sup10_prob / 100.0) * 0.46 * (1.10 if vni_bull else 0.88))
    u_res = max(0.12, (top_res_win / 100.0) * 0.34 * (0.92 if vni_bull else 1.38))

    tot_u = u_moon + u_rock + u_res
    w_m = round(float(np.clip(u_moon / tot_u * 100.0, 15.0, 42.0)), 1)
    w_s = round(float(np.clip(u_res / tot_u * 100.0, 20.0, 48.0)), 1)
    w_r = round(max(20.0, 100.0 - w_m - w_s), 1)
    norm = w_m + w_r + w_s
    w_m = round(w_m / norm * 100.0, 1)
    w_r = round(w_r / norm * 100.0, 1)
    w_s = round(100.0 - w_m - w_r, 1)

    if vni_bull and vni_mom_20 >= 0.015:
        mode_vi = f"TẤN CÔNG ĐẠI SÓNG (AI dồn {w_m:.0f}% Siêu Đột Biến >50% · {w_r:.0f}% Tên Lửa >10% · {w_s:.0f}% Dự Phòng)"
    elif vni_bull:
        mode_vi = f"CÂN BẰNG TỐI ƯU KELLY (AI chia {w_m:.0f}% Siêu Sóng >50% · {w_r:.0f}% Tên Lửa >10% · {w_s:.0f}% Dự Phòng)"
    else:
        mode_vi = f"THỦ PHẢN CÔNG THÔNG MINH (AI nâng {w_s:.0f}% Dự Phòng Ăn Nhanh · {w_r:.0f}% Tên Lửa · {w_m:.0f}% Hạt Giống >50%)"
    return w_m, w_r, w_s, mode_vi


def _solve_ai_residual_cash_knapsack(
    available_cash_vnd: float,
    moon_rec: BarbellSleeveRecommendation,
    rock_rec: BarbellSleeveRecommendation,
    res_rec: BarbellSleeveRecommendation,
    micro_sweeper_cand: tuple[str, Exchange, float, float, float] | None,
    w_moon_pct: float,
    w_rock_pct: float,
    w_res_pct: float,
    moon_gap: float,
    rock_gap: float,
    res_gap: float,
    regime_mode_vi: str,
    total_nav_vnd: float = 20_000_000.0,
    allow_odd_lot_new_buy: bool = False,
) -> DynamicResidualCashPlan:
    cash = max(0.0, float(available_cash_vnd))
    candidates: list[tuple[SleeveCode, str, str, Exchange, float, float, float, float, float, float]] = []

    def _add_rec(rec: BarbellSleeveRecommendation, badge: str, gap_vnd: float, target_w: float) -> None:
        if rec.entry_price_vnd <= 0:
            return
        unit_c = rec.entry_price_vnd * 1.0022
        gap_boost = 1.25 if gap_vnd >= unit_c * 0.8 else 0.88
        ev_sh = max(rec.entry_price_vnd * 0.012, rec.expected_ev_per_share_vnd or 0.0) * gap_boost * (0.7 + target_w / 100.0)
        tp_gain_sh = max(0.0, rec.take_profit_target_vnd - rec.entry_price_vnd)
        candidates.append(
            (
                rec.sleeve_code,
                badge,
                rec.symbol,
                rec.exchange,
                rec.entry_price_vnd,
                unit_c,
                rec.take_profit_target_vnd,
                rec.stop_loss_vnd,
                tp_gain_sh,
                ev_sh,
            )
        )

    _add_rec(moon_rec, "NẤC 3: SIÊU ĐỘT BIẾN >50%", moon_gap, w_moon_pct)
    if rock_rec.symbol != moon_rec.symbol:
        _add_rec(rock_rec, "NẤC 2: TÊN LỬA >10%–25%", rock_gap, w_rock_pct)
    if res_rec.symbol not in (moon_rec.symbol, rock_rec.symbol):
        _add_rec(res_rec, "NẤC 1: DỰ PHÒNG +3.6%–5%", res_gap, w_res_pct)

    if not allow_odd_lot_new_buy:
        g1_focused = [c for c in candidates if 12_000.0 <= c[4] <= 40_000.0] or candidates
        g1_focused.sort(key=lambda c: c[9] / max(1.0, c[5]), reverse=True)
        max_positions = 2 if total_nav_vnd < 20_000_000.0 else 3
        chosen_Pool = g1_focused[:max_positions]
        min_lot100_cost = min((c[5] * BOARD_LOT_SIZE for c in chosen_Pool), default=1_200_000.0)
        cheapest_sym_g1 = min(chosen_Pool, key=lambda c: c[5])[2] if chosen_Pool else "HPG"
        legs_g1: list[DynamicCashOrderLeg] = []
        rem_g1 = cash
        tot_dep_g1 = 0.0
        tot_tp_g1 = 0.0
        tot_ev_g1 = 0.0
        for item_c in chosen_Pool:
            slv_code, badge, sym, exch, px, unit_c, tp_px, sl_px, tp_gain_sh, ev_sh = item_c
            lot100_cost = unit_c * BOARD_LOT_SIZE
            if rem_g1 < lot100_cost:
                continue
            lots_cnt = int(rem_g1 // lot100_cost) if len(chosen_Pool) == 1 or total_nav_vnd < 6_000_000.0 else max(1, int((rem_g1 * 0.60) // lot100_cost))
            q_g1 = lots_cnt * BOARD_LOT_SIZE
            if q_g1 * unit_c > rem_g1:
                q_g1 = int(rem_g1 // lot100_cost) * BOARD_LOT_SIZE
            if q_g1 < BOARD_LOT_SIZE:
                continue
            leg_cost = q_g1 * unit_c
            leg_tp_prof = q_g1 * tp_gain_sh - leg_cost * 0.0020
            leg_ev = q_g1 * ev_sh
            gain_pct = ((tp_px - px) / max(1.0, px)) * 100.0
            rem_g1 -= leg_cost
            tot_dep_g1 += leg_cost
            tot_tp_g1 += max(0.0, leg_tp_prof)
            tot_ev_g1 += max(0.0, leg_ev)
            legs_g1.append(
                DynamicCashOrderLeg(
                    sleeve_code=slv_code,
                    sleeve_badge_vi=f"LÔ CHẴN G1 ({badge})",
                    symbol=sym,
                    exchange=exch,
                    shares=q_g1,
                    entry_price_vnd=round(px, 0),
                    estimated_cost_vnd=round(leg_cost, 0),
                    share_of_available_cash_pct=round(leg_cost / max(1.0, cash) * 100.0, 1),
                    take_profit_target_vnd=round(tp_px, 0),
                    stop_loss_vnd=round(sl_px, 0),
                    target_gain_pct=round(gain_pct, 1),
                    expected_profit_at_target_vnd=round(max(0.0, leg_tp_prof), 0),
                    risk_adjusted_ev_vnd=round(max(0.0, leg_ev), 0),
                )
            )
            if total_nav_vnd < 20_000_000.0 and len(legs_g1) >= 2:
                break

        if not legs_g1 and chosen_Pool:
            slv_code, badge, sym, exch, px, unit_c, tp_px, sl_px, tp_gain_sh, ev_sh = chosen_Pool[0]
            target_cost = BOARD_LOT_SIZE * unit_c
            gain_pct = ((tp_px - px) / max(1.0, px)) * 100.0
            tp_prof_100 = max(0.0, BOARD_LOT_SIZE * tp_gain_sh - target_cost * 0.0020)
            legs_g1.append(
                DynamicCashOrderLeg(
                    sleeve_code=slv_code,
                    sleeve_badge_vi="ĐÍCH GOM ĐỦ 1 LÔ CHẴN 100 CP G1 (KHÓA LÔ LẺ G4)",
                    symbol=sym,
                    exchange=exch,
                    shares=BOARD_LOT_SIZE,
                    entry_price_vnd=round(px, 0),
                    estimated_cost_vnd=round(target_cost, 0),
                    share_of_available_cash_pct=0.0,
                    take_profit_target_vnd=round(tp_px, 0),
                    stop_loss_vnd=round(sl_px, 0),
                    target_gain_pct=round(gain_pct, 1),
                    expected_profit_at_target_vnd=round(tp_prof_100, 0),
                    risk_adjusted_ev_vnd=round(max(0.0, BOARD_LOT_SIZE * ev_sh), 0),
                )
            )
            shortfall_g1 = max(0.0, target_cost - cash)
            expl_wait = (
                f"Chế độ Chống Phân Mảnh Vốn Nhỏ v23.0 (Khóa mua mới lô lẻ G4): Dồn mục tiêu vào đúng 100 cp {sym} bảng G1 "
                f"(~{target_cost:,.0f} đ — còn thiếu {shortfall_g1:,.0f} đ so với tiền mặt {cash:,.0f} đ)."
            )
            return DynamicResidualCashPlan(
                available_cash_vnd=round(cash, 0),
                market_regime_mode_vi=regime_mode_vi,
                ai_moonshot_weight_pct=w_moon_pct,
                ai_rocket_weight_pct=w_rock_pct,
                ai_reserve_weight_pct=w_res_pct,
                optimal_legs=legs_g1,
                total_deployed_from_cash_vnd=0.0,
                cash_utilization_pct=0.0,
                unallocated_crumbs_vnd=round(cash, 0),
                total_expected_profit_at_targets_vnd=round(tp_prof_100, 0),
                total_risk_adjusted_ev_vnd=round(max(0.0, BOARD_LOT_SIZE * ev_sh), 0),
                min_cash_for_next_share_vnd=round(min_lot100_cost, 0),
                cheapest_viable_symbol=cheapest_sym_g1,
                ai_explanation_vi=expl_wait,
            )

        crumbs_g1 = max(0.0, cash - tot_dep_g1)
        util_g1 = (tot_dep_g1 / cash * 100.0) if cash > 0 else 0.0
        desc_g1 = " + ".join(f"{lg.shares} cp {lg.symbol} (~{lg.estimated_cost_vnd:,.0f}đ)" for lg in legs_g1)
        return DynamicResidualCashPlan(
            available_cash_vnd=round(cash, 0),
            market_regime_mode_vi=regime_mode_vi,
            ai_moonshot_weight_pct=w_moon_pct,
            ai_rocket_weight_pct=w_rock_pct,
            ai_reserve_weight_pct=w_res_pct,
            optimal_legs=legs_g1,
            total_deployed_from_cash_vnd=round(tot_dep_g1, 0),
            cash_utilization_pct=round(util_g1, 1),
            unallocated_crumbs_vnd=round(crumbs_g1, 0),
            total_expected_profit_at_targets_vnd=round(tot_tp_g1, 0),
            total_risk_adjusted_ev_vnd=round(tot_ev_g1, 0),
            min_cash_for_next_share_vnd=round(min_lot100_cost, 0),
            cheapest_viable_symbol=cheapest_sym_g1,
            ai_explanation_vi=(
                f"Chế độ Dồn Vốn Lô Chẵn G1 v23.0 (Tối đa 1–2 vị thế thanh khoản >=30 tỷ): {desc_g1} | "
                f"Sử dụng {util_g1:.1f}% tiền mặt (dư bảo toàn {crumbs_g1:,.0f} đ)."
            ),
        )

    min_unit_among_3 = min((c[5] for c in candidates), default=15_000.0)
    cheapest_sym = min(candidates, key=lambda c: c[5])[2] if candidates else "AAS"
    min_cash_needed = min_unit_among_3

    if micro_sweeper_cand is not None:
        ms_sym, ms_exch, ms_px, ms_sup10, ms_win = micro_sweeper_cand
        ms_unit = ms_px * 1.0022
        if ms_unit < min_cash_needed:
            min_cash_needed = ms_unit
            cheapest_sym = ms_sym
        if cash < min_unit_among_3 and cash >= ms_unit and ms_sym not in {c[2] for c in candidates}:
            ms_tp = round_price_to_tick(ms_px * (1.18 if ms_exch != Exchange.HOSE else 1.135), ms_exch, direction="up")
            ms_sl = round_price_to_tick(ms_px * 0.94, ms_exch, direction="down")
            ms_ev = ms_px * max(0.02, (ms_sup10 / 100.0) * 0.14 + (ms_win / 100.0) * 0.04 - 0.025)
            candidates.append(
                (
                    "ROCKET_10_25",
                    "VÉT TIỀN LẺ SĂN SÓNG >10%",
                    ms_sym,
                    ms_exch,
                    ms_px,
                    ms_unit,
                    ms_tp,
                    ms_sl,
                    max(0.0, ms_tp - ms_px),
                    ms_ev,
                )
            )

    affordable = [c for c in candidates if c[5] <= cash]
    if not affordable:
        shortfall = max(0.0, min_cash_needed - cash)
        expl = (
            f"Tiền mặt còn sót lại ({cash:,.0f} đ) hiện nhỏ hơn giá 1 cổ phiếu chất lượng thấp nhất vượt chuẩn an toàn "
            f"({cheapest_sym} ~ {min_cash_needed:,.0f} đ/cp — còn thiếu {shortfall:,.0f} đ). "
            f"AI tự động bảo toàn khoản lẻ {cash:,.0f} đ này để cộng dồn ngay vào tiền bán chốt lời khi cổ phiếu T+2.5 về ví!"
        )
        return DynamicResidualCashPlan(
            available_cash_vnd=round(cash, 0),
            market_regime_mode_vi=regime_mode_vi,
            ai_moonshot_weight_pct=w_moon_pct,
            ai_rocket_weight_pct=w_rock_pct,
            ai_reserve_weight_pct=w_res_pct,
            optimal_legs=[],
            total_deployed_from_cash_vnd=0.0,
            cash_utilization_pct=0.0,
            unallocated_crumbs_vnd=round(cash, 0),
            total_expected_profit_at_targets_vnd=0.0,
            total_risk_adjusted_ev_vnd=0.0,
            min_cash_for_next_share_vnd=round(min_cash_needed, 0),
            cheapest_viable_symbol=cheapest_sym,
            ai_explanation_vi=expl,
        )

    k_len = len(affordable)
    max_q = [min(45, int(cash // c[5])) for c in affordable]

    best_score = -1e18
    best_counts = [0] * k_len

    if cash <= 650_000.0 and k_len <= 3:
        ranges = [range(mq + 1) for mq in max_q]
        if k_len == 1:
            combos = [(i,) for i in ranges[0]]
        elif k_len == 2:
            combos = [(i, j) for i in ranges[0] for j in ranges[1]]
        else:
            combos = [(i, j, l_idx) for i in ranges[0] for j in ranges[1] for l_idx in ranges[2]]

        for qtys in combos:
            tot_cost = sum(qtys[idx] * affordable[idx][5] for idx in range(k_len))
            if tot_cost <= 0 or tot_cost > cash:
                continue
            active_legs = sum(1 for q in qtys if q > 0)
            conc_utility = 0.0
            for idx in range(k_len):
                q = qtys[idx]
                if q <= 0:
                    continue
                conc_utility += (q ** 0.93) * affordable[idx][9] * (affordable[idx][5] / 10_000.0) ** 0.05
            div_bonus = 1.0 + (0.08 * (active_legs - 1) if cash >= 42_000.0 else 0.0)
            util_bonus = 1.0 + 0.06 * (tot_cost / max(1.0, cash))
            total_u = conc_utility * div_bonus * util_bonus
            if total_u > best_score:
                best_score = total_u
                best_counts = list(qtys)
    else:
        rem = cash
        targets = [w_moon_pct / 100.0, w_rock_pct / 100.0, w_res_pct / 100.0]
        for idx in range(k_len):
            w_share = targets[idx] if idx < len(targets) else (1.0 / k_len)
            alloc_i = min(rem, cash * w_share)
            q_i = _size_shares_for_sleeve(alloc_i, affordable[idx][4], allow_odd_lot=True)
            if q_i * affordable[idx][5] <= rem:
                best_counts[idx] = q_i
                rem -= q_i * affordable[idx][5]
        cheapest_idx = min(range(k_len), key=lambda ix: affordable[ix][5])
        extra_q = int(rem // affordable[cheapest_idx][5])
        if extra_q > 0 and (best_counts[cheapest_idx] + extra_q) < 100:
            best_counts[cheapest_idx] += extra_q

    legs: list[DynamicCashOrderLeg] = []
    tot_dep = 0.0
    tot_tp_profit = 0.0
    tot_ev = 0.0
    for idx, q in enumerate(best_counts):
        if q <= 0:
            continue
        slv_code, badge, sym, exch, px, unit_c, tp_px, sl_px, tp_gain_sh, ev_sh = affordable[idx]
        leg_cost = q * unit_c
        leg_tp_prof = q * tp_gain_sh - leg_cost * 0.0016
        leg_ev = q * ev_sh
        gain_pct = ((tp_px - px) / max(1.0, px)) * 100.0
        tot_dep += leg_cost
        tot_tp_profit += max(0.0, leg_tp_prof)
        tot_ev += max(0.0, leg_ev)
        legs.append(
            DynamicCashOrderLeg(
                sleeve_code=slv_code,
                sleeve_badge_vi=badge,
                symbol=sym,
                exchange=exch,
                shares=q,
                entry_price_vnd=round(px, 0),
                estimated_cost_vnd=round(leg_cost, 0),
                share_of_available_cash_pct=round(leg_cost / max(1.0, cash) * 100.0, 1),
                take_profit_target_vnd=round(tp_px, 0),
                stop_loss_vnd=round(sl_px, 0),
                target_gain_pct=round(gain_pct, 1),
                expected_profit_at_target_vnd=round(max(0.0, leg_tp_prof), 0),
                risk_adjusted_ev_vnd=round(max(0.0, leg_ev), 0),
            )
        )

    legs.sort(key=lambda x: x.risk_adjusted_ev_vnd, reverse=True)
    crumbs = max(0.0, cash - tot_dep)
    util_pct = (tot_dep / cash * 100.0) if cash > 0 else 0.0
    leg_desc = " + ".join(
        f"{lg.shares} cp {lg.symbol} ({lg.sleeve_badge_vi} · ~{lg.estimated_cost_vnd:,.0f}đ → mục tiêu +{lg.target_gain_pct:.1f}%)"
        for lg in legs
    )
    expl = (
        f"Từ đúng {cash:,.0f} đ tiền mặt khả dụng, AI giải bài toán Quy hoạch nguyên Kelly chọn giỏ tối ưu: {leg_desc} | "
        f"Sử dụng {util_pct:.1f}% tiền mặt (dư lẻ {crumbs:,.0f} đ), tổng lãi mục tiêu kỳ vọng +{tot_tp_profit:,.0f} đ."
    )
    return DynamicResidualCashPlan(
        available_cash_vnd=round(cash, 0),
        market_regime_mode_vi=regime_mode_vi,
        ai_moonshot_weight_pct=w_moon_pct,
        ai_rocket_weight_pct=w_rock_pct,
        ai_reserve_weight_pct=w_res_pct,
        optimal_legs=legs,
        total_deployed_from_cash_vnd=round(tot_dep, 0),
        cash_utilization_pct=round(util_pct, 1),
        unallocated_crumbs_vnd=round(crumbs, 0),
        total_expected_profit_at_targets_vnd=round(tot_tp_profit, 0),
        total_risk_adjusted_ev_vnd=round(tot_ev, 0),
        min_cash_for_next_share_vnd=round(min_cash_needed, 0),
        cheapest_viable_symbol=cheapest_sym,
        ai_explanation_vi=expl,
    )


def build_barbell_dual_sleeve_plan(
    total_budget_vnd: float,
    available_cash_vnd: float,
    bars_by_symbol: dict[str, pd.DataFrame],
    meta_by_symbol: dict[str, tuple[Exchange, str, str]],
    vnindex_df: pd.DataFrame | None = None,
    current_holdings: list[TickerHoldingBreakdown] | None = None,
    state_store: SQLiteStateStore | None = None,
    market_intel: MarketIntelligenceService | None = None,
    allow_odd_lot_new_buy: bool = False,
) -> BarbellDualSleevePlan:
    eff_total = max(total_budget_vnd, available_cash_vnd, 50_000.0)
    sleeve_map = load_holding_sleeve_map(state_store)
    holdings = current_holdings or []
    held_syms = {h.symbol.upper() for h in holdings if h.total_qty > 0}

    exch_map = {
        sym: meta_by_symbol.get(sym, (Exchange.HOSE, sym, "Cổ phiếu VN"))[0]
        for sym in bars_by_symbol
        if sym != "VNINDEX"
    }
    preds = GLOBAL_PANEL_STACKER.predict_universe_batch(bars_by_symbol, exch_map, vnindex_df=vnindex_df)
    board_map = market_intel.fetch_live_price_board_sync(list(exch_map.keys())[:200]) if market_intel is not None else {}

    top_moon_p = max((p.moonshot_50pct_prob_pct for p in preds.values()), default=32.0)
    top_sup10_p = max((p.super_surge_10pct_prob_pct for p in preds.values()), default=45.0)
    top_res_w = max((p.calibrated_win_prob_pct for p in preds.values()), default=58.0)

    w_moon_pct, w_rock_pct, w_res_pct, regime_mode_vi = _compute_dynamic_ai_weights(
        vnindex_df=vnindex_df,
        top_moon_prob=top_moon_p,
        top_sup10_prob=top_sup10_p,
        top_res_win=top_res_w,
    )

    moon_deployed = 0.0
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
                assigned = "ROCKET_10_25" if atr_h >= 2.25 or h.exchange != Exchange.HOSE else "INCOME_RESERVE"
            else:
                assigned = "ROCKET_10_25"
        if assigned == "MOONSHOT_50_PLUS":
            moon_deployed += h.market_value_vnd
        elif assigned == "INCOME_RESERVE":
            reserve_deployed += h.market_value_vnd
        else:
            rocket_deployed += h.market_value_vnd

    moon_cap_target = eff_total * (w_moon_pct / 100.0)
    rocket_cap_target = eff_total * (w_rock_pct / 100.0)
    reserve_cap_target = eff_total * (w_res_pct / 100.0)

    moon_gap = max(0.0, moon_cap_target - moon_deployed)
    rocket_gap = max(0.0, rocket_cap_target - rocket_deployed)
    reserve_gap = max(0.0, reserve_cap_target - reserve_deployed)
    gap_sum = moon_gap + rocket_gap + reserve_gap

    if gap_sum > 0 and available_cash_vnd > 0:
        moon_rem = available_cash_vnd * (moon_gap / gap_sum)
        rocket_rem = available_cash_vnd * (rocket_gap / gap_sum)
        reserve_rem = max(0.0, available_cash_vnd - moon_rem - rocket_rem)
    else:
        moon_rem = available_cash_vnd * (w_moon_pct / 100.0)
        rocket_rem = available_cash_vnd * (w_rock_pct / 100.0)
        reserve_rem = max(0.0, available_cash_vnd - moon_rem - rocket_rem)

    moon_sizing_ref = max(moon_rem, moon_cap_target if moon_rem < 12_000.0 else moon_rem)
    rocket_sizing_ref = max(rocket_rem, rocket_cap_target if rocket_rem < 12_000.0 else rocket_rem)
    reserve_sizing_ref = max(reserve_rem, reserve_cap_target if reserve_rem < 12_000.0 else reserve_rem)

    moon_cands: list[tuple[float, str, float, float, float, float, float]] = []
    rocket_cands: list[tuple[float, str, float, float, float, float, float]] = []
    reserve_cands: list[tuple[float, str, float, float, float, float, float]] = []
    micro_cands: list[tuple[float, str, Exchange, float, float, float]] = []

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
        if last_px < 4_200.0:
            continue
        avg_val_20 = float(np.mean(c[-20:] * v[-20:]))
        if avg_val_20 < 800_000_000.0 and len(bars_by_symbol) > 25:
            continue
        if eff_total < 20_000_000.0 and not allow_odd_lot_new_buy and len(bars_by_symbol) > 12:
            if not (12_000.0 <= last_px <= 40_000.0 and avg_val_20 >= 30_000_000_000.0):
                continue

        exch, _, _ = meta_by_symbol.get(sym, (Exchange.HOSE, sym, "Cổ phiếu VN"))
        p_ml = preds.get(sym)
        sup10_p = p_ml.super_surge_10pct_prob_pct if p_ml else 25.0
        moon50_p = p_ml.moonshot_50pct_prob_pct if p_ml else 18.0
        cal_win = p_ml.calibrated_win_prob_pct if p_ml else 54.0
        atr_pct = p_ml.daily_atr_pct if p_ml else float(np.mean((h[-14:] - l[-14:]) / np.maximum(1.0, c[-14:])) * 100.0)

        ema20 = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(pd.Series(c).ewm(span=50, adjust=False).mean().iloc[-1])
        vol_ratio = float(v[-1] / (np.mean(v[-20:]) + 1.0))
        hi60 = float(np.max(h[-min(60, len(h)) :]))
        lo60 = float(np.min(l[-min(60, len(l)) :]))
        pos60 = (last_px - lo60) / max(1.0, hi60 - lo60)
        max_8d_hist = float(np.max((h[-35:] - c[-40:-5]) / np.maximum(1.0, c[-40:-5])) * 100.0) if len(c) >= 45 else 8.0

        if last_px >= ema50 * 0.95 and cal_win >= 51.0:
            micro_cands.append((0.5 * sup10_p + 0.5 * cal_win, sym, exch, last_px, sup10_p, cal_win))

        exch_moon_bonus = 10.5 if exch == Exchange.UPCOM else (7.0 if exch == Exchange.HNX else 2.0)
        moon_ok = (atr_pct >= 2.35 or exch != Exchange.HOSE or max_8d_hist >= 11.0) and last_px >= ema50 * 0.96 and pos60 >= 0.42
        afford_moon = last_px * 1.005 <= max(moon_sizing_ref, eff_total * 0.45)
        if moon_ok and afford_moon:
            m_score = (
                0.48 * moon50_p
                + 0.24 * sup10_p
                + 0.16 * cal_win
                + min(15.0, atr_pct * 2.8)
                + exch_moon_bonus
                + (5.0 if pos60 >= 0.72 and vol_ratio >= 1.25 else 0.0)
            )
            moon_cands.append((m_score, sym, last_px, atr_pct, sup10_p, moon50_p, cal_win))

        exch_rocket_bonus = 8.0 if exch == Exchange.UPCOM else (5.5 if exch == Exchange.HNX else 0.0)
        high_beta_ok = atr_pct >= 2.20 or max_8d_hist >= 9.5 or exch != Exchange.HOSE
        afford_rocket = last_px * 1.005 <= max(rocket_sizing_ref, eff_total * 0.50)
        if high_beta_ok and afford_rocket and last_px >= ema50 * 0.94:
            r_score = (
                0.44 * sup10_p
                + 0.26 * cal_win
                + 0.12 * moon50_p
                + min(15.0, atr_pct * 3.0)
                + exch_rocket_bonus
                + (4.5 if vol_ratio >= 1.2 and c[-1] >= c[-2] else 0.0)
                + (3.0 if last_px >= ema20 else -2.0)
            )
            rocket_cands.append((r_score, sym, last_px, atr_pct, sup10_p, moon50_p, cal_win))

        afford_res = last_px * 1.005 <= max(reserve_sizing_ref, eff_total * 0.45)
        steady_ok = 1.25 <= atr_pct <= 3.8 and last_px >= ema20 * 0.97 and ema20 >= ema50 * 0.98
        if afford_res and steady_ok:
            s_score = (
                0.58 * cal_win
                + 0.22 * (p_ml.conformal_lower_90_pct if p_ml else 45.0)
                + (5.0 if 1.5 <= atr_pct <= 2.9 else 1.5)
                + (3.5 if b_snap and b_snap.whale_lot_asymmetry_ratio >= 1.15 else 0.0)
            )
            reserve_cands.append((s_score, sym, last_px, atr_pct, sup10_p, moon50_p, cal_win))

    moon_cands.sort(key=lambda x: x[0], reverse=True)
    rocket_cands.sort(key=lambda x: x[0], reverse=True)
    reserve_cands.sort(key=lambda x: x[0], reverse=True)
    micro_cands.sort(key=lambda x: (x[3], -x[0]))
    best_micro = (micro_cands[0][1], micro_cands[0][2], micro_cands[0][3], micro_cands[0][4], micro_cands[0][5]) if micro_cands else None

    if moon_cands:
        _, m_sym, m_px, m_atr, m_sup10, m_moon50, m_win = moon_cands[0]
    else:
        m_sym = next((s for s in exch_map if s not in held_syms), "HPG")
        m_px = float(bars_by_symbol[m_sym]["close"].iloc[-1]) if m_sym in bars_by_symbol else 18_000.0
        m_atr, m_sup10, m_moon50, m_win = 3.2, 42.0, 36.0, 57.0

    m_exch, m_comp, m_sec = meta_by_symbol.get(m_sym, (Exchange.HOSE, m_sym, "Siêu Cổ Chu Kỳ"))
    m_tp_mult = 1.68 if m_exch == Exchange.UPCOM else (1.58 if m_exch == Exchange.HNX else 1.52)
    m_tp = round_price_to_tick(m_px * m_tp_mult, m_exch, direction="up")
    m_sl = round_price_to_tick(m_px * 0.925, m_exch, direction="down")
    m_qty_live = _size_shares_for_sleeve(moon_rem, m_px, allow_odd_lot=allow_odd_lot_new_buy)
    m_qty_ref = m_qty_live if m_qty_live > 0 else max(BOARD_LOT_SIZE, _size_shares_for_sleeve(moon_sizing_ref, m_px, allow_odd_lot=allow_odd_lot_new_buy))
    m_gain_pct = ((m_tp - m_px) / max(1.0, m_px)) * 100.0
    m_ev_sh = m_px * max(0.025, 0.55 * (m_moon50 / 100.0) * (m_gain_pct / 100.0) + 0.45 * (m_sup10 / 100.0) * 0.16 - (1.0 - m_win / 100.0) * 0.065)

    rock_filtered = [x for x in rocket_cands if x[1] != m_sym] or rocket_cands
    if rock_filtered:
        _, r_sym, r_px, r_atr, r_sup10, r_moon50, r_win = rock_filtered[0]
    else:
        r_sym = next((s for s in exch_map if s != m_sym and s not in held_syms), "SSI")
        r_px = float(bars_by_symbol[r_sym]["close"].iloc[-1]) if r_sym in bars_by_symbol else 20_000.0
        r_atr, r_sup10, r_moon50, r_win = 2.8, 38.0, 24.0, 58.0

    r_exch, r_comp, r_sec = meta_by_symbol.get(r_sym, (Exchange.HOSE, r_sym, "Cổ phiếu Nhạy Sóng"))
    r_tp_mult = 1.22 if r_exch == Exchange.UPCOM else (1.165 if r_exch == Exchange.HNX else 1.135)
    r_tp = round_price_to_tick(r_px * r_tp_mult, r_exch, direction="up")
    r_sl = round_price_to_tick(r_px * 0.945, r_exch, direction="down")
    r_qty_live = _size_shares_for_sleeve(rocket_rem, r_px, allow_odd_lot=allow_odd_lot_new_buy)
    r_qty_ref = r_qty_live if r_qty_live > 0 else max(BOARD_LOT_SIZE, _size_shares_for_sleeve(rocket_sizing_ref, r_px, allow_odd_lot=allow_odd_lot_new_buy))
    r_gain_pct = ((r_tp - r_px) / max(1.0, r_px)) * 100.0
    r_ev_sh = r_px * max(0.020, (r_sup10 / 100.0) * (r_gain_pct / 100.0) + (r_win / 100.0) * 0.045 - (1.0 - r_win / 100.0) * 0.055)

    res_filtered = [x for x in reserve_cands if x[1] not in (m_sym, r_sym)] or reserve_cands
    if res_filtered:
        _, s_sym, s_px, s_atr, s_sup10, s_moon50, s_win = res_filtered[0]
    else:
        s_sym = next((s for s in exch_map if s not in (m_sym, r_sym) and s not in held_syms), "SHB")
        s_px = float(bars_by_symbol[s_sym]["close"].iloc[-1]) if s_sym in bars_by_symbol else 12_000.0
        s_atr, s_sup10, s_moon50, s_win = 2.0, 22.0, 14.0, 61.0

    s_exch, s_comp, s_sec = meta_by_symbol.get(s_sym, (Exchange.HOSE, s_sym, "Cổ phiếu Cơ Bản"))
    s_tp = round_price_to_tick(s_px * 1.045, s_exch, direction="up")
    s_sl = round_price_to_tick(s_px * 0.962, s_exch, direction="down")
    s_qty_live = _size_shares_for_sleeve(reserve_rem, s_px, allow_odd_lot=allow_odd_lot_new_buy)
    s_qty_ref = s_qty_live if s_qty_live > 0 else max(BOARD_LOT_SIZE, _size_shares_for_sleeve(reserve_sizing_ref, s_px, allow_odd_lot=allow_odd_lot_new_buy))
    s_gain_pct = ((s_tp - s_px) / max(1.0, s_px)) * 100.0
    s_ev_sh = s_px * max(0.015, (s_win / 100.0) * (s_gain_pct / 100.0) * 1.35 - (1.0 - s_win / 100.0) * 0.038)

    moon_rec = BarbellSleeveRecommendation(
        sleeve_code="MOONSHOT_50_PLUS",
        sleeve_title_vi=f"NẤC 3 — HẠT GIỐNG SIÊU ĐỘT BIẾN >50%–100% ({w_moon_pct:.0f}% Vốn)",
        allocation_pct=w_moon_pct,
        allocated_budget_vnd=round(moon_sizing_ref, 0),
        symbol=m_sym,
        company_name=m_comp,
        exchange=m_exch,
        sector=m_sec,
        actionable=bool(m_qty_live >= BOARD_LOT_SIZE or (allow_odd_lot_new_buy and m_qty_live >= 1)),
        recommended_shares=m_qty_ref,
        entry_price_vnd=round(m_px, 0),
        stop_loss_vnd=m_sl,
        take_profit_target_vnd=m_tp,
        expected_gain_pct=round(m_gain_pct, 1),
        daily_atr_pct=round(m_atr, 2),
        super_surge_10pct_prob_pct=round(m_sup10, 1),
        moonshot_50pct_prob_pct=round(m_moon50, 1),
        calibrated_win_prob_pct=round(m_win, 1),
        expected_ev_per_share_vnd=round(m_ev_sh, 0),
        exit_rule_vi=(
            "Luật O'Neil Gồng 8 Tuần: Cấm bán ở +10%..+25%! Lãi +8% khóa gốc (+1.8%), lãi +22% nâng sàn +12%, "
            "lãi +38% nâng sàn +25% để ăn trọn đại sóng +50%..+100% (quá 8 phiên đi ngang < +3% đảo vốn)."
        ),
        rationale_vi=(
            f"Sàn {m_exch.value} · AI dự báo Siêu Sóng >50% đạt {m_moon50:.1f}% (Nổ >10%: {m_sup10:.1f}% · ATR {m_atr:.2f}%/ngày)."
        ),
    )

    rocket_rec = BarbellSleeveRecommendation(
        sleeve_code="ROCKET_10_25",
        sleeve_title_vi=f"NẤC 2 — MŨI GIÁO TÊN LỬA SĂN SÓNG >10%–25% ({w_rock_pct:.0f}% Vốn)",
        allocation_pct=w_rock_pct,
        allocated_budget_vnd=round(rocket_sizing_ref, 0),
        symbol=r_sym,
        company_name=r_comp,
        exchange=r_exch,
        sector=r_sec,
        actionable=bool(r_qty_live >= BOARD_LOT_SIZE or (allow_odd_lot_new_buy and r_qty_live >= 1)),
        recommended_shares=r_qty_ref,
        entry_price_vnd=round(r_px, 0),
        stop_loss_vnd=r_sl,
        take_profit_target_vnd=r_tp,
        expected_gain_pct=round(r_gain_pct, 1),
        daily_atr_pct=round(r_atr, 2),
        super_surge_10pct_prob_pct=round(r_sup10, 1),
        moonshot_50pct_prob_pct=round(r_moon50, 1),
        calibrated_win_prob_pct=round(r_win, 1),
        expected_ev_per_share_vnd=round(r_ev_sh, 0),
        exit_rule_vi="Cấm bán non dưới +10.5%! Lãi +4.5% dời STOP về hòa vốn (+0.8%) gồng tới +13.5%..+22%; quá 5 phiên đi ngang < +3% trảm ngay (Time-Stop).",
        rationale_vi=(
            f"Sàn {r_exch.value} biên rộng · Độ nhạy ATR {r_atr:.2f}%/ngày · "
            f"AI dự báo xác suất nổ >=+10% đạt {r_sup10:.1f}% (Thắng T+2.5: {r_win:.1f}%)."
        ),
    )

    reserve_rec = BarbellSleeveRecommendation(
        sleeve_code="INCOME_RESERVE",
        sleeve_title_vi=f"NẤC 1 — DỰ PHÒNG LẮT NHẮT & ĐẢO VỐN 60S +3.6%..+5% ({w_res_pct:.0f}% Vốn)",
        allocation_pct=w_res_pct,
        allocated_budget_vnd=round(reserve_sizing_ref, 0),
        symbol=s_sym,
        company_name=s_comp,
        exchange=s_exch,
        sector=s_sec,
        actionable=bool(s_qty_live >= BOARD_LOT_SIZE or (allow_odd_lot_new_buy and s_qty_live >= 1)),
        recommended_shares=s_qty_ref,
        entry_price_vnd=round(s_px, 0),
        stop_loss_vnd=s_sl,
        take_profit_target_vnd=s_tp,
        expected_gain_pct=round(s_gain_pct, 1),
        daily_atr_pct=round(s_atr, 2),
        super_surge_10pct_prob_pct=round(s_sup10, 1),
        moonshot_50pct_prob_pct=round(s_moon50, 1),
        calibrated_win_prob_pct=round(s_win, 1),
        expected_ev_per_share_vnd=round(s_ev_sh, 0),
        exit_rule_vi="Hàng về T+2.5 lãi chạm +3.6%..+5.0% là CHỐT LỜI ĐÚT TÚI NGAY LẬP TỨC & xoay vòng mới trong 60 giây.",
        rationale_vi=(
            f"Cổ phiếu thanh khoản bền ({s_exch.value}) · Xác suất thắng T+2.5 cao {s_win:.1f}% · "
            f"Biên ATR êm {s_atr:.2f}%/ngày chuyên đánh nhanh thu tiền mặt đều đặn."
        ),
    )

    ai_cash_plan = _solve_ai_residual_cash_knapsack(
        available_cash_vnd=available_cash_vnd,
        moon_rec=moon_rec,
        rock_rec=rocket_rec,
        res_rec=reserve_rec,
        micro_sweeper_cand=best_micro,
        w_moon_pct=w_moon_pct,
        w_rock_pct=w_rock_pct,
        w_res_pct=w_res_pct,
        moon_gap=moon_gap,
        rock_gap=rocket_gap,
        res_gap=reserve_gap,
        regime_mode_vi=regime_mode_vi,
        total_nav_vnd=eff_total,
        allow_odd_lot_new_buy=allow_odd_lot_new_buy,
    )

    if ai_cash_plan.optimal_legs:
        next_prio: SleeveCode = ai_cash_plan.optimal_legs[0].sleeve_code
    else:
        gaps_ranked: list[tuple[float, SleeveCode]] = [
            (moon_gap, "MOONSHOT_50_PLUS"),
            (rocket_gap, "ROCKET_10_25"),
            (reserve_gap, "INCOME_RESERVE"),
        ]
        gaps_ranked.sort(key=lambda x: x[0], reverse=True)
        next_prio = gaps_ranked[0][1]

    sum_vi = (
        f"Tháp 3 Tầng Tự Trị AI v15.0 ({regime_mode_vi}): "
        f"Nấc 3 Siêu Đột Biến >50% ({moon_rec.symbol} +{moon_rec.expected_gain_pct:.0f}%) · "
        f"Nấc 2 Tên Lửa >10% ({rocket_rec.symbol} +{rocket_rec.expected_gain_pct:.1f}%) · "
        f"Nấc 1 Dự Phòng Lắt Nhắt ({reserve_rec.symbol} +{reserve_rec.expected_gain_pct:.1f}%). "
        f"{ai_cash_plan.ai_explanation_vi}"
    )

    return BarbellDualSleevePlan(
        total_nav_or_budget_vnd=round(eff_total, 0),
        available_cash_vnd=round(available_cash_vnd, 0),
        moonshot_target_pct=w_moon_pct,
        rocket_target_pct=w_rock_pct,
        reserve_target_pct=w_res_pct,
        moonshot_current_deployed_vnd=round(moon_deployed, 0),
        rocket_current_deployed_vnd=round(rocket_deployed, 0),
        reserve_current_deployed_vnd=round(reserve_deployed, 0),
        moonshot_remaining_budget_vnd=round(moon_rem, 0),
        rocket_remaining_budget_vnd=round(rocket_rem, 0),
        reserve_remaining_budget_vnd=round(reserve_rem, 0),
        next_priority_sleeve=next_prio,
        moonshot_sleeve=moon_rec,
        rocket_sleeve=rocket_rec,
        reserve_sleeve=reserve_rec,
        ai_residual_cash_plan=ai_cash_plan,
        strategy_summary_vi=sum_vi,
    )
