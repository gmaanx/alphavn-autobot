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
from backend.quant.pillars.brain_sizing_peers import build_peers_and_decision_output



def assemble_final_order_decision(
    sym: str,
    budget_vnd: float,
    risk_profile: RiskProfileType,
    allow_odd_lot: bool,
    ai_committee_decision: str | None,
    market_intel: MarketIntelligenceService | None,
    enable_live_intel: bool,
    workers_used: int,
    total_u: int,
    breadth_ema20: float,
    breadth_ema50: float,
    vni_last: float,
    vni_chg_5d: float,
    vni_rets: pd.Series | None,
    vnindex_df: pd.DataFrame | None,
    meta_by_symbol: dict[str, tuple[Exchange, str, str]],
    evaluated_universe: dict[str, dict[str, Any]],
    df_by_sym: dict[str, pd.DataFrame],
    rs_rating_by_sym: dict[str, int],
    world_by_sym: dict[str, WorldKnowledgeSynthesis],
    math_by_sym: dict[str, QuantitativeMathReport],
    winrate_by_sym: dict[str, WinRateCalibrationReport],
    alpha500_by_sym: dict[str, Alpha500Synthesis],
    ortho_by_sym: dict[str, FiveOrthogonalPillarsReport],
    panel_preds_by_sym: dict[str, PanelMLStockPrediction],
    master_score_by_sym: dict[str, float],
    confluence_by_sym: dict[str, float],
    bandit_snap: ThompsonBanditSnapshot,
    regime_gate: MarketRegimeGateResult,
    latency_ms: float,
) -> FinalOrderDecision:
    ranked_syms = sorted(
        evaluated_universe.keys(),
        key=lambda k: (master_score_by_sym[k], confluence_by_sym[k], ortho_by_sym[k].composite_orthogonal_score_pct),
        reverse=True,
    )
    symbol_rank = ranked_syms.index(sym) + 1

    target_ev = evaluated_universe[sym]
    target_sig: AlphaSignal = target_ev["signal"]
    target_votes: AIModelVotes = target_ev["ai_votes"]
    target_world = world_by_sym[sym]
    target_math = math_by_sym[sym]
    target_wr = winrate_by_sym[sym]
    target_a500 = alpha500_by_sym[sym]
    target_ortho = ortho_by_sym[sym]
    target_panel = panel_preds_by_sym.get(sym, PanelMLStockPrediction(symbol=sym))
    target_master = master_score_by_sym[sym]
    target_conf_prob = confluence_by_sym[sym]
    sym_meta = meta_by_symbol.get(sym, (target_sig.exchange, sym, "Cổ phiếu Việt Nam"))

    veto_active = (ai_committee_decision or "").upper() == "VETO"
    if veto_active:
        target_master = round(max(10.0, target_master - 18.0), 1)

    omni_obj: SymbolOmniIntel | None = None
    if enable_live_intel and market_intel is not None:
        omni_obj = market_intel.inspect_symbol_omni_sync(
            symbol=sym,
            universe_symbols=list(evaluated_universe.keys()),
            meta_by_symbol=meta_by_symbol,
        )
        target_master = round(float(np.clip(target_master + omni_obj.total_score_adjustment, 5.0, 98.5)), 1)
        if omni_obj.hard_blocked:
            veto_active = True

    sym_closes: pd.Series = df_by_sym[sym]["close"].astype(float)
    beta_60 = 1.0
    alpha_20_pct = 0.0
    if vni_rets is not None and vnindex_df is not None and len(sym_closes) >= 25:
        sym_rets = sym_closes.pct_change().dropna()
        min_len = min(60, len(sym_rets), len(vni_rets))
        if min_len >= 20:
            s_tail = sym_rets.iloc[-min_len:].to_numpy(dtype=float)
            m_tail = vni_rets.iloc[-min_len:].to_numpy(dtype=float)
            m_var = float(np.var(m_tail))
            if m_var > 1e-10:
                cov = float(np.cov(s_tail, m_tail)[0, 1])
                beta_60 = float(np.clip(cov / m_var, 0.2, 2.5))
            s_20 = (float(sym_closes.iloc[-1]) / float(sym_closes.iloc[-21]) - 1.0) * 100.0
            v_20 = (float(vnindex_df["close"].iloc[-1]) / float(vnindex_df["close"].iloc[-21]) - 1.0) * 100.0
            alpha_20_pct = s_20 - beta_60 * v_20

    er_val = float(target_ev["er_14"])
    if er_val >= 0.40:
        trend_quality_vi = "Sóng tăng mượt, ít bị nhiễu (Dễ giữ gồng lãi lớn)"
    elif er_val >= 0.22:
        trend_quality_vi = "Dao động vừa phải, có xen kẽ các phiên rung lắc"
    else:
        trend_quality_vi = "Đường giá giật cục răng cưa (Mua đuổi rất dễ lỗ ngắn hạn)"

    regime_snap = MarketRegimeSnapshot(
        market_phase_vi=regime_gate.regime_title_vi,
        breadth_above_ema20_pct=round(breadth_ema20, 1),
        breadth_above_ema50_pct=round(breadth_ema50, 1),
        vnindex_last=round(vni_last, 2),
        vnindex_change_5d_pct=round(vni_chg_5d, 2),
        symbol_rs_rating=rs_rating_by_sym[sym],
        symbol_beta_60d=round(beta_60, 2),
        symbol_alpha_20d_pct=round(alpha_20_pct, 2),
        trend_efficiency_ratio=round(er_val, 3),
        trend_quality_vi=trend_quality_vi,
    )

    has_bear_candle = any(p.bias == "BEARISH" and p.strength >= 75.0 for p in target_ev["candle_patterns"])
    stage4_or_red = target_world.weinstein_stage == 4 or target_world.elder_impulse_color == "RED"
    total_m = max(1, target_world.total_masters)
    total_f = max(1, target_math.total_formulas)
    is_sniper_mode = risk_profile == "BAN_TIA_XAC_SUAT_CAO"
    is_aggressive_wave = risk_profile == "SAN_SONG_MANH_BAO"

    c_np_sym = sym_closes.to_numpy(dtype=float)
    v_np_sym = df_by_sym[sym]["volume"].to_numpy(dtype=float)
    adtv20_sym = float(np.mean(c_np_sym[-20:] * v_np_sym[-20:]))
    chase_3d_sym = ((float(c_np_sym[-1]) / max(1.0, float(c_np_sym[-4]))) - 1.0) * 100.0 if len(c_np_sym) >= 4 else 0.0
    rsi_2_now = compute_rsi_fast(c_np_sym, 2)

    whale_dump_veto = bool(
        omni_obj is not None
        and omni_obj.board.whale_lot_asymmetry_ratio <= 0.50
        and omni_obj.board.order_book_imbalance_3lvl <= -0.22
    )
    if omni_obj is not None and omni_obj.hard_blocked:
        verdict_code: Literal["MUA_NGAY", "MUA_THAM_DO", "CHO_THEM", "KHONG_MUA"] = "KHONG_MUA"
        should_place = False
        verdict_title = f"CHẶN CỨNG CỔ PHIẾU RỦI RO {sym} — {omni_obj.hard_block_reason_vi}"
        alloc_scale = 0.0
    elif target_a500.distribution_veto or whale_dump_veto:
        verdict_code = "KHONG_MUA"
        should_place = False
        verdict_title = f"KHÓA TAY BẢO VỆ {sym} — Phát Hiện Cá Mập Đang Pha Phân Phối Xả Hàng!"
        alloc_scale = 0.0
    elif regime_gate.regime_code == "DISTRIBUTION_DEFENSIVE":
        verdict_code = "KHONG_MUA"
        should_place = False
        verdict_title = f"CỔNG DISTRIBUTION_DEFENSIVE KHÓA MUA {sym} — Trần Cổ Phiếu <=25% NAV, Siết Chandelier 1.20x ATR"
        alloc_scale = 0.0
    elif regime_gate.regime_code == "SIDEWAYS_SELECTIVE" and chase_3d_sym > 1.5 and not is_aggressive_wave:
        verdict_code = "CHO_THEM"
        should_place = False
        verdict_title = f"CỔNG SIDEWAYS_SELECTIVE CẤM MUA ĐUỔI {sym} (+{chase_3d_sym:.1f}%/3D > +1.5%) — Chờ Pullback EMA20"
        alloc_scale = 0.0
    elif is_aggressive_wave:
        connors_rsi2_spring = bool(
            rsi_2_now <= 18.5
            and target_sig.rsi_14 <= 50.0
            and target_world.weinstein_stage != 4
        )
        counter_trend_alpha = bool(alpha_20_pct >= 3.2 and bool(target_ev["ema20_above"]))
        wave_catalyst = (
            target_world.pocket_pivot_detected
            or target_world.wyckoff_spring_detected
            or target_world.bollinger_squeeze_detected
            or connors_rsi2_spring
            or counter_trend_alpha
            or target_world.bullish_masters_count >= int(round(total_m * 0.36))
        )
        agg_hit = (
            not veto_active
            and (target_wr.meta_label_approved or connors_rsi2_spring or counter_trend_alpha)
            and target_master >= 48.0
            and wave_catalyst
            and target_sig.risk_reward_ratio >= 1.22
            and target_sig.rsi_14 <= 78.0
        )
        if agg_hit:
            verdict_code = "MUA_NGAY"
            should_place = True
            verdict_title = f"ĐA THỜI TIẾT XUNG KÍCH {sym} ({target_sig.exchange.value}) — Điểm 5 Trụ Cột {target_master:.1f}/100!"
            alloc_scale = 1.0
        elif not veto_active and target_master >= 43.0:
            verdict_code = "CHO_THEM"
            should_place = False
            verdict_title = f"CANH SÁT NỔ SÓNG {sym} — Chờ Vượt {target_world.darvas_box_top_vnd:,.0f}đ"
            alloc_scale = 0.80
        else:
            verdict_code = "KHONG_MUA"
            should_place = False
            verdict_title = f"BỎ QUA {sym} — Chuyển Sang Mã Khác Nhạy Sóng Hơn"
            alloc_scale = 0.0
    elif is_sniper_mode:
        sniper_hit = (
            not veto_active
            and not has_bear_candle
            and target_world.weinstein_stage == 2
            and target_world.elder_impulse_color != "RED"
            and target_master >= 68.0
            and target_votes.ensemble_prob_pct >= 56.0
            and target_sig.risk_reward_ratio >= 1.65
            and target_sig.rsi_14 <= 72.0
        )
        if sniper_hit:
            verdict_code = "MUA_NGAY"
            should_place = True
            verdict_title = f"BẮN TỈA TRÚNG ĐÍCH {sym} — 5 Trụ Cột Gram-Schmidt Hội Tụ!"
            alloc_scale = 1.0
        elif not veto_active and target_master >= 52.0 and target_world.weinstein_stage != 4:
            verdict_code = "CHO_THEM"
            should_place = False
            verdict_title = f"CHẾ ĐỘ BẮN TỈA TẠM NHỊN {sym} — Chờ Hội Tụ Đỉnh ({target_conf_prob:.1f}%)"
            alloc_scale = 0.60
        else:
            verdict_code = "KHONG_MUA"
            should_place = False
            verdict_title = f"BẮN TỈA LOẠI BỎ {sym} — Giữ Tiền Mặt Chờ Siêu Cơ Hội"
            alloc_scale = 0.0
    else:
        if (
            not veto_active
            and not has_bear_candle
            and not stage4_or_red
            and target_master >= 62.0
            and target_sig.risk_reward_ratio >= 1.5
            and target_sig.rsi_14 <= 74.0
        ):
            verdict_code = "MUA_NGAY"
            should_place = True
            verdict_title = f"NÊN ĐẶT MUA {sym} — 5 Trụ Cột Trực Giao Gram-Schmidt Đồng Thuận!"
            alloc_scale = 1.0
        elif (
            not veto_active
            and not has_bear_candle
            and not stage4_or_red
            and target_master >= 53.0
            and target_sig.risk_reward_ratio >= 1.4
            and target_sig.rsi_14 <= 73.0
        ):
            verdict_code = "MUA_THAM_DO"
            should_place = True
            verdict_title = f"NÊN MUA THĂM DÒ {sym} — Điểm Khởi Đầu Sóng Tốt"
            alloc_scale = 0.65
        elif not veto_active and target_master >= 45.0 and target_world.weinstein_stage != 4:
            verdict_code = "CHO_THEM"
            should_place = False
            verdict_title = f"CHƯA MUA {sym} LÚC NÀY — Kiên Nhẫn Chờ Vượt {target_world.darvas_box_top_vnd:,.0f}đ"
            alloc_scale = 0.55
        else:
            verdict_code = "KHONG_MUA"
            should_place = False
            verdict_title = f"TUYỆT ĐỐI CHƯA MUA {sym} — Giữ Tiền Mặt An Toàn 100%"
            alloc_scale = 0.0

    entry_px = target_sig.entry_price_vnd
    stop_px = target_sig.stop_loss_vnd
    tp_px = target_sig.take_profit_vnd

    exec_tactic_vi = "Khớp nhanh chuẩn LO theo Sổ lệnh liên tục bảng G1"
    now_ict_local = datetime.now(tz=ICT_TZ)
    in_morning_fomo_window = now_ict_local.hour == 9 and 15 <= now_ict_local.minute <= 30
    if omni_obj is not None and omni_obj.pulse_15m.vwap_15m_vnd > 0 and omni_obj.board.match_price_vnd > 0:
        vwap_px = omni_obj.pulse_15m.vwap_15m_vnd
        live_mtc = omni_obj.board.match_price_vnd
        if in_morning_fomo_window and live_mtc > vwap_px * 1.022:
            pullback_anchor = max(vwap_px * 1.004, (omni_obj.board.ref_price_vnd or vwap_px) * 1.005)
            if omni_obj.board.floor_price_vnd > 0:
                pullback_anchor = max(pullback_anchor, omni_obj.board.floor_price_vnd)
            entry_px = round_price_to_tick(min(entry_px, pullback_anchor), target_sig.exchange, direction="down")
            exec_tactic_vi = f"CHỐNG FOMO 09:15–09:30 — Kê Lệnh Đón Nhịp Test VWAP ({entry_px:,.0f}đ)"

    mc_report = run_1000_monte_carlo_stress_test(
        symbol=sym,
        exchange=target_sig.exchange,
        df=df_by_sym[sym],
        stop_loss_pct=max(0.035, (entry_px - stop_px) / max(1.0, entry_px)),
        big_wave_target_pct=0.095 if target_sig.exchange != Exchange.HOSE else 0.075,
    )
    target_master = round(float(np.clip(target_master + mc_report.score_adjustment * 0.5, 5.0, 98.5)), 1)
    if not mc_report.stress_passed and risk_profile != "SAN_SONG_MANH_BAO":
        should_place = False
        verdict_code = "CHO_THEM"
        verdict_title = f"MONTE CARLO 1.000 KỊCH BẢN CẢNH BÁO RỦI RO {sym} — Tạm Chờ Cân Bằng"

    if risk_profile == "SAN_SONG_MANH_BAO":
        recent_swing_low = float(df_by_sym[sym]["low"].tail(3).min()) * 0.994
        tight_floor = round_price_to_tick(entry_px * 0.938, target_sig.exchange, direction="down")
        tight_ceil_stop = round_price_to_tick(entry_px * 0.976, target_sig.exchange, direction="down")
        candidate_stop = max(stop_px, round_price_to_tick(recent_swing_low, target_sig.exchange, direction="down"), tight_floor)
        stop_px = min(candidate_stop, tight_ceil_stop)
        exch_tp_mult = 1.18 if target_sig.exchange == Exchange.UPCOM else (1.14 if target_sig.exchange == Exchange.HNX else 1.11)
        big_wave_tp = max(tp_px, target_world.asymmetric_upside_target_vnd, round_price_to_tick(entry_px * exch_tp_mult, target_sig.exchange, direction="up"))
    else:
        big_wave_tp = max(tp_px, target_world.asymmetric_upside_target_vnd)

    atr_est = max(entry_px * 0.02, float(target_panel.daily_atr_pct / 100.0) * entry_px)
    chandelier_px = round_price_to_tick(
        max(stop_px, float(df_by_sym[sym]["high"].tail(20).max()) - regime_gate.chandelier_atr_mult * atr_est),
        target_sig.exchange,
        direction="down",
    )

    rt_fric = compute_dynamic_roundtrip_friction(
        price_vnd=entry_px,
        exchange=target_sig.exchange,
        is_cw=is_covered_warrant_symbol(sym),
        order_value_vnd=max(2_000_000.0, min(budget_vnd, entry_px * 100.0)),
        adtv20_vnd=adtv20_sym,
    )
    min_100_lot_cost = entry_px * BOARD_LOT_SIZE * (1.0 + rt_fric * 0.5)

    return build_peers_and_decision_output(
        sym=sym,
        sym_meta=sym_meta,
        target_sig=target_sig,
        budget_vnd=budget_vnd,
        risk_profile=risk_profile,
        should_place=should_place,
        verdict_code=verdict_code,
        verdict_title=verdict_title,
        target_master=target_master,
        target_conf_prob=target_conf_prob,
        workers_used=workers_used,
        allow_odd_lot=allow_odd_lot,
        alloc_scale=alloc_scale,
        entry_px=entry_px,
        stop_px=stop_px,
        tp_px=tp_px,
        big_wave_tp=big_wave_tp,
        chandelier_px=chandelier_px,
        rt_fric=rt_fric,
        min_100_lot_cost=min_100_lot_cost,
        exec_tactic_vi=exec_tactic_vi,
        target_ev=target_ev,
        target_votes=target_votes,
        regime_snap=regime_snap,
        target_ortho=target_ortho,
        regime_gate=regime_gate,
        target_world=target_world,
        target_math=target_math,
        omni_obj=omni_obj,
        target_wr=target_wr,
        target_a500=target_a500,
        target_panel=target_panel,
        mc_report=mc_report,
        bandit_snap=bandit_snap,
        symbol_rank=symbol_rank,
        total_u=total_u,
        ranked_syms=ranked_syms,
        evaluated_universe=evaluated_universe,
        world_by_sym=world_by_sym,
        math_by_sym=math_by_sym,
        meta_by_symbol=meta_by_symbol,
        master_score_by_sym=master_score_by_sym,
        confluence_by_sym=confluence_by_sym,
        rs_rating_by_sym=rs_rating_by_sym,
        total_m=total_m,
        total_f=total_f,
        latency_ms=latency_ms,
    )
