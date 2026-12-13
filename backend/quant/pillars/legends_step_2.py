from typing import Any, Literal
import numpy as np
import pandas as pd
from backend.quant.pillars.legends_models_utils import (
    LegendSchoolSummary, SignalLiteral, WorldKnowledgeSynthesis, WorldMasterVote,
    _clamp_sc, _ema_arr, _estimate_hurst_np, _rsi_last, _score_to_sig, _wilder_ema, _wma_tail,
)

def _legends_step_2(adx_val, asymmetry_rr, atr_now, bb_mid, bb_squeeze, bb_std, bb_upper, box_top, bw_now, c, chandelier_stop, cmf_20, e10, e20, e50, ema10, eps, h, hh_22, high_120, higher_lows, hurst_h, imp_color, imp_vi, l, last_close, last_low, liq_vnd_ma, log_c, log_r, low_120, low_w2, m_now, marcus_3, mh_now, mh_prev, minus_di, ms_now, n, obv_rising, plus_di, prev_c_arr, prev_close_val, r20_arr, r60_arr, reg, rel_vol, ret_20, ret_5, ret_60, rs_rating, rsi14_val, rsi2_val, s2, s200, sc_marcus, tr, turtle_10_low, turtle_20_high, turtle_55_high, v, vcp_ratio, vol_ann_20, vol_ann_60, vol_ma20, w20, w60, w_stage) -> Any:
    reg("M018", "18. Michael Marcus (Hội Tụ Ba Chân Kiềng)", "Market Wizards — Nhân tài khoản 30.000$ lên 80 triệu USD", s2, sc_marcus, f"Đạt {marcus_3}/3 chân kiềng hội tụ (Xu hướng + Dòng tiền + Nền giá chặt).", "Chỉ giải ngân lớn khi Xu hướng kỹ thuật, Xung lực dòng tiền và Phản ứng giá cùng chỉ về một hướng.")

    seykota_ok = e10 > e20 > e50 and last_close > e10
    sc_seykota = 88.0 if seykota_ok else (70.0 if e20 > e50 else (20.0 if e10 < e20 < e50 else 50.0))
    reg("M019", "19. Ed Seykota (Tiên Phong Giao Dịch Thuật Toán Xu Hướng)", "Market Wizards — Lãi suất >250.000% sau 16 năm", s2, sc_seykota, f"Trật tự dải trung bình động: {'EMA10 > EMA20 > EMA50 đồng pha tăng' if seykota_ok else 'Chưa xếp hàng hoàn chỉnh'}.", "Xu hướng là bạn cho tới điểm uốn cuối cùng; cắt lỗ nhanh, gồng lãi dài và giữ kỷ luật tuyệt đối.")

    sc_dennis = 91.0 if last_close >= turtle_55_high * 0.998 else (82.0 if last_close >= turtle_20_high * 0.995 else (22.0 if last_close < turtle_10_low else 50.0))
    reg("M020", "20. Richard Dennis (Hệ Thống Biệt Đội Rùa — Turtle)", "Cha đẻ thí nghiệm Turtle Traders nổi tiếng nhất lịch sử", s2, sc_dennis, f"Kênh Donchian 20P {turtle_20_high:,.0f}đ / 55P {turtle_55_high:,.0f}đ, thoát lệnh 10P {turtle_10_low:,.0f}đ.", "Đừng sợ mua khi cổ phiếu vượt đỉnh mới; chính các phiên vượt đỉnh 20–55 ngày mở ra con sóng lớn nhất.")

    pos_r = r60_arr[r60_arr > 0]
    neg_r = np.abs(r60_arr[r60_arr < 0])
    payoff_ratio = (float(np.mean(pos_r)) / (float(np.mean(neg_r)) + eps)) if len(pos_r) > 0 and len(neg_r) > 0 else 1.0
    sc_eckhardt = 87.0 if (payoff_ratio >= 1.20 and w_stage == 2) else (69.0 if payoff_ratio >= 1.02 else 29.0)
    reg("M021", "21. William Eckhardt (Toán Học Kỳ Vọng Bất Đối Xứng)", "The New Market Wizards — Đồng sáng lập toán học hệ thống Turtle", s2, sc_eckhardt, f"Tỷ số biên độ phiên thắng / phiên thua thực tế đạt {payoff_ratio:.2f}x.", "Bản chất con người thích chốt lời sớm cho chắc ăn, nhưng toán học chứng minh làm vậy sẽ xóa sạch lợi thế dài hạn.")

    pitbull_green = last_close > e10 and e10 > float(ema10[-3]) if n >= 4 else last_close > e10
    sc_schwartz = 86.0 if (pitbull_green and mh_now >= 0) else (68.0 if pitbull_green else 22.0)
    reg("M022", "22. Marty Schwartz — 'Pit Bull' (Đèn Giao Thông EMA10)", "Pit Bull: Lessons from Wall Street's Champion Day Trader", s2, sc_schwartz, f"Đèn tín hiệu EMA10 ({e10:,.0f}đ): {'ĐÈN XANH — Giá trên EMA10 dốc lên' if pitbull_green else 'ĐÈN ĐỎ — Dưới EMA10'}.", "Đường EMA 10 ngày là đèn xanh-đỏ tối thượng: Trên EMA10 ưu tiên mua, dưới EMA10 đứng ngoài bảo toàn vốn.")

    sniper_mw = w_stage == 2 and imp_color != "RED" and 42.0 <= rsi14_val <= 68.0 and cmf_20 >= 0.04 and vcp_ratio <= 0.92
    sc_mweinstein = 94.0 if sniper_mw else (73.0 if (w_stage == 2 and rsi14_val <= 70.0) else (25.0 if w_stage == 4 else 50.0))
    reg("M023", "23. Mark Weinstein (Chiến Thuật Bắn Tỉa Xác Suất Thắng Cực Cao)", "Market Wizards — Nhà giao dịch nổi tiếng với tỷ lệ lệnh thắng >90%", s2, sc_mweinstein, f"Bộ lọc bắn tỉa hội tụ (Sóng tăng + Không quá mua RSI {rsi14_val:.0f} + Tiền vào + Nén VCP): {'ĐẠT ĐỈNH' if sniper_mw else 'Chờ hội tụ đủ'}.", "Giống như báo săn mồi, tôi kiên nhẫn bỏ qua 90% cơ hội bình thường và chỉ vồ mồi khi mọi yếu tố cùng ủng hộ.")

    sc_trout = 85.0 if (vol_ann_20 <= 0.36 and ret_20 > 0.02 and last_close > e20) else (68.0 if vol_ann_20 <= 0.42 and last_close > e50 else 30.0)
    reg("M024", "24. Monroe Trout (Quán Tính Độ Giật Thấp)", "The New Market Wizards — Kỷ lục Sharpe cao & sụt giảm tài khoản cực thấp", s2, sc_trout, f"Biến động năm hóa 20P = {vol_ann_20 * 100:.1f}%, lợi suất 20P = {ret_20 * 100:+.1f}%.", "Kiểm soát biến động danh mục chặt chẽ giúp lãi kép tích tụ đều đặn mà không chịu cú sốc tâm lý.")

    vol_parity_score = (ret_60 / max(0.12, vol_ann_60)) if n >= 20 else 0.0
    sc_dalio = _clamp_sc(54.0 + vol_parity_score * 32.0)
    reg("M025", "25. Ray Dalio (Cân Bằng Rủi Ro All-Weather)", "Principles — Nhà sáng lập quỹ đầu cơ lớn nhất thế giới Bridgewater", s2, sc_dalio, f"Tỷ suất sinh lời quy chuẩn theo đơn vị rủi ro biến động đạt {vol_parity_score:+.2f}.", "Đừng phân bổ vốn theo cảm tính; hãy cân bằng trọng số theo độ biến động thực tế của từng tài sản.")

    horizon_align = int(ret_5 > 0) + int(ret_20 > 0) + int(ret_60 > 0)
    sc_bacon = 88.0 if horizon_align == 3 else (70.0 if horizon_align == 2 else (20.0 if horizon_align == 0 else 45.0))
    reg("M026", "26. Louis Bacon (Đồng Thuận Đa Khung Thời Gian)", "Moore Capital Management — Huyền thoại giao dịch vĩ mô toàn cầu", s2, sc_bacon, f"Đồng thuận lợi suất Ngắn (5P), Trung (20P), Dài (60P): {horizon_align}/3 khung dương.", "Khi xu hướng 1 tuần, 1 tháng và 1 quý cùng hướng lên, xác suất thành công tăng vọt.")

    s3 = "3. Hệ Thống Định Lượng Theo Xu Hướng (CTA)"
    sma5 = float(np.mean(c[-min(5, n) :]))
    sma20 = bb_mid
    donch_4w = last_close >= turtle_20_high * 0.995 and sma5 > sma20
    sc_donchian = 89.0 if donch_4w else (72.0 if sma5 > sma20 and last_close > sma20 else (24.0 if sma5 < sma20 and last_close < sma20 else 50.0))
    reg("M027", "27. Richard Donchian (Quy Tắc Kênh 4 Tuần & MA 5/20)", "Cha đẻ phương pháp Giao dịch Theo Xu hướng Hệ thống (1949)", s3, sc_donchian, f"Giao cắt SMA5 ({sma5:,.0f}đ) vs SMA20 ({sma20:,.0f}đ), đỉnh kênh 4 tuần {turtle_20_high:,.0f}đ.", "Quy tắc cơ học đơn giản loại bỏ hoàn toàn sự do dự và thiên kiến cảm xúc của con người.")

    parker_dist = (last_close - low_120) / max(eps, high_120 - low_120)
    sc_parker = 87.0 if (parker_dist >= 0.78 and last_close > e50) else (69.0 if parker_dist >= 0.55 else 26.0)
    reg("M028", "28. Jerry Parker (Nuôi Dài Sóng Lớn Không Chốt Non)", "Chesapeake Capital — Học trò thành công bền bỉ nhất của Turtle", s3, sc_parker, f"Vị thế giá nằm ở phân vị {parker_dist * 100:.0f}% của biên độ 120 phiên.", "Sai lầm đắt giá nhất là đặt trần giới hạn lợi nhuận khiến bạn lỡ mất siêu cổ phiếu tăng gấp đôi.")

    swing_thr = last_close > (low_w2 + 1.8 * atr_now) and last_close > e20
    sc_dunn = 84.0 if swing_thr else (30.0 if last_close < hh_22 - 2.5 * atr_now else 52.0)
    reg("M029", "29. Bill Dunn (Hệ Thống Đảo Chiều Biên Độ Giá Thuần)", "DUNN Capital Management — 50 năm giao dịch định lượng xu hướng", s3, sc_dunn, f"Trạng thái sóng thuần túy: {'Vượt ngưỡng đảo chiều tăng' if swing_thr else 'Chưa xác nhận sóng mới'}.", "Hệ thống thuần giá không dự báo tương lai mà phản ứng kỷ luật ngay khi thị trường tự xác nhận hướng đi.")

    jwh_z = (last_close - e50) / max(eps, atr_now * np.sqrt(10.0))
    sc_jwh = _clamp_sc(52.0 + jwh_z * 18.0)
    reg("M030", "30. John W. Henry (Độ Mạnh Xu Hướng Chuẩn Hóa Biến Động)", "JWH Investment & Chủ sở hữu Liverpool FC / Boston Red Sox", s3, sc_jwh, f"Độ lệch xu hướng chuẩn hóa biến động trung hạn đạt {jwh_z:+.2f} sigma.", "Thị trường luôn tạo ra các xu hướng kéo dài vượt xa dự tính của đám đông dựa trên tin tức ngắn hạn.")

    ewmac_16_64 = (float(_ema_arr(c, 16)[-1]) - float(_ema_arr(c, min(64, max(25, n - 1)))[-1])) / max(eps, atr_now)
    sc_harding = _clamp_sc(50.0 + ewmac_16_64 * 14.0)
    reg("M031", "31. Sir David Harding (Bộ Lọc Tín Hiệu Liên Tục Winton/AHL)", "Nhà sáng lập Winton Group & Đồng sáng lập Man AHL", s3, sc_harding, f"Chỉ số dự báo xu hướng liên tục EWMAC(16,64) = {ewmac_16_64:+.2f} đơn vị biến động.", "Thay vì tín hiệu nhị phân cứng nhắc, hãy đo cường độ xu hướng liên tục chia cho độ nhiễu.")

    ewmac_8_32 = (float(_ema_arr(c, 8)[-1]) - float(_ema_arr(c, min(32, max(16, n - 1)))[-1])) / max(eps, atr_now)
    carver_comb = float(np.clip(0.5 * ewmac_8_32 + 0.5 * ewmac_16_64, -2.5, 2.5))
    sc_carver = _clamp_sc(50.0 + carver_comb * 17.5)
    reg("M032", "32. Robert Carver (Tổ Hợp Đa Tốc Độ EWMAC)", "Systematic Trading — Cựu Giám đốc Định lượng Quỹ Man AHL", s3, sc_carver, f"Dự báo tổng hợp đa tốc độ EWMAC (8/32 & 16/64) đạt {carver_comb:+.2f}.", "Kết hợp bộ lọc xu hướng nhanh và trung hạn giúp bắt sóng sớm mà giảm thiểu tín hiệu giả.")

    w_clenow = min(60, max(15, n))
    t_cl = np.arange(w_clenow, dtype=float)
    y_cl = log_c[-w_clenow:]
    sl_cl, int_cl = np.polyfit(t_cl, y_cl, 1)
    yh_cl = sl_cl * t_cl + int_cl
    r2_cl = float(np.clip(1.0 - np.sum((y_cl - yh_cl) ** 2) / (np.sum((y_cl - np.mean(y_cl)) ** 2) + eps), 0.0, 1.0))
    clenow_metric = (np.exp(sl_cl * 252.0) - 1.0) * r2_cl * 100.0
    sc_clenow = _clamp_sc(50.0 + clenow_metric * 0.55)
    reg("M033", "33. Andreas Clenow (Hồi Quy Hàm Mũ Nhân Hệ Số R²)", "Stocks on the Move & Following the Trend — CIO ACIES Asset Management", s3, sc_clenow, f"Tốc độ tăng trưởng hồi quy hiệu chỉnh độ mượt R² ({r2_cl:.2f}) = {clenow_metric:+.1f}%/năm.", "Cổ phiếu đáng mua nhất không chỉ tăng nhanh mà đường giá phải đi lên mượt mà (R² cao).")

    er_10 = abs(last_close - float(c[-min(11, n)])) / (float(np.sum(np.abs(np.diff(c[-min(11, n) :])))) + eps)
    sc_kama_alpha = (er_10 * (2.0 / 3.0 - 2.0 / 31.0) + 2.0 / 31.0) ** 2
    kama_last = float(_ema_arr(c, max(3, int(round(2.0 / max(0.03, sc_kama_alpha) - 1.0))))[-1])
    sc_kaufman = 86.0 if (last_close > kama_last and er_10 >= 0.38) else (68.0 if last_close > kama_last else (25.0 if last_close < kama_last and er_10 >= 0.30 else 49.0))
    reg("M034", "34. Perry J. Kaufman (Đường Thích Nghi KAMA & ER)", "Trading Systems and Methods — Kinh thánh Hệ thống Giao dịch Định lượng", s3, sc_kaufman, f"Tỷ lệ hiệu suất sóng ER = {er_10:.2f}, giá so với KAMA ({kama_last:,.0f}đ).", "Khi thị trường nhiễu răng cưa (ER thấp), hãy đứng ngoài; chỉ đánh mạnh khi đường giá di chuyển có định hướng.")

    dow_ok = higher_lows and last_close >= box_top * 0.98 and obv_rising
    sc_dow = 87.0 if dow_ok else (70.0 if (last_close > e50 and obv_rising) else (24.0 if last_close < e50 and not obv_rising else 50.0))
    reg("M035", "35. Charles H. Dow (Lý Thuyết Dow: Đỉnh Đáy & Khối Lượng)", "Đồng sáng lập Dow Jones & Wall Street Journal — Nền tảng PTKT hiện đại", s3, sc_dow, f"Xác nhận xu hướng chính kèm khối lượng đồng thuận: {'Đạt chuẩn Lý thuyết Dow' if dow_ok else 'Chưa đồng bộ'}.", "Khối lượng bắt buộc phải mở rộng theo hướng của xu hướng chính để xác nhận dòng tiền thật.")

    merrill_ratio = (last_close - low_w2) / max(eps, atr_now * 2.5)
    sc_merrill = _clamp_sc(46.0 + merrill_ratio * 18.0)
    reg("M036", "36. Arthur A. Merrill (Sóng Lọc Nhiễu — Filtered Waves)", "Filtered Waves & Behavior of Prices on Wall Street", s3, sc_merrill, f"Biên độ sóng đã khử nhiễu đạt {merrill_ratio:.2f} lần ngưỡng dao động chuẩn.", "Lọc bỏ các biến động nhỏ dưới ngưỡng nhiễu giúp nhìn rõ cấu trúc sóng thực chất.")

    nd_pts = int(last_close > e50) + int(last_close > s200) + int(cmf_20 > 0) + int(rs_rating >= 60) + int(adx_val >= 20 and plus_di > minus_di)
    sc_ned = _clamp_sc(22.0 + nd_pts * 14.5)
    reg("M037", "37. Ned Davis (Bằng Chứng Khách Quan — Weight of Evidence)", "Being Right or Making Money — Nhà sáng lập Ned Davis Research", s3, sc_ned, f"Đạt {nd_pts}/5 tiêu chí khách quan (MA50, MA200, Dòng tiền, RS, ADX).", "Trong đầu tư, kiếm được tiền quan trọng hơn cố chứng minh dự đoán cá nhân là đúng; hãy nghe theo tổng bằng chứng.")

    chg20_arr = np.diff(c[-w20 - 1 :])
    up_v_sum = float(np.sum(v[-w20:][chg20_arr > 0]))
    dn_v_sum = float(np.sum(v[-w20:][chg20_arr < 0])) + eps
    zweig_vr = up_v_sum / dn_v_sum
    sc_zweig = 89.0 if (zweig_vr >= 1.45 and last_close > e20) else (71.0 if zweig_vr >= 1.10 else (22.0 if zweig_vr <= 0.75 else 50.0))
    reg("M038", "38. Martin Zweig (Xung Lực Khối Lượng Mua/Bán)", "Winning on Wall Street — Cha đẻ chỉ báo Zweig Breadth Thrust", s3, sc_zweig, f"Tổng khối lượng ngày tăng / ngày giảm 20 phiên = {zweig_vr:.2f}x.", "Đừng chống lại bảng điện: Chỉ giải ngân khi khối lượng các phiên tăng áp đảo hoàn toàn các phiên giảm.")

    faber_dist = (last_close / max(eps, s200) - 1.0) * 100.0
    sc_faber = 84.0 if (2.0 <= faber_dist <= 28.0) else (66.0 if faber_dist > 0 else 22.0)
    reg("M039", "39. Meb Faber (Khiên Bảo Vệ Động Lượng Tuyệt Đối 200 Ngày)", "A Quantitative Approach to Tactical Asset Allocation — Cambria Funds", s3, sc_faber, f"Khoảng cách giá so với ngưỡng bảo vệ dài hạn SMA200 là {faber_dist:+.1f}%.", "Quy tắc đứng ngoài khi tài sản nằm dưới trung bình 200 ngày giúp tránh toàn bộ các đợt sụp đổ thị trường gấu.")

    s4 = "4. Quỹ Định Lượng Toán Học & Thống Kê Phố Wall"
    z20 = (last_close - bb_mid) / bb_std
    sc_simons = 87.0 if (hurst_h >= 0.53 and 0.2 <= z20 <= 2.2 and last_close > e50) else (76.0 if (hurst_h < 0.48 and z20 <= -1.3 and last_close > s200) else (25.0 if z20 >= 2.6 else 54.0))
    reg("M040", "40. Jim Simons (Hệ Số Hurst & Thống Kê Medallion)", "Renaissance Technologies — Quỹ Medallion hiệu suất 66%/năm suốt 30 năm", s4, sc_simons, f"Hệ số quán tính Hurst H = {hurst_h:.2f}, điểm chuẩn hóa Z-Score = {z20:+.2f}.", "Khai thác các bất thường thống kê lặp đi lặp lại bằng toán học thay vì tin vào câu chuyện truyền thông.")

    snr_ratio = abs(float(np.mean(r20_arr))) / (float(np.std(r20_arr)) / np.sqrt(w20) + eps)
    sc_berlekamp = _clamp_sc(48.0 + np.sign(ret_20) * min(40.0, snr_ratio * 15.0))
    reg("M041", "41. GS. Elwyn Berlekamp (Lý Thuyết Mã Hóa Lọc Nhiễu Tín Hiệu)", "Giáo sư Toán UC Berkeley & Kiến trúc sư đời đầu quỹ Medallion", s4, sc_berlekamp, f"Tỷ số Tín hiệu trên Nhiễu thống kê ngắn hạn đạt {snr_ratio:.2f}.", "Dữ liệu giá chứa 90% là nhiễu; nhiệm vụ của nhà toán học là tách đúng 10% tín hiệu mang thông tin thực.")

    signs = np.sign(r60_arr)
    up_after_up = float(np.mean(signs[1:][signs[:-1] > 0] > 0)) if np.sum(signs[:-1] > 0) >= 5 else 0.5
    sc_mercer = _clamp_sc(35.0 + up_after_up * 55.0 + (6.0 if last_close > prev_close_val else -4.0))
    reg("M042", "42. Robert Mercer & Peter Brown (Xác Suất Chuyển Trạng Thái Markov)", "Đồng CEO Renaissance Technologies — Chuyên gia mô hình xác suất ẩn", s4, sc_mercer, f"Xác suất tiếp diễn phiên tăng có điều kiện P(Up|Up) = {up_after_up * 100:.0f}%.", "Mô hình chuỗi Markov đo xác suất chuyển pha thực nghiệm của cổ phiếu thay vì giả định các phiên độc lập.")

    sc_thorp = 88.0 if (asymmetry_rr >= 2.0 and w_stage == 2) else (69.0 if (asymmetry_rr >= 1.6 and w_stage in (1, 2)) else 30.0)
    reg("M043", "43. GS. Edward O. Thorp (Tiêu Chuẩn Tối Ưu Vốn Half-Kelly)", "A Man for All Markets — Cha đẻ quỹ đầu cơ định lượng đầu tiên thế giới", s4, sc_thorp, f"Lợi thế kỳ vọng R:R = {asymmetry_rr:.2f}x, giai đoạn chu kỳ {w_stage}.", "Công thức Half-Kelly giúp tối đa hóa tốc độ nhân vốn dài hạn mà triệt tiêu nguy cơ phá sản.")

    pos_days_20 = float(np.mean(r20_arr > 0))
    max_jmp = float(np.max(np.abs(r20_arr)))
    sc_asness = 87.0 if (ret_20 > 0.03 and pos_days_20 >= 0.55 and max_jmp <= 0.068) else (70.0 if (ret_20 > 0 and pos_days_20 >= 0.50) else (25.0 if ret_20 < -0.04 else 50.0))
    reg("M044", "44. Cliff Asness — Quỹ AQR (Động Lượng Bền Bỉ Frog-in-the-Pan)", "Đồng sáng lập AQR Capital Management — Tiến sĩ tài chính ĐH Chicago", s4, sc_asness, f"Tỷ lệ phiên xanh 20 ngày đạt {pos_days_20 * 100:.0f}%, biên độ giật tối đa {max_jmp * 100:.1f}%.", "Đà tăng êm ái qua nhiều phiên nhỏ có độ bền cao hơn gấp bội so với cú tăng giật cục do tin đồn.")

    down_vol_20 = float(np.std(r20_arr[r20_arr < 0]) * np.sqrt(252.0)) if np.sum(r20_arr < 0) >= 3 else vol_ann_20 * 0.7
    sc_bab = _clamp_sc(82.0 - down_vol_20 * 75.0 + (12.0 if ret_20 > 0 else -8.0))
    reg("M045", "45. Andrea Frazzini & Lasse Pedersen (Betting Against Beta)", "Nghiên cứu kinh điển JFE 2014 — AQR Capital & ĐH Copenhagen", s4, sc_bab, f"Độ biến động chiều giảm quy năm = {down_vol_20 * 100:.1f}%.", "Cổ phiếu có rủi ro sụt giảm thấp nhưng giữ đà tăng ổn định mang lại tỷ số Sharpe thực tế cao nhất.")

    m_sr = float(np.mean(r60_arr))
    sd_sr = float(np.std(r60_arr)) + eps
    sr_daily = m_sr / sd_sr
    psr_z = sr_daily * np.sqrt(max(2, len(r60_arr) - 1))
    psr_prob = 0.5 * (1.0 + float(np.tanh(0.79788 * np.clip(psr_z, -4.0, 4.0))))
    sc_prado = _clamp_sc(20.0 + psr_prob * 74.0)
    reg("M046", "46. TS. Marcos López de Prado (Xác Suất Sharpe Thực PSR)", "Advances in Financial Machine Learning — Giáo sư ĐH Cornell / ADIA", s4, sc_prado, f"Xác suất tỷ số Sharpe thực dương (PSR) đạt {psr_prob * 100:.1f}%.", "Phải kiểm định xác suất thống kê của Sharpe để loại bỏ các tín hiệu ăn may ngẫu nhiên do nhiễu mẫu nhỏ.")

    y_lag = log_c[-w60:-1]
    dy_ou = np.diff(log_c[-w60:])
    b_ou = float(np.polyfit(y_lag, dy_ou, 1)[0]) if np.std(y_lag) > eps else -0.05
    hl_ou = float(np.clip(-np.log(2.0) / b_ou, 1.0, 90.0)) if b_ou < -1e-4 else 65.0
    sc_chan = 84.0 if (hl_ou >= 18.0 and last_close > e20) else (74.0 if (hl_ou < 12.0 and z20 < -1.0 and last_close > s200) else 52.0)
    reg("M047", "47. TS. Ernest P. Chan (Chu Kỳ Bán Rã Ornstein-Uhlenbeck)", "Quantitative Trading & Algorithmic Trading — QTS Capital", s4, sc_chan, f"Chu kỳ bán rã OU ước tính = {hl_ou:.1f} phiên.", "Đo chu kỳ bán rã giúp chọn đúng vũ khí: Chu kỳ dài đánh theo sóng, chu kỳ ngắn mua ở nhịp điều chỉnh.")

    impact_est = vol_ann_20 / np.sqrt(max(1.0, liq_vnd_ma / 1e8))
    sc_bouchaud = _clamp_sc(86.0 - impact_est * 95.0 + (8.0 if last_close > e20 else -6.0))
    reg("M048", "48. GS. Jean-Philippe Bouchaud (Vật Lý Thống Kê & Luật Căn Bậc Hai)", "Chủ tịch Quỹ định lượng CFM (Capital Fund Management) — Vật lý kinh tế", s4, sc_bouchaud, f"Hệ số trượt giá tác động thị trường ước tính = {impact_est:.4f}.", "Chi phí trượt giá tỷ lệ thuận với độ biến động và nghịch đảo căn bậc hai của thanh khoản khớp lệnh.")

    resid_pull = (last_close - e20) / max(eps, atr_now)
    sc_deshaw = 86.0 if (w_stage == 2 and -0.4 <= resid_pull <= 1.8) else (30.0 if resid_pull > 3.2 or w_stage == 4 else 54.0)
    reg("M049", "49. TS. David E. Shaw (Tối Ưu Phần Dư Đa Tầng)", "Nhà sáng lập quỹ định lượng D.E. Shaw & Co.", s4, sc_deshaw, f"Độ giãn cách so với trục cân bằng EMA20 là {resid_pull:+.2f}x ATR.", "Mua vào cổ phiếu có xu hướng lớn hướng lên ngay khi độ giãn ngắn hạn vừa lùi về gần đường cân bằng.")

    cum60 = np.cumprod(1.0 + r60_arr)
    dd60 = float(np.max((np.maximum.accumulate(cum60) - cum60) / np.maximum(eps, np.maximum.accumulate(cum60))))
    sc_englander = _clamp_sc(88.0 - dd60 * 210.0 + (10.0 if sr_daily > 0 else -10.0))
    reg("M050", "50. Israel Englander (Kiểm Soát Sụt Giảm Tối Đa Pod Risk)", "Nhà sáng lập Millennium Management — Hệ thống quản trị rủi ro đa nhóm", s4, sc_englander, f"Mức sụt giảm tối đa (Max Drawdown) 60 phiên = {dd60 * 100:.1f}%.", "Bí quyết bất bại của các quỹ đa chiến lược là cắt giảm rủi ro ngay trước khi sụt giảm vượt ngưỡng cho phép.")

    hl_spread_pct = float(np.mean((h[-w20:] - l[-w20:]) / np.maximum(eps, c[-w20:]))) * 100.0
    sc_griffin = _clamp_sc(84.0 - max(0.0, hl_spread_pct - 3.2) * 12.0 + (8.0 if cmf_20 > 0 else -6.0))
    reg("M051", "51. Ken Griffin (Vi Cấu Trúc Khớp Lệnh & Thanh Khoản Citadel)", "Nhà sáng lập Citadel & Citadel Securities", s4, sc_griffin, f"Biên độ dao động nội phiên trung bình = {hl_spread_pct:.2f}%.", "Tối ưu chất lượng khớp lệnh và tránh các mã có chênh lệch giá mua-bán rộng bất thường giúp giữ trọn lợi nhuận.")

    ortho_mom = ret_20 - 0.35 * ret_5
    sc_muller = _clamp_sc(52.0 + ortho_mom * 220.0)
    reg("M052", "52. Peter Muller (Tín Hiệu Nhân Tố Trực Giao PDT)", "Nhà sáng lập PDT Partners (Process Driven Trading) — Morgan Stanley Quant", s4, sc_muller, f"Động lượng cốt lõi sau khi khử nhiễu giật 5 phiên = {ortho_mom * 100:+.2f}%.", "Tách bỏ nhiễu đảo chiều cực ngắn hạn giúp lộ ra xu hướng dòng tiền tổ chức thực chất.")

    s5 = "5. Kinh Tế Học Giải Nobel & Định Giá Học Thuật"
    mv_eff = (m_sr * 252.0) / (vol_ann_60 ** 2 + 0.04)
    sc_markowitz = _clamp_sc(50.0 + mv_eff * 12.0)
    reg("M053", "53. GS. Harry Markowitz (Tối Ưu Kỳ Vọng – Phương Sai)", "Giải Nobel Kinh tế 1990 — Cha đẻ Lý thuyết Danh mục Đầu tư Hiện đại (MPT)", s5, sc_markowitz, f"Hiệu suất lợi nhuận trên phương sai (Mean-Variance Score) = {mv_eff:+.2f}.", "Không bao giờ xét lợi nhuận kỳ vọng tách rời khỏi phương sai rủi ro của cổ phiếu đó.")

    sharpe_ann = sr_daily * np.sqrt(252.0)
    sc_sharpe = _clamp_sc(50.0 + sharpe_ann * 15.0)
    reg("M054", "54. GS. William F. Sharpe (Tỷ Số Sharpe & Mô Hình CAPM)", "Giải Nobel Kinh tế 1990 — Giáo sư Tài chính ĐH Stanford", s5, sc_sharpe, f"Tỷ số Sharpe thực nghiệm 60 phiên = {sharpe_ann:+.2f}.", "Tỷ số Sharpe là thước đo chuẩn mực toàn cầu để biết mỗi đồng rủi ro bạn gánh mang về bao nhiêu đồng lãi.")

    umd_proxy = ret_60 - ret_5
    sc_famafrench = _clamp_sc(52.0 + umd_proxy * 140.0 + (8.0 if rs_rating >= 70 else -5.0))
    reg("M055", "55. GS. Eugene Fama & Kenneth French (Mô Hình Đa Nhân Tố & UMD)", "Giải Nobel Kinh tế 2013 — ĐH Chicago Booth & Dartmouth", s5, sc_famafrench, f"Nhân tố động lượng chuẩn học thuật (12-1 / 60-5 ngày) = {umd_proxy * 100:+.1f}%.", "Nhân tố Động lượng (UMD) là dị thường bền vững nhất được chứng minh suốt gần 100 năm dữ liệu chứng khoán.")

    detrend_z = (last_close - s200) / max(eps, float(np.std(c[-min(120, n) :])))
    sc_shiller = 82.0 if (-0.3 <= detrend_z <= 1.8 and last_close > e50) else (26.0 if detrend_z > 2.8 else 54.0)
    reg("M056", "56. GS. Robert J. Shiller (Kiểm Soát Bong Bóng Hưng Phấn Phi Lý)", "Giải Nobel Kinh tế 2013 — Giáo sư ĐH Yale, Tác giả Irrational Exuberance", s5, sc_shiller, f"Độ lệch chuẩn chu kỳ dài hạn = {detrend_z:+.2f} sigma.", "Tránh mua đuổi khi giá đã phóng vọt quá xa giá trị cân bằng dài hạn vì hưng phấn đám đông.")

    loss_aversion_guard = last_close > e50 and dd60 <= 0.14
    sc_kahneman = 85.0 if loss_aversion_guard else (24.0 if last_close < e50 and ret_20 < -0.05 else 52.0)
    reg("M057", "57. GS. Daniel Kahneman & Amos Tversky (Lý Thuyết Triển Vọng)", "Giải Nobel Kinh tế 2002 — Cha đẻ Kinh tế học Hành vi", s5, sc_kahneman, f"Kiểm tra bẫy tâm lý gồng lỗ (Disposition Effect): {'An toàn, cổ phiếu giữ nền thắng' if loss_aversion_guard else 'Cảnh báo tránh ôm cổ phiếu suy yếu'}.", "Nhà đầu tư cá nhân thua lỗ vì bán quá nhanh cổ phiếu đang thắng nhưng ôm chặt cổ phiếu đang rơi.")

    drift_under = ret_20 > 0.03 and 0.85 <= rel_vol <= 1.6 and rsi14_val < 72.0
    sc_thaler = 84.0 if drift_under else (52.0 if ret_20 >= 0 else 32.0)
    reg("M058", "58. GS. Richard H. Thaler (Khai Thác Phản Ứng Chậm Đám Đông)", "Giải Nobel Kinh tế 2017 — Giáo sư ĐH Chicago", s5, sc_thaler, f"Trạng thái hấp thụ thông tin từ tốn (Post-Event Drift): {'Thuận lợi' if drift_under else 'Bình thường'}.", "Đám đông thường phản ứng chậm ở đầu chu kỳ tốt đẹp và phản ứng thái quá ở cuối chu kỳ.")

    garch_v = float(np.var(r60_arr)) + eps
    for rv in r60_arr:
        garch_v = 0.05 * float(np.var(r60_arr)) + 0.10 * (rv ** 2) + 0.85 * garch_v
    garch_ann = float(np.sqrt(252.0 * garch_v))
    sc_engle = _clamp_sc(82.0 - max(0.0, garch_ann - 0.32) * 105.0 + (10.0 if last_close > e20 else -8.0))
    reg("M059", "59. GS. Robert F. Engle (Mô Hình Cụm Biến Động ARCH/GARCH)", "Giải Nobel Kinh tế 2003 — Giáo sư Tài chính NYU Stern", s5, sc_engle, f"Biến động có điều kiện dự báo GARCH(1,1) = {garch_ann * 100:.1f}%/năm.", "Rủi ro biến động luôn đi theo từng cụm; giải ngân khi GARCH ổn định giúp giảm xác suất dính cú sập bất ngờ.")

    merton_opt = (float(np.mean(log_r[-w60:])) * 252.0) / (vol_ann_60 ** 2 + 0.04)
    sc_merton = _clamp_sc(50.0 + merton_opt * 12.0)
    reg("M060", "60. GS. Robert C. Merton & Myron Scholes (Giải Tích Ngẫu Nhiên Liên Tục)", "Giải Nobel Kinh tế 1997 — Tối ưu danh mục thời gian liên tục", s5, sc_merton, f"Tỷ trọng tối ưu hóa Merton (Drift / Variance) = {merton_opt:+.2f}.", "Tỷ trọng cổ phiếu tối ưu tỷ lệ thuận với độ trôi kỳ vọng (drift) và tỷ lệ nghịch với phương sai biến động.")

    var1 = float(np.var(log_r[-w60:])) + eps
    r5_agg = log_c[-w60:][5:] - log_c[-w60:][:-5]
    vr_lo = float(np.var(r5_agg) / (5.0 * var1)) if len(r5_agg) >= 8 else 1.0
    sc_lo = _clamp_sc(52.0 + (vr_lo - 1.0) * 45.0 * np.sign(ret_20))
    reg("M061", "61. GS. Andrew W. Lo (Giả Thuyết Thị Trường Thích Nghi & Variance Ratio)", "Giáo sư Tài chính MIT Sloan — Tác giả Adaptive Markets Hypothesis", s5, sc_lo, f"Tỷ số phương sai Lo-MacKinlay VR(5) = {vr_lo:.2f}.", "Hiệu quả thị trường thay đổi theo sinh thái dòng tiền; VR > 1 xác nhận xu hướng có quán tính thật.")

    jt_ir = ret_20 / max(0.06, vol_ann_20 / np.sqrt(12.0))
    sc_jt = 84.0 if jt_ir >= 0.8 else (25.0 if jt_ir <= -0.5 else 53.0)
    reg("M062", "62. Jegadeesh & Titman (Động Lượng Chéo Ngành Học Thuật)", "Công trình nền tảng Journal of Finance 1993", s5, sc_jt, f"Chỉ số động lượng chuẩn hóa biến động 20P đạt {jt_ir:+.2f}.", "Nhóm cổ phiếu dẫn đầu lợi suất trung hạn tiếp tục đánh bại thị trường trong giai đoạn nắm giữ kế tiếp.")

    tsmom_sig = (ret_60 / max(0.10, vol_ann_60))
    sc_moskowitz = _clamp_sc(50.0 + tsmom_sig * 28.0)
    reg("M063", "63. Tobias Moskowitz (Động Lượng Chuỗi Thời Gian TSMOM)", "Giáo sư ĐH Yale & AQR — Nghiên cứu JFE 2012 trên 58 thị trường", s5, sc_moskowitz, f"Tín hiệu Time-Series Momentum chuẩn hóa biến động = {tsmom_sig:+.2f}.", "Bản thân xu hướng quá khứ của chính tài sản đó chuẩn hóa theo biến động là chỉ báo dự báo cực mạnh.")

    amihud = float(np.mean(np.abs(r20_arr) / np.maximum(1.0, (c[-w20:] * v[-w20:]) / 1e9)))
    sc_amihud = _clamp_sc(88.0 - min(55.0, amihud * 420.0))
    reg("M064", "64. GS. Yakov Amihud (Hệ Số Rủi Ro Kém Thanh Khoản ILLIQ)", "Journal of Financial Markets 2002 — Giáo sư NYU Stern", s5, sc_amihud, f"Hệ số tác động giá Amihud ILLIQ = {amihud:.4f} (càng nhỏ càng dễ khớp lệnh).", "Cổ phiếu có hệ số Amihud thấp cho phép thoát hàng bảo vệ vốn ngay lập tức khi thị trường biến động.")

    signed_v = np.sign(r20_arr[:-1]) * (v[-w20:-1] / vol_ma20)
    ps_gamma = float(np.cov(r20_arr[1:], signed_v)[0, 1]) * 1000.0 if len(signed_v) >= 6 else 0.0
    sc_pastor = _clamp_sc(66.0 + np.clip(ps_gamma * 12.0, -30.0, 24.0) + (8.0 if last_close > e20 else -6.0))
    reg("M065", "65. Lubos Pastor & Robert Stambaugh (Độ Nhạy Thanh Khoản Hệ Thống)", "Journal of Political Economy 2003 — ĐH Chicago & Wharton", s5, sc_pastor, f"Hệ số hấp thụ thanh khoản Pastor-Stambaugh = {ps_gamma:+.3f}.", "Cổ phiếu không bị đảo chiều gãy sâu sau phiên thanh khoản cao chứng tỏ lực cầu tổ chức nâng đỡ thật.")

    s6 = "6. Cha Đẻ Chỉ Báo Kỹ Thuật & Xử Lý Tín Hiệu Số DSP"
    sc_wilder = 86.0 if (adx_val >= 22.0 and plus_di > minus_di and last_close > chandelier_stop) else (68.0 if plus_di > minus_di and last_close > chandelier_stop else 26.0)
    reg("M066", "66. J. Welles Wilder Jr. (Cha Đẻ RSI, ATR & Hệ Thống ADX)", "New Concepts in Technical Trading Systems (1978)", s6, sc_wilder, f"ADX(14) = {adx_val:.1f}, +DI ({plus_di:.1f}) vs -DI ({minus_di:.1f}).", "Chỉ áp dụng chiến lược đánh theo sóng khi ADX xác nhận xu hướng thật và +DI nằm trên -DI.")

    sc_bollinger = 85.0 if (last_close > bb_upper and rel_vol >= 1.25) else (81.0 if (bb_squeeze and last_close > bb_mid) else (34.0 if last_close < bb_mid else 55.0))
    reg("M067", "67. John Bollinger (Nút Thắt Cổ Chai Bollinger Squeeze)", "Bollinger on Bollinger Bands — Chủ tịch Bollinger Capital", s6, sc_bollinger, f"Độ rộng dải băng = {bw_now * 100:.1f}%, trạng thái nén Squeeze: {'CÓ' if bb_squeeze else 'Bình thường'}.", "Giai đoạn biến động nén cực hẹp luôn là bệ phóng cho cơn sóng bứt phá mạnh mẽ kế tiếp.")

    sc_appel = 86.0 if (m_now > ms_now and m_now > 0 and mh_now > mh_prev) else (72.0 if (m_now > ms_now and mh_now > mh_prev) else (22.0 if m_now < ms_now and m_now < 0 else 50.0))
    reg("M068", "68. Gerald Appel (Cha Đẻ Chỉ Báo MACD)", "Technical Analysis: Power Tools for Active Investors", s6, sc_appel, f"MACD = {m_now:.2f}, Signal = {ms_now:.2f}, gia tốc Histogram {'dương tăng' if mh_now > mh_prev else 'chững/giảm'}.", "Tín hiệu mua mạnh nhất của MACD là khi đường MACD cắt lên trên đường tín hiệu phía trên trục 0.")

    sc_elder = 85.0 if imp_color == "GREEN" else (18.0 if imp_color == "RED" else 54.0)
    reg("M069", "69. TS. Alexander Elder (Hệ Thống Ba Màn Hình & Nến Impulse)", "Trading for a Living & Come Into My Trading Room", s6, sc_elder, imp_vi, "Hệ thống Impulse đóng vai trò bộ kiểm duyệt: Tuyệt đối cấm mua khi nến xung lực đang mang màu ĐỎ.")

    hh14 = float(np.max(h[-min(14, n) :]))
    ll14 = float(np.min(l[-min(14, n) :]))
    will_r = -100.0 * (hh14 - last_close) / max(eps, hh14 - ll14)
    bp_arr = c - np.minimum(l, prev_c_arr)
    uo_val = 100.0 * (4.0 * float(np.sum(bp_arr[-7:]) / (np.sum(tr[-7:]) + eps)) + 2.0 * float(np.sum(bp_arr[-14:]) / (np.sum(tr[-14:]) + eps)) + float(np.sum(bp_arr[-min(28, n) :]) / (np.sum(tr[-min(28, n) :]) + eps))) / 7.0
    sc_lw = 87.0 if (will_r >= -25.0 and uo_val >= 56.0 and last_close > e20) else (69.0 if uo_val >= 50.0 and will_r >= -50.0 else (24.0 if uo_val < 42.0 else 50.0))
    reg("M070", "70. Larry Williams (Williams %R & Ultimate Oscillator)", "Vô địch Cúp Giao dịch Thế giới Robbins (+11.376% trong 1 năm)", s6, sc_lw, f"Williams %R = {will_r:.0f}, Ultimate Oscillator = {uo_val:.1f}.", "Khi lực mua ngắn, trung và dài hạn đồng loạt đẩy giá đóng sát đỉnh ngày, phe mua hoàn toàn làm chủ.")

    holy_grail = adx_val >= 24.0 and plus_di > minus_di and last_low <= e20 * 1.02 and last_close >= e20
    sc_raschke = 88.0 if (holy_grail or (last_close > e20 + 2.0 * atr_now and adx_val >= 22.0)) else (71.0 if plus_di > minus_di and last_close >= e20 else (24.0 if last_close < e20 - 1.5 * atr_now else 50.0))
    reg("M071", "71. Linda Bradford Raschke (Mẫu Hình Chén Thánh Holy Grail)", "Street Smarts & The New Market Wizards", s6, sc_raschke, f"Kiểm tra điểm lùi về EMA20 trong sóng ADX mạnh: {'Kích hoạt Holy Grail' if holy_grail else 'Trạng thái thường'}.", "Trong xu hướng mạnh (ADX cao), nhịp lùi nhẹ chạm EMA20 cho điểm vào lệnh có xác suất thắng cao nhất.")

    sc_connors = 88.0 if (last_close > s200 and last_close > e50 and rsi2_val <= 25.0) else (72.0 if (last_close > e50 and 25.0 < rsi2_val <= 78.0) else (28.0 if last_close < s200 or rsi2_val >= 96.0 else 52.0))
    reg("M072", "72. Larry Connors (Chiến Lược Nhịp Chỉnh Ngắn RSI-2)", "Short-Term Trading Strategies That Work — Connors Research", s6, sc_connors, f"RSI(2) cực nhạy = {rsi2_val:.1f} trên nền {'trên' if last_close > s200 else 'dưới'} MA200.", "Mua nhịp nghỉ ngắn hạn của cổ phiếu đang tăng dài hạn an toàn hơn nhiều so với mua đuổi khi RSI quá căng.")

    pos10 = float(np.clip(2.0 * ((last_close - float(np.min(l[-10:]))) / max(eps, float(np.max(h[-10:]) - np.min(l[-10:]))) - 0.5), -0.98, 0.98))
    fisher_v = 0.5 * float(np.log((1.0 + pos10) / (1.0 - pos10)))
    sc_ehlers = _clamp_sc(52.0 + fisher_v * 17.0)
    reg("M073", "73. John F. Ehlers (Xử Lý Tín Hiệu Số Vũ Trụ & Fisher Transform)", "Rocket Science for Traders — Kỹ sư trưởng Xử lý tín hiệu Raytheon", s6, sc_ehlers, f"Chỉ số biến đổi chuẩn hóa Gaussian Fisher = {fisher_v:+.2f}.", "Giá cổ phiếu không có phân phối chuẩn; phép biến đổi Fisher làm lộ rõ các điểm đảo chiều sắc nét.")

    sc_chaikin = 86.0 if cmf_20 >= 0.10 else (68.0 if cmf_20 >= 0.02 else (26.0 if cmf_20 <= -0.05 else 48.0))
    return (dd60, m_sr, pos_days_20, s6, sc_carver, sc_chaikin, sc_connors, sc_kaufman, sc_prado, sc_raschke, sd_sr,)
