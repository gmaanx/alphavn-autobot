from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

SignalTag = Literal["MUA_MANH", "UNG_HO_MUA", "TRUNG_LAP", "CANH_BAO_BAN"]


class MathFormulaResult(BaseModel):
    formula_id: str
    name_vi: str
    domain_vi: str
    citation: str
    raw_value: float
    score: float = Field(ge=0.0, le=100.0)
    signal: SignalTag


class MathDomainSummary(BaseModel):
    domain_code: str
    domain_name_vi: str
    formula_count: int
    avg_score: float
    bullish_count: int
    bearish_count: int


class QuantitativeMathReport(BaseModel):
    composite_math_score: float = Field(ge=0.0, le=100.0)
    total_formulas: int
    bullish_formulas_count: int
    bearish_formulas_count: int
    neutral_formulas_count: int
    probabilistic_sharpe_pct: float
    omega_ratio: float
    hurst_exponent: float
    ou_half_life_bars: float
    shannon_entropy_norm: float
    kalman_velocity_pct: float
    vpin_order_toxicity: float
    cvar_95_pct: float
    regression_r2: float
    domain_summaries: list[MathDomainSummary] = Field(default_factory=list)
    formulas: list[MathFormulaResult] = Field(default_factory=list)


def _score_to_signal(score: float) -> SignalTag:
    if score >= 76.0:
        return "MUA_MANH"
    if score >= 60.0:
        return "UNG_HO_MUA"
    if score <= 36.0:
        return "CANH_BAO_BAN"
    return "TRUNG_LAP"


def _clamp_score(val: float) -> float:
    if not np.isfinite(val):
        return 50.0
    return round(float(np.clip(val, 4.0, 98.0)), 1)


def _safe_float(val: float, fallback: float = 0.0) -> float:
    if not np.isfinite(val):
        return fallback
    return round(float(val), 5)


def _ema_np(arr: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=float)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _wma_last(arr: np.ndarray, window: int) -> float:
    w = min(window, len(arr))
    if w <= 1:
        return float(arr[-1])
    sl = arr[-w:]
    weights = np.arange(1.0, w + 1.0)
    return float(np.dot(sl, weights) / weights.sum())


def _normal_cdf_approx(z: float) -> float:
    zc = float(np.clip(z, -6.0, 6.0))
    return float(0.5 * (1.0 + np.tanh(0.7978845608 * (zc + 0.044715 * (zc ** 3)))))


