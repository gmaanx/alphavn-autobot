from typing import Any
import numpy as np
import pandas as pd
from backend.quant.pillars.math_models_utils import (
    MathDomainSummary, MathFormulaResult, QuantitativeMathReport, SignalTag,
    _clamp_score, _ema_np, _normal_cdf_approx, _safe_float, _score_to_signal, _wma_last,
)

def _math_step_2(add_f, c, detrended, dom4, ema20, eps, h, l, log_c, n, px, r, r20, r60, sr60, up_trend, v, vnindex_df, vol5, vol60, w20) -> Any:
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
    return (cvar_95, dom7, i, kurt_ex, omega, psr_pct, r2_lin, r_prev_win, skew_s, slope_b, ulcer_idx,)
