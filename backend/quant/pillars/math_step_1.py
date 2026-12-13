from typing import Any
import numpy as np
import pandas as pd
from backend.quant.pillars.math_models_utils import (
    MathDomainSummary, MathFormulaResult, QuantitativeMathReport, SignalTag,
    _clamp_score, _ema_np, _normal_cdf_approx, _safe_float, _score_to_signal, _wma_last,
)

def _math_step_1(df) -> Any:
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
    return (add_f, c, detrended, dom4, ema20, ema50, eps, formulas, h, half_life, hurst, kalman_vel_pct, l, log_c, n, o, px, r, r20, r60, shannon_h, simple_r, sr60, up_trend, v, vol5, vol60, vpin, vwap20, w20, w60,)