def evaluate_108_math_formulas(
    df: pd.DataFrame,
    vnindex_df: pd.DataFrame | None = None,
) -> QuantitativeMathReport:
    work = df.sort_values("ts").reset_index(drop=True)
    c = work["close"].to_numpy(dtype=float)
    o = work["open"].to_numpy(dtype=float)
    h = work["high"].to_numpy(dtype=float)
    l = work["low"].to_numpy(dtype=float)
    v = np.maximum(1.0, work["volume"].to_numpy(dtype=float))
    n = len(c)
    eps = 1e-9

    log_c = np.log(np.maximum(eps, c))
    log_o = np.log(np.maximum(eps, o))
    log_h = np.log(np.maximum(eps, h))
    log_l = np.log(np.maximum(eps, l))

    r = np.diff(log_c, prepend=log_c[0])
    r[0] = 0.0
    simple_r = np.diff(c, prepend=c[0]) / np.maximum(eps, np.roll(c, 1))
    simple_r[0] = 0.0

    w20 = min(20, max(5, n - 1))
    w60 = min(60, max(10, n - 1))
    r20 = r[-w20:]
    r60 = r[-w60:]
    sr60 = simple_r[-w60:]

    ema20 = _ema_np(c, 20)
    ema50 = _ema_np(c, 50)
    up_trend = 1.0 if c[-1] >= ema20[-1] >= ema50[-1] * 0.99 else (-1.0 if c[-1] < ema50[-1] else 0.2)

    formulas: list[MathFormulaResult] = []

    def add_f(fid: str, name_vi: str, domain_vi: str, citation: str, raw_v: float, sc: float) -> None:
        s_clamped = _clamp_score(sc)
        formulas.append(
            MathFormulaResult(
                formula_id=fid,
                name_vi=name_vi,
                domain_vi=domain_vi,
                citation=citation,
                raw_value=_safe_float(raw_v),
                score=s_clamped,
                signal=_score_to_signal(s_clamped),
            )
        )

    dom1 = "1. Biến Động Ngẫu Nhiên & GARCH"
    vol_cc = float(np.std(r20) * np.sqrt(252.0))
    add_f("F001", "Độ biến động thực tế Close-to-Close", dom1, "Black-Scholes (1973)", vol_cc, 78.0 - abs(vol_cc - 0.28) * 90.0 + up_trend * 10.0)

    hl_sq = (log_h[-w20:] - log_l[-w20:]) ** 2
    vol_park = float(np.sqrt(252.0 / (4.0 * w20 * np.log(2.0)) * np.sum(hl_sq)))
    add_f("F002", "Ước lượng biến động cực trị Parkinson", dom1, "Parkinson (1980, JB)", vol_park, 76.0 - abs(vol_park - 0.26) * 85.0 + up_trend * 10.0)

    co_sq = (log_c[-w20:] - log_o[-w20:]) ** 2
    gk_var = np.maximum(eps, np.mean(0.5 * hl_sq - (2.0 * np.log(2.0) - 1.0) * co_sq))
    vol_gk = float(np.sqrt(252.0 * gk_var))
    add_f("F003", "Ước lượng biến động OHLC Garman-Klass", dom1, "Garman & Klass (1980)", vol_gk, 77.0 - abs(vol_gk - 0.25) * 85.0 + up_trend * 10.0)

    rs_term = (log_h[-w20:] - log_c[-w20:]) * (log_h[-w20:] - log_o[-w20:]) + (log_l[-w20:] - log_c[-w20:]) * (log_l[-w20:] - log_o[-w20:])
    vol_rs = float(np.sqrt(252.0 * max(eps, float(np.mean(rs_term)))))
    add_f("F004", "Biến động độc lập xu hướng Rogers-Satchell", dom1, "Rogers & Satchell (1991)", vol_rs, 75.0 - max(0.0, vol_rs - 0.38) * 110.0 + up_trend * 12.0)

    overnight = log_o[1:] - log_c[:-1]
    oc_intraday = log_c[1:] - log_o[1:]
    vo = float(np.var(overnight[-w20:])) if len(overnight) >= 5 else 0.0001
    vc = float(np.var(oc_intraday[-w20:])) if len(oc_intraday) >= 5 else 0.0001
    k_yz = 0.34 / (1.34 + (w20 + 1.0) / max(1.0, w20 - 1.0))
    vol_yz = float(np.sqrt(252.0 * max(eps, vo + k_yz * vc + (1.0 - k_yz) * max(eps, float(np.mean(rs_term))))))
    add_f("F005", "Biến động tối thiểu phương sai Yang-Zhang", dom1, "Yang & Zhang (2000, JB)", vol_yz, 78.0 - abs(vol_yz - 0.27) * 80.0 + up_trend * 10.0)

    ewma_v = r[0] ** 2
    for rv in r[1:]:
        ewma_v = 0.94 * ewma_v + 0.06 * (rv ** 2)
    vol_ewma = float(np.sqrt(252.0 * max(eps, ewma_v)))
    add_f("F006", "Phương sai có điều kiện RiskMetrics EWMA", dom1, "J.P. Morgan RiskMetrics (1996)", vol_ewma, 75.0 - max(0.0, vol_ewma - 0.35) * 100.0 + up_trend * 10.0)

    long_var = float(np.var(r60)) + eps
    garch_v = long_var
    for rv in r60:
        garch_v = 0.05 * long_var + 0.10 * (rv ** 2) + 0.85 * garch_v
    vol_garch = float(np.sqrt(252.0 * max(eps, garch_v)))
    add_f("F007", "Mô hình phương sai tự hồi quy GARCH(1,1)", dom1, "Bollerslev (1986) & Engle (Nobel)", vol_garch, 76.0 - max(0.0, vol_garch - 0.36) * 95.0 + up_trend * 10.0)

    gjr_v = long_var
    for rv in r60:
        neg_ind = 1.0 if rv < 0 else 0.0
        gjr_v = 0.04 * long_var + (0.06 + 0.08 * neg_ind) * (rv ** 2) + 0.84 * gjr_v
    gjr_ratio = float(np.sqrt(gjr_v / max(eps, garch_v)))
    add_f("F008", "Bất đối xứng đòn bẩy GJR-GARCH", dom1, "Glosten, Jagannathan & Runkle (1993, JF)", gjr_ratio, 88.0 - gjr_ratio * 28.0 + up_trend * 8.0)

    roll_v5 = pd.Series(r).rolling(5, min_periods=3).std().dropna().to_numpy(dtype=float)
    vov = float(np.std(roll_v5[-w20:]) / (np.mean(roll_v5[-w20:]) + eps)) if len(roll_v5) >= 6 else 0.3
    add_f("F009", "Độ biến động của biến động HAR-RV Vol-of-Vol", dom1, "Corsi (2009, JFE)", vov, 82.0 - vov * 45.0)

    rs_pos = float(np.sum(r20[r20 > 0] ** 2))
    rs_neg = float(np.sum(r20[r20 < 0] ** 2))
    semivar_ratio = rs_pos / max(eps, rs_pos + rs_neg)
    add_f("F010", "Tỷ số Bán phương sai Tăng/Giảm (Realized Semivariance)", dom1, "Barndorff-Nielsen et al. (2010)", semivar_ratio, 25.0 + semivar_ratio * 68.0)

    bv = float((np.pi / 2.0) * np.sum(np.abs(r20[1:]) * np.abs(r20[:-1]))) if len(r20) >= 3 else eps
    rv_sum = float(np.sum(r20 ** 2)) + eps
    jump_share = max(0.0, (rv_sum - bv) / rv_sum)
    add_f("F011", "Tách nhiễu bước nhảy Bipower Variation", dom1, "Barndorff-Nielsen & Shephard (2004, JFE)", jump_share, 78.0 - jump_share * 45.0 + (8.0 if r[-1] > 0 else -6.0))

    vol5 = float(np.std(r[-5:]) * np.sqrt(252.0)) if n >= 6 else vol_cc
    vol60 = float(np.std(r60) * np.sqrt(252.0)) + eps
    v_term = vol5 / vol60
    add_f("F012", "Cấu trúc kỳ hạn nén biến động (Vol Term Ratio)", dom1, "Sinclair Volatility Compression", v_term, 85.0 - abs(v_term - 0.78) * 40.0 + up_trend * 8.0)

    dom2 = "2. Vi Cấu Trúc Thị Trường & Dòng Lệnh"
    dval = np.maximum(1e6, c * v)
    amihud = float(np.mean(np.abs(simple_r[-w20:]) / (dval[-w20:] / 1e9)))
    add_f("F013", "Hệ số Kém thanh khoản Amihud ILLIQ", dom2, "Amihud (2002, JFM)", amihud, 86.0 - min(55.0, amihud * 120.0))

    dp = np.diff(c[-w20 - 1:])
    cov_dp = float(np.cov(dp[1:], dp[:-1])[0, 1]) if len(dp) >= 5 else 0.0
    roll_sp = float(2.0 * np.sqrt(max(0.0, -cov_dp)) / max(eps, c[-1]))
    add_f("F014", "Ước lượng chênh lệch Bid-Ask ngầm Roll", dom2, "Roll (1984, JF)", roll_sp, 85.0 - min(55.0, roll_sp * 900.0))

    hl_2d_max = np.maximum(h[-w20:], np.roll(h, 1)[-w20:])
    hl_2d_min = np.minimum(l[-w20:], np.roll(l, 1)[-w20:])
    beta_cs = float(np.mean((log_h[-w20:] - log_l[-w20:]) ** 2 + np.roll((log_h - log_l) ** 2, 1)[-w20:]))
    gamma_cs = float(np.mean((np.log(np.maximum(eps, hl_2d_max / np.maximum(eps, hl_2d_min)))) ** 2))
    alpha_cs = (np.sqrt(2.0 * beta_cs) - np.sqrt(beta_cs)) / (3.0 - 2.0 * np.sqrt(2.0)) - np.sqrt(max(0.0, gamma_cs / (3.0 - 2.0 * np.sqrt(2.0))))
    cs_spread = float(max(0.0, 2.0 * (np.exp(alpha_cs) - 1.0) / (1.0 + np.exp(alpha_cs))))
    add_f("F015", "Ước lượng biên độ trượt giá Corwin-Schultz", dom2, "Corwin & Schultz (2012, JF)", cs_spread, 84.0 - min(50.0, cs_spread * 800.0))

    mid_hl = 0.5 * (log_h + log_l)
    ar_cov = float(np.mean((log_c[-w20:] - mid_hl[-w20:]) * (log_c[-w20:] - np.roll(mid_hl, 1)[-w20:])))
    ar_sp = float(2.0 * np.sqrt(max(0.0, -ar_cov)))
    add_f("F016", "Biên độ vi cấu trúc Abdi-Ranaldo", dom2, "Abdi & Ranaldo (2017, RFS)", ar_sp, 84.0 - min(50.0, ar_sp * 850.0))

    signed_v = np.sign(simple_r[-w20:]) * np.sqrt(v[-w20:])
    kyle_lam = float(np.abs(np.cov(simple_r[-w20:], signed_v)[0, 1]) / (np.var(signed_v) + eps))
    add_f("F017", "Độ dốc tác động giá Kyle's Lambda", dom2, "Kyle (1985, Econometrica)", kyle_lam * 1e4, 82.0 - min(45.0, kyle_lam * 2e5) + up_trend * 6.0)

    sig_dp = float(np.std(np.diff(c[-w20 - 1:]))) + eps
    buy_frac = np.array([_normal_cdf_approx(float(x / sig_dp)) for x in np.diff(c[-w20 - 1:])])
    v_slice = v[-w20:]
    v_buy = buy_frac * v_slice
    v_sell = (1.0 - buy_frac) * v_slice
    vpin = float(np.sum(np.abs(v_buy - v_sell)) / (np.sum(v_slice) + eps))
    net_bvc = float(np.sum(v_buy - v_sell) / (np.sum(v_slice) + eps))
    add_f("F018", "Độc tính dòng lệnh VPIN & BVC", dom2, "Easley, Lopez de Prado & O'Hara (2012, RFS)", net_bvc, 52.0 + net_bvc * 95.0 - max(0.0, vpin - 0.55) * 30.0)

    ps_x = np.sign(simple_r[-w20 - 1:-1]) * (dval[-w20 - 1:-1] / 1e9)
    ps_gamma = float(np.cov(simple_r[-w20:], ps_x)[0, 1] / (np.var(ps_x) + eps)) if len(ps_x) == w20 else 0.0
    add_f("F019", "Hệ số đảo chiều thanh khoản Pastor-Stambaugh", dom2, "Pastor & Stambaugh (2003, JPE)", ps_gamma, 62.0 + np.tanh(ps_gamma * 10.0) * 20.0 + up_trend * 8.0)

    hh5 = (float(np.max(h[-5:])) - float(np.min(l[-5:]))) / max(eps, float(np.min(l[-5:])))
    turn_rel = float(np.mean(v[-5:]) / (np.mean(v[-w20:]) + eps))
    hui_heubel = hh5 / max(0.1, turn_rel)
    add_f("F020", "Chỉ số chiều sâu thanh khoản Hui-Heubel", dom2, "Hui & Heubel (1984)", hui_heubel, 84.0 - min(50.0, hui_heubel * 260.0) + up_trend * 8.0)

    add_f("F021", "Gia tốc vòng quay thanh khoản (Turnover Velocity)", dom2, "Datar, Naik & Radcliffe (1998)", turn_rel, 50.0 + (turn_rel - 1.0) * 28.0 * np.sign(up_trend + 0.1))

    vwap20 = float(np.sum(c[-w20:] * v[-w20:]) / (np.sum(v[-w20:]) + eps))
    vwap_z = (c[-1] - vwap20) / (float(np.std(c[-w20:])) + eps)
    add_f("F022", "Độ lệch chuẩn giá so với VWAP tổ chức 20 phiên", dom2, "Berkowitz, Logue & Noser (1988)", vwap_z, 55.0 + np.clip(vwap_z, -2.0, 2.2) * 16.0)

    ofi_norm = float(np.sum(np.sign(c[-10:] - o[-10:]) * dval[-10:]) / (np.sum(dval[-10:]) + eps))
    add_f("F023", "Mất cân bằng dòng tiền ròng OFI", dom2, "Cont, Kukanov & Stoikov (2014, JFE)", ofi_norm, 50.0 + ofi_norm * 42.0)

    clv = ((c - l) - (h - c)) / np.maximum(eps, h - l)
    vsa_abs = float(np.sum(clv[-15:] * v[-15:]) / (np.sum(v[-15:]) + eps))
    add_f("F024", "Cường độ hấp thụ cung cầu CLV-Volume", dom2, "Microstructure Order Absorption", vsa_abs, 50.0 + vsa_abs * 44.0)

    dom3 = "3. Quá Trình Ngẫu Nhiên, Fractal & Kinh Tế Vật Lý"
    lags = [2, 4, 8, 16]
    l_x, l_y = [], []
    arr_h = log_c[-min(80, n):]
    for lg in lags:
        if len(arr_h) > lg + 3:
            sd = float(np.std(arr_h[lg:] - arr_h[:-lg]))
            if sd > eps:
                l_x.append(np.log(lg))
                l_y.append(np.log(sd))
    hurst = float(np.clip(np.polyfit(l_x, l_y, 1)[0], 0.2, 0.85)) if len(l_x) >= 3 else 0.50
    h_score = 52.0 + (hurst - 0.50) * 110.0 * np.sign(up_trend)
    add_f("F025", "Số mũ nhớ dài hạn Hurst R/S", dom3, "Hurst (1951) & Mandelbrot (1968)", hurst, h_score)

    fractal_d = 2.0 - hurst
    add_f("F026", "Số chiều hình học phân dạng Fractal Dimension", dom3, "Peters Fractal Market Hypothesis (1994)", fractal_d, 85.0 - (fractal_d - 1.35) * 55.0 + up_trend * 8.0)

    r5_sum = log_c[5:] - log_c[:-5] if n > 15 else r20
    vr_5 = float(np.var(r5_sum[-min(50, len(r5_sum)):]) / max(eps, 5.0 * np.var(r60)))
    add_f("F027", "Kiểm định tỷ số phương sai Lo-MacKinlay VR(5)", dom3, "Lo & MacKinlay (1988, RFS)", vr_5, 52.0 + (vr_5 - 1.0) * 35.0 * np.sign(up_trend))

    y_ou = np.diff(log_c[-w60:])
    x_ou = log_c[-w60:-1] - np.mean(log_c[-w60:-1])
    beta_ou = float(np.cov(y_ou, x_ou)[0, 1] / (np.var(x_ou) + eps)) if len(x_ou) >= 8 else -0.05
    half_life = float(np.clip(-np.log(2.0) / min(-0.005, beta_ou), 1.5, 120.0)) if beta_ou < 0 else 65.0
    ou_sc = 72.0 if (half_life >= 18.0 and up_trend > 0) else (75.0 if (half_life < 12.0 and c[-1] > ema50[-1] and r[-1] < 0) else 48.0)
    add_f("F028", "Chu kỳ bán rã quá trình Ornstein-Uhlenbeck", dom3, "Uhlenbeck & Ornstein (1930) / Avellaneda (2010)", half_life, ou_sc)

    ac1 = float(np.corrcoef(r60[1:], r60[:-1])[0, 1]) if len(r60) >= 10 and np.std(r60) > eps else 0.0
    add_f("F029", "Tự tương quan bậc 1 chuỗi lợi suất", dom3, "Fama (1965) Serial Dependence", ac1, 54.0 + ac1 * 45.0 * np.sign(up_trend))

    ac2 = float(np.corrcoef(r60[2:], r60[:-2])[0, 1]) if len(r60) >= 12 and np.std(r60) > eps else 0.0
    q_lb = float(len(r60) * (len(r60) + 2) * ((ac1 ** 2) / max(1, len(r60) - 1) + (ac2 ** 2) / max(1, len(r60) - 2)))
    add_f("F030", "Thống kê kiểm định tự tương quan Ljung-Box Q", dom3, "Ljung & Box (1978, Biometrika)", q_lb, 50.0 + min(30.0, q_lb * 2.5) * np.sign(up_trend))

    prof = np.cumsum(r60 - np.mean(r60))
    dfa_scales = [4, 8, 16]
    dx_l, dy_l = [], []
    for sc_w in dfa_scales:
        n_seg = len(prof) // sc_w
        if n_seg >= 2:
            rms_list = []
            t_seg = np.arange(sc_w, dtype=float)
            for sg in range(n_seg):
                seg = prof[sg * sc_w:(sg + 1) * sc_w]
                fit = np.polyval(np.polyfit(t_seg, seg, 1), t_seg)
                rms_list.append(np.mean((seg - fit) ** 2))
            rms_v = float(np.sqrt(np.mean(rms_list)))
            if rms_v > eps:
                dx_l.append(np.log(sc_w))
                dy_l.append(np.log(rms_v))
    dfa_alpha = float(np.clip(np.polyfit(dx_l, dy_l, 1)[0], 0.2, 1.2)) if len(dx_l) >= 2 else 0.52
    add_f("F031", "Hệ số khuếch tán khử xu hướng DFA Alpha", dom3, "Peng et al. (1994) Econophysics", dfa_alpha, 52.0 + (dfa_alpha - 0.5) * 70.0 * np.sign(up_trend))

    diff_ratio = float(np.std(log_c[-10:] - log_c[-20:-10]) / (np.sqrt(10.0) * np.std(r20) + eps)) if n >= 22 else 1.0
    add_f("F032", "Tỷ số khuếch tán phương sai Bouchaud", dom3, "Bouchaud & Potters (2003)", diff_ratio, 52.0 + (diff_ratio - 1.0) * 25.0 * np.sign(up_trend))

    mu_ann = float(np.mean(r60) * 252.0)
    var_ann = float(np.var(r60) * 252.0) + eps
    gbm_drift_ratio = mu_ann / var_ann
    add_f("F033", "Tỷ số Drift/Diffusion chuyển động Brown hình học", dom3, "Merton (1971, JET)", gbm_drift_ratio, 50.0 + np.clip(gbm_drift_ratio, -3.0, 3.5) * 11.0)

    kf_x = c[0]
    kf_p = 1.0
    q_noise = float(np.var(np.diff(c[-w20:]))) * 0.08 + eps
    r_noise = float(np.var(np.diff(c[-w20:]))) * 0.65 + eps
    kf_prev = kf_x
    for px in c[1:]:
        kf_prev = kf_x
        p_pred = kf_p + q_noise
        k_gain = p_pred / (p_pred + r_noise)
        kf_x = kf_x + k_gain * (px - kf_x)
        kf_p = (1.0 - k_gain) * p_pred
    kalman_vel_pct = ((kf_x - kf_prev) / max(eps, kf_prev)) * 100.0
    add_f("F034", "Bộ lọc không gian trạng thái tối ưu Kalman 1D", dom3, "Kalman (1960)", kalman_vel_pct, 54.0 + np.clip(kalman_vel_pct * 32.0, -35.0, 38.0))

    signs = np.sign(r60[r60 != 0])
    if len(signs) >= 12:
        runs = 1 + int(np.sum(signs[1:] != signs[:-1]))
        n_p = int(np.sum(signs > 0))
        n_m = int(np.sum(signs < 0))
        exp_runs = 1.0 + (2.0 * n_p * n_m) / max(1, n_p + n_m)
        std_runs = np.sqrt(max(eps, (2.0 * n_p * n_m * (2.0 * n_p * n_m - n_p - n_m)) / max(1.0, ((n_p + n_m) ** 2) * (n_p + n_m - 1))))
        z_runs = float((runs - exp_runs) / (std_runs + eps))
    else:
        z_runs = 0.0
    add_f("F035", "Kiểm định chuỗi phi tham số Wald-Wolfowitz Runs", dom3, "Wald & Wolfowitz (1940)", z_runs, 54.0 - z_runs * 12.0 * np.sign(up_trend))

    cusum_pos = 0.0
    cusum_neg = 0.0
    s_thresh = float(np.std(r60)) * 0.5
    for rv in r20:
        cusum_pos = max(0.0, cusum_pos + rv - s_thresh * 0.2)
        cusum_neg = min(0.0, cusum_neg + rv + s_thresh * 0.2)
    cusum_net = (cusum_pos + cusum_neg) / (float(np.std(r60)) * np.sqrt(w20) + eps)
    add_f("F036", "Thống kê bứt phá cấu trúc CUSUM", dom3, "Page (1954) & Lopez de Prado (2018)", cusum_net, 50.0 + np.clip(cusum_net * 22.0, -35.0, 40.0))

    dom4 = "4. Lý Thuyết Thông Tin & Entropy"
    hist_cnt, _ = np.histogram(r60, bins=8)
    probs = hist_cnt[hist_cnt > 0] / max(1.0, float(np.sum(hist_cnt)))
    shannon_h = float(-np.sum(probs * np.log(probs)) / np.log(8.0))
    add_f("F037", "Entropy thông tin chuẩn hóa Shannon", dom4, "Claude Shannon (1948, Bell Labs)", shannon_h, 86.0 - shannon_h * 32.0 + up_trend * 8.0)

    detrended = c[-min(64, n):] - np.linspace(c[-min(64, n)], c[-1], min(64, n))
    fft_psd = np.abs(np.fft.rfft(detrended)) ** 2
    psd_p = fft_psd[1:] / (np.sum(fft_psd[1:]) + eps)
    psd_p = psd_p[psd_p > 0]
    spec_ent = float(-np.sum(psd_p * np.log(psd_p)) / max(eps, np.log(max(2, len(psd_p)))))
    add_f("F038", "Entropy phổ tần số Spectral Entropy", dom4, "Powell & Percival (1979)", spec_ent, 85.0 - spec_ent * 34.0 + up_trend * 6.0)

    perm_counts: dict[tuple[int, ...], int] = {}
    seg_p = c[-min(45, n):]
    for i in range(len(seg_p) - 2):
        pat = tuple(np.argsort(seg_p[i:i + 3]).tolist())
        perm_counts[pat] = perm_counts.get(pat, 0) + 1
    p_vals = np.array(list(perm_counts.values()), dtype=float)
    p_vals = p_vals / max(1.0, float(np.sum(p_vals)))
    perm_ent = float(-np.sum(p_vals * np.log(p_vals)) / np.log(6.0))
    add_f("F039", "Entropy hoán vị thứ tự Bandt-Pompe", dom4, "Bandt & Pompe (2002, PRL)", perm_ent, 86.0 - perm_ent * 32.0 + up_trend * 8.0)

    r_prev_win = r[-2 * w20:-w20] if n >= 2 * w20 + 2 else r60
    edges = np.linspace(min(float(np.min(r60)), -0.07), max(float(np.max(r60)), 0.07), 7)
    p_rec = (np.histogram(r20, bins=edges)[0] + 0.5)
    q_pri = (np.histogram(r_prev_win, bins=edges)[0] + 0.5)
    p_rec = p_rec / np.sum(p_rec)
    q_pri = q_pri / np.sum(q_pri)
    kl_div = float(np.sum(p_rec * np.log(p_rec / q_pri)))
    add_f("F040", "Phân kỳ chuyển pha Kullback-Leibler", dom4, "Kullback & Leibler (1951)", kl_div, 58.0 + min(25.0, kl_div * 30.0) * np.sign(np.mean(r20)))

    m_mid = 0.5 * (p_rec + q_pri)
    js_div = float(0.5 * np.sum(p_rec * np.log(p_rec / m_mid)) + 0.5 * np.sum(q_pri * np.log(q_pri / m_mid)))
    add_f("F041", "Khoảng cách đối xứng Jensen-Shannon", dom4, "Lin (1991, IEEE Info Theory)", js_div, 58.0 + min(25.0, js_div * 45.0) * np.sign(np.mean(r20)))

    diff_abs = np.abs(np.subtract.outer(r20, r20))
    tol_r = 0.25 * float(np.std(r20)) + eps
    ap_reg = float(np.mean(diff_abs <= tol_r))
    add_f("F042", "Độ trật tự chuỗi xấp xỉ Pincus ApEn Proxy", dom4, "Steve Pincus (1991, PNAS)", ap_reg, 45.0 + ap_reg * 45.0 + up_trend * 6.0)

    bin_seq = "".join("1" if x > 0 else "0" for x in r[-min(48, n):])
    seen_sub: set[str] = set()
    w_buf = ""
    for ch in bin_seq:
        wc = w_buf + ch
        if wc in seen_sub:
            w_buf = wc
        else:
            seen_sub.add(wc)
            w_buf = ""
    lz_norm = float(len(seen_sub) / max(1.0, len(bin_seq) / np.log2(max(2, len(bin_seq)))))
    add_f("F043", "Độ phức tạp nhị phân Lempel-Ziv", dom4, "Lempel & Ziv (1976, IEEE)", lz_norm, 82.0 - min(40.0, lz_norm * 24.0) + up_trend * 8.0)

    vol_chg = np.diff(np.log(v[-w20 - 1:]))
    mi_corr = float(np.corrcoef(np.abs(r20), np.abs(vol_chg))[0, 1]) if len(vol_chg) == len(r20) and np.std(vol_chg) > eps else 0.0
    mi_pv = float(-0.5 * np.log(max(0.05, 1.0 - (mi_corr ** 2))))
    add_f("F044", "Thông tin tương hỗ Giá – Khối lượng (Mutual Info)", dom4, "Cover & Thomas Info Theory", mi_pv, 52.0 + min(32.0, mi_pv * 45.0) * np.sign(up_trend + 0.1))

    sig_pow = float((c[-1] - c[-w20]) ** 2) / max(1, w20)
    noi_pow = float(np.sum(np.diff(c[-w20:]) ** 2)) + eps
    snr_db = float(10.0 * np.log10(max(0.01, sig_pow / noi_pow) * w20))
    add_f("F045", "Tỷ số Tín hiệu trên Nhiễu SNR (dB)", dom4, "John Ehlers Rocket Science", snr_db, 55.0 + np.clip(snr_db * 2.2, -25.0, 32.0) * np.sign(up_trend + 0.1))

    curv = float(np.mean(np.diff(r20) ** 2) / (np.var(r20) ** 2 + eps))
    fisher_norm = float(np.log1p(min(1e4, curv)))
    add_f("F046", "Độ cong lượng thông tin Fisher", dom4, "Frieden Fisher Information", fisher_norm, 68.0 - abs(fisher_norm - 5.0) * 4.0 + up_trend * 8.0)

    dom5 = "5. Xử Lý Tín Hiệu Số (DSP) & Bộ Lọc Trễ Bằng Không"
    a1 = np.exp(-1.414 * np.pi / 10.0)
    b1 = 2.0 * a1 * np.cos(1.414 * np.pi / 10.0)
    c2 = b1
    c3 = -(a1 ** 2)
    c1_ss = 1.0 - c2 - c3
    ss = np.copy(c)
    for i in range(2, n):
        ss[i] = c1_ss * 0.5 * (c[i] + c[i - 1]) + c2 * ss[i - 1] + c3 * ss[i - 2]
    ss_slope = ((ss[-1] - ss[-3]) / max(eps, ss[-3])) * 100.0 if n >= 4 else 0.0
    add_f("F047", "Bộ lọc 2 cực Butterworth Ehlers SuperSmoother", dom5, "John Ehlers (2013)", ss_slope, 52.0 + np.clip(ss_slope * 14.0, -38.0, 40.0))

    roof = (c[-1] - float(np.mean(c[-min(40, n):]))) / (float(np.std(c[-min(40, n):])) + eps)
    add_f("F048", "Dao động thông dải Ehlers Roofing Filter", dom5, "Ehlers Spectral Dilation Filter", roof, 52.0 + np.clip(roof * 16.0, -35.0, 36.0))

    itrend = ss[-1] + 0.5 * (c[-1] - ss[-min(6, n)])
    it_pct = ((c[-1] - itrend) / max(eps, itrend)) * 100.0 + ss_slope
    add_f("F049", "Đường xu hướng tức thời Instantaneous Trendline", dom5, "Ehlers Cybernetic Analysis (2004)", it_pct, 52.0 + np.clip(it_pct * 9.0, -36.0, 38.0))

    min10, max10 = float(np.min(l[-10:])), float(np.max(h[-10:]))
    norm_pos = float(np.clip(2.0 * ((c[-1] - min10) / max(eps, max10 - min10) - 0.5), -0.96, 0.96))
    fisher_tr = float(0.5 * np.log((1.0 + norm_pos) / (1.0 - norm_pos)))
    add_f("F050", "Biến đổi chuẩn hóa Gaussian Fisher Transform", dom5, "John Ehlers Fisher Transform", fisher_tr, 50.0 + np.clip(fisher_tr * 18.0, -36.0, 38.0))

    gains = np.maximum(0.0, np.diff(c[-16:]))
    losses = np.maximum(0.0, -np.diff(c[-16:]))
    rsi14 = 100.0 - 100.0 / (1.0 + (float(np.mean(gains)) / (float(np.mean(losses)) + eps)))
    x_rsi = 0.1 * (rsi14 - 50.0)
    ift_rsi = float((np.exp(2.0 * x_rsi) - 1.0) / (np.exp(2.0 * x_rsi) + 1.0))
    add_f("F051", "Biến đổi Fisher ngược trên RSI (IFT-RSI)", dom5, "Ehlers Inverse Fisher RSI", ift_rsi, 52.0 + ift_rsi * 32.0 - (18.0 if rsi14 > 78.0 else 0.0))

    hma_series = np.array([2.0 * _wma_last(c[:k], 8) - _wma_last(c[:k], 16) for k in range(max(4, n - 6), n + 1)])
    hma_now = _wma_last(hma_series, 4)
    hma_prev = float(hma_series[-2]) if len(hma_series) >= 2 else hma_now
    hma_slope = ((hma_now - hma_prev) / max(eps, hma_prev)) * 100.0
    add_f("F052", "Trung bình trượt khử trễ Hull Moving Average", dom5, "Alan Hull (2005)", hma_slope, 52.0 + np.clip(hma_slope * 18.0, -36.0, 40.0))

    e1 = _ema_np(c, 8)
    e2 = _ema_np(e1, 8)
    e3 = _ema_np(e2, 8)
    e4 = _ema_np(e3, 8)
    v_t3 = 0.7
    t3_val = float(-(v_t3 ** 3) * e4[-1] + 3 * (v_t3 ** 2 + v_t3 ** 3) * e3[-1] - 3 * (2 * v_t3 ** 2 + v_t3 + v_t3 ** 3) * e2[-1] + (1 + 3 * v_t3 + v_t3 ** 3 + 3 * v_t3 ** 2) * e1[-1])
    t3_diff = ((c[-1] - t3_val) / max(eps, t3_val)) * 100.0
    add_f("F053", "Bộ lọc bậc ba Tillson T3 Generalized DEMA", dom5, "Tim Tillson (1998, TASC)", t3_diff, 52.0 + np.clip(t3_diff * 10.0, -35.0, 38.0))

    vol_adapt_alpha = float(np.clip(vol5 / (vol60 + eps), 0.15, 0.85))
    jma_proxy = vol_adapt_alpha * c[-1] + (1.0 - vol_adapt_alpha) * ema20[-1]
    jma_gap = ((c[-1] - jma_proxy) / max(eps, jma_proxy)) * 100.0
    add_f("F054", "Bộ lọc pha thích nghi biến động Jurik Proxy", dom5, "Adaptive Phase Tracking", jma_gap, 52.0 + np.clip(jma_gap * 14.0, -34.0, 36.0))

    lag_z = 4
    z_src = c + (c - np.roll(c, lag_z))
    z_src[:lag_z] = c[:lag_z]
    zlema = _ema_np(z_src, 14)
    zl_gap = ((c[-1] - zlema[-1]) / max(eps, zlema[-1])) * 100.0
    add_f("F055", "Trung bình mũ triệt tiêu độ trễ ZLEMA", dom5, "Ehlers & RicWay ZLEMA", zl_gap, 52.0 + np.clip(zl_gap * 11.0, -35.0, 38.0))

    w_alma = min(14, n)
    idx_a = np.arange(w_alma, dtype=float)
    m_alma = 0.85 * (w_alma - 1.0)
    s_alma = w_alma / 6.0
    wts_alma = np.exp(-((idx_a - m_alma) ** 2) / (2.0 * (s_alma ** 2)))
    alma_val = float(np.dot(c[-w_alma:], wts_alma) / np.sum(wts_alma))
    alma_pct = ((c[-1] - alma_val) / max(eps, alma_val)) * 100.0
    add_f("F056", "Cửa sổ Gaussian Arnaud Legoux ALMA", dom5, "Legoux & Kouzis-Loukas (2009)", alma_pct, 52.0 + np.clip(alma_pct * 12.0, -35.0, 38.0))

    md = c[0]
    for px in c[1:]:
        ratio_md = max(0.25, min(4.0, px / max(eps, md)))
        md = md + (px - md) / max(1.0, 12.0 * (ratio_md ** 4))
    md_pct = ((c[-1] - md) / max(eps, md)) * 100.0
    add_f("F057", "Bộ lọc tốc độ tự điều chỉnh McGinley Dynamic", dom5, "John R. McGinley Jr. (1997, MTA)", md_pct, 52.0 + np.clip(md_pct * 10.0, -35.0, 38.0))

    dom_idx = int(np.argmax(fft_psd[1:])) + 1 if len(fft_psd) > 2 else 1
    dom_phase = float(np.angle(np.fft.rfft(detrended)[dom_idx])) if len(fft_psd) > dom_idx else 0.0
    add_f("F058", "Pha chu kỳ trội biến đổi Fourier nhanh FFT", dom5, "Cooley-Tukey Spectral Phase", dom_phase, 55.0 + np.cos(dom_phase) * 20.0 + up_trend * 10.0)

    dom6 = "6. Quản Trị Rủi Ro Đuôi (EVT) & Tỷ Số Hiệu Suất"
    mean_sr = float(np.mean(sr60))
    std_sr = float(np.std(sr60)) + eps
    sharpe = float((mean_sr / std_sr) * np.sqrt(252.0))
    add_f("F059", "Tỷ số lợi nhuận điều chỉnh rủi ro Sharpe", dom6, "William F. Sharpe (Nobel 1990)", sharpe, 50.0 + np.clip(sharpe * 16.0, -38.0, 42.0))

    neg_sr = sr60[sr60 < 0]
    dd_dev = float(np.sqrt(np.mean(neg_sr ** 2))) + eps if len(neg_sr) > 0 else std_sr * 0.5
    sortino = float((mean_sr / dd_dev) * np.sqrt(252.0))
    add_f("F060", "Tỷ số lệch chuẩn chiều giảm Sortino", dom6, "Sortino & Price (1994, JOI)", sortino, 50.0 + np.clip(sortino * 12.0, -38.0, 42.0))

    gains_sum = float(np.sum(sr60[sr60 > 0]))
    loss_sum = float(np.sum(np.abs(sr60[sr60 < 0]))) + eps
    omega = float(np.clip(gains_sum / loss_sum, 0.1, 6.0))
    add_f("F061", "Tỷ số phân phối toàn phần Keating-Shadwick Omega", dom6, "Keating & Shadwick (2002)", omega, 35.0 + np.clip((omega - 0.8) * 38.0, -28.0, 56.0))

    cum_eq = np.cumprod(1.0 + sr60)
    run_max = np.maximum.accumulate(cum_eq)
    dd_arr = (run_max - cum_eq) / np.maximum(eps, run_max)
    max_dd = float(np.max(dd_arr)) + 0.005
    ann_ret = float((cum_eq[-1] ** (252.0 / max(1, len(sr60)))) - 1.0)
    calmar = float(np.clip(ann_ret / max_dd, -5.0, 8.0))
    add_f("F062", "Tỷ số tăng trưởng trên sụt giảm tối đa Calmar", dom6, "Terry Young (1991)", calmar, 48.0 + np.clip(calmar * 11.0, -35.0, 42.0))

    ulcer_idx = float(np.sqrt(np.mean((dd_arr * 100.0) ** 2))) + 0.2
    martin = float(np.clip((ann_ret * 100.0) / ulcer_idx, -6.0, 10.0))
    add_f("F063", "Chỉ số hiệu suất Ulcer & Tỷ số Martin", dom6, "Peter Martin (1987)", martin, 48.0 + np.clip(martin * 7.5, -35.0, 42.0))

    burke = float(np.clip(ann_ret / (np.sqrt(np.sum(dd_arr ** 2)) + 0.02), -5.0, 8.0))
    add_f("F064", "Tỷ số căn bậc hai tổng bình phương sụt giảm Burke", dom6, "Gibbons Burke (1994)", burke, 48.0 + np.clip(burke * 10.0, -35.0, 42.0))

    var_95 = float(-np.percentile(sr60, 5) * 100.0)
    add_f("F065", "Giá trị rủi ro lịch sử VaR 95%", dom6, "Philippe Jorion Value-at-Risk", var_95, 88.0 - min(60.0, max(0.0, var_95) * 11.0))

    tail_losses = sr60[sr60 <= np.percentile(sr60, 5)]
    cvar_95 = float(-np.mean(tail_losses) * 100.0) if len(tail_losses) > 0 else var_95 * 1.25
    add_f("F066", "Tổn thất kỳ vọng đuôi CVaR / Expected Shortfall 95%", dom6, "Rockafellar & Uryasev (2000, JR)", cvar_95, 90.0 - min(62.0, max(0.0, cvar_95) * 9.5))

    centered = (sr60 - mean_sr) / std_sr
    skew_s = float(np.mean(centered ** 3))
    kurt_ex = float(np.mean(centered ** 4) - 3.0)
    z95 = -1.64485
    z_cf = z95 + ((z95 ** 2 - 1.0) * skew_s) / 6.0 + ((z95 ** 3 - 3.0 * z95) * kurt_ex) / 24.0 - ((2.0 * (z95 ** 3) - 5.0 * z95) * (skew_s ** 2)) / 36.0
    cf_var = float(-(mean_sr + z_cf * std_sr) * 100.0)
    add_f("F067", "Khai triển Cornish-Fisher VaR điều chỉnh độ lệch & độ nhọn", dom6, "Zangari (1996) & Favre-Galeano (2002, JPM)", cf_var, 88.0 - min(60.0, max(0.0, cf_var) * 10.0))

    tail_gains = sr60[sr60 >= np.percentile(sr60, 95)]
    etg_95 = float(np.mean(tail_gains) * 100.0) if len(tail_gains) > 0 else 2.5
    rachev = float(np.clip(etg_95 / max(0.4, cvar_95), 0.2, 4.0))
    add_f("F068", "Tỷ số kỳ vọng đuôi lãi trên đuôi lỗ Rachev Ratio", dom6, "Biglova, Rachev & Stoyanov (2004)", rachev, 38.0 + np.clip((rachev - 0.8) * 35.0, -25.0, 52.0))

    gain_to_pain = omega
    add_f("F069", "Tỷ số Lợi nhuận trên Đau đớn (Gain-to-Pain)", dom6, "Jack Schwager (2012)", gain_to_pain, 36.0 + np.clip((gain_to_pain - 0.8) * 38.0, -25.0, 54.0))

    sr_non_ann = mean_sr / std_sr
    psr_denom = np.sqrt(max(0.2, 1.0 - skew_s * sr_non_ann + ((kurt_ex + 2.0) / 4.0) * (sr_non_ann ** 2)))
    psr_z = sr_non_ann * np.sqrt(max(2, len(sr60) - 1)) / psr_denom
    psr_pct = round(_normal_cdf_approx(float(psr_z)) * 100.0, 1)
    add_f("F070", "Xác suất Sharpe thực dương PSR", dom6, "Bailey & Lopez de Prado (2012, JR)", psr_pct, float(np.clip(psr_pct * 0.95, 8.0, 96.0)))

    q95 = abs(float(np.percentile(sr60, 95)))
    q05 = abs(float(np.percentile(sr60, 5))) + eps
    tail_asym = float(np.clip(q95 / q05, 0.2, 4.0))
    add_f("F071", "Độ lồi bất đối xứng hai đuôi phân phối", dom6, "Nassim Taleb Convexity Tail Ratio", tail_asym, 40.0 + np.clip((tail_asym - 0.85) * 34.0, -28.0, 50.0))

    kelly_f = float(np.clip((mean_sr / (std_sr ** 2 + eps)) * 0.5, -0.5, 1.0))
    add_f("F072", "Tiêu chuẩn tối ưu vốn liên tục Half-Kelly", dom6, "Kelly (1956) & Edward Thorp (2006)", kelly_f, 50.0 + kelly_f * 42.0)

    dom7 = "7. Định Giá Tài Sản Đa Nhân Tố & Hình Học Hồi Quy"
    if vnindex_df is not None and len(vnindex_df) >= 25:
        vc_arr = vnindex_df["close"].to_numpy(dtype=float)
        mr = np.diff(vc_arr) / np.maximum(eps, vc_arr[:-1])
        m_len = min(len(sr60), len(mr))
        s_sub = sr60[-m_len:]
        m_sub = mr[-m_len:]
    else:
        s_sub = sr60
        m_sub = sr60 * 0.65

    var_m = float(np.var(m_sub)) + eps
    beta_capm = float(np.clip(np.cov(s_sub, m_sub)[0, 1] / var_m, 0.1, 2.5)) if len(m_sub) >= 10 else 1.0
    add_f("F073", "Hệ số nhạy cảm hệ thống CAPM Beta", dom7, "Sharpe (1964) & Lintner (1965)", beta_capm, 76.0 - abs(beta_capm - 1.05) * 25.0 + up_trend * 8.0)

    jensen_alpha = float((np.mean(s_sub) - beta_capm * np.mean(m_sub)) * 252.0 * 100.0)
    add_f("F074", "Lợi suất vượt trội thuần Jensen's Alpha (%/năm)", dom7, "Michael C. Jensen (1968, JF)", jensen_alpha, 52.0 + np.clip(jensen_alpha * 0.9, -38.0, 42.0))

    treynor = float((np.mean(s_sub) * 252.0) / max(0.2, beta_capm))
    add_f("F075", "Tỷ số lợi suất trên rủi ro hệ thống Treynor", dom7, "Jack Treynor (1965, HBR)", treynor, 50.0 + np.clip(treynor * 48.0, -35.0, 40.0))

    resid = s_sub - beta_capm * m_sub
    tracking_err = float(np.std(resid) * np.sqrt(252.0)) + eps
    info_r = float((jensen_alpha / 100.0) / tracking_err)
    add_f("F076", "Tỷ số thông tin chủ động Grinold-Kahn IR", dom7, "Grinold & Kahn (1999)", info_r, 50.0 + np.clip(info_r * 18.0, -36.0, 42.0))

    sigma_m = float(np.std(m_sub) * np.sqrt(252.0))
    m2_modigliani = float(sharpe * sigma_m * 100.0)
    add_f("F077", "Hiệu suất quy chuẩn rủi ro Modigliani M²", dom7, "Franco Modigliani (Nobel) & Leah Modigliani (1997)", m2_modigliani, 50.0 + np.clip(m2_modigliani * 1.1, -35.0, 42.0))

    if len(m_sub) >= 12 and np.std(m_sub) > eps:
        x_tm = np.column_stack([np.ones(len(m_sub)), m_sub, m_sub ** 2])
        coef_tm, _, _, _ = np.linalg.lstsq(x_tm, s_sub, rcond=None)
        gamma_tm = float(coef_tm[2])
    else:
        gamma_tm = 0.0
    add_f("F078", "Độ lồi chọn thời điểm thị trường Treynor-Mazuy Gamma", dom7, "Treynor & Mazuy (1966, HBR)", gamma_tm, 54.0 + np.clip(gamma_tm * 6.0, -28.0, 34.0))

    up_m = m_sub > 0
    dn_m = m_sub < 0
    up_cap = float(np.mean(s_sub[up_m]) / (np.mean(m_sub[up_m]) + eps)) if np.sum(up_m) >= 3 else 1.0
    dn_cap = float(np.mean(s_sub[dn_m]) / (np.mean(m_sub[dn_m]) - eps)) if np.sum(dn_m) >= 3 else 1.0
    hm_convex = float(np.clip(up_cap / max(0.25, abs(dn_cap)), 0.2, 3.5))
    add_f("F079", "Tỷ số hấp thụ sóng tăng / kháng giảm Henriksson-Merton", dom7, "Henriksson & Merton (1981, JB)", hm_convex, 38.0 + np.clip((hm_convex - 0.8) * 32.0, -25.0, 52.0))

    if np.sum(dn_m) >= 5 and np.var(m_sub[dn_m]) > eps:
        down_beta = float(np.clip(np.cov(s_sub[dn_m], m_sub[dn_m])[0, 1] / np.var(m_sub[dn_m]), 0.1, 2.8))
    else:
        down_beta = beta_capm
    add_f("F080", "Hệ số nhạy rủi ro giảm giá Bawa-Lindenberg Downside Beta", dom7, "Ang, Chen & Xing (2006, RFS)", down_beta, 84.0 - down_beta * 24.0)

    idio_vol = tracking_err
    add_f("F081", "Kiểm soát dị thường biến động riêng biệt (Idiosyncratic Vol)", dom7, "Ang, Hodrick, Xing & Zhang (2006, JF)", idio_vol, 82.0 - max(0.0, idio_vol - 0.25) * 95.0)

    t_idx = np.arange(w20, dtype=float)
    y_reg = log_c[-w20:]
    slope_b, intercept_a = np.polyfit(t_idx, y_reg, 1)
    y_hat = slope_b * t_idx + intercept_a
    ss_res = float(np.sum((y_reg - y_hat) ** 2)) + eps
    ss_tot = float(np.sum((y_reg - np.mean(y_reg)) ** 2)) + eps
    r2_lin = float(np.clip(1.0 - ss_res / ss_tot, 0.0, 1.0))
    se_b = np.sqrt((ss_res / max(1, w20 - 2)) / max(eps, float(np.sum((t_idx - np.mean(t_idx)) ** 2))))
    t_stat_b = float(slope_b / (se_b + eps))
    add_f("F082", "Kiểm định t-Statistic độ dốc hồi quy hàm mũ", dom7, "Andreas Clenow Regression Slope t-Stat", t_stat_b, 50.0 + np.clip(t_stat_b * 7.5, -40.0, 44.0))
    add_f("F083", "Hệ số xác định độ mượt kênh giá tuyến tính R²", dom7, "Linear Trend Determinism", r2_lin, 48.0 + r2_lin * 44.0 * np.sign(slope_b))

    pair_slopes: list[float] = []
    sub_ts = log_c[-min(15, n):]
    for i in range(len(sub_ts)):
        for j in range(i + 1, len(sub_ts)):
            pair_slopes.append((sub_ts[j] - sub_ts[i]) / (j - i))
    theil_sen = float(np.median(pair_slopes) * 252.0) if pair_slopes else 0.0
    add_f("F084", "Ước lượng độ dốc trung vị kháng nhiễu Theil-Sen", dom7, "Theil (1950) & Sen (1968, JASA)", theil_sen, 50.0 + np.clip(theil_sen * 42.0, -38.0, 42.0))

    dom8 = "8. Mô-men Bậc Cao & Thống Kê Bền Vững Kháng Nhiễu"
    add_f("F085", "Độ bất đối xứng phân phối bậc 3 Fisher Skewness", dom8, "Harvey & Siddique (2000, JF)", skew_s, 52.0 + np.clip(skew_s * 14.0, -28.0, 32.0))
    add_f("F086", "Độ nhọn đuôi béo bậc 4 Excess Kurtosis", dom8, "Benoit Mandelbrot (1963)", kurt_ex, 76.0 - min(42.0, max(0.0, kurt_ex) * 5.0))

    jb_stat = float((len(sr60) / 6.0) * ((skew_s ** 2) + 0.25 * (kurt_ex ** 2)))
    add_f("F087", "Kiểm định chuẩn tắc phân phối Jarque-Bera", dom8, "Jarque & Bera (1987)", jb_stat, 74.0 - min(36.0, jb_stat * 0.8) + (10.0 if skew_s > 0 else -5.0))

    q1, q2, q3 = np.percentile(sr60, [25, 50, 75])
    bowley_sk = float((q3 + q1 - 2.0 * q2) / max(eps, q3 - q1))
    add_f("F088", "Độ lệch tứ phân vị kháng ngoại lai Bowley Skewness", dom8, "Bowley Quartile Asymmetry", bowley_sk, 52.0 + bowley_sk * 30.0)

    med20 = float(np.median(c[-w20:]))
    mad20 = float(np.median(np.abs(c[-w20:] - med20))) * 1.4826 + eps
    mad_z = (c[-1] - med20) / mad20
    add_f("F089", "Điểm chuẩn hóa trung vị tuyệt đối Hampel MAD Z-Score", dom8, "Hampel (1974) & Rousseeuw", mad_z, 52.0 + np.clip(mad_z * 14.0, -34.0, 36.0) - (16.0 if mad_z > 3.0 else 0.0))

    s_rec = np.sort(r20)
    s_pri = np.sort(r_prev_win[-len(r20):]) if len(r_prev_win) >= len(r20) else np.sort(r20)
    wasserstein = float(np.mean(np.abs(s_rec - s_pri)) * 100.0)
    add_f("F090", "Khoảng cách vận chuyển tối ưu Wasserstein-1", dom8, "Optimal Transport Regime Metric", wasserstein, 54.0 + min(28.0, wasserstein * 15.0) * np.sign(np.mean(r20) - np.mean(s_pri)))

    ranks_c = pd.Series(c[-w20:]).rank().to_numpy(dtype=float)
    ranks_t = np.arange(1.0, w20 + 1.0)
    spearman = float(np.corrcoef(ranks_c, ranks_t)[0, 1]) if np.std(ranks_c) > eps else 0.0
    add_f("F091", "Tương quan hạng đơn điệu Spearman Rho", dom8, "Charles Spearman (1904)", spearman, 50.0 + spearman * 42.0)

    concord = 0
    discord = 0
    sub_k = c[-min(16, n):]
    for i in range(len(sub_k)):
        for j in range(i + 1, len(sub_k)):
            if sub_k[j] > sub_k[i]:
                concord += 1
            elif sub_k[j] < sub_k[i]:
                discord += 1
    kendall_tau = float((concord - discord) / max(1, concord + discord))
    add_f("F092", "Hệ số đồng thuận thứ tự Kendall's Tau", dom8, "Maurice Kendall (1938, Biometrika)", kendall_tau, 50.0 + kendall_tau * 42.0)

    emp_pct = float(np.mean(c[-w60:] <= c[-1]))
    add_f("F093", "Bách phân vị Copula thực nghiệm 60 phiên", dom8, "Empirical Quantile Position", emp_pct, 32.0 + emp_pct * 56.0)

    lo_w, hi_w = np.percentile(sr60, [5, 95])
    win_r = np.clip(sr60, lo_w, hi_w)
    win_sr = float((np.mean(win_r) / (np.std(win_r) + eps)) * np.sqrt(252.0))
    add_f("F094", "Tín hiệu trung bình cắt ngọn Tukey Winsorized Sharpe", dom8, "John Tukey (1962)", win_sr, 50.0 + np.clip(win_sr * 15.0, -36.0, 42.0))

    fsd_score = float(np.mean(sr60 > 0) - 0.5) * 100.0
    add_f("F095", "Ưu thế ngẫu nhiên bậc nhất Hadar-Russell FSD", dom8, "Hadar & Russell (1969, AER)", fsd_score, 52.0 + np.clip(fsd_score * 1.4, -34.0, 38.0))

    up_v = v[-w20:][simple_r[-w20:] > 0]
    dn_v = v[-w20:][simple_r[-w20:] <= 0]
    bhat_ratio = float(np.mean(up_v) / (np.mean(dn_v) + eps)) if len(up_v) > 0 and len(dn_v) > 0 else 1.0
    add_f("F096", "Tỷ số tách biệt phân phối khối lượng Bhattacharyya", dom8, "Bhattacharyya (1943)", bhat_ratio, 45.0 + np.clip((bhat_ratio - 0.9) * 32.0, -28.0, 45.0))

    dom9 = "9. Động Lượng Định Lượng, Dòng Tiền & Hình Học Giá"
    d_c = np.diff(c[-w20 - 1:])
    cmo = float((np.sum(d_c[d_c > 0]) - np.sum(np.abs(d_c[d_c < 0]))) / (np.sum(np.abs(d_c)) + eps) * 100.0)
    add_f("F097", "Dao động động lượng thuần Chande CMO", dom9, "Tushar Chande (1994)", cmo, 50.0 + cmo * 0.42)

    hlc = h + l + c
    dm_k = h - l
    vf_sign = np.where(np.diff(hlc, prepend=hlc[0]) >= 0, 1.0, -1.0)
    kvo_raw = v * vf_sign * (1.0 + dm_k / np.maximum(eps, c))
    kvo_osc = float((_ema_np(kvo_raw, 13)[-1] - _ema_np(kvo_raw, 28)[-1]) / (np.mean(v[-w20:]) + eps))
    add_f("F098", "Lực đẩy khối lượng Klinger Volume Oscillator", dom9, "Stephen Klinger (1997, TASC)", kvo_osc, 52.0 + np.clip(kvo_osc * 65.0, -36.0, 40.0))

    tr_arr = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    vm_plus = np.abs(h[1:] - l[:-1])
    vm_minus = np.abs(l[1:] - h[:-1])
    vi_diff = float((np.sum(vm_plus[-14:]) - np.sum(vm_minus[-14:])) / (np.sum(tr_arr[-14:]) + eps))
    add_f("F099", "Chỉ báo xoáy xu hướng Vortex (VI+ trừ VI-)", dom9, "Botes & Siepman (2010, TASC)", vi_diff, 50.0 + np.clip(vi_diff * 95.0, -38.0, 42.0))

    macd_v = _ema_np(c, 12) - _ema_np(c, 26)
    m_min = float(np.min(macd_v[-10:]))
    m_max = float(np.max(macd_v[-10:]))
    stc_val = float(((macd_v[-1] - m_min) / max(eps, m_max - m_min)) * 100.0)
    add_f("F100", "Chu kỳ xu hướng kép Schaff Trend Cycle", dom9, "Doug Schaff (2008)", stc_val, 30.0 + stc_val * 0.58)

    roc14 = (c[-min(12, n):] / np.maximum(eps, c[-min(26, n):-14])) - 1.0 if n >= 28 else np.zeros(5)
    roc11 = (c[-len(roc14):] / np.maximum(eps, c[-len(roc14) - 11:-11])) - 1.0 if n >= 28 else np.zeros(len(roc14))
    coppock = _wma_last((roc14 + roc11) * 100.0, min(10, len(roc14)))
    add_f("F101", "Đường cong sóng dài hạn Coppock Curve", dom9, "Edwin Coppock (1962, Barron's)", coppock, 50.0 + np.clip(coppock * 2.4, -36.0, 40.0))

    pc_d = np.diff(c, prepend=c[0])
    tsi_num = _ema_np(_ema_np(pc_d, 25), 13)[-1]
    tsi_den = _ema_np(_ema_np(np.abs(pc_d), 25), 13)[-1] + eps
    tsi_val = float(100.0 * tsi_num / tsi_den)
    add_f("F102", "Chỉ số sức mạnh thực làm mượt kép Blau TSI", dom9, "William Blau (1995)", tsi_val, 50.0 + np.clip(tsi_val * 0.9, -36.0, 42.0))

    hl_e9 = _ema_np(h - l, 9)
    hl_e9_e9 = _ema_np(hl_e9, 9) + eps
    mass_idx = float(np.sum((hl_e9 / hl_e9_e9)[-25:])) if n >= 26 else 25.0
    add_f("F103", "Chỉ số phình biên độ đảo chiều Dorsey Mass Index", dom9, "Donald Dorsey (1992, TASC)", mass_idx, 74.0 - abs(mass_idx - 24.5) * 6.0 + up_trend * 8.0)

    aroon_up = float((np.argmax(h[-25:]) + 1) / 25.0 * 100.0) if n >= 25 else 50.0
    aroon_dn = float((np.argmin(l[-25:]) + 1) / 25.0 * 100.0) if n >= 25 else 50.0
    aroon_osc = aroon_up - aroon_dn
    add_f("F104", "Dao động khởi phát sóng Aroon Oscillator", dom9, "Tushar Chande (1995)", aroon_osc, 50.0 + aroon_osc * 0.38)

    tp20 = (h[-w20:] + l[-w20:] + c[-w20:]) / 3.0
    tp_mean = float(np.mean(tp20))
    tp_md = float(np.mean(np.abs(tp20 - tp_mean))) + eps
    cci20 = float((tp20[-1] - tp_mean) / (0.015 * tp_md))
    add_f("F105", "Chỉ số kênh độ lệch trung bình Lambert CCI-20", dom9, "Donald Lambert (1980)", cci20, 52.0 + np.clip(cci20 * 0.16, -34.0, 36.0) - (14.0 if cci20 > 210 else 0.0))

    tp_all = (h + l + c) / 3.0
    rmf = tp_all * v
    tp_diff = np.diff(tp_all[-15:])
    pos_mf = float(np.sum(rmf[-14:][tp_diff > 0]))
    neg_mf = float(np.sum(rmf[-14:][tp_diff < 0])) + eps
    mfi14 = 100.0 - (100.0 / (1.0 + pos_mf / neg_mf))
    add_f("F106", "Chỉ số dòng tiền trọng số khối lượng MFI-14", dom9, "Quong & Soudack (1989, TASC)", mfi14, 42.0 + np.clip(mfi14 * 0.55, 0.0, 44.0) - (18.0 if mfi14 > 82.0 else 0.0))

    vp_bins = np.linspace(float(np.min(l[-w60:])), float(np.max(h[-w60:])) + eps, 13)
    vp_vol = np.zeros(12, dtype=float)
    for px_i, vol_i in zip(c[-w60:], v[-w60:]):
        b_idx = int(np.clip(np.searchsorted(vp_bins, px_i) - 1, 0, 11))
        vp_vol[b_idx] += vol_i
    poc_idx = int(np.argmax(vp_vol))
    poc_px = 0.5 * (vp_bins[poc_idx] + vp_bins[poc_idx + 1])
    poc_dist_pct = ((c[-1] - poc_px) / max(eps, poc_px)) * 100.0
    add_f("F107", "Khoảng cách giá tới vùng cân bằng thanh khoản POC", dom9, "Steidlmayer Market Profile POC", poc_dist_pct, 62.0 + np.clip(poc_dist_pct * 2.2, -32.0, 26.0))

    sw_hi = float(np.max(h[-w60:]))
    sw_lo = float(np.min(l[-w60:]))
    fib_pos = (c[-1] - sw_lo) / max(eps, sw_hi - sw_lo)
    fib_sc = 84.0 if (0.55 <= fib_pos <= 0.92 and up_trend > 0) else (74.0 if (0.382 <= fib_pos < 0.55 and up_trend >= 0) else (28.0 if fib_pos < 0.25 else 54.0))
    add_f("F108", "Vị thế tỷ lệ vàng Fibonacci 0.382–0.618", dom9, "Harmonic Retracement Geometry", fib_pos, fib_sc)

    dom10 = "10. Bắt Đáy Đảo Chiều & Bảo Vệ Lỗ Tối Đa"
    d_c2 = np.diff(c[-10:]) if n >= 10 else np.diff(c)
    g2 = float(np.mean(np.maximum(0.0, d_c2[-2:]))) if len(d_c2) >= 2 else 0.0
    l2 = float(np.mean(np.maximum(0.0, -d_c2[-2:]))) + eps if len(d_c2) >= 2 else 1.0
    rsi2_f = 100.0 - (100.0 / (1.0 + g2 / l2))
    green_f = 1.0 if c[-1] >= o[-1] else 0.0
    add_f("F109", "Dao động đàn hồi cực ngắn Connors RSI(2)", dom10, "Larry Connors & Alvarez (2009)", rsi2_f, 92.0 if (rsi2_f <= 20.0 and green_f > 0) else (74.0 if (20.0 < rsi2_f <= 75.0 and up_trend > 0) else 48.0))

    prev10_lo_f = float(np.min(l[-min(11, n) : -1])) if n >= 5 else float(l[-1])
    u2b_flag = 1.0 if (l[-1] <= prev10_lo_f * 1.004 and c[-1] > prev10_lo_f and green_f > 0) else 0.0
    add_f("F110", "Hàm phát hiện phá đáy giả kéo ngược Trader Vic 2B", dom10, "Victor Sperandeo (1994)", u2b_flag, 95.0 if u2b_flag > 0 else (68.0 if up_trend > 0 else 48.0))

    d_all = np.diff(c, prepend=c[0])
    up_14 = _ema_np(np.maximum(0.0, d_all), 14)
    dn_14 = _ema_np(np.maximum(0.0, -d_all), 14) + eps
    rsi14_series = 100.0 - (100.0 / (1.0 + up_14 / dn_14))
    rsi_slope5 = float(rsi14_series[-1] - rsi14_series[-min(6, n)])
    px_slope5 = float((c[-1] / max(eps, c[-min(6, n)]) - 1.0) * 100.0)
    div_bull = rsi_slope5 - px_slope5 * 1.5
    add_f("F111", "Độ lệch phân kỳ dương giá - động lượng RSI", dom10, "Andrew Cardwell & Wilder", div_bull, 88.0 if (px_slope5 <= 0.5 and rsi_slope5 >= 2.5 and green_f > 0) else (72.0 if rsi_slope5 > 0 and up_trend > 0 else 48.0))

    macd_line = _ema_np(c, 12) - _ema_np(c, 26)
    macd_sig = _ema_np(macd_line, 9)
    macd_hist = macd_line - macd_sig
    hist_d2 = float(macd_hist[-1] - 2.0 * macd_hist[-2] + macd_hist[-3]) if n >= 4 else 0.0
    hist_turn = 1.0 if (n >= 3 and macd_hist[-1] > macd_hist[-2] and hist_d2 >= 0) else 0.0
    add_f("F112", "Đạo hàm bậc 2 điểm uốn MACD Histogram", dom10, "Gerald Appel & Alexander Elder", hist_d2, 89.0 if (hist_turn > 0 and green_f > 0) else (66.0 if macd_hist[-1] > 0 else 42.0))

    span_last = max(eps, float(h[-1] - l[-1]))
    l_wick = float((min(o[-1], c[-1]) - l[-1]) / span_last)
    v_ratio20 = float(v[-1] / (np.mean(v[-w20:]) + eps))
    stop_vol_idx = l_wick * v_ratio20
    add_f("F113", "Chỉ số Hấp thụ Khối lượng Đáy (Stopping Volume)", dom10, "Richard Wyckoff & Tom Williams VSA", stop_vol_idx, 93.0 if (l_wick >= 0.42 and v_ratio20 >= 1.15 and green_f > 0) else (68.0 if l_wick >= 0.25 else 50.0))

    bb_m = float(np.mean(c[-w20:]))
    bb_s = float(np.std(c[-w20:])) + eps
    pct_b = float((c[-1] - (bb_m - 2.0 * bb_s)) / (4.0 * bb_s))
    add_f("F114", "Vị trí chuẩn hóa Bollinger %B W-Reversal", dom10, "John Bollinger (2001)", pct_b, 88.0 if (0.15 <= pct_b <= 0.82 and green_f > 0 and c[-1] >= bb_m * 0.985) else (34.0 if pct_b > 1.08 else 52.0))

    tr_20 = np.maximum(h[-w20:] - l[-w20:], np.abs(c[-w20:] - np.roll(c[-w20:], 1)))
    kc_half = 1.5 * float(np.mean(tr_20)) + eps
    squeeze_ratio = (2.0 * bb_s) / kc_half
    add_f("F115", "Hệ số Nén Năng Lượng TTM Bollinger-Keltner Squeeze", dom10, "John Carter (2005, Mastering the Trade)", squeeze_ratio, 91.0 if (squeeze_ratio <= 1.05 and c[-1] > bb_m and green_f > 0) else (72.0 if c[-1] > bb_m else 48.0))

    up_tail = float(np.percentile(sr60, 90)) if len(sr60) >= 10 else 0.03
    dn_tail = abs(float(np.percentile(sr60, 10))) + eps if len(sr60) >= 10 else 0.03
    tail_convexity = up_tail / dn_tail
    add_f("F116", "Tỷ số Độ lồi Đuôi Lãi/Lỗ Bất đối xứng (Tail Convexity)", dom10, "Nassim Taleb & Pabrai Convexity", tail_convexity, _clamp_score(40.0 + tail_convexity * 32.0))

    efi_arr = _ema_np(np.diff(c, prepend=c[0]) * v, 2)
    efi_hook = 1.0 if (n >= 3 and efi_arr[-2] < 0 and efi_arr[-1] > 0) else (0.5 if efi_arr[-1] > 0 else -0.5)
    add_f("F117", "Móc câu đảo chiều Lực Đẩy Elder Force-2", dom10, "Alexander Elder (1993)", efi_hook, 90.0 if efi_hook >= 1.0 else (72.0 if efi_hook > 0 else 44.0))

    hh14 = float(np.max(h[-14:])) if n >= 14 else float(np.max(h))
    ll14 = float(np.min(l[-14:])) if n >= 14 else float(np.min(l))
    will_r = -100.0 * (hh14 - c[-1]) / max(eps, hh14 - ll14)
    add_f("F118", "Xung lực thoát vùng quá bán Larry Williams %R", dom10, "Larry Williams (1979)", will_r, 86.0 if (-65.0 <= will_r <= -12.0 and green_f > 0) else (36.0 if will_r > -4.0 else 52.0))

    mfi_turn = 1.0 if (22.0 <= mfi14 <= 68.0 and green_f > 0) else 0.0
    add_f("F119", "Vùng đảo chiều dòng tiền thực Quong-Soudack MFI", dom10, "Quong & Soudack Capitulation Filter", mfi14, 85.0 if mfi_turn > 0 else (35.0 if mfi14 > 84.0 else 52.0))

    clv_f = ((c - l) - (h - c)) / np.maximum(eps, h - l)
    adl_f = np.cumsum(clv_f * v)
    chaikin_osc = float(_ema_np(adl_f, 3)[-1] - _ema_np(adl_f, 10)[-1]) / (float(np.mean(v[-w20:])) + eps)
    add_f("F120", "Dao động Tích lũy/Phân phối Chaikin Oscillator", dom10, "Marc Chaikin (1981)", chaikin_osc, 55.0 + np.clip(chaikin_osc * 18.0, -32.0, 36.0))

    vwap20 = float(np.sum(tp20 * v[-w20:]) / (np.sum(v[-w20:]) + eps))
    vwap_dev_pct = ((c[-1] - vwap20) / max(eps, vwap20)) * 100.0
    add_f("F121", "Độ lệch chuẩn giá hồi quy về VWAP-20 tổ chức", dom10, "Berkowitz, Logue & Noser (1988, JF)", vwap_dev_pct, 88.0 if (-2.0 <= vwap_dev_pct <= 4.5 and green_f > 0) else (36.0 if vwap_dev_pct > 11.0 else 52.0))

    adr20_f = float(np.mean((h[-w20:] - l[-w20:]) / np.maximum(eps, l[-w20:]))) * 100.0
    add_f("F122", "Biên độ nhiên liệu chạy sóng Qullamägi ADR-20%", dom10, "Kristjan Qullamägi Momentum Research", adr20_f, 89.0 if (2.2 <= adr20_f <= 6.8 and up_trend >= 0) else 52.0)

    ret1_pct = float(simple_r[-1] * 100.0)
    burst_4p = 1.0 if (ret1_pct >= 3.5 and v_ratio20 >= 1.35) else (0.5 if ret1_pct >= 1.5 and v_ratio20 >= 1.1 else 0.0)
    add_f("F123", "Chỉ số bùng nổ khởi phát sóng StockBee 4% Thrust", dom10, "Pradeep Bonde Momentum Burst", burst_4p, 94.0 if burst_4p >= 1.0 else (75.0 if burst_4p >= 0.5 else 50.0))

    ema10_f = _ema_np(c, 10)
    wedge_pop = 1.0 if (l[-1] <= ema20[-1] * 1.003 and c[-1] > ema20[-1] and c[-1] >= ema10_f[-1] * 0.995 and green_f > 0) else 0.0
    add_f("F124", "Tín hiệu rũ thủng rồi lấy lại EMA20 Wedge Pop", dom10, "Oliver Kell (USIC +941%)", wedge_pop, 94.0 if wedge_pop > 0 else (72.0 if c[-1] > ema10_f[-1] > ema20[-1] else 48.0))

    neg_rets = sr60[sr60 < 0]
    downside_std_pct = float(np.std(neg_rets) * 100.0) if len(neg_rets) >= 3 else 1.5
    add_f("F125", "Khiên kiểm soát Bán độ lệch chuẩn giảm (Downside Deviation)", dom10, "Sortino & Price (1994, JPM)", downside_std_pct, _clamp_score(92.0 - downside_std_pct * 16.0))

    swing3_lo = float(np.min(l[-min(3, n) :]))
    stop_dist_pct = ((c[-1] - swing3_lo) / max(eps, c[-1])) * 100.0
    add_f("F126", "Khoảng cách Cắt lỗ Bất lợi Tối đa 3 Phiên (MAE Shield)", dom10, "John Sweeney Maximum Adverse Excursion", stop_dist_pct, 91.0 if (1.2 <= stop_dist_pct <= 5.8 and green_f > 0) else (42.0 if stop_dist_pct > 9.5 else 60.0))

    sum_gains = float(np.sum(sr60[sr60 > 0]))
    sum_pains = abs(float(np.sum(sr60[sr60 < 0]))) + eps
    gpr_schwager = sum_gains / sum_pains
    add_f("F127", "Hệ số Thu hoạch trên Nỗi đau Schwager Gain-to-Pain", dom10, "Jack Schwager (Market Sense & Nonsense)", gpr_schwager, _clamp_score(35.0 + gpr_schwager * 34.0))

    max_cap_loss_pct = min(6.2, max(2.2, stop_dist_pct))
    asym_edge_ratio = max(11.0, adr20_f * 4.2) / max_cap_loss_pct
    add_f("F128", "Tỷ số Ưu thế Khóa lỗ Tối đa 6.2% (Asymmetric Loss-Cap)", dom10, "Paul Tudor Jones 5:1 Asymmetric Rule", asym_edge_ratio, _clamp_score(36.0 + asym_edge_ratio * 22.0))

    dom11 = "11. Tối Ưu Tỷ Lệ Thắng & Định Lượng Phái Sinh"
    wins_60 = int(np.sum(sr60 > 0.001))
    tot_60 = max(1, int(np.sum(np.abs(sr60) > 0.001)))
    bayes_post_wr = ((wins_60 + 6.0) / (tot_60 + 11.0)) * 100.0
    add_f("F129", "Hậu nghiệm Bayes Beta-Binomial Tỷ lệ Thắng", dom11, "Thomas Bayes & Laplace Shrinkage", bayes_post_wr, _clamp_score(bayes_post_wr * 1.25 - 8.0))

    fwd3_wins = 0
    fwd3_tot = 0
    for k_i in range(max(20, n - 90), n - 4):
        if c[k_i] >= ema20[k_i] and c[k_i] >= o[k_i]:
            fwd3_tot += 1
            if c[k_i + 3] > c[k_i] * 1.002:
                fwd3_wins += 1
    tb_prec_pct = ((fwd3_wins + 4.0) / (fwd3_tot + 7.0)) * 100.0
    add_f("F130", "Độ chính xác Rào chắn Ba cạnh T+3 (Triple-Barrier Precision)", dom11, "Marcos López de Prado (2018)", tb_prec_pct, _clamp_score(tb_prec_pct * 1.22 - 6.0))

    rng7_f = (h[-min(7, n) :] - l[-min(7, n) :]) / np.maximum(eps, c[-min(7, n) :])
    nr7_ratio = float(rng7_f[-1] / (np.mean(rng7_f) + eps))
    add_f("F131", "Tỷ số Nén Biên độ Hẹp NR7 Toby Crabel", dom11, "Toby Crabel (1990)", nr7_ratio, 90.0 if (nr7_ratio <= 0.75 and up_trend >= 0) else (72.0 if up_trend > 0 else 50.0))

    sma3_f = pd.Series(c).rolling(3, min_periods=1).mean().to_numpy(dtype=float)
    sma10_f = pd.Series(c).rolling(10, min_periods=2).mean().to_numpy(dtype=float)
    lbr_osc = float((sma3_f[-1] - sma10_f[-1]) / max(eps, c[-1]) * 100.0)
    add_f("F132", "Dao động Phái sinh tốc độ cao LBR 3/10", dom11, "Linda Bradford Raschke", lbr_osc, _clamp_score(56.0 + lbr_osc * 14.0))

    q25_px, q75_px = float(np.percentile(c[-w20:], 25)), float(np.percentile(c[-w20:], 75))
    va_pos = (c[-1] - q25_px) / max(eps, q75_px - q25_px)
    add_f("F133", "Vị thế Vùng Giá Trị Đấu Giá Market Profile (VAL–VAH)", dom11, "Steidlmayer & Dalton CBOT", va_pos, 88.0 if (0.5 <= va_pos <= 1.6 and green_f > 0) else (44.0 if va_pos < 0 else 58.0))

    cvd_arr = clv_f[-w20:] * v[-w20:]
    cvd_z = float(np.mean(cvd_arr[-5:]) / (np.std(cvd_arr) + eps)) if len(cvd_arr) >= 6 else 0.0
    add_f("F134", "Điểm chuẩn Z-Score Dòng lệnh tích lũy CVD", dom11, "Orderflow Microstructure Analytics", cvd_z, _clamp_score(56.0 + cvd_z * 24.0))

    p_hat = float(np.clip(tb_prec_pct / 100.0, 0.05, 0.95))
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
