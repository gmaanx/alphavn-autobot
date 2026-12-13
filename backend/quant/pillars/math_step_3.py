from typing import Any
import numpy as np
import pandas as pd
from backend.quant.pillars.math_models_utils import (
    MathDomainSummary, MathFormulaResult, QuantitativeMathReport, SignalTag,
    _clamp_score, _ema_np, _normal_cdf_approx, _safe_float, _score_to_signal, _wma_last,
)

def _math_step_3(add_f, c, dom7, ema20, eps, h, i, kurt_ex, l, log_c, n, o, r20, r2_lin, r_prev_win, simple_r, skew_s, slope_b, sr60, up_trend, v, vwap20, w20, w60) -> Any:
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
    return (bayes_post_wr, dom11, green_f, p_hat, tb_prec_pct, tot_60, wins_60,)
