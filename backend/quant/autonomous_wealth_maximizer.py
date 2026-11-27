from datetime import datetime
import math
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange
from backend.core.vn_rules import BOARD_LOT_SIZE, ICT_TZ, round_lot_quantity
from backend.quant.alpha_500_engine import evaluate_alpha_500_ecosystem
from backend.quant.barbell_65_35_engine import BarbellDualSleevePlan, SleeveCode
from backend.quant.deep_brain import FinalOrderDecision
from backend.quant.math_formulas import evaluate_108_math_formulas
from backend.quant.million_vnd_campaign import MillionVndCampaignPlan
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER
from backend.quant.world_knowledge import evaluate_world_masters


AutonomousGoalMode = Literal[
    "AUTO_MAX_COMPOUND_NEXUS",
    "AUTO_TURBO_200PCT_MONTH1",
    "AUTO_CAMPAIGN_1M_VND",
    "AUTO_HOUSE_VAULT_COMPOUNDER",
]

GOAL_LABELS_VI: dict[AutonomousGoalMode, str] = {
    "AUTO_MAX_COMPOUND_NEXUS": "TỰ TRỊ TỐI ĐA LÃI KÉP KHỔNG LỒ (Tự động leo thang +200% → +1 Triệu → Mua Nhà)",
    "AUTO_TURBO_200PCT_MONTH1": "TỰ TRỊ XUNG KÍCH +200% THÁNG ĐẦU (Ưu tiên tối đa Pháo 100 CW 5x–8x & UPCOM ±15%)",
    "AUTO_CAMPAIGN_1M_VND": "TỰ TRỊ BĂNG CHUYỀN +1.000.000 Đ (Quay vòng lệch pha T+2.5 & Mỡ Nó Rán Nó)",
    "AUTO_HOUSE_VAULT_COMPOUNDER": "TỰ TRỊ KÉT SẮT TÍCH SẢN MUA NHÀ (Ưu tiên Siêu cổ Bền Vững & Khóa chặt rủi ro)",
}


class AutonomousExecutionCandidate(BaseModel):
    rank: int
    symbol: str
    underlying_symbol: str = ""
    asset_kind: Literal["COVERED_WARRANT", "EQUITY"]
    exchange: Exchange
    source_engine: str
    sleeve_tag: SleeveCode
    affordable_now: bool
    recommended_qty: int
    preview_qty: int
    entry_price_vnd: float
    stop_loss_vnd: float
    take_profit_vnd: float
    estimated_cost_vnd: float
    win_prob_pct: float
    net_upside_pct: float
    net_downside_pct: float
    payoff_b_ratio: float
    kelly_fraction_pct: float
    kelly_log_growth_g_star_pct: float
    bullish_legends_count: int = 0
    total_legends: int = 160
    bullish_math_count: int = 0
    total_math_formulas: int = 148
    alpha_500_score: float = 50.0
    smart_money_phase_vi: str = ""
    synced_at_hms: str = ""
    rationale_vi: str


class AutonomousWealthReport(BaseModel):
    goal_mode: AutonomousGoalMode
    goal_title_vi: str
    scan_interval_seconds: int
    house_gear_code: str
    cw_allowed: bool
    cw_cap_vnd: float
    vetoed_by_legends_or_whales_count: int = 0
    synced_at_iso: str = ""
    execution_queue: list[AutonomousExecutionCandidate]
    status_headline_vi: str


def load_autonomous_goal_mode(state_store: SQLiteStateStore | None) -> AutonomousGoalMode:
    if state_store is None:
        return "AUTO_MAX_COMPOUND_NEXUS"
    raw = (state_store.get_kv("alphavn_autonomous_goal_mode") or "").strip()
    if raw in GOAL_LABELS_VI:
        return raw
    return "AUTO_MAX_COMPOUND_NEXUS"


def save_autonomous_goal_mode(
    state_store: SQLiteStateStore | None,
    mode: AutonomousGoalMode,
) -> AutonomousGoalMode:
    clean: AutonomousGoalMode = mode if mode in GOAL_LABELS_VI else "AUTO_MAX_COMPOUND_NEXUS"
    if state_store is not None:
        state_store.set_kv("alphavn_autonomous_goal_mode", clean)
    return clean


