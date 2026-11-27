import math
from typing import Literal

import numpy as np
from pydantic import BaseModel

from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange
from backend.core.vn_rules import BOARD_LOT_SIZE, round_lot_quantity
from backend.quant.barbell_65_35_engine import BarbellDualSleevePlan, SleeveCode
from backend.quant.deep_brain import FinalOrderDecision
from backend.quant.million_vnd_campaign import MillionVndCampaignPlan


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
    rationale_vi: str


class AutonomousWealthReport(BaseModel):
    goal_mode: AutonomousGoalMode
    goal_title_vi: str
    scan_interval_seconds: int
    house_gear_code: str
    cw_allowed: bool
    cw_cap_vnd: float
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
    p = float(np.clip(win_prob, 0.25, 0.82))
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
) -> AutonomousWealthReport:
    held = {s.upper() for s in (held_symbols or set())}
    eff_nav = max(current_nav_vnd, deployable_cash_vnd, 200_000.0)
    hs = campaign.house_shield if campaign is not None else None
    gear_code = hs.active_gear_code if hs is not None else "GEAR1_MICRO_TURBO_200PCT"
    cb_hit = bool(hs.circuit_breaker_triggered) if hs is not None else False

    if goal_mode == "AUTO_TURBO_200PCT_MONTH1":
        scan_sec = 45
        kelly_mult = 0.88 if eff_nav < 5_000_000.0 else 0.55
        cw_boost = 1.22
    elif goal_mode == "AUTO_MAX_COMPOUND_NEXUS":
        scan_sec = 45 if eff_nav < 10_000_000.0 else 60
        kelly_mult = 0.82 if eff_nav < 5_000_000.0 else (0.60 if eff_nav < 50_000_000.0 else 0.42)
        cw_boost = 1.16 if eff_nav < 10_000_000.0 else 1.0
    elif goal_mode == "AUTO_CAMPAIGN_1M_VND":
        scan_sec = 50
        kelly_mult = 0.72
        cw_boost = 1.10
    else:
        scan_sec = 60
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

    by_sym: dict[str, AutonomousExecutionCandidate] = {}

    def _consider(cand: AutonomousExecutionCandidate) -> None:
        if cand.kelly_log_growth_g_star_pct <= 0.02 or cand.symbol.upper() in held:
            return
        prev = by_sym.get(cand.symbol.upper())
        if prev is None or cand.kelly_log_growth_g_star_pct > prev.kelly_log_growth_g_star_pct:
            by_sym[cand.symbol.upper()] = cand

    if cw_allowed and campaign is not None:
        cw_pool = min(deployable_cash_vnd, cw_cap)
        for cw in campaign.cw_sniper_report.watchlist[:4]:
            if cw.days_to_last_trading < 40 or cw.snipe_grade == "AVOID_THETA_TRAP":
                continue
            lot_cost = cw.cw_price_vnd * 100.0 * 1.002
            lots_now = int(max(0.0, cw_pool) // lot_cost)
            qty_now = min(cw.recommended_board_lots, lots_now) * 100
            prev_qty = max(100, qty_now)
            u_cw = ((cw.take_profit_target_vnd * 0.9985) - (cw.cw_price_vnd * 1.0015)) / max(1.0, cw.cw_price_vnd * 1.0015)
            u_cw = max(0.18, u_cw - (cw.daily_theta_decay_pct * 3.0 / 100.0))
            d_cw = max(0.07, ((cw.cw_price_vnd * 1.0015) - (cw.stop_loss_vnd * 0.995)) / max(1.0, cw.cw_price_vnd * 1.0015))
            p_cw = (0.55 * cw.mother_win_prob_pct + 0.45 * min(70.0, 45.0 + cw.mother_super10_prob_pct * 0.48)) / 100.0
            if cw.snipe_grade == "S_PLUS_SNIPE":
                p_cw += 0.03
            b_r, f_pct, g_pct = _compute_kelly_g_star(p_cw, u_cw, d_cw, kelly_mult, max_frac=0.58)
            g_pct = round(g_pct * cw_boost, 3)
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=cw.cw_symbol.upper(),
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
                    win_prob_pct=round(min(78.0, p_cw * 100.0), 1),
                    net_upside_pct=round(u_cw * 100.0, 1),
                    net_downside_pct=round(d_cw * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_pct,
                    rationale_vi=(
                        f"Pháo Lô chẵn 100 CW {cw.cw_symbol} (Mẹ {cw.underlying_symbol} · Đòn bẩy {cw.effective_gearing:.1f}x) · "
                        f"Tốc độ nhân vốn Kelly g* = +{g_pct:.2f}%/vòng!"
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
        for aw in campaign.all_weather_report.top_picks[:6]:
            q_now, prev_q = _size_equity(aw.entry_price_vnd)
            blend_tp = (
                0.62 * aw.runner_tp_vnd + 0.38 * aw.quick_harvest_tp_vnd
                if goal_mode in ("AUTO_MAX_COMPOUND_NEXUS", "AUTO_TURBO_200PCT_MONTH1")
                else aw.quick_harvest_tp_vnd
            )
            u_eq = (blend_tp * 0.9987 - aw.entry_price_vnd * 1.002) / max(1.0, aw.entry_price_vnd * 1.002)
            d_eq = max(0.035, (aw.entry_price_vnd * 1.002 - aw.stop_loss_vnd * 0.997) / max(1.0, aw.entry_price_vnd * 1.002))
            p_eq = np.clip(0.42 + (aw.all_weather_score - 55.0) * 0.0065, 0.45, 0.74)
            b_r, f_pct, g_pct = _compute_kelly_g_star(float(p_eq), u_eq, d_eq, kelly_mult, max_frac=0.95 if eff_nav < 5_000_000.0 else 0.40)
            slv_tag: SleeveCode = "MOONSHOT_50_PLUS" if aw.exchange == Exchange.UPCOM else "ROCKET_10_25"
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=aw.symbol.upper(),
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
                    win_prob_pct=round(float(p_eq) * 100.0, 1),
                    net_upside_pct=round(u_eq * 100.0, 1),
                    net_downside_pct=round(d_eq * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_pct,
                    rationale_vi=f"{aw.strategy_title_vi} ({aw.exchange.value}) · Tốc độ nhân vốn Kelly g* = +{g_pct:.2f}%/vòng.",
                )
            )

        for ep in campaign.qullamaggie_setups[:4]:
            q_now, prev_q = _size_equity(ep.entry_price_vnd)
            u_ep = (ep.target_price_vnd * 0.9987 - ep.entry_price_vnd * 1.002) / max(1.0, ep.entry_price_vnd * 1.002)
            d_ep = max(0.035, (ep.entry_price_vnd * 1.002 - ep.stop_loss_vnd * 0.997) / max(1.0, ep.entry_price_vnd * 1.002))
            p_ep = np.clip(0.40 + (ep.conviction_score - 50.0) * 0.0055, 0.44, 0.72)
            b_r, f_pct, g_pct = _compute_kelly_g_star(float(p_ep), u_ep, d_ep, kelly_mult, max_frac=0.95 if eff_nav < 5_000_000.0 else 0.40)
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=ep.symbol.upper(),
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
                    win_prob_pct=round(float(p_ep) * 100.0, 1),
                    net_upside_pct=round(u_ep * 100.0, 1),
                    net_downside_pct=round(d_ep * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_pct,
                    rationale_vi=f"{ep.setup_title_vi} ({ep.reward_risk_r:.1f}R) · Kelly g* = +{g_pct:.2f}%/vòng.",
                )
            )

    if barbell is not None:
        sleeves = [s for s in (barbell.moonshot_sleeve, barbell.rocket_sleeve, barbell.reserve_sleeve) if s is not None]
        for slv in sleeves:
            q_now, prev_q = _size_equity(slv.entry_price_vnd)
            u_s = max(0.035, slv.expected_gain_pct / 100.0 - 0.003)
            d_s = max(0.035, (slv.entry_price_vnd - slv.stop_loss_vnd) / max(1.0, slv.entry_price_vnd) + 0.003)
            p_s = np.clip(slv.calibrated_win_prob_pct / 100.0, 0.42, 0.75)
            b_r, f_pct, g_pct = _compute_kelly_g_star(float(p_s), u_s, d_s, kelly_mult, max_frac=0.95 if eff_nav < 5_000_000.0 else 0.40)
            _consider(
                AutonomousExecutionCandidate(
                    rank=0,
                    symbol=slv.symbol.upper(),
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
                    win_prob_pct=round(float(p_s) * 100.0, 1),
                    net_upside_pct=round(u_s * 100.0, 1),
                    net_downside_pct=round(d_s * 100.0, 1),
                    payoff_b_ratio=b_r,
                    kelly_fraction_pct=f_pct,
                    kelly_log_growth_g_star_pct=g_pct,
                    rationale_vi=f"Tháp 3 Tầng {slv.sleeve_title_vi} · Kelly g* = +{g_pct:.2f}%/vòng.",
                )
            )

    if best_pick.should_place_order and best_pick.symbol.upper() not in held:
        q_now, prev_q = _size_equity(best_pick.recommended_entry_vnd)
        tp_use = best_pick.big_wave_target_vnd if best_pick.big_wave_target_vnd > 0 else best_pick.take_profit_vnd
        u_bp = max(0.04, (tp_use - best_pick.recommended_entry_vnd) / max(1.0, best_pick.recommended_entry_vnd) - 0.003)
        d_bp = max(0.035, (best_pick.recommended_entry_vnd - best_pick.stop_loss_vnd) / max(1.0, best_pick.recommended_entry_vnd) + 0.003)
        p_bp = np.clip((best_pick.confluence_win_prob_pct or 56.0) / 100.0, 0.45, 0.76)
        b_r, f_pct, g_pct = _compute_kelly_g_star(float(p_bp), u_bp, d_bp, kelly_mult, max_frac=0.95 if eff_nav < 5_000_000.0 else 0.40)
        _consider(
            AutonomousExecutionCandidate(
                rank=0,
                symbol=best_pick.symbol.upper(),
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
                win_prob_pct=round(float(p_bp) * 100.0, 1),
                net_upside_pct=round(u_bp * 100.0, 1),
                net_downside_pct=round(d_bp * 100.0, 1),
                payoff_b_ratio=b_r,
                kelly_fraction_pct=f_pct,
                kelly_log_growth_g_star_pct=g_pct,
                rationale_vi=f"Hội tụ 500 Alpha & ML ({best_pick.master_score:.1f}/100) · Kelly g* = +{g_pct:.2f}%/vòng.",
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
            f"SẴN SÀNG TỰ ĐỘNG KHỚP NGAY #{top1.symbol} ({top1.source_engine} · {top1.recommended_qty} đv @ {top1.entry_price_vnd:,.0f}đ · "
            f"Tốc độ nhân vốn Kelly g* = +{top1.kelly_log_growth_g_star_pct:.2f}%/vòng)!"
        )
    elif sorted_cands:
        top1 = sorted_cands[0]
        headline = (
            f"Đã giải ngân hết tiền mặt khả dụng ({deployable_cash_vnd:,.0f}đ). Hàng đợi tự động số #1 ngay khi có tiền về/nạp thêm: "
            f"#{top1.symbol} ({top1.source_engine} · cần ~{top1.estimated_cost_vnd:,.0f}đ · Kelly g* = +{top1.kelly_log_growth_g_star_pct:.2f}%/vòng)."
        )
    else:
        headline = "Đang quét tự động 45s tìm cơ hội có tốc độ nhân vốn Kelly g* dương."

    return AutonomousWealthReport(
        goal_mode=goal_mode,
        goal_title_vi=GOAL_LABELS_VI[goal_mode],
        scan_interval_seconds=scan_sec,
        house_gear_code=gear_code,
        cw_allowed=cw_allowed,
        cw_cap_vnd=round(cw_cap, 0),
        execution_queue=sorted_cands,
        status_headline_vi=headline,
    )
