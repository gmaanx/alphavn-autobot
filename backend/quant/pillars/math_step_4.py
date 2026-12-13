from typing import Any
import numpy as np
import pandas as pd
from backend.quant.pillars.math_models_utils import (
    MathDomainSummary, MathFormulaResult, QuantitativeMathReport, SignalTag,
    _clamp_score, _ema_np, _normal_cdf_approx, _safe_float, _score_to_signal, _wma_last,
)

def _math_step_4(add_f, bayes_post_wr, c, cvar_95, dom11, ema20, ema50, eps, formulas, green_f, h, half_life, hurst, kalman_vel_pct, l, n, o, omega, p_hat, psr_pct, r2_lin, shannon_h, simple_r, sr60, tb_prec_pct, tot_60, ulcer_idx, up_trend, v, vpin, w20, wins_60) -> Any:
    y_actual = 1.0 if simple_r[-1] > 0 else 0.0
    brier_skill = 1.0 - ((p_hat - y_actual) ** 2) / 0.25
    add_f("F135", "Điểm Kỹ năng Hiệu chuẩn Xác suất Brier Skill Score", dom11, "Glenn Brier (1950, MWR)", brier_skill, _clamp_score(62.0 + brier_skill * 24.0))

    avg_w_f = float(np.mean(sr60[sr60 > 0])) if np.any(sr60 > 0) else 0.02
    avg_l_f = abs(float(np.mean(sr60[sr60 < 0]))) + eps if np.any(sr60 < 0) else 0.02
    b_payoff = avg_w_f / avg_l_f
    p_win_f = bayes_post_wr / 100.0
    thorp_kelly = p_win_f - (1.0 - p_win_f) / max(0.2, b_payoff)
    add_f("F136", "Tiêu chuẩn Tối ưu Vốn Kelly-Thorp Thực Nghiệm", dom11, "John Kelly (1956) & Edward Thorp", thorp_kelly, _clamp_score(54.0 + thorp_kelly * 140.0))

    sprt_llr = float(wins_60 * np.log(0.62 / 0.48) + (tot_60 - wins_60) * np.log(0.38 / 0.52))
    add_f("F137", "Kiểm định Tỷ số Khả năng Tuần tự Wald SPRT", dom11, "Abraham Wald (1945, AMS)", sprt_llr, _clamp_score(58.0 + sprt_llr * 8.5))

    ema5_f = _ema_np(c, 5)
    ema13_f = _ema_np(c, 13)
    ribbon_align = 1.0 if (c[-1] >= ema5_f[-1] >= ema13_f[-1] >= ema20[-1]) else (-1.0 if c[-1] < ema20[-1] else 0.2)
    add_f("F138", "Độ đồng thuận Dải băng EMA Đa Tầng (5-13-20-50)", dom11, "Daryl Guppy GMMA Alignment", ribbon_align, 91.0 if (ribbon_align >= 1.0 and ema20[-1] >= ema50[-1] * 0.99) else (64.0 if ribbon_align > 0 else 38.0))

    open_drv = float((c[-1] - o[-1]) / max(eps, h[-1] - l[-1]))
    add_f("F139", "Hệ số Áp đảo Thân nến Thực (Marubozu Body Dominance)", dom11, "Nison & Brooks Bar Strength", open_drv, _clamp_score(55.0 + open_drv * 35.0))

    up_vol = float(np.sum(v[-w20:][simple_r[-w20:] > 0]))
    dn_vol = float(np.sum(v[-w20:][simple_r[-w20:] < 0])) + eps
    ud_vol_ratio = up_vol / dn_vol
    add_f("F140", "Tỷ số Khối lượng Phiên Tăng / Phiên Giảm O'Neil U/D", dom11, "William O'Neil IBD Institutional Accumulation", ud_vol_ratio, _clamp_score(42.0 + ud_vol_ratio * 26.0))

    inside_bar = 1.0 if (n >= 3 and h[-2] <= h[-3] and l[-2] >= l[-3] and c[-1] > h[-2]) else 0.0
    add_f("F141", "Mô hình Phá vỡ Thanh Nến Nằm Trong (Inside-Bar Breakout)", dom11, "Crabel & Brooks Price Action", inside_bar, 94.0 if inside_bar > 0 else (70.0 if up_trend > 0 else 50.0))

    ret_std = float(np.std(sr60)) + eps
    sharpe_daily = float(np.mean(sr60) / ret_std * np.sqrt(252.0))
    info_ratio_hit = p_win_f * sharpe_daily
    add_f("F142", "Tích số Xác suất Thắng nhân Sharpe (Win-Sharpe Product)", dom11, "Grinold & Kahn Fundamental Law", info_ratio_hit, _clamp_score(55.0 + info_ratio_hit * 22.0))

    hl_mid = 0.5 * (float(np.max(h[-9:])) + float(np.min(l[-9:]))) if n >= 9 else c[-1]
    kijun_mid = 0.5 * (float(np.max(h[-26:])) + float(np.min(l[-26:]))) if n >= 26 else c[-1]
    ichi_bull = 1.0 if (c[-1] > hl_mid >= kijun_mid) else (0.3 if c[-1] >= kijun_mid else -0.6)
    add_f("F143", "Cân bằng Động lượng Goichi Hosoda Ichimoku TK-Cross", dom11, "Goichi Hosoda (1969)", ichi_bull, _clamp_score(60.0 + ichi_bull * 30.0))

    mfe_3 = float(np.max(h[-min(5, n) :]) - c[-min(5, n)]) / max(eps, c[-min(5, n)])
    mae_3 = float(c[-min(5, n)] - np.min(l[-min(5, n) :])) / max(eps, c[-min(5, n)]) + eps
    edge_e_ratio = mfe_3 / mae_3
    add_f("F144", "Tỷ số Lợi thế Đường đi Curtis Faith E-Ratio (MFE/MAE)", dom11, "Curtis Faith Way of the Turtle", edge_e_ratio, _clamp_score(44.0 + min(3.0, edge_e_ratio) * 17.0))

    autocorr1 = float(np.corrcoef(sr60[1:], sr60[:-1])[0, 1]) if len(sr60) >= 8 and np.std(sr60) > eps else 0.0
    if not np.isfinite(autocorr1):
        autocorr1 = 0.0
    pers_sc = 84.0 if (autocorr1 >= 0.05 and simple_r[-1] > 0) else (80.0 if (autocorr1 <= -0.08 and simple_r[-2] < 0 and green_f > 0) else 56.0)
    add_f("F145", "Khai thác Tự tương quan bậc 1 (Serial Correlation Regime)", dom11, "Lo & MacKinlay (1988, RFS)", autocorr1, pers_sc)

    ulcer_sq = np.mean(((c[-w20:] / np.maximum.accumulate(c[-w20:]) - 1.0) * 100.0) ** 2)
    ulcer_idx = float(np.sqrt(max(0.0, ulcer_sq)))
    martin_ratio = float((c[-1] / max(eps, c[-w20]) - 1.0) * 100.0) / max(0.5, ulcer_idx)
    add_f("F146", "Tỷ số Sinh lời trên Độ loét Sụt giảm Peter Martin", dom11, "Peter Martin (1987, Ulcer Performance Index)", martin_ratio, _clamp_score(54.0 + martin_ratio * 9.0))

    close_near_highs = float(np.mean((c[-5:] - l[-5:]) / np.maximum(eps, h[-5:] - l[-5:]))) if n >= 5 else 0.5
    add_f("F147", "Mật độ Đóng cửa Vùng Đỉnh 5 Phiên (Closing Thrust Persistence)", dom11, "Institutional Accumulation Persistence", close_near_highs, _clamp_score(28.0 + close_near_highs * 68.0))

    meta_prob_final = 0.50 * bayes_post_wr + 0.50 * tb_prec_pct
    add_f("F148", "Điểm Hội tụ Xác suất Thắng Thực Nghiệm Tổng Hợp", dom11, "AlphaVN Meta-Calibration Engine v11", meta_prob_final, _clamp_score(meta_prob_final * 1.25 - 6.0))

    domain_map: dict[str, list[MathFormulaResult]] = {}
    for item in formulas:
        domain_map.setdefault(item.domain_vi, []).append(item)

    domain_summaries: list[MathDomainSummary] = []
    for idx_d, (d_name, f_list) in enumerate(domain_map.items(), start=1):
        d_avg = float(np.mean([f.score for f in f_list]))
        domain_summaries.append(
            MathDomainSummary(
                domain_code=f"DOM_{idx_d:02d}",
                domain_name_vi=d_name,
                formula_count=len(f_list),
                avg_score=round(d_avg, 1),
                bullish_count=sum(1 for f in f_list if f.signal in ("MUA_MANH", "UNG_HO_MUA")),
                bearish_count=sum(1 for f in f_list if f.signal == "CANH_BAO_BAN"),
            )
        )

    comp_score = float(np.mean([f.score for f in formulas]))
    bull_f = sum(1 for f in formulas if f.signal in ("MUA_MANH", "UNG_HO_MUA"))
    bear_f = sum(1 for f in formulas if f.signal == "CANH_BAO_BAN")
    neut_f = len(formulas) - bull_f - bear_f

    return QuantitativeMathReport(
        composite_math_score=round(float(np.clip(comp_score, 5.0, 98.0)), 1),
        total_formulas=len(formulas),
        bullish_formulas_count=bull_f,
        bearish_formulas_count=bear_f,
        neutral_formulas_count=neut_f,
        probabilistic_sharpe_pct=psr_pct,
        omega_ratio=round(omega, 2),
        hurst_exponent=round(hurst, 3),
        ou_half_life_bars=round(half_life, 1),
        shannon_entropy_norm=round(shannon_h, 3),
        kalman_velocity_pct=round(kalman_vel_pct, 3),
        vpin_order_toxicity=round(vpin, 3),
        cvar_95_pct=round(cvar_95, 2),
        regression_r2=round(r2_lin, 3),
        domain_summaries=domain_summaries,
        formulas=formulas,
    )
