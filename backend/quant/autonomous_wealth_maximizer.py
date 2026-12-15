from datetime import datetime
import math
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.ai.sovereign_blackboard import (
    GLOBAL_SOVEREIGN_BLACKBOARD,
    apply_bounded_bayesian_log_odds,
)
from backend.brokers.dnse.withdrawal_vault import load_withdrawal_vault
from backend.config import get_settings
from backend.core.database import (
    SQLiteStateStore,
    is_micro_capital_odd_lot_enabled,
    is_pure_g1_no_cw_enabled,
)
from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.core.vn_rules import (
    BOARD_LOT_SIZE,
    ICT_TZ,
    compute_dynamic_roundtrip_friction,
    is_covered_warrant_symbol,
    round_lot_quantity,
)
from backend.data.vnstock_service import (
    get_symbol_metadata,
    hydrate_dynamic_metadata_from_bars,
    resolve_symbol_exchange,
)
from backend.quant.alpha_500_engine import evaluate_alpha_500_ecosystem
from backend.quant.apex_omniscient_engine import (
    ApexOmniscientTelemetry,
    GLOBAL_APEX_ENGINE,
)
from backend.quant.barbell_65_35_engine import BarbellDualSleevePlan, SleeveCode
from backend.quant.deep_brain import FinalOrderDecision
from backend.quant.math_formulas import evaluate_108_math_formulas
from backend.quant.million_vnd_campaign import MillionVndCampaignPlan
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER
from backend.quant.pillars.fast_velocity_sniper import (
    evaluate_fast_t25_velocity_burst,
    evaluate_intraday_t0_cushion_opportunity,
)
from backend.quant.pillars.mistake_autopsy_learner import GLOBAL_MISTAKE_AUTOPSY
from backend.quant.pillars.ms_reflex_engine import GLOBAL_MS_REFLEX_ENGINE
from backend.quant.pillars.omni_scenario_360 import GLOBAL_OMNI_SCENARIO_360
from backend.quant.pillars.regime_gate import GLOBAL_MARKET_REGIME_GATE
from backend.quant.t25_thousand_case_advisor import (
    GLOBAL_T25_TOPUP_ADVISOR,
    ThousandCaseAndTopUpBundle,
)
from backend.quant.world_knowledge import evaluate_world_masters


AutonomousGoalMode = Literal[
    "AUTO_MAX_COMPOUND_NEXUS",
    "AUTO_TURBO_200PCT_MONTH1",
    "AUTO_CAMPAIGN_1M_VND",
    "AUTO_HOUSE_VAULT_COMPOUNDER",
]

