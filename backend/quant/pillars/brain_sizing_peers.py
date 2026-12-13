from datetime import datetime
from typing import Any, Literal

import numpy as np
import pandas as pd

from backend.core.models import Exchange
from backend.core.vn_rules import (
    BOARD_LOT_SIZE,
    ICT_TZ,
    compute_dynamic_roundtrip_friction,
    is_covered_warrant_symbol,
    round_lot_quantity,
    round_price_to_tick,
)
from backend.data.market_intel_service import MarketIntelligenceService, SymbolOmniIntel
from backend.quant.all_weather_4season_engine import compute_rsi_fast
from backend.quant.alpha_500_engine import Alpha500Synthesis
from backend.quant.evolution_monte_carlo import (
    ThompsonBanditSnapshot,
    run_1000_monte_carlo_stress_test,
)
from backend.quant.math_formulas import QuantitativeMathReport
from backend.quant.panel_ml_engine import PanelMLStockPrediction
from backend.quant.pillars.brain_models_candles import (
    AIModelVotes,
    FinalOrderDecision,
    MarketRegimeSnapshot,
    PeerComparisonItem,
    RiskProfileType,
    _describe_sniper_tier,
)
from backend.quant.pillars.orthogonal_pillars import FiveOrthogonalPillarsReport
from backend.quant.pillars.regime_gate import MarketRegimeGateResult
from backend.quant.signals import AlphaSignal
from backend.quant.winrate_optimizer import WinRateCalibrationReport
from backend.quant.world_knowledge import WorldKnowledgeSynthesis