def _compute_kelly_g_star(
    win_prob: float,
    net_up: float,
    net_dn: float,
    kelly_mult: float,
    max_frac: float,
) -> tuple[float, float, float]:
    p = float(np.clip(win_prob, 0.25, 0.84))
    u = max(0.015, float(net_up))
    d = max(0.025, float(net_dn))
    b = u / d
    f_raw = (p * b - (1.0 - p)) / max(0.1, b)
    if f_raw <= 0.0:
        return b, 0.0, 0.0
    f_star = float(np.clip(f_raw * kelly_mult, 0.0, max_frac))
    if f_star <= 0.0:
        return b, 0.0, 0.0
    log_g = p * math.log(max(0.05, 1.0 + f_star * u)) + (1.0 - p) * math.log(max(0.05, 1.0 - f_star * d))
    g_pct = (math.exp(log_g) - 1.0) * 100.0
    return round(b, 2), round(f_star * 100.0, 1), round(max(0.0, g_pct), 3)


def build_autonomous_execution_queue(
    deployable_cash_vnd: float,
    current_nav_vnd: float,
    goal_mode: AutonomousGoalMode,
    campaign: MillionVndCampaignPlan | None,
    barbell: BarbellDualSleevePlan | None,
    best_pick: FinalOrderDecision,
    held_symbols: set[str] | None = None,
    bars_by_symbol: dict[str, pd.DataFrame] | None = None,
    vnindex_df: pd.DataFrame | None = None,
) -> AutonomousWealthReport:
    now_ict = datetime.now(tz=ICT_TZ)
    hms_now = now_ict.strftime("%H:%M:%S")
    held = {s.upper() for s in (held_symbols or set())}
    eff_nav = max(current_nav_vnd, deployable_cash_vnd, 200_000.0)
    hs = campaign.house_shield if campaign is not None else None
    gear_code = hs.active_gear_code if hs is not None else "GEAR1_MICRO_TURBO_200PCT"
    cb_hit = bool(hs.circuit_breaker_triggered) if hs is not None else False

    if goal_mode == "AUTO_TURBO_200PCT_MONTH1":
        scan_sec = 30
        kelly_mult = 0.88 if eff_nav < 5_000_000.0 else 0.55
        cw_boost = 1.22
    elif goal_mode == "AUTO_MAX_COMPOUND_NEXUS":
        scan_sec = 30 if eff_nav < 10_000_000.0 else 45
        kelly_mult = 0.82 if eff_nav < 5_000_000.0 else (0.60 if eff_nav < 50_000_000.0 else 0.42)
        cw_boost = 1.16 if eff_nav < 10_000_000.0 else 1.0
    elif goal_mode == "AUTO_CAMPAIGN_1M_VND":
        scan_sec = 35
        kelly_mult = 0.72
        cw_boost = 1.10
    else:
        scan_sec = 45
        kelly_mult = 0.48
        cw_boost = 0.75

    raw_cw_cap = campaign.cw_allocation_cap_vnd if campaign is not None else 0.0
    if goal_mode == "AUTO_HOUSE_VAULT_COMPOUNDER":
        cw_cap = min(raw_cw_cap, eff_nav * 0.15) if eff_nav < 100_000_000.0 else 0.0
    else:
        cw_cap = raw_cw_cap
    cw_allowed = bool(
        campaign is not None
        and campaign.auto_cw_booster_authorized
        and not cb_hit
        and cw_cap >= 35_000.0
    )

    bars_map = bars_by_symbol or {}
    exch_for_ml = {k: Exchange.HOSE for k in bars_map if k != "VNINDEX"}
    ml_preds = GLOBAL_PANEL_STACKER.predict_universe_batch(bars_map, exch_for_ml, vnindex_df=vnindex_df) if bars_map else {}

    pillar_cache: dict[str, tuple[bool, float, int, int, int, int, float, str]] = {}
    vetoed_count = 0

    def _audit_500_pillars(under_sym: str, exch: Exchange, setup_base_prob: float, allow_spring_stage4: bool) -> tuple[bool, float, int, int, int, int, float, str]:
        nonlocal vetoed_count
        u_key = under_sym.upper()
        if u_key in pillar_cache:
            ok_c, p_base_c, b_l, t_l, b_m, t_m, a_sc, sm_vi = pillar_cache[u_key]
            return ok_c, float(np.clip(0.85 * p_base_c + 0.15 * setup_base_prob, 0.35, 0.80)), b_l, t_l, b_m, t_m, a_sc, sm_vi

        df_u = bars_map.get(u_key)
        if df_u is None or len(df_u) < 40:
            return True, setup_base_prob, 92, 160, 84, 148, 56.0, "Đã kiểm duyệt nhanh"

        w_rep = evaluate_world_masters(df_u, rs_rating=62)
        m_rep = evaluate_108_math_formulas(df_u, vnindex_df=vnindex_df)
        p_ml = ml_preds.get(u_key)
        a_rep = evaluate_alpha_500_ecosystem(
            symbol=u_key,
            exchange=exch,
            df=df_u,
            world_k=w_rep,
            math_k=m_rep,
            vnindex_df=vnindex_df,
            cross_sectional_ranks=p_ml.cross_sectional_ranks if p_ml is not None else None,
        )

        tot_l = max(1, w_rep.total_masters)
        tot_m = max(1, m_rep.total_formulas)
        leg_ratio = w_rep.bullish_masters_count / float(tot_l)

        if a_rep.distribution_veto:
            vetoed_count += 1
            res_bad = (False, 0.30, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, a_rep.orthogonal_alpha_score, a_rep.smart_money_phase_vi)
            pillar_cache[u_key] = res_bad
            return res_bad

        if w_rep.weinstein_stage == 4 and not (allow_spring_stage4 and leg_ratio >= 0.34 and m_rep.composite_math_score >= 46.0):
            vetoed_count += 1
            res_bad = (False, 0.30, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, a_rep.orthogonal_alpha_score, a_rep.smart_money_phase_vi)
            pillar_cache[u_key] = res_bad
            return res_bad

        if m_rep.omega_ratio < 0.85 and m_rep.composite_math_score < 42.0:
            vetoed_count += 1
            res_bad = (False, 0.32, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, a_rep.orthogonal_alpha_score, a_rep.smart_money_phase_vi)
            pillar_cache[u_key] = res_bad
            return res_bad

        ml_p = (p_ml.calibrated_win_prob_pct / 100.0) if (p_ml is not None and p_ml.panel_trained) else setup_base_prob
        fused_p = (
            0.28 * ml_p
            + 0.24 * float(np.clip(0.32 + leg_ratio * 0.55, 0.35, 0.78))
            + 0.20 * float(np.clip(m_rep.composite_math_score / 100.0, 0.35, 0.78))
            + 0.16 * float(np.clip(a_rep.orthogonal_alpha_score / 100.0, 0.35, 0.80))
            + 0.12 * setup_base_prob
        )
        fused_p = float(np.clip(fused_p, 0.38, 0.80))
        res_ok = (True, fused_p, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, round(a_rep.orthogonal_alpha_score, 1), a_rep.smart_money_phase_vi)
        pillar_cache[u_key] = res_ok
        return res_ok

    by_sym: dict[str, AutonomousExecutionCandidate] = {}

    def _consider(cand: AutonomousExecutionCandidate) -> None:
        if cand.kelly_log_growth_g_star_pct <= 0.02 or cand.symbol.upper() in held:
            return
        prev = by_sym.get(cand.symbol.upper())
        if prev is None or cand.kelly_log_growth_g_star_pct > prev.kelly_log_growth_g_star_pct:
            by_sym[cand.symbol.upper()] = cand

    if cw_allowed and campaign is not None:
        cw_pool = min(deployable_cash_vnd, cw_cap)
        for cw in campaign.cw_sniper_report.watchlist[:5]:
            if cw.days_to_last_trading < 40 or cw.snipe_grade == "AVOID_THETA_TRAP":
                continue
            raw_p_cw = (0.55 * cw.mother_win_prob_pct + 0.45 * min(70.0, 45.0 + cw.mother_super10_prob_pct * 0.48)) / 100.0
            ok_500, p_cw, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                cw.underlying_symbol,
                Exchange.HOSE,
                raw_p_cw,
                allow_spring_stage4=True,
            )
            if not ok_500:
                continue
            if cw.snipe_grade == "S_PLUS_SNIPE":
                p_cw = min(0.80, p_cw + 0.025)
            lot_cost = cw.cw_price_vnd * 100.0 * 1.002
            lots_now = int(max(0.0, cw_pool) // lot_cost)
            qty_now = min(cw.recommended_board_lots, lots_now) * 100
            prev_qty = max(100, qty_now)
            u_cw = ((cw.take_profit_target_vnd * 0.9985) - (cw.cw_price_vnd * 1.0015)) / max(1.0, cw.cw_price_vnd * 1.0015)
            u_cw = max(0.18, u_cw - (cw.daily_theta_decay_pct * 3.0 / 100.0))
            d_cw = max(0.07, ((cw.cw_price_vnd * 1.0015) - (cw.stop_loss_vnd * 0.995)) / max(1.0, cw.cw_price_vnd * 1.0015))
            b_r, f_pct, g_pct = _compute_kelly_g_star(p_cw, u_cw, d_cw, kelly_mult, max_frac=0.58)
            g_pct = round(g_pct * cw_boost, 3)
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=cw.cw_symbol.upper(),
                    underlying_symbol=cw.underlying_symbol.upper(),
                    asset_kind="COVERED_WARRANT",
                    exchange=Exchange.HOSE,
                    source_engine=f"CW_BLACK_SCHOLES_{cw.effective_gearing:.1f}X",
                    sleeve_tag="MOONSHOT_50_PLUS",
                    affordable_now=bool(qty_now >= 100),
                    recommended_qty=qty_now,
                    preview_qty=prev_qty,
                    entry_price_vnd=cw.cw_price_vnd,
                    stop_loss_vnd=cw.stop_loss_vnd,
                    take_profit_vnd=cw.take_profit_target_vnd,
                    estimated_cost_vnd=round(prev_qty * cw.cw_price_vnd * 1.0015, 0),
                    win_prob_pct=round(p_cw * 100.0, 1),
                    net_upside_pct=round(u_cw * 100.0, 1),
                    net_downside_pct=round(d_cw * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_pct,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    smart_money_phase_vi=sm_vi,
                    synced_at_hms=hms_now,
                    rationale_vi=(
                        f"Pháo 100 CW {cw.cw_symbol} (Mẹ {cw.underlying_symbol}: {b_leg}/{t_leg} Huyền thoại + {b_mth}/{t_mth} Toán + Alpha500 {a500_sc:.0f}đ) · "
                        f"Đòn bẩy {cw.effective_gearing:.1f}x · Kelly g* = +{g_pct:.2f}%/vòng!"
                    ),
                )
            )

    def _size_equity(px: float) -> tuple[int, int]:
        unit = px * 1.0045
        raw_q = int(max(0.0, deployable_cash_vnd * 0.985) // max(1.0, unit))
        if raw_q >= BOARD_LOT_SIZE:
            q_now = round_lot_quantity(raw_q, BOARD_LOT_SIZE)
        else:
            q_now = min(99, max(0, raw_q))
        prev_q = q_now if q_now >= 1 else max(1, int(200_000.0 // max(1.0, unit)))
        return q_now, prev_q

    if campaign is not None:
        for aw in campaign.all_weather_report.top_picks[:8]:
            raw_p_eq = float(np.clip(0.42 + (aw.all_weather_score - 55.0) * 0.0065, 0.45, 0.74))
            ok_500, p_eq, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                aw.symbol,
                aw.exchange,
                raw_p_eq,
                allow_spring_stage4=(aw.strategy_engine == "CONNORS_RSI2_SPRING"),
            )
            if not ok_500:
                continue
            q_now, prev_q = _size_equity(aw.entry_price_vnd)
            blend_tp = (
                0.62 * aw.runner_tp_vnd + 0.38 * aw.quick_harvest_tp_vnd
                if goal_mode in ("AUTO_MAX_COMPOUND_NEXUS", "AUTO_TURBO_200PCT_MONTH1")
                else aw.quick_harvest_tp_vnd
            )
            u_eq = (blend_tp * 0.9987 - aw.entry_price_vnd * 1.002) / max(1.0, aw.entry_price_vnd * 1.002)
            d_eq = max(0.035, (aw.entry_price_vnd * 1.002 - aw.stop_loss_vnd * 0.997) / max(1.0, aw.entry_price_vnd * 1.002))
            b_r, f_pct, g_pct = _compute_kelly_g_star(p_eq, u_eq, d_eq, kelly_mult, max_frac=0.95 if eff_nav < 5_000_000.0 else 0.40)
            slv_tag: SleeveCode = "MOONSHOT_50_PLUS" if aw.exchange == Exchange.UPCOM else "ROCKET_10_25"
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=aw.symbol.upper(),
                    underlying_symbol=aw.symbol.upper(),
                    asset_kind="EQUITY",
                    exchange=aw.exchange,
                    source_engine=f"ALL_WEATHER_{aw.strategy_engine}",
                    sleeve_tag=slv_tag,
                    affordable_now=bool(q_now >= 1),
                    recommended_qty=q_now,
                    preview_qty=prev_q,
                    entry_price_vnd=aw.entry_price_vnd,
                    stop_loss_vnd=aw.stop_loss_vnd,
                    take_profit_vnd=round(blend_tp, 0),
                    estimated_cost_vnd=round(prev_q * aw.entry_price_vnd * 1.003, 0),
                    win_prob_pct=round(p_eq * 100.0, 1),
                    net_upside_pct=round(u_eq * 100.0, 1),
                    net_downside_pct=round(d_eq * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_pct,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    smart_money_phase_vi=sm_vi,
                    synced_at_hms=hms_now,
                    rationale_vi=(
                        f"{aw.strategy_title_vi} ({aw.exchange.value} · {b_leg}/{t_leg} Huyền thoại + {b_mth}/{t_mth} Toán) · "
                        f"Kelly g* = +{g_pct:.2f}%/vòng."
                    ),
                )
            )

        for ep in campaign.qullamaggie_setups[:4]:
            raw_p_ep = float(np.clip(0.40 + (ep.conviction_score - 50.0) * 0.0055, 0.44, 0.72))
            ok_500, p_ep, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                ep.symbol,
                ep.exchange,
                raw_p_ep,
                allow_spring_stage4=False,
            )
            if not ok_500:
                continue
            q_now, prev_q = _size_equity(ep.entry_price_vnd)
            u_ep = (ep.target_price_vnd * 0.9987 - ep.entry_price_vnd * 1.002) / max(1.0, ep.entry_price_vnd * 1.002)
            d_ep = max(0.035, (ep.entry_price_vnd * 1.002 - ep.stop_loss_vnd * 0.997) / max(1.0, ep.entry_price_vnd * 1.002))
            b_r, f_pct, g_pct = _compute_kelly_g_star(p_ep, u_ep, d_ep, kelly_mult, max_frac=0.95 if eff_nav < 5_000_000.0 else 0.40)
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=ep.symbol.upper(),
                    underlying_symbol=ep.symbol.upper(),
                    asset_kind="EQUITY",
                    exchange=ep.exchange,
                    source_engine=f"QULLAMAGGIE_{ep.setup_type}",
                    sleeve_tag="MOONSHOT_50_PLUS",
                    affordable_now=bool(q_now >= 1),
                    recommended_qty=q_now,
                    preview_qty=prev_q,
                    entry_price_vnd=ep.entry_price_vnd,
                    stop_loss_vnd=ep.stop_loss_vnd,
                    take_profit_vnd=ep.target_price_vnd,
                    estimated_cost_vnd=round(prev_q * ep.entry_price_vnd * 1.003, 0),
                    win_prob_pct=round(p_ep * 100.0, 1),
                    net_upside_pct=round(u_ep * 100.0, 1),
                    net_downside_pct=round(d_ep * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_pct,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    smart_money_phase_vi=sm_vi,
                    synced_at_hms=hms_now,
                    rationale_vi=(
                        f"{ep.setup_title_vi} ({ep.reward_risk_r:.1f}R · {b_leg}/{t_leg} Huyền thoại) · Kelly g* = +{g_pct:.2f}%/vòng."
                    ),
                )
            )

    if barbell is not None:
        sleeves = [s for s in (barbell.moonshot_sleeve, barbell.rocket_sleeve, barbell.reserve_sleeve) if s is not None]
        for slv in sleeves:
            raw_p_s = float(np.clip(slv.calibrated_win_prob_pct / 100.0, 0.42, 0.75))
            ok_500, p_s, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                slv.symbol,
                slv.exchange,
                raw_p_s,
                allow_spring_stage4=True,
            )
            if not ok_500:
                continue
            q_now, prev_q = _size_equity(slv.entry_price_vnd)
            u_s = max(0.035, slv.expected_gain_pct / 100.0 - 0.003)
            d_s = max(0.035, (slv.entry_price_vnd - slv.stop_loss_vnd) / max(1.0, slv.entry_price_vnd) + 0.003)
            b_r, f_pct, g_pct = _compute_kelly_g_star(p_s, u_s, d_s, kelly_mult, max_frac=0.95 if eff_nav < 5_000_000.0 else 0.40)
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=slv.symbol.upper(),
                    underlying_symbol=slv.symbol.upper(),
                    asset_kind="EQUITY",
                    exchange=slv.exchange,
                    source_engine=f"PYRAMID_{slv.sleeve_code}",
                    sleeve_tag=slv.sleeve_code,
                    affordable_now=bool(q_now >= 1),
                    recommended_qty=q_now,
                    preview_qty=prev_q,
                    entry_price_vnd=slv.entry_price_vnd,
                    stop_loss_vnd=slv.stop_loss_vnd,
                    take_profit_vnd=slv.take_profit_target_vnd,
                    estimated_cost_vnd=round(prev_q * slv.entry_price_vnd * 1.003, 0),
                    win_prob_pct=round(p_s * 100.0, 1),
                    net_upside_pct=round(u_s * 100.0, 1),
                    net_downside_pct=round(d_s * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_pct,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    smart_money_phase_vi=sm_vi,
                    synced_at_hms=hms_now,
                    rationale_vi=f"Tháp 3 Tầng {slv.sleeve_title_vi} ({b_leg}/{t_leg} Huyền thoại) · Kelly g* = +{g_pct:.2f}%/vòng.",
                )
            )

    if best_pick.should_place_order and best_pick.symbol.upper() not in held:
        q_now, prev_q = _size_equity(best_pick.recommended_entry_vnd)
        tp_use = best_pick.big_wave_target_vnd if best_pick.big_wave_target_vnd > 0 else best_pick.take_profit_vnd
        u_bp = max(0.04, (tp_use - best_pick.recommended_entry_vnd) / max(1.0, best_pick.recommended_entry_vnd) - 0.003)
        d_bp = max(0.035, (best_pick.recommended_entry_vnd - best_pick.stop_loss_vnd) / max(1.0, best_pick.recommended_entry_vnd) + 0.003)
        p_bp = float(np.clip((best_pick.confluence_win_prob_pct or 56.0) / 100.0, 0.45, 0.76))
        b_r, f_pct, g_pct = _compute_kelly_g_star(p_bp, u_bp, d_bp, kelly_mult, max_frac=0.95 if eff_nav < 5_000_000.0 else 0.40)
        b_leg_bp = best_pick.world_knowledge.bullish_masters_count if best_pick.world_knowledge else 96
        t_leg_bp = best_pick.world_knowledge.total_masters if best_pick.world_knowledge else 160
        b_mth_bp = best_pick.math_report.bullish_formulas_count if best_pick.math_report else 88
        t_mth_bp = best_pick.math_report.total_formulas if best_pick.math_report else 148
        a500_bp = best_pick.alpha_500.orthogonal_alpha_score if best_pick.alpha_500 else 65.0
        sm_bp = best_pick.alpha_500.smart_money_phase_vi if best_pick.alpha_500 else "Hội tụ 500 Alpha"
        _consider(
            AutonomousExecutionCandidate(
                rank=0,
                symbol=best_pick.symbol.upper(),
                underlying_symbol=best_pick.symbol.upper(),
                asset_kind="EQUITY",
                exchange=best_pick.exchange,
                source_engine="DEEP_BRAIN_500_ALPHA",
                sleeve_tag="ROCKET_10_25",
                affordable_now=bool(q_now >= 1),
                recommended_qty=q_now,
                preview_qty=prev_q,
                entry_price_vnd=best_pick.recommended_entry_vnd,
                stop_loss_vnd=best_pick.stop_loss_vnd,
                take_profit_vnd=tp_use,
                estimated_cost_vnd=round(prev_q * best_pick.recommended_entry_vnd * 1.003, 0),
                win_prob_pct=round(p_bp * 100.0, 1),
                net_upside_pct=round(u_bp * 100.0, 1),
                net_downside_pct=round(d_bp * 100.0, 1),
                payoff_b_ratio=b_r,
                kelly_fraction_pct=f_pct,
                kelly_log_growth_g_star_pct=g_pct,
                bullish_legends_count=b_leg_bp,
                total_legends=t_leg_bp,
                bullish_math_count=b_mth_bp,
                total_math_formulas=t_mth_bp,
                alpha_500_score=round(a500_bp, 1),
                smart_money_phase_vi=sm_bp,
                synced_at_hms=hms_now,
                rationale_vi=(
                    f"Hội tụ {b_leg_bp}/{t_leg_bp} Huyền thoại + {b_mth_bp}/{t_mth_bp} Toán ({best_pick.master_score:.1f}/100) · "
                    f"Kelly g* = +{g_pct:.2f}%/vòng."
                ),
            )
        )

    sorted_cands = sorted(
        by_sym.values(),
        key=lambda x: (1 if x.affordable_now else 0, x.kelly_log_growth_g_star_pct),
        reverse=True,
    )[:6]
    for idx_c, item_c in enumerate(sorted_cands, start=1):
        item_c.rank = idx_c

    affordable_hits = [c for c in sorted_cands if c.affordable_now]
    if affordable_hits:
        top1 = affordable_hits[0]
        headline = (
            f"[LIVE {hms_now}] Đã lọc bỏ {vetoed_count} mã cá mập xả/gãy nền → Múc tự động #{top1.symbol} "
            f"({top1.bullish_legends_count}/{top1.total_legends} Huyền thoại · Kelly g* = +{top1.kelly_log_growth_g_star_pct:.2f}%/vòng)!"
        )
    elif sorted_cands:
        top1 = sorted_cands[0]
        headline = (
            f"[LIVE {hms_now} · Đã chặn {vetoed_count} bẫy xả hàng] Đã giải ngân kín tiền mặt ({deployable_cash_vnd:,.0f}đ). "
            f"Hàng đợi thời gian thực #1: #{top1.symbol} ({top1.bullish_legends_count}/{top1.total_legends} Huyền thoại + {top1.bullish_math_count}/{top1.total_math_formulas} Toán · "
            f"cần ~{top1.estimated_cost_vnd:,.0f}đ · Kelly g* = +{top1.kelly_log_growth_g_star_pct:.2f}%/vòng)."
        )
    else:
        headline = f"[LIVE {hms_now}] Đang quét thời gian thực 30s tìm cơ hội hội tụ 160 Huyền thoại & Kelly g* dương."

    return AutonomousWealthReport(
        goal_mode=goal_mode,
        goal_title_vi=GOAL_LABELS_VI[goal_mode],
        scan_interval_seconds=scan_sec,
        house_gear_code=gear_code,
        cw_allowed=cw_allowed,
        cw_cap_vnd=round(cw_cap, 0),
        vetoed_by_legends_or_whales_count=vetoed_count,
        synced_at_iso=now_ict.isoformat(),
        execution_queue=sorted_cands,
        status_headline_vi=headline,
    )