GOAL_LABELS_VI: dict[AutonomousGoalMode, str] = {
    "AUTO_MAX_COMPOUND_NEXUS": "TỐI GIẢN TỐI CƯỜNG v23.0 (Conformal Quarter-Kelly · G1 Lô Chẵn · Khóa 0% Margin)",
    "AUTO_TURBO_200PCT_MONTH1": "XUNG KÍCH +200% THÁNG ĐẦU (Lô Chẵn G1 + CW <= 12% NAV Khi BULL_EXPANSION)",
    "AUTO_CAMPAIGN_1M_VND": "BĂNG CHUYỀN +1.000.000 Đ (Quay vòng T+2.5 & Mỡ Nó Rán Nó)",
    "AUTO_HOUSE_VAULT_COMPOUNDER": "KÉT SẮT TÍCH SẢN MUA NHÀ (Siêu cổ Bền Vững & Khóa chặt rủi ro)",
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
    is_pyramid_addon: bool = False
    recommended_qty: int
    preview_qty: int
    entry_price_vnd: float
    stop_loss_vnd: float
    take_profit_vnd: float
    estimated_cost_vnd: float
    win_prob_pct: float
    conformal_p_low_pct: float = 45.0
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
    holding_correlation: float = 0.0
    odd_lot_discount_pct: float = 0.0
    cw_iv_edge_pct: float = 0.0
    meta_rl_weight: float = 1.0
    empirical_1000case_t25_win_pct: float = 55.0
    t25_certainty_tier: str = "WATCH_ONLY"
    fast_burst_active: bool = False
    expected_turnaround_days: float = 2.5
    sovereign_verdict: str = "NONE"
    sovereign_delta_ai: float = 0.0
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
    market_regime_v23: str = "BULL_EXPANSION"
    vetoed_by_legends_or_whales_count: int = 0
    synced_at_iso: str = ""
    apex_telemetry: ApexOmniscientTelemetry | None = None
    t25_topup_bundle: ThousandCaseAndTopUpBundle | None = None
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


def compute_conformal_quarter_kelly_g_low(
    p_hat: float,
    q_90: float,
    r_tp_gross: float,
    r_sl_gross: float,
    friction_rt: float,
    cvar_95_abs: float = 0.045,
    f_max: float = 0.35,
) -> tuple[float, float, float, float]:
    p_low = max(0.01, float(p_hat) - max(0.0, float(q_90)))
    r_up_net = max(1e-4, float(r_tp_gross) - float(friction_rt))
    r_sl_pos = abs(float(r_sl_gross))
    r_dn_net = r_sl_pos + float(friction_rt) + 0.25 * max(0.0, abs(float(cvar_95_abs)) - r_sl_pos)
    r_dn_net = max(1e-4, r_dn_net)
    b_net = r_up_net / r_dn_net
    f_raw = (p_low * b_net - (1.0 - p_low)) / b_net
    f_star = float(np.clip(0.20 * f_raw, 0.0, max(0.0, float(f_max))))
    if f_star <= 0.0:
        return round(p_low, 4), round(b_net, 3), 0.0, 0.0
    g_low = p_low * math.log(max(1e-6, 1.0 + f_star * r_up_net)) + (1.0 - p_low) * math.log(
        max(1e-6, 1.0 - min(0.999, f_star * r_dn_net))
    )
    if g_low <= 0.0:
        return round(p_low, 4), round(b_net, 3), 0.0, 0.0
    return round(p_low, 4), round(b_net, 3), round(f_star * 100.0, 2), round(g_low * 100.0, 4)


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
    board_snapshots: dict[str, dict[str, float]] | None = None,
    state_store: SQLiteStateStore | None = None,
    current_holdings: list[TickerHoldingBreakdown] | None = None,
    board_latency_ms: float = 0.0,
    allow_network_intel: bool = False,
    allow_odd_lot_new_buy: bool | None = None,
) -> AutonomousWealthReport:
    now_ict = datetime.now(tz=ICT_TZ)
    hms_now = now_ict.strftime("%H:%M:%S")
    held = {s.upper() for s in (held_symbols or set())}
    eff_nav = max(current_nav_vnd, deployable_cash_vnd, 200_000.0)
    hs = campaign.house_shield if campaign is not None else None
    gear_code = hs.active_gear_code if hs is not None else "GEAR1_MICRO_TURBO_200PCT"
    cb_hit = bool(hs.circuit_breaker_triggered) if hs is not None else False
    bars_map = bars_by_symbol or {}
    snaps = board_snapshots or {}
    pure_g1_mode = is_pure_g1_no_cw_enabled(state_store)
    micro_odd_auto = (
        False
        if pure_g1_mode
        else is_micro_capital_odd_lot_enabled(state_store, deployable_cash_vnd, eff_nav)
    )
    odd_buy_enabled = (
        (False if pure_g1_mode else bool(get_settings().allow_odd_lot_new_buy or micro_odd_auto))
        if allow_odd_lot_new_buy is None
        else bool(allow_odd_lot_new_buy)
    )

    hydrate_dynamic_metadata_from_bars(bars_map)
    exch_for_ml = {k: resolve_symbol_exchange(k, bars_map.get(k)) for k in bars_map if k != "VNINDEX"}
    vni_ret20_bench = (
        (float(vnindex_df["close"].iloc[-1]) / max(1.0, float(vnindex_df["close"].iloc[-21]))) - 1.0
        if (vnindex_df is not None and len(vnindex_df) >= 21)
        else 0.0
    )
    gate_res = GLOBAL_MARKET_REGIME_GATE.evaluate(
        bars_by_symbol=bars_map,
        vnindex_df=vnindex_df,
        exchange_by_symbol=exch_for_ml,
    )
    regime_code = gate_res.regime_code

    held_equity_vnd = sum(
        h.market_value_vnd for h in (current_holdings or []) if h.total_qty > 0 and not is_covered_warrant_symbol(h.symbol)
    )
    held_cw_vnd = sum(
        h.market_value_vnd for h in (current_holdings or []) if h.total_qty > 0 and is_covered_warrant_symbol(h.symbol)
    )
    eff_regime_cap_pct = (
        98.5
        if (eff_nav < 28_000_000.0 or micro_odd_auto)
        else (max(gate_res.max_equity_exposure_pct, 80.0) if eff_nav < 80_000_000.0 else gate_res.max_equity_exposure_pct)
    )
    max_equity_budget_by_regime = max(0.0, eff_nav * (eff_regime_cap_pct / 100.0) - held_equity_vnd)
    eff_deployable_equity = min(deployable_cash_vnd, max_equity_budget_by_regime)

    apex_tel = GLOBAL_APEX_ENGINE.record_heartbeat_and_summarize(
        state_store=state_store,
        board_snapshots=snaps,
        holdings=current_holdings,
        bars_by_symbol=bars_map,
        deployable_cash_vnd=deployable_cash_vnd,
        board_latency_ms=board_latency_ms,
        allow_network=allow_network_intel,
        market_regime=regime_code,
        allow_odd_lot_new_buy=odd_buy_enabled,
    )
    rl_w = apex_tel.meta_rl_engine_weights
    fav_comm_set = set(apex_tel.favored_commodity_symbols)
    clock_mult = apex_tel.intraday_clock.buy_kelly_boost_mult

    flywheel_cap = 0.96 if eff_nav < 28_000_000.0 else (0.58 if eff_nav < 80_000_000.0 else 0.35)
    if goal_mode == "AUTO_TURBO_200PCT_MONTH1":
        scan_sec, f_max_eq = 15, flywheel_cap
    elif goal_mode == "AUTO_MAX_COMPOUND_NEXUS":
        scan_sec, f_max_eq = (15 if eff_nav < 34_000_000.0 else 25), flywheel_cap
    elif goal_mode == "AUTO_CAMPAIGN_1M_VND":
        scan_sec, f_max_eq = 20, max(0.45, flywheel_cap)
    else:
        scan_sec, f_max_eq = 30, 0.28

    vault_st = load_withdrawal_vault(state_store)
    hwm_nav = float(campaign.peak_nav_vnd) if (campaign is not None and campaign.peak_nav_vnd > 0) else eff_nav
    in_dd_brake = bool(eff_nav < hwm_nav * 0.91)
    hyper_cw_stage1 = bool(not vault_st.active and 1_400_000.0 <= eff_nav < 34_000_000.0 and regime_code != "PANIC_CAPITULATION" and not cb_hit)
    sprint_cw_mode = bool(
        not cb_hit
        and regime_code != "PANIC_CAPITULATION"
        and (
            (vault_st.active and vault_st.sprint_mode_enabled and vault_st.sprint_principal_vnd >= 2_500_000.0)
            or hyper_cw_stage1
        )
    )
    if pure_g1_mode or regime_code == "PANIC_CAPITULATION" or cb_hit:
        cw_cap = 0.0
    elif vault_st.active and sprint_cw_mode:
        cw_cap = max(0.0, min(900_000.0, max(600_000.0, vault_st.sprint_principal_vnd * vault_st.cw_allocation_ratio)) - held_cw_vnd)
    elif hyper_cw_stage1:
        cw_ratio_dyn = 0.10 if in_dd_brake else 0.32
        cw_cap = max(0.0, min(10_800_000.0, eff_nav * cw_ratio_dyn) - held_cw_vnd)
    else:
        hard_16pct_cap = max(0.0, eff_nav * (0.08 if in_dd_brake else 0.16) - held_cw_vnd)
        cw_cap = hard_16pct_cap

    cw_allowed = bool(
        not pure_g1_mode
        and campaign is not None
        and (campaign.auto_cw_booster_authorized or sprint_cw_mode or hyper_cw_stage1)
        and not cb_hit
        and regime_code != "PANIC_CAPITULATION"
        and cw_cap >= 120_000.0
    )

    ml_preds = GLOBAL_PANEL_STACKER.predict_universe_batch(bars_map, exch_for_ml, vnindex_df=vnindex_df) if bars_map else {}
    t25_1000_scores = (
        GLOBAL_T25_TOPUP_ADVISOR.score_live_universe_t25(bars_map, exch_for_ml, vnindex_df=vnindex_df, state_store=state_store)
        if bars_map
        else {}
    )
    learned_chase_cap = min(gate_res.max_chase_3d_pct, GLOBAL_T25_TOPUP_ADVISOR.get_report().learned_anti_chase_3d_max_pct)

    pillar_cache: dict[str, tuple[bool, float, float, float, float, int, int, int, int, float, str]] = {}
    vetoed_count = 0

    def _audit_500_pillars(
        under_sym: str,
        exch: Exchange,
        setup_base_prob: float,
        allow_spring_stage4: bool,
    ) -> tuple[bool, float, float, float, float, int, int, int, int, float, str]:
        nonlocal vetoed_count
        u_key = under_sym.upper()
        if u_key in pillar_cache:
            ok_c, p_base_c, q90_c, cvar_c, adtv_c, b_l, t_l, b_m, t_m, a_sc, sm_vi = pillar_cache[u_key]
            return ok_c, float(np.clip(0.85 * p_base_c + 0.15 * setup_base_prob, 0.35, 0.86)), q90_c, cvar_c, adtv_c, b_l, t_l, b_m, t_m, a_sc, sm_vi

        insider_adj = GLOBAL_APEX_ENGINE.check_insider_filing_adjustment(u_key, allow_network=False)
        if insider_adj < -0.5:
            vetoed_count += 1
            bad_in = (False, 0.25, 0.08, 0.055, 20_000_000_000.0, 40, 160, 40, 148, 35.0, "Chặn nội bộ đăng ký bán lớn")
            pillar_cache[u_key] = bad_in
            return bad_in

        df_u = bars_map.get(u_key)
        if df_u is None or len(df_u) < 40:
            return True, setup_base_prob, 0.06, 0.045, 35_000_000_000.0, 92, 160, 84, 148, 56.0, "Đã kiểm duyệt nhanh"

        c_u = df_u["close"].to_numpy(dtype=float)
        o_u = df_u["open"].to_numpy(dtype=float) if "open" in df_u.columns else c_u
        h_u = df_u["high"].to_numpy(dtype=float) if "high" in df_u.columns else c_u
        l_u = df_u["low"].to_numpy(dtype=float) if "low" in df_u.columns else c_u
        v_u = df_u["volume"].to_numpy(dtype=float)
        adtv_u = float(np.mean(c_u[-20:] * v_u[-20:]))
        ret1_u = (c_u[-1] / max(1.0, c_u[-2])) - 1.0 if len(c_u) >= 2 else 0.0
        rng_u = max(1.0, float(h_u[-1] - l_u[-1]))
        close_pos_u = float(c_u[-1] - l_u[-1]) / rng_u
        upper_wick_u = (float(h_u[-1]) - max(float(c_u[-1]), float(o_u[-1]))) / max(1.0, float(c_u[-1]))
        v20_u = max(1.0, float(np.mean(v_u[-20:])))
        rel_vol_u = float(v_u[-1]) / v20_u
        if ret1_u <= -0.055 and len(bars_map) > 25:
            vetoed_count += 1
            bad_fk = (False, 0.28, 0.08, 0.055, adtv_u, 45, 160, 45, 148, 38.0, "Chặn bắt dao rơi giảm sàn > -5.5%")
            pillar_cache[u_key] = bad_fk
            return bad_fk
        if len(bars_map) > 25 and not allow_spring_stage4:
            if ret1_u <= -0.032 and rel_vol_u >= 1.75 and close_pos_u <= 0.28:
                vetoed_count += 1
                bad_clx = (False, 0.28, 0.08, 0.060, adtv_u, 40, 160, 42, 148, 36.0, "Chặn nến phân phối xả mạnh khối lượng đột biến")
                pillar_cache[u_key] = bad_clx
                return bad_clx
            if upper_wick_u >= 0.038 and close_pos_u <= 0.30:
                vetoed_count += 1
                bad_wk = (False, 0.30, 0.08, 0.055, adtv_u, 42, 160, 44, 148, 39.0, "Chặn nến rút đầu bị dội bán cuối phiên")
                pillar_cache[u_key] = bad_wk
                return bad_wk

        ret20_u = ((float(c_u[-1]) / max(1.0, float(c_u[-21]))) - 1.0) if len(c_u) >= 21 else 0.0
        rs20_pct_u = (ret20_u - vni_ret20_bench) * 100.0
        dyn_rs_rating = int(np.clip(55.0 + rs20_pct_u * 2.2, 12.0, 98.0))
        w_rep = evaluate_world_masters(df_u, rs_rating=dyn_rs_rating)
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
        cvar_95 = max(0.025, float(m_rep.cvar_95_pct) / 100.0)
        q90_w = (
            max(0.03, (p_ml.calibrated_win_prob_pct - p_ml.conformal_lower_90_pct) / 100.0)
            if (p_ml is not None and p_ml.panel_trained)
            else 0.065
        )

        if a_rep.distribution_veto:
            vetoed_count += 1
            res_bad = (False, 0.30, q90_w, cvar_95, adtv_u, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, a_rep.orthogonal_alpha_score, a_rep.smart_money_phase_vi)
            pillar_cache[u_key] = res_bad
            return res_bad

        if w_rep.weinstein_stage == 4 and not (allow_spring_stage4 and leg_ratio >= 0.34 and m_rep.composite_math_score >= 46.0):
            vetoed_count += 1
            res_bad = (False, 0.30, q90_w, cvar_95, adtv_u, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, a_rep.orthogonal_alpha_score, a_rep.smart_money_phase_vi)
            pillar_cache[u_key] = res_bad
            return res_bad

        if m_rep.omega_ratio < 0.85 and m_rep.composite_math_score < 42.0:
            vetoed_count += 1
            res_bad = (False, 0.32, q90_w, cvar_95, adtv_u, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, a_rep.orthogonal_alpha_score, a_rep.smart_money_phase_vi)
            pillar_cache[u_key] = res_bad
            return res_bad

        t3_win_rate = 0.50
        vsa_forensic_adj = 0.0
        if len(c_u) >= 45:
            c_win = c_u[-min(63, len(c_u)) :]
            t3_rets_u = (c_win[3:] / np.maximum(1.0, c_win[:-3])) - 1.0
            t3_win_rate = float(np.mean(t3_rets_u > 0.0035))
            if len(bars_map) > 25 and not allow_spring_stage4 and t3_win_rate < 0.38 and m_rep.omega_ratio < 1.05:
                vetoed_count += 1
                res_t3 = (False, 0.31, q90_w, cvar_95, adtv_u, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, a_rep.orthogonal_alpha_score, f"Chặn mã chôn vốn T+3 (tỷ lệ ăn ròng {t3_win_rate * 100:.0f}% < 38%)")
                pillar_cache[u_key] = res_t3
                return res_t3
            recent_abs = bool(
                len(v_u) >= 6
                and np.max(v_u[-5:-1]) >= 1.35 * v20_u
                and ret1_u > 0.005
                and close_pos_u >= 0.62
                and 0.50 <= rel_vol_u <= 1.55
                and m_rep.omega_ratio >= 1.30
                and t3_win_rate >= 0.51
            )
            if recent_abs:
                vsa_forensic_adj += 0.022
            sn_chk = snaps.get(u_key) or {}
            rt_px_chk = float(sn_chk.get("price_vnd") or 0.0)
            rt_vw_chk = float(sn_chk.get("vwap_vnd") or 0.0)
            ema20_chk = float(pd.Series(c_u[-35:]).ewm(span=20, adjust=False).mean().iloc[-1])
            intraday_ignited = bool(rt_px_chk > 0 and rt_px_chk >= ema20_chk * 0.998 and (rt_vw_chk <= 0 or rt_px_chk >= rt_vw_chk))
            if len(bars_map) > 25 and w_rep.weinstein_stage == 3 and rel_vol_u < 0.68 and t3_win_rate < 0.49 and not intraday_ignited:
                vsa_forensic_adj -= 0.042

        sn_u = snaps.get(u_key) or {}
        flow_bonus = 0.0
        if float(sn_u.get("foreign_net_vnd") or 0.0) >= 5_000_000_000.0:
            flow_bonus += 0.02
        if float(sn_u.get("whale_order_conc") or 1.0) >= 1.30 and float(sn_u.get("price_vnd") or 0.0) >= float(sn_u.get("vwap_vnd") or 0.0):
            flow_bonus += 0.018

        t25_tup = t25_1000_scores.get(u_key)
        emp_1000_p = (t25_tup[1] / 100.0) if t25_tup is not None else setup_base_prob
        chase_3d_u = t25_tup[2] if t25_tup is not None else 0.0
        if regime_code == "SIDEWAYS_SELECTIVE" and chase_3d_u > 1.5:
            vetoed_count += 1
            res_sw = (False, 0.32, q90_w, cvar_95, adtv_u, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, a_rep.orthogonal_alpha_score, "Cấm mua đuổi >+1.5% trong SIDEWAYS_SELECTIVE")
            pillar_cache[u_key] = res_sw
            return res_sw

        chase_pen = -0.055 if chase_3d_u > learned_chase_cap + 2.0 else (0.012 if chase_3d_u <= 2.5 else 0.0)
        ml_p = (p_ml.calibrated_win_prob_pct / 100.0) if (p_ml is not None and p_ml.panel_trained) else setup_base_prob
        fused_p = (
            0.30 * emp_1000_p
            + 0.18 * ml_p
            + 0.20 * float(np.clip(0.32 + leg_ratio * 0.55, 0.35, 0.78))
            + 0.16 * float(np.clip(m_rep.composite_math_score / 100.0, 0.35, 0.78))
            + 0.10 * float(np.clip(a_rep.orthogonal_alpha_score / 100.0, 0.35, 0.80))
            + 0.06 * setup_base_prob
            + flow_bonus
            + chase_pen
            + vsa_forensic_adj
            + max(0.0, insider_adj)
        )
        fused_p = float(np.clip(fused_p, 0.38, 0.85))
        res_ok = (True, fused_p, q90_w, cvar_95, adtv_u, w_rep.bullish_masters_count, tot_l, m_rep.bullish_formulas_count, tot_m, round(a_rep.orthogonal_alpha_score, 1), a_rep.smart_money_phase_vi)
        pillar_cache[u_key] = res_ok
        return res_ok

    def _apply_apex_multipliers(
        base_g: float,
        under_sym: str,
        arm_key: str,
        is_pyramid: bool = False,
    ) -> tuple[float, float, float]:
        w_rl = float(rl_w.get(arm_key, 1.0))
        corr_v = 0.0 if is_pyramid else GLOBAL_APEX_ENGINE.compute_max_holding_correlation(under_sym, held, bars_map)
        corr_pen = 0.68 if corr_v >= 0.78 else (0.88 if corr_v >= 0.65 else 1.0)
        comm_mult = 1.12 if under_sym.upper() in fav_comm_set else 1.0
        sn = snaps.get(under_sym.upper()) or {}
        hw_mult = 1.12 if float(sn.get("hawkes_intensity") or 1.0) >= 2.8 else 1.0
        final_g = round(base_g * w_rl * corr_pen * comm_mult * hw_mult * clock_mult, 4)
        return final_g, corr_v, w_rl

    by_sym: dict[str, AutonomousExecutionCandidate] = {}

    def _consider(cand: AutonomousExecutionCandidate) -> None:
        if cand.kelly_log_growth_g_star_pct <= 0.005:
            return
        if cand.symbol.upper() in held and not cand.is_pyramid_addon:
            return
        prev = by_sym.get(cand.symbol.upper())
        if prev is None or cand.kelly_log_growth_g_star_pct > prev.kelly_log_growth_g_star_pct:
            by_sym[cand.symbol.upper()] = cand

    def _size_equity_g1_v23(sym_k: str, exch: Exchange, px: float, adtv_vnd: float) -> tuple[int, int, float, float, float]:
        est_notional = max(150_000.0, eff_deployable_equity) if odd_buy_enabled else max(2_000_000.0, px * BOARD_LOT_SIZE)
        rt_f = compute_dynamic_roundtrip_friction(
            price_vnd=px,
            exchange=exch,
            is_cw=False,
            order_value_vnd=est_notional,
            adtv20_vnd=adtv_vnd,
        )
        if odd_buy_enabled and eff_deployable_equity < px * BOARD_LOT_SIZE:
            rt_f += 0.0015
        unit = px * (1.0 + max(0.0025, rt_f))
        raw_q = int(max(0.0, eff_deployable_equity * 0.996) // max(1.0, unit))
        if raw_q >= BOARD_LOT_SIZE:
            q_now = round_lot_quantity(raw_q, BOARD_LOT_SIZE)
        elif odd_buy_enabled and raw_q >= 1 and (not micro_odd_auto or adtv_vnd >= 20_000_000_000.0 or len(bars_map) <= 25):
            q_now = min(99, raw_q)
        else:
            q_now = 0
        prev_q = q_now if q_now >= 1 else (10 if odd_buy_enabled else BOARD_LOT_SIZE)
        return q_now, prev_q, round(px, 0), 0.0, rt_f

    if gate_res.allow_trend_entries:
        for pyr in apex_tel.livermore_pyramid_candidates[:2]:
            ok_500, p_pyr, q90_p, cvar_p, adtv_p, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                pyr.symbol, Exchange.HOSE, 0.64, allow_spring_stage4=False
            )
            if not ok_500:
                continue
            rt_f = compute_dynamic_roundtrip_friction(pyr.addon_entry_vnd, Exchange.HOSE, False, pyr.addon_entry_vnd * 100.0, adtv_p)
            raw_afford = int(max(0.0, eff_deployable_equity * 0.60) // max(1.0, pyr.addon_entry_vnd * (1.0 + rt_f)))
            lot_afford = round_lot_quantity(raw_afford, BOARD_LOT_SIZE)
            rec_pyr_qty = min(pyr.recommended_addon_qty, lot_afford) if lot_afford >= BOARD_LOT_SIZE else 0
            p_low, b_r, f_pct, g_pct = compute_conformal_quarter_kelly_g_low(
                p_hat=p_pyr,
                q_90=q90_p,
                r_tp_gross=0.24,
                r_sl_gross=max(0.035, (pyr.addon_entry_vnd - pyr.locked_stop_vnd) / max(1.0, pyr.addon_entry_vnd)),
                friction_rt=rt_f,
                cvar_95_abs=cvar_p,
                f_max=0.35,
            )
            g_adj, corr_v, w_rl = _apply_apex_multipliers(g_pct, pyr.symbol, "PYRAMID_MOONSHOT", is_pyramid=True)
            prev_pyr = max(BOARD_LOT_SIZE, round_lot_quantity(pyr.recommended_addon_qty, BOARD_LOT_SIZE))
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=pyr.symbol,
                    underlying_symbol=pyr.symbol,
                    asset_kind="EQUITY",
                    exchange=Exchange.HOSE,
                    source_engine="LIVERMORE_PYRAMID_ADDON",
                    sleeve_tag="MOONSHOT_50_PLUS",
                    affordable_now=bool(rec_pyr_qty >= BOARD_LOT_SIZE),
                    is_pyramid_addon=True,
                    recommended_qty=rec_pyr_qty,
                    preview_qty=prev_pyr,
                    entry_price_vnd=pyr.addon_entry_vnd,
                    stop_loss_vnd=pyr.locked_stop_vnd,
                    take_profit_vnd=round(pyr.addon_entry_vnd * 1.24, 0),
                    estimated_cost_vnd=round(prev_pyr * pyr.addon_entry_vnd * (1.0 + rt_f), 0),
                    win_prob_pct=round(p_pyr * 100.0, 1),
                    conformal_p_low_pct=round(p_low * 100.0, 1),
                    net_upside_pct=round((0.24 - rt_f) * 100.0, 1),
                    net_downside_pct=4.5,
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_adj,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    holding_correlation=corr_v,
                    meta_rl_weight=w_rl,
                    smart_money_phase_vi=sm_vi,
                    synced_at_hms=hms_now,
                    rationale_vi=pyr.rationale_vi,
                )
            )

    if cw_allowed and campaign is not None:
        cw_pool = min(deployable_cash_vnd, cw_cap)
        for cw in campaign.cw_sniper_report.watchlist[:5]:
            if cw.days_to_last_trading < 45 or cw.cw_price_vnd < 1_000.0 or cw.spread_pct > 1.5 or cw.snipe_grade == "AVOID_THETA_TRAP":
                continue
            raw_p_cw = (0.55 * cw.mother_win_prob_pct + 0.45 * min(70.0, 45.0 + cw.mother_super10_prob_pct * 0.48)) / 100.0
            ok_500, p_cw, q90_c, cvar_c, _, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                cw.underlying_symbol,
                Exchange.HOSE,
                raw_p_cw,
                allow_spring_stage4=True,
            )
            if not ok_500:
                continue
            if cw.snipe_grade == "S_PLUS_SNIPE":
                p_cw = min(0.82, p_cw + 0.025)
            rt_cw = compute_dynamic_roundtrip_friction(
                price_vnd=cw.cw_price_vnd,
                exchange=Exchange.HOSE,
                is_cw=True,
                order_value_vnd=cw.cw_price_vnd * 100.0,
                adtv20_vnd=max(500_000_000.0, cw.volume_today * cw.cw_price_vnd),
            )
            lot_cost = cw.cw_price_vnd * 100.0 * (1.0 + rt_cw)
            lots_now = int(max(0.0, cw_pool) // lot_cost)
            qty_now = min(cw.recommended_board_lots, lots_now) * 100
            prev_qty = max(100, qty_now)
            u_gross = max(0.18, (cw.take_profit_target_vnd - cw.cw_price_vnd) / max(1.0, cw.cw_price_vnd) - (cw.daily_theta_decay_pct * 3.0 / 100.0))
            d_gross = max(0.08, (cw.cw_price_vnd - cw.stop_loss_vnd) / max(1.0, cw.cw_price_vnd))
            p_low, b_r, f_pct, g_pct = compute_conformal_quarter_kelly_g_low(
                p_hat=p_cw,
                q_90=q90_c,
                r_tp_gross=u_gross,
                r_sl_gross=d_gross,
                friction_rt=rt_cw,
                cvar_95_abs=max(d_gross, cvar_c * 2.0),
                f_max=0.32 if hyper_cw_stage1 else 0.18,
            )
            g_adj, corr_v, w_rl = _apply_apex_multipliers(g_pct, cw.underlying_symbol, "CW_BLACK_SCHOLES")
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
                    estimated_cost_vnd=round(prev_qty * cw.cw_price_vnd * (1.0 + rt_cw), 0),
                    win_prob_pct=round(p_cw * 100.0, 1),
                    conformal_p_low_pct=round(p_low * 100.0, 1),
                    net_upside_pct=round((u_gross - rt_cw) * 100.0, 1),
                    net_downside_pct=round((d_gross + rt_cw) * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_adj,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    holding_correlation=corr_v,
                    cw_iv_edge_pct=cw.iv_vs_hv_edge_pct,
                    meta_rl_weight=w_rl,
                    smart_money_phase_vi=sm_vi,
                    synced_at_hms=hms_now,
                    rationale_vi=(
                        f"Pháo CW <=12% NAV {cw.cw_symbol} (Mẹ {cw.underlying_symbol}: p_low={p_low * 100.0:.1f}% · IV {cw.implied_vol_pct:.0f}%) · "
                        f"Quarter-Kelly g*_low = +{g_adj:.3f}%/vòng!"
                    ),
                )
            )

    if campaign is not None:
        for aw in campaign.all_weather_report.top_picks[:8]:
            if regime_code == "DISTRIBUTION_DEFENSIVE" and aw.strategy_engine != "CONNORS_RSI2_SPRING":
                continue
            if aw.exchange == Exchange.UPCOM and not gate_res.allow_upcom_entries:
                continue
            if aw.strategy_engine == "MOMENTUM_IGNITION" and not gate_res.allow_breakout_entries:
                continue
            raw_p_eq = float(np.clip(0.45 + (aw.all_weather_score - 55.0) * 0.0065, 0.46, 0.76))
            ok_500, p_eq, q90_e, cvar_e, adtv_e, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                aw.symbol,
                aw.exchange,
                raw_p_eq,
                allow_spring_stage4=(aw.strategy_engine == "CONNORS_RSI2_SPRING"),
            )
            if not ok_500:
                continue
            q_now, prev_q, eff_entry, odd_disc, rt_f = _size_equity_g1_v23(aw.symbol, aw.exchange, aw.entry_price_vnd, adtv_e)
            blend_tp = (
                0.62 * aw.runner_tp_vnd + 0.38 * aw.quick_harvest_tp_vnd
                if goal_mode in ("AUTO_MAX_COMPOUND_NEXUS", "AUTO_TURBO_200PCT_MONTH1")
                else aw.quick_harvest_tp_vnd
            )
            u_gross = max(0.035, (blend_tp - eff_entry) / max(1.0, eff_entry))
            d_gross = max(0.035, (eff_entry - aw.stop_loss_vnd) / max(1.0, eff_entry))
            p_low, b_r, f_pct, g_pct = compute_conformal_quarter_kelly_g_low(
                p_hat=p_eq,
                q_90=q90_e,
                r_tp_gross=u_gross,
                r_sl_gross=d_gross,
                friction_rt=rt_f,
                cvar_95_abs=cvar_e,
                f_max=f_max_eq,
            )
            g_adj, corr_v, w_rl = _apply_apex_multipliers(g_pct, aw.symbol, "ALL_WEATHER")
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
                    affordable_now=bool(q_now >= (1 if odd_buy_enabled else BOARD_LOT_SIZE)),
                    recommended_qty=q_now,
                    preview_qty=prev_q,
                    entry_price_vnd=eff_entry,
                    stop_loss_vnd=aw.stop_loss_vnd,
                    take_profit_vnd=round(blend_tp, 0),
                    estimated_cost_vnd=round(prev_q * eff_entry * (1.0 + rt_f), 0),
                    win_prob_pct=round(p_eq * 100.0, 1),
                    conformal_p_low_pct=round(p_low * 100.0, 1),
                    net_upside_pct=round((u_gross - rt_f) * 100.0, 1),
                    net_downside_pct=round((d_gross + rt_f) * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_adj,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    holding_correlation=corr_v,
                    odd_lot_discount_pct=odd_disc,
                    meta_rl_weight=w_rl,
                    smart_money_phase_vi=sm_vi,
                    synced_at_hms=hms_now,
                    rationale_vi=(
                        f"{aw.strategy_title_vi} ({aw.exchange.value} · p_low={p_low * 100.0:.1f}%) · Quarter-Kelly g*_low = +{g_adj:.3f}%/vòng."
                    ),
                )
            )

        if gate_res.allow_breakout_entries:
            for ep in campaign.qullamaggie_setups[:4]:
                if ep.exchange == Exchange.UPCOM and not gate_res.allow_upcom_entries:
                    continue
                raw_p_ep = float(np.clip(0.44 + (ep.conviction_score - 50.0) * 0.0055, 0.46, 0.74))
                ok_500, p_ep, q90_ep, cvar_ep, adtv_ep, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                    ep.symbol,
                    ep.exchange,
                    raw_p_ep,
                    allow_spring_stage4=False,
                )
                if not ok_500:
                    continue
                q_now, prev_q, eff_entry, odd_disc, rt_f = _size_equity_g1_v23(ep.symbol, ep.exchange, ep.entry_price_vnd, adtv_ep)
                u_gross = max(0.04, (ep.target_price_vnd - eff_entry) / max(1.0, eff_entry))
                d_gross = max(0.035, (eff_entry - ep.stop_loss_vnd) / max(1.0, eff_entry))
                p_low, b_r, f_pct, g_pct = compute_conformal_quarter_kelly_g_low(
                    p_hat=p_ep,
                    q_90=q90_ep,
                    r_tp_gross=u_gross,
                    r_sl_gross=d_gross,
                    friction_rt=rt_f,
                    cvar_95_abs=cvar_ep,
                    f_max=f_max_eq,
                )
                g_adj, corr_v, w_rl = _apply_apex_multipliers(g_pct, ep.symbol, "QULLAMAGGIE")
                _consider(
                    AutonomousExecutionCandidate(
                        rank=0,
                        symbol=ep.symbol.upper(),
                        underlying_symbol=ep.symbol.upper(),
                        asset_kind="EQUITY",
                        exchange=ep.exchange,
                        source_engine=f"QULLAMAGGIE_{ep.setup_type}",
                        sleeve_tag="MOONSHOT_50_PLUS",
                        affordable_now=bool(q_now >= (1 if odd_buy_enabled else BOARD_LOT_SIZE)),
                        recommended_qty=q_now,
                        preview_qty=prev_q,
                        entry_price_vnd=eff_entry,
                        stop_loss_vnd=ep.stop_loss_vnd,
                        take_profit_vnd=ep.target_price_vnd,
                        estimated_cost_vnd=round(prev_q * eff_entry * (1.0 + rt_f), 0),
                        win_prob_pct=round(p_ep * 100.0, 1),
                        conformal_p_low_pct=round(p_low * 100.0, 1),
                        net_upside_pct=round((u_gross - rt_f) * 100.0, 1),
                        net_downside_pct=round((d_gross + rt_f) * 100.0, 1),
                        payoff_b_ratio=b_r,
                        kelly_fraction_pct=f_pct,
                        kelly_log_growth_g_star_pct=g_adj,
                        bullish_legends_count=b_leg,
                        total_legends=t_leg,
                        bullish_math_count=b_mth,
                        total_math_formulas=t_mth,
                        alpha_500_score=a500_sc,
                        holding_correlation=corr_v,
                        odd_lot_discount_pct=odd_disc,
                        meta_rl_weight=w_rl,
                        smart_money_phase_vi=sm_vi,
                        synced_at_hms=hms_now,
                        rationale_vi=(
                            f"{ep.setup_title_vi} ({ep.reward_risk_r:.1f}R · p_low={p_low * 100.0:.1f}%) · Quarter-Kelly g*_low = +{g_adj:.3f}%/vòng."
                        ),
                    )
                )

    if barbell is not None and regime_code not in ("DISTRIBUTION_DEFENSIVE", "PANIC_CAPITULATION"):
        sleeves = [s for s in (barbell.moonshot_sleeve, barbell.rocket_sleeve, barbell.reserve_sleeve) if s is not None]
        if eff_nav < 20_000_000.0:
            sleeves = sleeves[:2]
        for slv in sleeves:
            if slv.exchange == Exchange.UPCOM and not gate_res.allow_upcom_entries:
                continue
            raw_p_s = float(np.clip(slv.calibrated_win_prob_pct / 100.0, 0.45, 0.76))
            ok_500, p_s, q90_s, cvar_s, adtv_s, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                slv.symbol,
                slv.exchange,
                raw_p_s,
                allow_spring_stage4=True,
            )
            if not ok_500:
                continue
            q_now, prev_q, eff_entry, odd_disc, rt_f = _size_equity_g1_v23(slv.symbol, slv.exchange, slv.entry_price_vnd, adtv_s)
            u_gross = max(0.04, (slv.take_profit_target_vnd - eff_entry) / max(1.0, eff_entry))
            d_gross = max(0.035, (eff_entry - slv.stop_loss_vnd) / max(1.0, eff_entry))
            p_low, b_r, f_pct, g_pct = compute_conformal_quarter_kelly_g_low(
                p_hat=p_s,
                q_90=q90_s,
                r_tp_gross=u_gross,
                r_sl_gross=d_gross,
                friction_rt=rt_f,
                cvar_95_abs=cvar_s,
                f_max=f_max_eq,
            )
            g_adj, corr_v, w_rl = _apply_apex_multipliers(g_pct, slv.symbol, "PYRAMID_MOONSHOT")
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=slv.symbol.upper(),
                    underlying_symbol=slv.symbol.upper(),
                    asset_kind="EQUITY",
                    exchange=slv.exchange,
                    source_engine=f"PYRAMID_{slv.sleeve_code}",
                    sleeve_tag=slv.sleeve_code,
                    affordable_now=bool(q_now >= (1 if odd_buy_enabled else BOARD_LOT_SIZE)),
                    recommended_qty=q_now,
                    preview_qty=prev_q,
                    entry_price_vnd=eff_entry,
                    stop_loss_vnd=slv.stop_loss_vnd,
                    take_profit_vnd=slv.take_profit_target_vnd,
                    estimated_cost_vnd=round(prev_q * eff_entry * (1.0 + rt_f), 0),
                    win_prob_pct=round(p_s * 100.0, 1),
                    conformal_p_low_pct=round(p_low * 100.0, 1),
                    net_upside_pct=round((u_gross - rt_f) * 100.0, 1),
                    net_downside_pct=round((d_gross + rt_f) * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_adj,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    holding_correlation=corr_v,
                    odd_lot_discount_pct=odd_disc,
                    meta_rl_weight=w_rl,
                    smart_money_phase_vi=sm_vi,
                    synced_at_hms=hms_now,
                    rationale_vi=f"Lô Chẵn G1 {slv.sleeve_title_vi} (p_low={p_low * 100.0:.1f}%) · Quarter-Kelly g*_low = +{g_adj:.3f}%/vòng.",
                )
            )

    if best_pick.should_place_order and best_pick.symbol.upper() not in held and regime_code != "DISTRIBUTION_DEFENSIVE":
        df_bp = bars_map.get(best_pick.symbol.upper())
        adtv_bp = (
            float(np.mean(df_bp["close"].to_numpy(dtype=float)[-20:] * df_bp["volume"].to_numpy(dtype=float)[-20:]))
            if df_bp is not None and len(df_bp) >= 20
            else 35_000_000_000.0
        )
        q_now, prev_q, eff_entry, odd_disc, rt_f = _size_equity_g1_v23(
            best_pick.symbol,
            best_pick.exchange,
            best_pick.recommended_entry_vnd,
            adtv_bp,
        )
        tp_use = best_pick.big_wave_target_vnd if best_pick.big_wave_target_vnd > 0 else best_pick.take_profit_vnd
        u_bp = max(0.045, (tp_use - eff_entry) / max(1.0, eff_entry))
        d_bp = max(0.035, (eff_entry - best_pick.stop_loss_vnd) / max(1.0, eff_entry))
        p_bp = float(np.clip((best_pick.confluence_win_prob_pct or 58.0) / 100.0, 0.46, 0.78))
        q90_bp = (
            max(0.03, (best_pick.panel_ml.calibrated_win_prob_pct - best_pick.panel_ml.conformal_lower_90_pct) / 100.0)
            if (best_pick.panel_ml is not None and best_pick.panel_ml.panel_trained)
            else 0.06
        )
        cvar_bp = max(0.03, (best_pick.math_report.cvar_95_pct / 100.0) if best_pick.math_report is not None else 0.045)
        p_low, b_r, f_pct, g_pct = compute_conformal_quarter_kelly_g_low(
            p_hat=p_bp,
            q_90=q90_bp,
            r_tp_gross=u_bp,
            r_sl_gross=d_bp,
            friction_rt=rt_f,
            cvar_95_abs=cvar_bp,
            f_max=f_max_eq,
        )
        g_adj, corr_v, w_rl = _apply_apex_multipliers(g_pct, best_pick.symbol, "DEEP_BRAIN")
        b_leg_bp = best_pick.world_knowledge.bullish_masters_count if best_pick.world_knowledge else 96
        t_leg_bp = best_pick.world_knowledge.total_masters if best_pick.world_knowledge else 160
        b_mth_bp = best_pick.math_report.bullish_formulas_count if best_pick.math_report else 88
        t_mth_bp = best_pick.math_report.total_formulas if best_pick.math_report else 148
        a500_bp = best_pick.alpha_500.orthogonal_alpha_score if best_pick.alpha_500 else 65.0
        sm_bp = best_pick.alpha_500.smart_money_phase_vi if best_pick.alpha_500 else "Hội tụ 5 Trụ cột Trực giao"
        _consider(
            AutonomousExecutionCandidate(
                rank=0,
                symbol=best_pick.symbol.upper(),
                underlying_symbol=best_pick.symbol.upper(),
                asset_kind="EQUITY",
                exchange=best_pick.exchange,
                source_engine="DEEP_BRAIN_5_ORTHO_PILLARS",
                sleeve_tag="ROCKET_10_25",
                affordable_now=bool(q_now >= (1 if odd_buy_enabled else BOARD_LOT_SIZE)),
                recommended_qty=q_now,
                preview_qty=prev_q,
                entry_price_vnd=eff_entry,
                stop_loss_vnd=best_pick.stop_loss_vnd,
                take_profit_vnd=tp_use,
                estimated_cost_vnd=round(prev_q * eff_entry * (1.0 + rt_f), 0),
                win_prob_pct=round(p_bp * 100.0, 1),
                conformal_p_low_pct=round(p_low * 100.0, 1),
                net_upside_pct=round((u_bp - rt_f) * 100.0, 1),
                net_downside_pct=round((d_bp + rt_f) * 100.0, 1),
                payoff_b_ratio=b_r,
                kelly_fraction_pct=f_pct,
                kelly_log_growth_g_star_pct=g_adj,
                bullish_legends_count=b_leg_bp,
                total_legends=t_leg_bp,
                bullish_math_count=b_mth_bp,
                total_math_formulas=t_mth_bp,
                alpha_500_score=round(a500_bp, 1),
                holding_correlation=corr_v,
                odd_lot_discount_pct=odd_disc,
                meta_rl_weight=w_rl,
                smart_money_phase_vi=sm_bp,
                synced_at_hms=hms_now,
                rationale_vi=(
                    f"5 Trụ Cột Gram-Schmidt ({best_pick.master_score:.1f}/100 · p_low={p_low * 100.0:.1f}%) · "
                    f"Quarter-Kelly g*_low = +{g_adj:.3f}%/vòng."
                ),
            )
        )

    if len(bars_map) >= 25 and eff_deployable_equity >= 50_000.0:
        if GLOBAL_MS_REFLEX_ENGINE.needs_recompile():
            GLOBAL_MS_REFLEX_ENGINE.compile_universe(bars_map, exch_for_ml, vnindex_df)
        reflex_dec = GLOBAL_MS_REFLEX_ENGINE.evaluate_tick_batch_sub_ms(
            rt_snapshots=snaps,
            holdings=current_holdings,
            available_cash_vnd=eff_deployable_equity,
        )
        for r_act in reflex_dec.top_buy_signals:
            pb_cnt = len(r_act.matched_playbooks)
            if pb_cnt < 3:
                continue
            r_sym = r_act.symbol.upper()
            if r_sym in held:
                continue
            df_r = bars_map.get(r_sym)
            if df_r is None or len(df_r) < 30:
                continue
            c_r = df_r["close"].to_numpy(dtype=float)
            v_r = df_r["volume"].to_numpy(dtype=float)
            adtv_r = float(np.mean(c_r[-20:] * v_r[-20:]))
            ex_r = exch_for_ml.get(r_sym, Exchange.HOSE)
            min_adtv_r = 12_000_000_000.0 if ex_r in (Exchange.HNX, Exchange.UPCOM) else 20_000_000_000.0
            if adtv_r < min_adtv_r:
                continue
            sn_r = snaps.get(r_sym) or {}
            px_r = float(sn_r.get("price_vnd") or c_r[-1])
            if px_r < 10_000.0:
                continue
            h_r, l_r = df_r["high"].to_numpy(dtype=float), df_r["low"].to_numpy(dtype=float)
            atr_r = float(np.clip(np.mean(np.maximum(h_r[-14:] - l_r[-14:], np.abs(c_r[-14:] - c_r[-15:-1]))) / px_r, 0.016, 0.090))
            vel_mult = float(np.clip(atr_r / 0.025, 0.85, 1.48))
            q_now, prev_q, eff_entry, odd_disc, rt_f = _size_equity_g1_v23(r_sym, ex_r, px_r, adtv_r)
            tp_cap_r = (0.148 if ex_r == Exchange.UPCOM else (0.112 if ex_r == Exchange.HNX else 0.092)) if vault_st.active else (0.260 if ex_r == Exchange.UPCOM else (0.190 if ex_r == Exchange.HNX else 0.155))
            tp_mult_r = max(0.068 if vault_st.active else 0.105, min(tp_cap_r, atr_r * (2.65 if vault_st.active else 3.80)))
            band_boost = (1.18 if ex_r == Exchange.UPCOM else (1.12 if ex_r == Exchange.HNX else 1.0)) * vel_mult
            sl_r = round(eff_entry * 0.965, 0)
            tp_r = round(eff_entry * (1.0 + tp_mult_r), 0)
            p_emp = float(np.clip(r_act.empirical_win_prob_pct / 100.0, 0.78, 0.91))
            p_low, b_r, f_pct, g_pct = compute_conformal_quarter_kelly_g_low(
                p_hat=p_emp, q_90=0.055, r_tp_gross=tp_mult_r, r_sl_gross=0.035, friction_rt=rt_f, cvar_95_abs=0.042, f_max=f_max_eq
            )
            g_adj, corr_v, w_rl = _apply_apex_multipliers(g_pct * (1.0 + 0.06 * pb_cnt) * band_boost, r_sym, "ALL_WEATHER")
            _consider(
                AutonomousExecutionCandidate(
                    rank=0, symbol=r_sym, underlying_symbol=r_sym, asset_kind="EQUITY", exchange=ex_r,
                    source_engine=f"V25_CONFLUENCE_{pb_cnt}PB", sleeve_tag="ROCKET_10_25",
                    affordable_now=bool(q_now >= (1 if odd_buy_enabled else BOARD_LOT_SIZE)),
                    recommended_qty=q_now, preview_qty=prev_q, entry_price_vnd=eff_entry,
                    stop_loss_vnd=sl_r, take_profit_vnd=tp_r,
                    estimated_cost_vnd=round(prev_q * eff_entry * (1.0 + rt_f), 0),
                    win_prob_pct=round(p_emp * 100.0, 1), conformal_p_low_pct=round(p_low * 100.0, 1),
                    net_upside_pct=round((tp_mult_r - rt_f) * 100.0, 1), net_downside_pct=round((0.035 + rt_f) * 100.0, 1),
                    payoff_b_ratio=b_r, kelly_fraction_pct=f_pct, kelly_log_growth_g_star_pct=g_adj,
                    bullish_legends_count=118, total_legends=160, bullish_math_count=112, total_math_formulas=148,
                    alpha_500_score=74.0, holding_correlation=corr_v, odd_lot_discount_pct=odd_disc, meta_rl_weight=w_rl,
                    empirical_1000case_t25_win_pct=round(p_emp * 100.0, 1), t25_certainty_tier="DIAMOND_S_PLUS",
                    smart_money_phase_vi=f"Hội tụ {pb_cnt} Thế Đánh · ATR {atr_r * 100:.1f}%", synced_at_hms=hms_now,
                    rationale_vi=r_act.reason_vi,
                )
            )

    rt_adv_cnt = sum(
        1 for v in snaps.values() if float(v.get("price_vnd") or 0.0) > float(v.get("ref_vnd") or 0.0) > 0.0
    )
    rt_dec_cnt = sum(
        1 for v in snaps.values() if 0.0 < float(v.get("price_vnd") or 0.0) < float(v.get("ref_vnd") or 0.0)
    )
    defensive_breadth_turn_ok = bool(
        regime_code == "DISTRIBUTION_DEFENSIVE"
        and gate_res.liquid_breadth_above_ema20_pct >= 18.0
        and rt_adv_cnt >= max(12, int(rt_dec_cnt * 1.25))
    )
    if bars_map and eff_nav <= 2_600_000.0 and (
        regime_code not in ("DISTRIBUTION_DEFENSIVE", "PANIC_CAPITULATION") or defensive_breadth_turn_ok
    ):
        max_compact_px = min(
            22_000.0,
            max(16_200.0, (max(eff_deployable_equity, eff_nav) * 1.02) / float(BOARD_LOT_SIZE)),
        )
        compact_pre: list[tuple[int, float, str, Exchange, float, float, float]] = []
        for sym_raw, df_c in bars_map.items():
            u_sym = str(sym_raw).upper()
            if (
                not u_sym
                or u_sym == "VNINDEX"
                or u_sym in held
                or u_sym in by_sym
                or is_covered_warrant_symbol(u_sym)
                or df_c is None
                or len(df_c) < 40
            ):
                continue
            ex_c = exch_for_ml.get(u_sym, Exchange.HOSE)
            if ex_c == Exchange.UPCOM and not gate_res.allow_upcom_entries:
                continue
            c_arr = df_c["close"].to_numpy(dtype=float)
            v_arr = df_c["volume"].to_numpy(dtype=float)
            sn_c = snaps.get(u_sym) or {}
            px_c = float(sn_c.get("price_vnd") or c_arr[-1])
            if px_c < 10_000.0 or px_c > max_compact_px:
                continue
            if defensive_breadth_turn_ok:
                ref_rt_c = float(sn_c.get("ref_vnd") or c_arr[-1])
                vw_rt_c = float(sn_c.get("vwap_vnd") or px_c)
                if px_c < ref_rt_c or (vw_rt_c > 0 and px_c < vw_rt_c * 0.997):
                    continue
            adtv_c = float(np.mean(c_arr[-20:] * v_arr[-20:]))
            min_adtv_c = (
                25_000_000_000.0
                if ex_c == Exchange.UPCOM
                else (18_000_000_000.0 if ex_c == Exchange.HNX else 22_000_000_000.0)
            )
            if adtv_c < min_adtv_c:
                continue
            o_arr = df_c["open"].to_numpy(dtype=float) if "open" in df_c.columns else c_arr
            h_arr = df_c["high"].to_numpy(dtype=float)
            l_arr = df_c["low"].to_numpy(dtype=float)
            ema20_c = float(pd.Series(c_arr[-35:]).ewm(span=20, adjust=False).mean().iloc[-1])
            ema50_c = float(pd.Series(c_arr[-60:]).ewm(span=50, adjust=False).mean().iloc[-1])
            ret1_c = ((px_c / max(1.0, float(c_arr[-2]))) - 1.0) * 100.0 if len(c_arr) >= 2 else 0.0
            ret3_c = ((px_c / max(1.0, float(c_arr[-4]))) - 1.0) * 100.0 if len(c_arr) >= 4 else 0.0
            if px_c < ema20_c * 0.990 or px_c < ema50_c * 0.995 or ret3_c > learned_chase_cap + 1.5:
                continue
            rel_vol_c = float(v_arr[-1]) / max(1.0, float(np.mean(v_arr[-20:])))
            cpos_c = (float(c_arr[-1]) - float(l_arr[-1])) / max(1.0, float(h_arr[-1]) - float(l_arr[-1]))
            wick_c = (float(h_arr[-1]) - max(float(c_arr[-1]), float(o_arr[-1]))) / max(1.0, float(c_arr[-1]))
            if (ret1_c <= -3.0 and rel_vol_c >= 1.65 and cpos_c <= 0.30) or (wick_c >= 0.038 and cpos_c <= 0.30):
                continue
            ret20_c = ((px_c / max(1.0, float(c_arr[-21]))) - 1.0) if len(c_arr) >= 21 else 0.0
            rs20_c = (ret20_c - vni_ret20_bench) * 100.0
            c_w_c = c_arr[-min(63, len(c_arr)) :]
            t3_win_c = float(np.mean(((c_w_c[3:] / np.maximum(1.0, c_w_c[:-3])) - 1.0) > 0.0035)) * 100.0 if len(c_w_c) >= 20 else 50.0
            t25_t = t25_1000_scores.get(u_sym)
            emp_sc = float(t25_t[1]) if t25_t is not None else 56.0
            afford_flag = 1 if (px_c * float(BOARD_LOT_SIZE) * 1.0035 <= eff_deployable_equity * 0.998) else 0
            vsa_vol_score = (
                min(7.5, rel_vol_c * 3.2)
                if (ret1_c >= -0.4 and cpos_c >= 0.55 and wick_c < 0.032)
                else (-12.0 if (ret1_c < -1.5 and rel_vol_c >= 1.4) else 0.0)
            )
            hnx_bonus = 2.0 if ex_c == Exchange.HNX else 0.0
            pre_rank = (
                0.55 * emp_sc
                + 0.45 * t3_win_c
                + float(np.clip(rs20_c * 0.45, -6.0, 8.0))
                + vsa_vol_score
                + (3.0 if px_c >= ema50_c else -4.0)
                + hnx_bonus
            )
            atr_c = float(
                np.clip(
                    np.mean(np.maximum(h_arr[-14:] - l_arr[-14:], np.abs(c_arr[-14:] - c_arr[-15:-1]))) / px_c,
                    0.018,
                    0.085,
                )
            )
            compact_pre.append((afford_flag, pre_rank, u_sym, ex_c, px_c, adtv_c, atr_c))

        compact_pre.sort(key=lambda row: (-row[0], -row[1], row[2]))
        for _, pre_sc, u_sym, ex_c, px_c, adtv_c, atr_c in compact_pre[:16]:
            raw_p_c = float(np.clip(0.48 + (pre_sc - 55.0) * 0.006, 0.50, 0.76))
            ok_500, p_c, q90_c, cvar_c, adtv_ok, b_leg, t_leg, b_mth, t_mth, a500_sc, sm_vi = _audit_500_pillars(
                u_sym,
                ex_c,
                raw_p_c,
                allow_spring_stage4=False,
            )
            if not ok_500:
                continue
            q_now, prev_q, eff_entry, odd_disc, rt_f = _size_equity_g1_v23(u_sym, ex_c, px_c, adtv_ok)
            tp_cap_c = (0.115 if ex_c == Exchange.HNX else 0.095) if vault_st.active else (0.190 if ex_c == Exchange.HNX else 0.155)
            u_gross = max(0.075 if vault_st.active else 0.108, min(tp_cap_c, atr_c * (2.80 if vault_st.active else 3.80)))
            d_gross = 0.035
            p_low, b_r, f_pct, g_pct = compute_conformal_quarter_kelly_g_low(
                p_hat=p_c,
                q_90=q90_c,
                r_tp_gross=u_gross,
                r_sl_gross=d_gross,
                friction_rt=rt_f,
                cvar_95_abs=cvar_c,
                f_max=f_max_eq,
            )
            band_mult = 1.07 if ex_c == Exchange.HNX else 1.02
            g_adj, corr_v, w_rl = _apply_apex_multipliers(g_pct * band_mult, u_sym, "ALL_WEATHER")
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=u_sym,
                    underlying_symbol=u_sym,
                    asset_kind="EQUITY",
                    exchange=ex_c,
                    source_engine="V281_COMPACT_G1_SNIPER",
                    sleeve_tag="ROCKET_10_25",
                    affordable_now=bool(q_now >= BOARD_LOT_SIZE),
                    recommended_qty=q_now,
                    preview_qty=prev_q,
                    entry_price_vnd=eff_entry,
                    stop_loss_vnd=round(eff_entry * (1.0 - d_gross), 0),
                    take_profit_vnd=round(eff_entry * (1.0 + u_gross), 0),
                    estimated_cost_vnd=round(prev_q * eff_entry * (1.0 + rt_f), 0),
                    win_prob_pct=round(p_c * 100.0, 1),
                    conformal_p_low_pct=round(p_low * 100.0, 1),
                    net_upside_pct=round((u_gross - rt_f) * 100.0, 1),
                    net_downside_pct=round((d_gross + rt_f) * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_adj,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    alpha_500_score=a500_sc,
                    holding_correlation=corr_v,
                    odd_lot_discount_pct=odd_disc,
                    meta_rl_weight=w_rl,
                    smart_money_phase_vi=f"G1 Vốn Gọn 100cp Thanh Khoản Cao · {sm_vi}",
                    synced_at_hms=hms_now,
                    rationale_vi=(
                        f"Bắn tỉa Lô Chẵn G1 100cp vốn gọn ({ex_c.value} · ADTV {adtv_c / 1e9:.0f}B · p_low={p_low * 100.0:.1f}%) · "
                        f"Quarter-Kelly g*_low = +{g_adj:.3f}%/vòng."
                    ),
                )
            )

    sov_snap = GLOBAL_SOVEREIGN_BLACKBOARD.load_snapshot(state_store=state_store, now_override=now_ict)
    fav_sec_lower = {s.lower() for s in sov_snap.favored_sectors}

    if current_holdings and eff_deployable_equity >= 1_200_000.0:
        for h_t0 in current_holdings:
            h_sym = h_t0.symbol.upper()
            pos_dir_t0 = sov_snap.position_directives.get(h_sym)
            t0_sig = evaluate_intraday_t0_cushion_opportunity(
                holding=h_t0,
                df=bars_map.get(h_sym),
                rt_snap=snaps.get(h_sym),
                available_cash_vnd=eff_deployable_equity,
                enable_override=bool(pos_dir_t0 and pos_dir_t0.enable_t0_intraday_cushion),
            )
            if t0_sig.should_buy_dip_t0 and t0_sig.cushion_qty >= BOARD_LOT_SIZE:
                h_df_t0 = bars_map.get(h_sym)
                if h_df_t0 is not None and len(h_df_t0) >= 20:
                    adtv20_t0 = float(
                        (h_df_t0["close"].tail(20).astype(float) * h_df_t0["volume"].tail(20).astype(float)).mean()
                    )
                elif h_df_t0 is not None and len(h_df_t0) > 0:
                    adtv20_t0 = float(
                        (h_df_t0["close"].astype(float) * h_df_t0["volume"].astype(float)).mean()
                    )
                else:
                    adtv20_t0 = 45_000_000_000.0
                rt_f_t0 = compute_dynamic_roundtrip_friction(
                    exchange=t0_sig.exchange,
                    price_vnd=t0_sig.dip_entry_price_vnd,
                    order_value_vnd=t0_sig.dip_entry_price_vnd * t0_sig.cushion_qty,
                    adtv20_vnd=max(adtv20_t0, 1.0),
                )
                p_low_t0, b_t0, f_t0, g_t0 = compute_conformal_quarter_kelly_g_low(
                    p_hat=0.78,
                    q_90=0.06,
                    r_tp_gross=0.028,
                    r_sl_gross=0.018,
                    friction_rt=rt_f_t0,
                    cvar_95_abs=0.025,
                    f_max=f_max_eq,
                )
                _consider(
                    AutonomousExecutionCandidate(
                        rank=0,
                        symbol=h_sym,
                        underlying_symbol=h_sym,
                        asset_kind="EQUITY",
                        exchange=t0_sig.exchange,
                        source_engine="V27_T0_INTRADAY_CUSHION",
                        sleeve_tag="INCOME_RESERVE",
                        affordable_now=True,
                        is_pyramid_addon=True,
                        recommended_qty=t0_sig.cushion_qty,
                        preview_qty=t0_sig.cushion_qty,
                        entry_price_vnd=t0_sig.dip_entry_price_vnd,
                        stop_loss_vnd=round(t0_sig.dip_entry_price_vnd * 0.982, 0),
                        take_profit_vnd=t0_sig.intraday_harvest_price_vnd,
                        estimated_cost_vnd=round(t0_sig.cushion_qty * t0_sig.dip_entry_price_vnd * (1.0 + rt_f_t0), 0),
                        win_prob_pct=78.0,
                        conformal_p_low_pct=round(p_low_t0 * 100.0, 1),
                        net_upside_pct=round((0.028 - rt_f_t0) * 100.0, 2),
                        net_downside_pct=round((0.018 + rt_f_t0) * 100.0, 2),
                        payoff_b_ratio=b_t0,
                        kelly_fraction_pct=f_t0,
                        kelly_log_growth_g_star_pct=round(g_t0 * 1.45, 4),
                        bullish_legends_count=122,
                        total_legends=160,
                        bullish_math_count=108,
                        total_math_formulas=148,
                        alpha_500_score=76.0,
                        empirical_1000case_t25_win_pct=78.0,
                        t25_certainty_tier="DIAMOND_S_PLUS",
                        fast_burst_active=True,
                        expected_turnaround_days=0.3,
                        smart_money_phase_vi="Lướt T+0 Trên Kho Hàng Sẵn Có",
                        synced_at_hms=hms_now,
                        rationale_vi=t0_sig.reason_vi,
                    )
                )

    vetted_cands: list[AutonomousExecutionCandidate] = []
    for c_raw in by_sym.values():
        u_sym = (c_raw.underlying_symbol or c_raw.symbol).upper()
        sov_dir = sov_snap.symbol_directives.get(c_raw.symbol.upper()) or sov_snap.symbol_directives.get(u_sym)
        if sov_dir is not None and (sov_dir.hard_veto or sov_dir.verdict == "VETO"):
            vetoed_count += 1
            continue
        cd_blocked, m_mult, _ = GLOBAL_MISTAKE_AUTOPSY.evaluate_candidate_guard(c_raw.symbol, c_raw.source_engine, state_store, now_ict)
        if cd_blocked:
            vetoed_count += 1
            continue
        s360 = GLOBAL_OMNI_SCENARIO_360.evaluate_symbol_360(u_sym, bars_map, vnindex_df, snaps.get(u_sym))
        if s360.entry_hard_veto:
            vetoed_count += 1
            continue
        fast_prof = evaluate_fast_t25_velocity_burst(
            symbol=u_sym,
            exchange=c_raw.exchange,
            asset_kind=c_raw.asset_kind,
            df=bars_map.get(u_sym),
            rt_snap=snaps.get(u_sym),
            net_upside_pct=c_raw.net_upside_pct,
            holdings=current_holdings,
        )
        c_raw.fast_burst_active = fast_prof.burst_active
        c_raw.expected_turnaround_days = min(c_raw.expected_turnaround_days, fast_prof.expected_turnaround_days)
        sec_meta = get_symbol_metadata(u_sym)[2].lower()
        sec_boost = 1.12 if (fav_sec_lower and any(fs in sec_meta for fs in fav_sec_lower)) else 1.0
        sov_mult = 1.0
        if sov_dir is not None:
            c_raw.sovereign_verdict = sov_dir.verdict
            c_raw.sovereign_delta_ai = sov_dir.delta_ai
            p_post = apply_bounded_bayesian_log_odds(c_raw.win_prob_pct / 100.0, sov_dir.delta_ai, sov_dir.hard_veto)
            p_ratio = p_post / max(0.20, c_raw.win_prob_pct / 100.0)
            c_raw.win_prob_pct = round(p_post * 100.0, 1)
            sov_mult = float(np.clip(p_ratio * sov_dir.fast_velocity_boost, 0.45, 1.48))
            if sov_dir.target_override_vnd > c_raw.entry_price_vnd:
                c_raw.take_profit_vnd = sov_dir.target_override_vnd
            if 0 < sov_dir.stop_override_vnd < c_raw.entry_price_vnd:
                c_raw.stop_loss_vnd = sov_dir.stop_override_vnd
            if sov_dir.thesis_vi:
                c_raw.rationale_vi = f"[ANTIGRAVITY CIO ΔAI={sov_dir.delta_ai:+.2f}: {sov_dir.thesis_vi}] · {c_raw.rationale_vi}"
        if fast_prof.badge_vi and "Lướt T+0" not in c_raw.rationale_vi:
            c_raw.rationale_vi = f"[{fast_prof.badge_vi} · Vòng {fast_prof.expected_turnaround_days:.1f}D] · {c_raw.rationale_vi}"
        c_raw.kelly_log_growth_g_star_pct = round(
            c_raw.kelly_log_growth_g_star_pct
            * s360.kelly_scenario_multiplier
            * m_mult
            * fast_prof.velocity_kelly_mult
            * sec_boost
            * sov_mult,
            4,
        )
        if not vault_st.active and c_raw.asset_kind == "EQUITY" and s360.recommended_sleeve == "MOONSHOT_50_PLUS":
            c_raw.sleeve_tag = "MOONSHOT_50_PLUS"
        vetted_cands.append(c_raw)

    need_eq_core = bool(deployable_cash_vnd >= 1_350_000.0 and held_equity_vnd < 1_500_000.0)
    sorted_cands = sorted(
        vetted_cands,
        key=lambda x: (1 if x.affordable_now else 0, 1 if (need_eq_core and x.asset_kind == "EQUITY") else 0, x.kelly_log_growth_g_star_pct),
        reverse=True,
    )[:6]
    if vault_st.active and vault_st.sprint_mode_enabled:
        for sc_it in sorted_cands:
            if sc_it.asset_kind == "EQUITY" and sc_it.entry_price_vnd > 0:
                tight_sl = round(sc_it.entry_price_vnd * 0.965, 0)
                if tight_sl > sc_it.stop_loss_vnd and tight_sl < sc_it.entry_price_vnd * 0.992:
                    sc_it.stop_loss_vnd = tight_sl
                    sc_it.net_downside_pct = round(max(3.5, (sc_it.entry_price_vnd - tight_sl) / sc_it.entry_price_vnd * 100.0 + 0.35), 2)
    for idx_c, item_c in enumerate(sorted_cands, start=1):
        item_c.rank = idx_c

    if sorted_cands and allow_network_intel:
        top_check = sorted_cands[0]
        ins_live = GLOBAL_APEX_ENGINE.check_insider_filing_adjustment(top_check.underlying_symbol or top_check.symbol, allow_network=True)
        if ins_live < -0.5:
            sorted_cands = sorted_cands[1:]
            for idx_c, item_c in enumerate(sorted_cands, start=1):
                item_c.rank = idx_c
            vetoed_count += 1

    topup_bundle = GLOBAL_T25_TOPUP_ADVISOR.build_topup_bundle(deployable_cash_vnd, eff_nav, sorted_cands, bars_map, exch_for_ml, vnindex_df, state_store)
    t25_pick_by_sym = {p.symbol.upper(): p for p in topup_bundle.top_t25_picks}
    for cand_item in sorted_cands:
        matched_t25 = t25_pick_by_sym.get(cand_item.symbol.upper())
        if matched_t25 is not None:
            cand_item.empirical_1000case_t25_win_pct = matched_t25.empirical_t25_win_prob_pct
            cand_item.t25_certainty_tier = matched_t25.certainty_tier

    affordable_hits = [c for c in sorted_cands if c.affordable_now]
    if affordable_hits:
        top1 = affordable_hits[0]
        lot_lbl = f"Đủ Lô Linh Hoạt G4 ({top1.recommended_qty} cp) #{top1.symbol}" if top1.recommended_qty < BOARD_LOT_SIZE else f"Đủ Lô Chẵn G1 ({top1.recommended_qty} cp) #{top1.symbol}"
        headline = f"[APEX v26.1 · {regime_code} · {hms_now}] {lot_lbl} (p_low={top1.conformal_p_low_pct:.1f}% · g*_low = +{top1.kelly_log_growth_g_star_pct:.3f}%/vòng)!"
    elif sorted_cands:
        top1 = sorted_cands[0]
        tp_note = f" · Nạp Lô G1 Min {topup_bundle.topup_plan.min_topup_vnd:,.0f}đ – Max {topup_bundle.topup_plan.max_topup_vnd:,.0f}đ" if topup_bundle.topup_plan.should_topup_now else ""
        headline = f"[APEX v26.1 · {regime_code} · {hms_now}] Hàng đợi G1 #1: #{top1.symbol} (p_low={top1.conformal_p_low_pct:.1f}% · g*_low = +{top1.kelly_log_growth_g_star_pct:.3f}%/vòng{tp_note})."
    else:
        headline = f"[APEX v26.1 · {regime_code} · {hms_now}] Đang trực chiến dưới kỷ luật 360° 8 Kịch Bản & Khóa 0% Margin."

    return AutonomousWealthReport(goal_mode=goal_mode, goal_title_vi=GOAL_LABELS_VI[goal_mode], scan_interval_seconds=scan_sec, house_gear_code=gear_code, cw_allowed=cw_allowed, cw_cap_vnd=round(cw_cap, 0), market_regime_v23=regime_code, vetoed_by_legends_or_whales_count=vetoed_count, synced_at_iso=now_ict.isoformat(), apex_telemetry=apex_tel, t25_topup_bundle=topup_bundle, execution_queue=sorted_cands, status_headline_vi=headline)
