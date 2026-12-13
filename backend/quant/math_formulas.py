import pandas as pd
from backend.quant.pillars.math_models_utils import (
    MathDomainSummary,
    MathFormulaResult,
    QuantitativeMathReport,
    SignalTag,
)
from backend.quant.pillars.math_step_1 import _math_step_1
from backend.quant.pillars.math_step_2 import _math_step_2
from backend.quant.pillars.math_step_3 import _math_step_3
from backend.quant.pillars.math_step_4 import _math_step_4


def evaluate_108_math_formulas(df: pd.DataFrame, vnindex_df: pd.DataFrame | None = None) -> QuantitativeMathReport:
    add_f, c, detrended, dom4, ema20, ema50, eps, formulas, h, half_life, hurst, kalman_vel_pct, l, log_c, n, o, px, r, r20, r60, shannon_h, simple_r, sr60, up_trend, v, vol5, vol60, vpin, vwap20, w20, w60 = _math_step_1(df)
    cvar_95, dom7, i, kurt_ex, omega, psr_pct, r2_lin, r_prev_win, skew_s, slope_b, ulcer_idx = _math_step_2(add_f, c, detrended, dom4, ema20, eps, h, l, log_c, n, px, r, r20, r60, sr60, up_trend, v, vnindex_df, vol5, vol60, w20)
    bayes_post_wr, dom11, green_f, p_hat, tb_prec_pct, tot_60, wins_60 = _math_step_3(add_f, c, dom7, ema20, eps, h, i, kurt_ex, l, log_c, n, o, r20, r2_lin, r_prev_win, simple_r, skew_s, slope_b, sr60, up_trend, v, vwap20, w20, w60)
    return _math_step_4(add_f, bayes_post_wr, c, cvar_95, dom11, ema20, ema50, eps, formulas, green_f, h, half_life, hurst, kalman_vel_pct, l, n, o, omega, p_hat, psr_pct, r2_lin, shannon_h, simple_r, sr60, tb_prec_pct, tot_60, ulcer_idx, up_trend, v, vpin, w20, wins_60)