def build_peers_and_decision_output(
    sym: str,
    sym_meta: tuple[Exchange, str, str],
    target_sig: AlphaSignal,
    budget_vnd: float,
    risk_profile: RiskProfileType,
    should_place: bool,
    verdict_code: Literal["MUA_NGAY", "MUA_THAM_DO", "CHO_THEM", "KHONG_MUA"],
    verdict_title: str,
    target_master: float,
    target_conf_prob: float,
    workers_used: int,
    allow_odd_lot: bool,
    alloc_scale: float,
    entry_px: float,
    stop_px: float,
    tp_px: float,
    big_wave_tp: float,
    chandelier_px: float,
    rt_fric: float,
    min_100_lot_cost: float,
    exec_tactic_vi: str,
    target_ev: dict[str, Any],
    target_votes: AIModelVotes,
    regime_snap: MarketRegimeSnapshot,
    target_ortho: FiveOrthogonalPillarsReport,
    regime_gate: MarketRegimeGateResult,
    target_world: WorldKnowledgeSynthesis,
    target_math: QuantitativeMathReport,
    omni_obj: SymbolOmniIntel | None,
    target_wr: WinRateCalibrationReport,
    target_a500: Alpha500Synthesis,
    target_panel: PanelMLStockPrediction,
    mc_report: Any,
    bandit_snap: ThompsonBanditSnapshot,
    symbol_rank: int,
    total_u: int,
    ranked_syms: list[str],
    evaluated_universe: dict[str, dict[str, Any]],
    world_by_sym: dict[str, WorldKnowledgeSynthesis],
    math_by_sym: dict[str, QuantitativeMathReport],
    meta_by_symbol: dict[str, tuple[Exchange, str, str]],
    master_score_by_sym: dict[str, float],
    confluence_by_sym: dict[str, float],
    rs_rating_by_sym: dict[str, int],
    total_m: int,
    total_f: int,
    latency_ms: float,
) -> FinalOrderDecision:
    is_micro_budget = budget_vnd < 10_000_000.0
    if risk_profile == "AN_TOAN":
        risk_pct_cap = 0.025 if is_micro_budget else 0.010
        max_alloc_pct = 0.70 if is_micro_budget else 0.18
    elif risk_profile == "SAN_SONG_MANH_BAO":
        risk_pct_cap = 0.088 if is_micro_budget else 0.028
        max_alloc_pct = 0.97 if is_micro_budget else 0.35
    elif risk_profile == "TAP_TRUNG_VON_NHO":
        risk_pct_cap = 0.060 if is_micro_budget else 0.020
        max_alloc_pct = 0.96 if is_micro_budget else 0.28
    elif risk_profile == "BAN_TIA_XAC_SUAT_CAO":
        risk_pct_cap = 0.045 if is_micro_budget else 0.016
        max_alloc_pct = 0.94 if is_micro_budget else 0.25
    else:
        risk_pct_cap = 0.040 if is_micro_budget else 0.015
        max_alloc_pct = 0.88 if is_micro_budget else 0.22

    kelly_tier_vi = f"Quarter-Kelly Conformal 90% ({regime_gate.regime_code})"
    effective_alloc_pct = max_alloc_pct * (alloc_scale if alloc_scale > 0 else 0.65)
    max_spend_vnd = budget_vnd * effective_alloc_pct

    buy_fric_half = max(0.0008, rt_fric * 0.45)
    sell_fric_half = max(0.0013, rt_fric * 0.55)
    unit_all_in_buy = entry_px * (1.0 + buy_fric_half)
    per_share_stop_loss = max(entry_px * 0.018, (entry_px - stop_px) + entry_px * rt_fric)
    risk_budget_vnd = budget_vnd * risk_pct_cap

    qty_by_spend = int(max_spend_vnd // unit_all_in_buy)
    qty_by_risk = int(risk_budget_vnd // per_share_stop_loss)
    raw_target_qty = max(0, min(qty_by_spend, max(1 if qty_by_spend >= 1 and is_micro_budget else 0, qty_by_risk)))

    if raw_target_qty >= BOARD_LOT_SIZE:
        sized_preview_qty = round_lot_quantity(raw_target_qty, BOARD_LOT_SIZE)
        lot_type_used: Literal["LO_CHAN", "LO_LE", "KHONG_DAT"] = "LO_CHAN"
        lot_exp = f"Mua Lô chẵn chuẩn bảng G1 ({sized_preview_qty} cổ phiếu — khớp nhanh và hưởng bảo vệ STOP server DNSE)."
    elif allow_odd_lot and raw_target_qty >= 1:
        sized_preview_qty = min(99, raw_target_qty)
        lot_type_used = "LO_LE"
        lot_exp = f"Mô phỏng {sized_preview_qty} cp theo ngân sách {budget_vnd:,.0f}đ (lưu ý Robot tự động v23.0 khóa chiều mua mới lô lẻ G4)."
    else:
        sized_preview_qty = 0
        lot_type_used = "KHONG_DAT"
        lot_exp = f"Ngân sách {budget_vnd:,.0f}đ chưa đủ mua 100 cp bảng G1 ({min_100_lot_cost:,.0f}đ)."

    final_qty = sized_preview_qty if should_place else 0
    calc_qty = final_qty if final_qty > 0 else sized_preview_qty

    gross_buy = calc_qty * entry_px
    est_fee_slip = calc_qty * entry_px * buy_fric_half
    total_cost = gross_buy + est_fee_slip if final_qty > 0 else 0.0
    rem_budget = max(0.0, budget_vnd - total_cost)
    util_pct = (total_cost / budget_vnd * 100.0) if budget_vnd > 0 else 0.0

    loss_vnd = calc_qty * per_share_stop_loss
    net_tp_per_share = max(0.0, (big_wave_tp - entry_px) - big_wave_tp * sell_fric_half - entry_px * buy_fric_half)
    profit_vnd = calc_qty * net_tp_per_share

    if should_place and final_qty > 0:
        entrade_steps = [
            "Bước 1: Đảm bảo đã mở khóa OTP Giao Dịch (8 tiếng) trong khung khớp lệnh liên tục.",
            "Bước 2: Đặt lệnh LO Tiền mặt 100% (0% Margin) trên bảng G1 lô chẵn 100 cp.",
            f"Bước 3: Giá đặt = {entry_px:,.0f} đ · Khối lượng = {final_qty} cp {sym} (Tổng ~{total_cost:,.0f}đ, dư {rem_budget:,.0f}đ).",
            f"Bước 4: Từ 13:00 chiều T+2, Robot gài lệnh điều kiện STOP server DNSE tại {stop_px:,.0f}đ cho phần bội số 100 cp!",
        ]
    else:
        entrade_steps = [
            "Bước 1: Hôm nay KHÔNG đặt lệnh mua mã này — giữ nguyên tiền mặt trong tài khoản Entrade X.",
            f"Bước 2: Chờ {sym} vượt dứt khoát {target_world.darvas_box_top_vnd:,.0f}đ dưới Cổng BULL_EXPANSION.",
            "Bước 3: Để Robot v23.0 quét tự động và cảnh báo khi đạt chuẩn 5 Trụ cột Gram-Schmidt.",
        ]

    reasons = [
        f"Trụ cột Gram-Schmidt v23.0 (|rho_Spearman|={target_ortho.max_pairwise_spearman_abs:.2f} <= 0.35, trần <=20%/trụ): Điểm trực giao {target_ortho.composite_orthogonal_score_pct:.1f}/100 · Cổng {regime_gate.regime_code}.",
        f"Siêu mô hình Học máy Nhãn 13:00 T+2.5: {target_panel.summary_vi}.",
        f"Hội đồng {target_world.bullish_masters_count}/{total_m} Huyền thoại & {target_math.bullish_formulas_count}/{total_f} Toán · Ma sát KRX động = {rt_fric * 100.0:.2f}%.",
        f"Monte Carlo & Quản trị rủi ro: {mc_report.summary_vi} | Chiến thuật: {exec_tactic_vi}.",
    ]
    warnings = [
        f"Kỷ luật v23.0: Khóa 0% Margin, khóa mua mới lô lẻ G4 trên Robot tự động, tách STOP server G1 và ClientOddLotExitEngine G4."
    ]
    if target_world.weinstein_stage == 4:
        warnings.append("Cảnh báo Stan Weinstein: Cổ phiếu đang ở Giai đoạn 4 — cấm bắt đáy sớm.")

    top_peers: list[PeerComparisonItem] = []
    for idx, p_sym in enumerate(ranked_syms[:12], start=1):
        p_sig: AlphaSignal = evaluated_universe[p_sym]["signal"]
        p_world = world_by_sym[p_sym]
        p_math = math_by_sym[p_sym]
        p_meta = meta_by_symbol.get(p_sym, (Exchange.HOSE, p_sym, "Cổ phiếu VN"))
        p_score = master_score_by_sym[p_sym]
        p_conf = confluence_by_sym[p_sym]
        p_min_100 = p_sig.entry_price_vnd * 100.0 * 1.003
        p_bad = p_world.weinstein_stage == 4 or p_world.elder_impulse_color == "RED"
        p_verdict = "NÊN MUA" if (not p_bad and p_score >= 62.0 and p_sig.risk_reward_ratio >= 1.5) else ("CANH MUA" if p_score >= 48.0 else "ĐỨNG NGOÀI")
        top_peers.append(
            PeerComparisonItem(
                rank=idx,
                symbol=p_sym,
                company_name=p_meta[1],
                exchange=p_meta[0],
                sector=p_meta[2],
                price_vnd=p_sig.entry_price_vnd,
                master_score=p_score,
                math_score=p_math.composite_math_score,
                confluence_prob_pct=p_conf,
                conviction_score=p_sig.conviction_score,
                rs_rating=rs_rating_by_sym[p_sym],
                risk_reward=p_sig.risk_reward_ratio,
                min_100_lot_vnd=round(p_min_100, 0),
                fits_100_lot_in_budget=(budget_vnd >= p_min_100),
                trigger_buy_price_vnd=p_world.darvas_box_top_vnd,
                verdict_short_vi=p_verdict,
            )
        )

    summary_vi = (
        f"MUA {final_qty} cp {sym} @ {entry_px:,.0f}đ (5 Trụ cột trực giao {target_ortho.composite_orthogonal_score_pct:.1f}/100 · Hội tụ {target_conf_prob:.1f}%)."
        if (should_place and final_qty > 0)
        else f"CHƯA MUA {sym} (Điểm {target_master:.1f}/100 · Cổng {regime_gate.regime_code}). Giữ kỷ luật bảo toàn vốn!"
    )

    return FinalOrderDecision(
        symbol=sym,
        company_name=sym_meta[1],
        sector=sym_meta[2],
        exchange=target_sig.exchange,
        budget_vnd=budget_vnd,
        risk_profile=risk_profile,
        should_place_order=bool(should_place and final_qty > 0),
        verdict_code=verdict_code if (not should_place or final_qty > 0) else "KHONG_MUA",
        verdict_title_vi=verdict_title,
        verdict_summary_vi=summary_vi,
        entrade_steps_vi=entrade_steps,
        master_score=target_master,
        confluence_win_prob_pct=target_conf_prob,
        sniper_tier_vi=_describe_sniper_tier(target_conf_prob, target_world.weinstein_stage),
        parallel_workers_used=workers_used,
        recommended_shares=final_qty,
        preview_shares_if_triggered=sized_preview_qty,
        lot_type=lot_type_used if final_qty > 0 else ("LO_LE" if 0 < sized_preview_qty < 100 else lot_type_used),
        lot_explanation_vi=lot_exp,
        recommended_entry_vnd=entry_px,
        stop_loss_vnd=stop_px,
        take_profit_vnd=tp_px,
        big_wave_target_vnd=round(big_wave_tp, 0),
        chandelier_Lock_profit_vnd=chandelier_px,
        risk_reward_ratio=target_sig.risk_reward_ratio,
        estimated_total_cost_vnd=round(total_cost, 0),
        estimated_fee_and_slippage_vnd=round(est_fee_slip if final_qty > 0 else 0.0, 0),
        remaining_budget_vnd=round(rem_budget, 0),
        budget_utilization_pct=round(util_pct, 1),
        max_loss_if_stopped_vnd=round(loss_vnd, 0),
        max_loss_pct_of_budget=round((loss_vnd / budget_vnd * 100.0) if budget_vnd > 0 else 0.0, 2),
        expected_profit_at_tp_vnd=round(profit_vnd, 0),
        expected_profit_pct_of_budget=round((profit_vnd / budget_vnd * 100.0) if budget_vnd > 0 else 0.0, 2),
        reasons_vi=reasons,
        warnings_vi=warnings,
        candle_patterns=target_ev["candle_patterns"],
        ai_votes=target_votes,
        market_regime=regime_snap,
        orthogonal_pillars=target_ortho,
        regime_gate_v23=regime_gate,
        world_knowledge=target_world,
        math_report=target_math,
        omni_intel=omni_obj,
        winrate_calibration=target_wr,
        alpha_500=target_a500,
        panel_ml=target_panel,
        monte_carlo=mc_report,
        bandit_memory=bandit_snap,
        execution_tactic_vi=exec_tactic_vi,
        kelly_conviction_tier_vi=kelly_tier_vi,
        symbol_rank=symbol_rank,
        universe_size=total_u,
        top_alternatives=top_peers,
        compute_latency_ms=latency_ms,
    )
