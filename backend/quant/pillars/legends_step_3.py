from typing import Any, Literal
import numpy as np
import pandas as pd
from backend.quant.pillars.legends_models_utils import (
    LegendSchoolSummary, SignalLiteral, WorldKnowledgeSynthesis, WorldMasterVote,
    _clamp_sc, _ema_arr, _estimate_hurst_np, _rsi_last, _score_to_sig, _wilder_ema, _wma_tail,
)

def _legends_step_3(atr_now, bb_mid, bb_squeeze, box_tight, box_top, c, chandelier_stop, close_loc, cmf_20, dd60, e10, e20, e50, e50_rising, eps, h, high_120, higher_lows, hurst_h, l, last_close, last_high, last_low, last_open, liq_vnd_ma, low_120, m_sr, n, no_supply_test, o, obv_arr, obv_rising, pos_days_20, prev_c_arr, prev_close_val, r20_arr, r60_arr, reg, rel_vol, ret_20, ret_5, rsi14_val, s6, sc_chaikin, sd_sr, simple_r, upside_swing_target, utad_trap, v, vcp_ratio, vol_ma20, w20, w60, w_stage, wyckoff_spring) -> Any:
    reg("M074", "74. Marc Chaikin (Dòng Tiền Tổ Chức Chaikin CMF-20)", "Cha đẻ chỉ báo Accumulation/Distribution & Chaikin Money Flow", s6, sc_chaikin, f"Chỉ số dòng tiền tích lũy 20 phiên CMF = {cmf_20:+.3f}.", "Cổ phiếu liên tục đóng cửa ở nửa trên cây nến kèm thanh khoản chứng tỏ tổ chức đang gom ròng.")

    obv_hi20 = float(np.max(obv_arr[-w20:-1])) if n >= 6 else float(obv_arr[-1])
    obv_break = float(obv_arr[-1]) >= obv_hi20
    sc_granville = 87.0 if (obv_break and obv_rising) else (69.0 if obv_rising else 27.0)
    reg("M075", "75. Joseph Granville (Khối Lượng Cân Bằng OBV Dẫn Đường)", "Granville's New Key to Stock Market Profits (1963)", s6, sc_granville, f"Đường OBV: {'Vượt đỉnh 20 phiên dẫn trước giá!' if obv_break else ('Đang đi lên' if obv_rising else 'Đang suy yếu')}.", "Khối lượng đi trước giá: Khi OBV âm thầm vượt đỉnh trước khi giá vượt đỉnh, cú nổ lớn sắp xảy ra.")

    tenkan = 0.5 * (float(np.max(h[-min(9, n) :])) + float(np.min(l[-min(9, n) :])))
    kijun = 0.5 * (float(np.max(h[-min(26, n) :])) + float(np.min(l[-min(26, n) :])))
    lag_k = min(26, max(1, n // 4))
    sub_h = h[:-lag_k] if n > lag_k + 10 else h
    sub_l = l[:-lag_k] if n > lag_k + 10 else l
    sp_a = 0.25 * (float(np.max(sub_h[-min(9, len(sub_h)) :])) + float(np.min(sub_l[-min(9, len(sub_l)) :])) + float(np.max(sub_h[-min(26, len(sub_h)) :])) + float(np.min(sub_l[-min(26, len(sub_l)) :])))
    sp_b = 0.5 * (float(np.max(sub_h[-min(52, len(sub_h)) :])) + float(np.min(sub_l[-min(52, len(sub_l)) :])))
    kumo_top = max(sp_a, sp_b)
    kumo_bot = min(sp_a, sp_b)
    sc_hosoda = 87.0 if (last_close > kumo_top and tenkan >= kijun) else (68.0 if last_close >= kumo_bot and tenkan >= kijun else (22.0 if last_close < kumo_bot else 50.0))
    reg("M076", "76. Goichi Hosoda (Mây Cân Bằng Ichimoku Kinko Hyo)", "Viện nghiên cứu Ichimoku Nhật Bản — 30 năm kiểm nghiệm trước khi công bố", s6, sc_hosoda, f"Giá so với Đám mây Kumo [{kumo_bot:,.0f}đ – {kumo_top:,.0f}đ], Tenkan {'>=' if tenkan >= kijun else '<'} Kijun.", "Khi giá thoát lên trên đám mây Kumo và Tenkan dẫn Kijun, cả hỗ trợ quá khứ lẫn tương lai cùng nâng đỡ giá.")

    body_ratio = (last_close - last_open) / max(eps, last_high - last_low)
    three_soldiers = n >= 3 and c[-1] > o[-1] and c[-2] > o[-2] and c[-3] > o[-3] and c[-1] > c[-2] > c[-3]
    sc_homma = 89.0 if three_soldiers else (_clamp_sc(54.0 + body_ratio * 28.0 + (8.0 if last_close > e20 else -6.0)))
    reg("M077", "77. Munehisa Homma (Ngũ Pháp Sakata & Tâm Lý Đồ Thị Nến)", "Thần Giao dịch Gạo Sakata thế kỷ 18 — Cha đẻ Biểu đồ Nến Nhật", s6, sc_homma, f"Tỷ lệ thân nến ròng = {body_ratio:+.2f}{', xuất hiện Ba Chàng Lính Trắng!' if three_soldiers else ''}.", "Mỗi cây nến phơi bày cuộc chiến thực sự giữa lòng tham và nỗi sợ của phe mua – phe bán ngay trong phiên.")

    hma_s = np.array([2.0 * _wma_tail(c[:k], 8) - _wma_tail(c[:k], 16) for k in range(max(4, n - 5), n + 1)])
    hma_now = _wma_tail(hma_s, 4)
    aroon_osc = ((float(np.argmax(h[-min(25, n) :])) + 1.0) - (float(np.argmin(l[-min(25, n) :])) + 1.0)) / min(25.0, float(n)) * 100.0
    sc_hull = _clamp_sc(52.0 + (18.0 if last_close > hma_now else -16.0) + aroon_osc * 0.22)
    reg("M078", "78. Alan Hull & Tushar Chande (Trung Bình Khử Trễ HMA & Aroon)", "Cha đẻ chỉ báo Hull Moving Average, CMO & Aroon Oscillator", s6, sc_hull, f"Giá {'trên' if last_close > hma_now else 'dưới'} HMA ({hma_now:,.0f}đ), Aroon Osc = {aroon_osc:+.0f}.", "Khử độ trễ trung bình động giúp bắt kịp điểm khởi phát sóng mới ngay từ những phiên đầu tiên.")

    s7 = "7. Đọc Bảng Điện, Vi Cấu Trúc VSA & Market Profile"
    sc_wyckoff = 90.0 if wyckoff_spring else (16.0 if utad_trap else (80.0 if (rel_vol >= 1.3 and last_close > last_open and close_loc >= 0.7) else (74.0 if no_supply_test else 50.0)))
    reg("M079", "79. Richard D. Wyckoff (Dấu Chân Cá Mập Composite Man)", "Studies in Tape Reading (1910) — Nền tảng phương pháp Wyckoff hiện đại", s7, sc_wyckoff, f"Tín hiệu Wyckoff: {'Spring rũ bỏ rút chân!' if wyckoff_spring else ('Bẫy phân phối UTAD!' if utad_trap else ('Test cạn cung tốt' if no_supply_test else 'Tái tích lũy cân bằng'))}.", "Quan sát mối quan hệ Nỗ lực (Khối lượng) và Kết quả (Biên độ giá) để đi cùng dòng tiền thông minh.")

    spread_now = last_high - last_low
    spread_ma = float(np.mean(h[-w20:] - l[-w20:])) + eps
    vsa_good = (spread_now >= spread_ma * 1.1 and rel_vol >= 1.2 and close_loc >= 0.68) or (spread_now < spread_ma * 0.85 and rel_vol < 0.8 and last_close >= e20)
    vsa_churn = rel_vol >= 1.45 and close_loc <= 0.40
    sc_tomw = 86.0 if vsa_good else (20.0 if vsa_churn else 53.0)
    reg("M080", "80. Tom Williams (Phân Tích Chênh Lệch Khối Lượng VSA)", "Master the Markets — Nhà giao dịch nghiệp đoàn Syndicate phát minh VSA", s7, sc_tomw, f"Biên độ nến = {spread_now / spread_ma:.2f}x TB, vị trí đóng cửa = {close_loc * 100:.0f}%.", "Thị trường yếu xuất hiện trên nến tăng khối lượng cạn hoặc bị xả ngược; thị trường mạnh xuất hiện khi cạn cung trên các nến chỉnh.")

    fake_move = spread_now > spread_ma * 1.35 and rel_vol < 0.72 and last_close > last_open
    sc_coulling = 28.0 if fake_move else (85.0 if (last_close > last_open and rel_vol >= 1.15 and close_loc >= 0.65) else 56.0)
    reg("M081", "81. Anna Coulling (Kiểm Chứng Bất Thường Giá – Khối Lượng VPA)", "A Complete Guide to Volume Price Analysis", s7, sc_coulling, f"Kiểm định tính chân thực nến-khối lượng: {'Cảnh báo kéo giá rỗng thiếu tiền!' if fake_move else 'Hợp lệ'}.", "Nến tăng dài nhưng khối lượng thấp bất thường là cái bẫy của nhà tạo lập, tuyệt đối không mua đuổi.")

    vp_bins = np.linspace(float(np.min(l[-w60:])), float(np.max(h[-w60:])) + eps, 13)
    vp_hist = np.zeros(12, dtype=float)
    for px_i, vl_i in zip(c[-w60:], v[-w60:]):
        vp_hist[int(np.clip(np.searchsorted(vp_bins, px_i) - 1, 0, 11))] += vl_i
    poc_idx = int(np.argmax(vp_hist))
    poc_px = 0.5 * (vp_bins[poc_idx] + vp_bins[poc_idx + 1])
    sc_steidlmayer = 85.0 if (last_close > poc_px * 1.01 and last_close > e20) else (32.0 if last_close < poc_px * 0.96 else 60.0)
    reg("M082", "82. J. Peter Steidlmayer (Vùng Cân Bằng Thanh Khoản POC)", "Giám đốc Sàn Giao dịch Chicago CBOT — Cha đẻ Market Profile (1985)", s7, sc_steidlmayer, f"Mức giá khớp lệnh dày đặc nhất POC 60P tại {poc_px:,.0f}đ.", "Khi giá bứt lên trên vùng giá trị hợp lý POC và đứng vững, POC trở thành bệ đỡ thanh khoản cực mạnh.")

    va_high = float(np.percentile(c[-w60:], 70))
    sc_dalton = 86.0 if (last_close > va_high and rel_vol >= 1.1) else (66.0 if last_close >= poc_px else 30.0)
    reg("M083", "83. James F. Dalton (Lực Mua Chủ Động — Initiative Buying)", "Mind Over Markets & Markets in Profile", s7, sc_dalton, f"Biên trên vùng giá trị (VAH 70%) = {va_high:,.0f}đ.", "Lực mua chủ động chấp nhận giao dịch phía trên vùng giá trị cũ là động lực tạo ra xu hướng mới.")

    tp_20 = (h[-w20:] + l[-w20:] + c[-w20:]) / 3.0
    vwap_20 = float(np.sum(tp_20 * v[-w20:]) / (np.sum(v[-w20:]) + eps))
    swing_lo_idx = int(np.argmin(l[-w60:]))
    avwap_slice_tp = (h[-w60 + swing_lo_idx :] + l[-w60 + swing_lo_idx :] + c[-w60 + swing_lo_idx :]) / 3.0
    avwap_slice_v = v[-w60 + swing_lo_idx :]
    anchored_vwap = float(np.sum(avwap_slice_tp * avwap_slice_v) / (np.sum(avwap_slice_v) + eps))
    sc_shannon = 88.0 if (last_close > vwap_20 and last_close > anchored_vwap) else (66.0 if last_close > anchored_vwap else 26.0)
    reg("M084", "84. Brian Shannon (Giá Vốn Bình Quân Tổ Chức Anchored VWAP)", "Maximum Trading Gains With Anchored VWAP — CMT", s7, sc_shannon, f"VWAP 20P = {vwap_20:,.0f}đ, Anchored VWAP từ đáy sóng = {anchored_vwap:,.0f}đ.", "Khi thị trường đứng trên Anchored VWAP, phe mua trung bình đang có lãi và sẵn sàng mua đỡ thêm khi giá chỉnh.")

    neill_churn = rel_vol >= 1.6 and abs(last_close - prev_close_val) / max(eps, prev_close_val) < 0.004
    sc_neill = 26.0 if neill_churn else (78.0 if (rel_vol >= 1.15 and last_close > prev_close_val * 1.008) else 56.0)
    reg("M085", "85. Humphrey B. Neill (Đọc Bảng Điện & Tư Duy Ngược Đám Đông)", "Tape Reading and Market Tactics (1931) & The Art of Contrary Thinking", s7, sc_neill, f"Kiểm tra hiện tượng quay tay khối lượng lớn giá đứng im: {'Phát hiện xả ngầm!' if neill_churn else 'Không bị nghẽn cung'}.", "Khối lượng khớp khổng lồ ở vùng cao nhưng giá không thể nhích lên là dấu hiệu phân phối cổ điển nhất.")

    buy_pwr = float(np.sum(np.maximum(0.0, c[-w20:] - prev_c_arr[-w20:]) * v[-w20:]))
    sell_prs = float(np.sum(np.maximum(0.0, prev_c_arr[-w20:] - c[-w20:]) * v[-w20:])) + eps
    lowry_r = buy_pwr / sell_prs
    sc_lowry = _clamp_sc(44.0 + np.clip((lowry_r - 0.85) * 32.0, -28.0, 48.0))
    reg("M086", "86. L.M. Lowry (Sức Mua Mở Rộng vs Áp Lực Bán Thu Hẹp)", "Lowry Research (1938) — Tổ chức phân tích Cung-Cầu lâu đời nhất Phố Wall", s7, sc_lowry, f"Tỷ số Sức mua (Buying Power) / Áp lực bán (Selling Pressure) = {lowry_r:.2f}x.", "Mọi thị trường bò tót lành mạnh đều được dẫn dắt bởi Sức mua dâng lên song song với Áp lực bán rút xuống.")

    equivol_adv = ((last_close - float(c[-min(10, n)])) / max(eps, atr_now)) / max(0.5, float(np.mean(v[-min(10, n) :])) / vol_ma20)
    sc_arms = _clamp_sc(52.0 + equivol_adv * 12.0)
    reg("M087", "87. Richard W. Arms Jr. (Chỉ Số Arms TRIN & Biểu Đồ Equivolume)", "Volume Cycles in the Stock Market — Giải thưởng trọn đời MTA", s7, sc_arms, f"Hiệu suất hộp giá-khối lượng Equivolume 10P = {equivol_adv:+.2f}.", "Hình dạng hộp giá kết hợp khối lượng cho biết cổ phiếu vượt cản dễ dàng hay đang gặp tường bán dày.")

    hlc_all = h + l + c
    vf_s = np.where(np.diff(hlc_all, prepend=hlc_all[0]) >= 0, 1.0, -1.0)
    kvo_r = v * vf_s * (1.0 + (h - l) / np.maximum(eps, c))
    kvo_v = float((_ema_arr(kvo_r, 13)[-1] - _ema_arr(kvo_r, 28)[-1]) / vol_ma20)
    sc_klinger = _clamp_sc(52.0 + kvo_v * 58.0)
    reg("M088", "88. Stephen J. Klinger (Dao Động Lực Khối Lượng KVO)", "Technical Analysis of Stocks & Commodities (1997)", s7, sc_klinger, f"Xung lực dòng tiền Klinger KVO = {kvo_v:+.3f}.", "KVO đo dòng chảy tiền tệ ròng vào/ra cổ phiếu thông qua cả biên độ thực lẫn hướng dịch chuyển giá điển hình.")

    tp_all = hlc_all / 3.0
    rmf = tp_all * v
    tp_d = np.diff(tp_all[-min(15, n) :])
    rmf_sub = rmf[-len(tp_d) :]
    mfi14 = 100.0 - 100.0 / (1.0 + float(np.sum(rmf_sub[tp_d > 0])) / (float(np.sum(rmf_sub[tp_d < 0])) + eps))
    sc_mfi = 84.0 if (50.0 <= mfi14 <= 76.0 and last_close > e20) else (28.0 if mfi14 > 84.0 or mfi14 < 30.0 else 56.0)
    reg("M089", "89. Gene Quong & Avrum Soudack (RSI Trọng Số Khối Lượng MFI-14)", "Cha đẻ chỉ báo Money Flow Index (MFI)", s7, sc_mfi, f"Chỉ số dòng tiền MFI(14) = {mfi14:.1f}.", "MFI nằm trong vùng 50–76 xác nhận tiền vào khỏe mà chưa rơi vào trạng thái hưng phấn quá mua.")

    farrell_stretch = (last_close / max(eps, e50) - 1.0) * 100.0
    sc_farrell = 83.0 if (1.0 <= farrell_stretch <= 14.0 and e50_rising) else (26.0 if farrell_stretch > 24.0 or farrell_stretch < -8.0 else 55.0)
    reg("M090", "90. Bob Farrell (10 Quy Tắc Bất Hủ Về Quá Đà & Trục Trung Bình)", "Chiến lược gia trưởng Merrill Lynch suốt 45 năm", s7, sc_farrell, f"Độ giãn giá so với trục EMA50 = {farrell_stretch:+.1f}%.", "Giá đi quá xa đường trung bình theo một hướng cuối cùng sẽ luôn bị hút ngược về đường trung bình đó.")

    up_wave_v = float(np.sum(v[-min(10, n) :][simple_r[-min(10, n) :] > 0]))
    dn_wave_v = float(np.sum(v[-min(10, n) :][simple_r[-min(10, n) :] < 0])) + eps
    weis_ratio = up_wave_v / dn_wave_v
    sc_weis = _clamp_sc(46.0 + np.clip((weis_ratio - 0.9) * 30.0, -28.0, 46.0))
    reg("M091", "91. TS. David H. Weis (Khối Lượng Sóng Cộng Dồn Weis Wave)", "Trades About to Happen — Chuyên gia Wyckoff & Sóng khối lượng hiện đại", s7, sc_weis, f"Tỷ số sóng khối lượng đẩy lên / sóng rũ xuống 10P = {weis_ratio:.2f}x.", "Đừng chỉ nhìn khối lượng từng phiên rời rạc; hãy cộng dồn khối lượng cả con sóng tăng so với con sóng chỉnh.")

    s8 = "8. Quản Trị Rủi Ro Đuôi, Định Cỡ Vốn & Kỷ Luật Bắn Tỉa"
    q95 = abs(float(np.percentile(r60_arr, 95)))
    q05 = abs(float(np.percentile(r60_arr, 5))) + eps
    tail_conv = q95 / q05
    sc_taleb = _clamp_sc(42.0 + (tail_conv - 0.85) * 36.0 + (6.0 if last_close > e50 else -6.0))
    reg("M092", "92. Nassim Nicholas Taleb (Độ Lồi Bất Đối Xứng & Phòng Thủ Thiên Nga Đen)", "The Black Swan & Antifragile — Quỹ Empirica Capital", s8, sc_taleb, f"Tỷ số độ lồi đuôi phải / đuôi trái (Tail Convexity) = {tail_conv:.2f}x.", "Hãy xây dựng vị thế có độ lồi dương: Rủi ro thua lỗ bị khóa cứng nhưng phần thưởng khi nổ sóng không bị giới hạn.")

    kurt_val = float(np.mean(((r60_arr - m_sr) / sd_sr) ** 4) - 3.0)
    sc_mandelbrot = _clamp_sc(78.0 - max(0.0, kurt_val) * 4.5 + (8.0 if hurst_h >= 0.52 and ret_20 > 0 else -4.0))
    reg("M093", "93. GS. Benoit Mandelbrot (Hình Học Phân Dạng Fractal & Đuôi Béo)", "The (Mis)Behavior of Markets — Cha đẻ Hình học Fractal (ĐH Yale / IBM)", s8, sc_mandelbrot, f"Độ nhọn đuôi béo Excess Kurtosis = {kurt_val:+.2f}, Fractal D = {2.0 - hurst_h:.2f}.", "Thị trường tài chính không tuân theo hình chuông Gauss êm đềm mà có tính phân dạng và biến động nhảy cóc.")

    sqn_proxy = float(np.sqrt(min(30, len(r60_arr))) * (m_sr / sd_sr))
    sc_tharp = _clamp_sc(50.0 + sqn_proxy * 22.0)
    reg("M094", "94. TS. Van K. Tharp (Chỉ Số Chất Lượng Hệ Thống SQN & Bội Số R)", "Trade Your Way to Financial Freedom — Huấn luyện viên các quỹ đầu cơ", s8, sc_tharp, f"Điểm chất lượng kỳ vọng SQN = {sqn_proxy:+.2f}.", "Chúng ta không giao dịch cổ phiếu mà giao dịch Bội số Rủi ro (R-Multiples) và quy mô phân bổ vốn.")

    worst_loss = abs(float(np.min(r60_arr))) + 0.01
    opt_f_safe = float(np.clip((m_sr / (worst_loss ** 2 + eps)) * 0.15, -0.4, 0.8))
    sc_vince = _clamp_sc(52.0 + opt_f_safe * 45.0)
    reg("M095", "95. Ralph Vince (Tăng Trưởng Hình Học Optimal-f Có Khóa Rủi Ro)", "Portfolio Management Formulas & The Leverage Space Model", s8, sc_vince, f"Hệ số tăng trưởng hình học an toàn = {opt_f_safe:+.2f}.", "Vượt quá ngưỡng đòn bẩy tối ưu sẽ làm tài khoản sụt giảm thảm khốc dù chiến lược có tỷ lệ thắng cao.")

    sc_lebeau = 87.0 if (last_close > chandelier_stop and last_close > e20) else (20.0 if last_close <= chandelier_stop else 58.0)
    reg("M096", "96. Chuck LeBeau (Chặn Lãi Đèn Chùm Chandelier ATR Exit)", "Computer Analysis of the Futures Market — Đồng tác giả với Lucas", s8, sc_lebeau, f"Mốc khóa lãi động Chandelier 2.8xATR hiện đặt tại {chandelier_stop:,.0f}đ.", " Treo lệnh thoát vị thế từ đỉnh cao nhất trừ đi bội số ATR giúp gồng trọn con sóng mà không bị rung rụng sớm.")

    g2p = float(np.sum(r60_arr[r60_arr > 0]) / (np.sum(np.abs(r60_arr[r60_arr < 0])) + eps))
    sc_schwager = _clamp_sc(38.0 + (g2p - 0.85) * 38.0)
    reg("M097", "97. Jack D. Schwager (Tỷ Số Lợi Nhuận Trên Đau Đớn Gain-to-Pain)", "Tác giả bộ sách huyền thoại Market Wizards & Đồng sáng lập FundSeeder", s8, sc_schwager, f"Tỷ số Gain-to-Pain 60 phiên đạt {g2p:.2f}x.", "Điểm chung duy nhất của mọi phù thủy thị trường là kỷ luật kiểm soát rủi ro nghiêm ngặt hơn người thường.")

    downside_cushion = (last_close - low_120) / max(eps, high_120 - low_120)
    sc_marks = 84.0 if (0.35 <= downside_cushion <= 0.88 and last_close > e50 and rsi14_val <= 70.0) else (32.0 if rsi14_val > 78.0 or w_stage == 4 else 56.0)
    reg("M098", "98. Howard Marks (Tư Duy Cấp Độ 2 & Kiểm Soát Rủi Ro Bất Đối Xứng)", "The Most Important Thing — Đồng chủ tịch Oaktree Capital (~200 tỷ USD)", s8, sc_marks, f"Vị thế chu kỳ tâm lý (RSI {rsi14_val:.0f}, phân vị 120P {downside_cushion * 100:.0f}%).", "Đầu tư xuất sắc là tạo ra sự bất đối xứng: Kiếm tốt khi thị trường thuận lợi và mất rất ít khi thị trường xấu.")

    sc_klarman = 83.0 if (dd60 <= 0.12 and liq_vnd_ma >= 1e9 and last_close >= e50) else (30.0 if dd60 > 0.22 else 55.0)
    reg("M099", "99. Seth Klarman (Biên An Toàn & Ưu Tiên Bảo Toàn Vốn Gốc)", "Margin of Safety — Nhà sáng lập Baupost Group", s8, sc_klarman, f"Độ sụt giảm lịch sử gần nhất = {dd60 * 100:.1f}%, thanh khoản bảo vệ vốn đảm bảo.", "Lo lắng về rủi ro thua lỗ trước khi nghĩ đến lợi nhuận là cách duy nhất để tồn tại qua mọi chu kỳ.")

    clean_bound = (last_close > box_top and close_loc >= 0.70) or (box_tight and last_close > e20)
    false_brk = last_high > box_top and last_close < box_top * 0.99
    sc_brandt = 88.0 if clean_bound else (18.0 if false_brk else 52.0)
    reg("M100", "100. Peter L. Brandt (Biên Ngang Cổ Điển & Thoát Ngay Bẫy Phá Vỡ Giả)", "Diary of a Professional Commodity Trader — Hơn 45 năm thực chiến", s8, sc_brandt, f"Kiểm định biên mẫu hình ngang: {'Bứt phá/Nén chuẩn' if clean_bound else ('Cảnh báo phá vỡ giả!' if false_brk else 'Đang xây biên')}.", "Một cú bứt phá thật phải dứt khoát đóng cửa ở vùng cao; nếu quay đầu chui ngược vào nền, phải cắt ngay lập tức.")

    vic_123 = last_close > e20 and higher_lows and last_close > float(np.max(h[-min(8, n) : -1])) if n >= 8 else last_close > e20
    sc_vic = 87.0 if vic_123 else (68.0 if higher_lows and last_close >= e20 else (25.0 if last_close < e50 else 50.0))
    reg("M101", "101. Victor Sperandeo — 'Trader Vic' (Quy Tắc Đảo Chiều 1-2-3)", "Methods of a Wall Street Master — 18 năm liên tiếp sinh lời dương", s8, sc_vic, f"Mô hình xác nhận xu hướng 1-2-3 (Vượt đường cản + Tạo đáy cao hơn + Phá đỉnh phụ): {'Hoàn tất!' if vic_123 else 'Đang theo dõi'}.", "Chờ đủ 3 bước xác nhận 1-2-3 giúp loại bỏ gần như toàn bộ các cú bắt đáy sớm bị cụt tay.")

    win_rate_20 = pos_days_20 * 100.0
    sc_blake = _clamp_sc(34.0 + win_rate_20 * 0.88 + (8.0 if g2p >= 1.1 else -6.0))
    reg("M102", "102. Gil Blake (Tính Nhất Quán Tỷ Lệ Thắng Thống Kê)", "The New Market Wizards — Kỷ lục >65 tháng thắng liên tiếp, lãi ~40%/năm", s8, sc_blake, f"Tần suất phiên sinh lời dương thực nghiệm 20P đạt {win_rate_20:.0f}%.", "Chỉ đặt cược vào những quy luật có xác suất thống kê lặp lại ổn định với độ tin cậy vượt mức ngẫu nhiên.")

    var_ratio_5_20 = float(np.var(r20_arr[-5:]) / (np.var(r20_arr) + eps)) if len(r20_arr) >= 8 else 1.0
    sc_bhull = 85.0 if (var_ratio_5_20 <= 0.85 and last_close >= e20) else (66.0 if last_close >= e20 else 34.0)
    reg("M103", "103. Blair Hull (Định Thời Điểm Nén Phương Sai Trước Sóng)", "Hull Trading — Tiên phong định lượng quyền chọn & định thời điểm thị trường", s8, sc_bhull, f"Tỷ số phương sai 5P / 20P = {var_ratio_5_20:.2f}x.", "Phương sai ngắn hạn thu hẹp trên nền giá nâng cao tạo ra điểm vào có chi phí rủi ro rẻ nhất.")

    today_jump = (last_close / max(eps, prev_close_val) - 1.0) * 100.0
    fomo_chase = today_jump >= 6.2 and (last_close - e20) / max(eps, e20) > 0.09
    sc_steen = 24.0 if fomo_chase else (86.0 if (last_close > e20 and -1.5 <= today_jump <= 4.8 and rsi14_val <= 72.0) else 56.0)
    reg("M104", "104. TS. Brett Steenbarger (Kỷ Luật Tâm Lý Chống Đu Đỉnh FOMO)", "The Psychology of Trading — Huấn luyện viên tâm lý các quỹ đầu cơ Phố Wall", s8, sc_steen, f"Biến động phiên hôm nay {today_jump:+.2f}%: {'Cảnh báo hưng phấn FOMO quá đà!' if fomo_chase else 'Tâm lý điểm vào điềm tĩnh, chuẩn kỷ luật'}.", "Lệnh thua đau đớn nhất luôn xuất phát từ nỗi sợ bỏ lỡ (FOMO) mua đuổi khi giá đã tăng nóng xa nền.")

    s9 = "9. Bắt Đáy Đảo Chiều & Lợi Nhuận Bất Đối Xứng"
    rsi2_val = _rsi_last(c, 2)
    rsi5_val = _rsi_last(c, 5)
    candle_span = max(eps, last_high - last_low)
    lower_wick_ratio = (min(last_open, last_close) - last_low) / candle_span
    green_today = last_close >= last_open
    prev10_low = float(np.min(l[-min(11, n) : -1])) if n >= 5 else last_low
    undercut_2b = (last_low <= prev10_low * 1.004) and (last_close > prev10_low) and green_today
    ema20_u_r = (last_low <= e20 * 1.003) and (last_close > e20) and green_today
    mean20_px = float(np.mean(c[-w20:]))
    std20_px = float(np.std(c[-w20:])) + eps
    z_px20 = (last_close - mean20_px) / std20_px
    rsi14_prev5 = _rsi_last(c[:-5], 14) if n >= 22 else rsi14_val
    bull_div_rsi = (last_close <= float(c[-min(6, n)]) * 1.015) and (rsi14_val >= rsi14_prev5 + 2.2) and green_today
    adr20_pct = float(np.mean((h[-w20:] - l[-w20:]) / np.maximum(eps, l[-w20:]))) * 100.0
    stockbee_burst = (today_jump >= 3.5) and (rel_vol >= 1.35) and (close_loc >= 0.68)
    prev15_high = float(np.max(h[-min(16, n) : -1])) if n >= 6 else last_high
    episodic_piv = (today_jump >= 4.0) and (rel_vol >= 1.75) and (last_close >= prev15_high * 0.995)
    asym_rr = max(0.2, (upside_swing_target - last_close) / max(eps, last_close - max(last_close * 0.938, chandelier_stop * 0.99)))

    sc_templeton = 90.0 if (rsi14_val <= 38.0 and green_today and rel_vol >= 1.1) else (76.0 if (z_px20 <= -1.2 and green_today) else 54.0)
    reg("M105", "105. Sir John Templeton (Mua Tại Điểm Bi Quan Tột Độ)", "Templeton Growth Fund — Huyền thoại đầu tư ngược dòng vĩ đại nhất thế kỷ 20", s9, sc_templeton, f"RSI-14={rsi14_val:.1f}, nến đảo chiều xanh={green_today} sau nhịp chiết khấu.", "Thị trường giá lên luôn sinh ra từ sự bi quan tột độ khi đám đông hoảng loạn bán tháo xong xuôi.")

    sc_hmarks = 89.0 if (-2.3 <= z_px20 <= -0.9 and green_today and close_loc >= 0.6) else (72.0 if (-0.9 < z_px20 <= 1.2 and last_close >= e20) else 45.0)
    reg("M106", "106. Howard Marks (Chu Kỳ Con Lắc Tâm Lý Cấp Độ 2)", "The Most Important Thing — Đồng sáng lập Oaktree Capital", s9, sc_hmarks, f"Độ lệch chuẩn con lắc Z-Score 20P = {z_px20:+.2f}σ.", "Khi con lắc tâm lý bị kéo căng quá mức về phía sợ hãi rồi chững lại, lực đàn hồi bật ngược là mạnh nhất.")

    sc_klarman = 91.0 if (lower_wick_ratio >= 0.42 and rel_vol >= 1.15 and close_loc >= 0.58) else (70.0 if lower_wick_ratio >= 0.30 else 50.0)
    reg("M107", "107. Seth Klarman (Biên An Toàn Hấp Thụ Lực Bán Giải Chấp)", "Margin of Safety — Nhà sáng lập Baupost Group", s9, sc_klarman, f"Tỷ lệ râu nến rút chân hấp thụ dưới = {lower_wick_ratio * 100:.0f}% biên độ phiên.", "Mua lại cổ phiếu từ tay người bị ép bán giải chấp với biên an toàn dày giúp hạn chế tối đa cửa thua.")

    sc_burry = 90.0 if bull_div_rsi else (74.0 if (rsi14_val <= 45.0 and cmf_20 > 0) else 52.0)
    reg("M108", "108. Michael Burry (Phân Kỳ Đáy Sâu Kèm Xúc Tác Dòng Tiền)", "Scion Asset Management — Nhà đầu tư huyền thoại phim The Big Short", s9, sc_burry, f"Phân kỳ dương RSI tại vùng đáy: {'Xác nhận!' if bull_div_rsi else 'Chưa xuất hiện'}.", "Tìm kiếm những cổ phiếu bị định giá sai lệch cực đoan nhưng dòng tiền thông minh đã âm thầm gom cạn cung.")

    sc_tepper = 88.0 if (ret_20 < -0.04 and today_jump >= 2.2 and rel_vol >= 1.2) else (73.0 if today_jump >= 1.5 and last_close > e20 else 50.0)
    reg("M109", "109. David Tepper (Xung Lực Phục Hồi Chữ V Sau Rũ Bỏ)", "Appaloosa Management — Tỷ phú đầu cơ đảo chiều vĩ mô hàng đầu Phố Wall", s9, sc_tepper, f"Nhịp bật hôm nay {today_jump:+.2f}% với Vol gấp {rel_vol:.2f}x.", "Khi yếu tố xấu nhất đã phản ánh hết vào giá và nến nổ xung lực đầu tiên xuất hiện, hãy dứt khoát lên tàu.")

    sc_icahn = 85.0 if (last_close <= high_120 * 0.85 and obv_rising and green_today) else (68.0 if obv_rising else 46.0)
    reg("M110", "110. Carl Icahn (Tích Lũy Gom Hàng Chiết Khấu Sâu)", "Icahn Enterprises — Huyền thoại săn tài sản chiết khấu dưới giá trị", s9, sc_icahn, f"Giá chiết khấu {(1.0 - last_close / max(eps, high_120)) * 100:.1f}% từ đỉnh 120P, OBV đi lên={obv_rising}.", "Mua khi không ai muốn giữ nhưng dòng tiền tích lũy ròng OBV đã bắt đầu dốc lên.")

    sc_bmiller = 84.0 if (rsi5_val <= 35.0 and green_today and close_loc >= 0.65) else (70.0 if last_close > e10 else 48.0)
    reg("M111", "111. Bill Miller (Độ Đàn Hồi Quá Bán Ngắn Hạn)", "Legg Mason Value Trust — 15 năm liên tiếp đánh bại chỉ số S&P 500", s9, sc_bmiller, f"RSI-5 ngắn hạn = {rsi5_val:.1f}, vị trí đóng cửa = {close_loc * 100:.0f}%.", "Giá giảm mạnh về vùng hỗ trợ cứng làm tăng xác suất bật tăng mạnh hơn chứ không làm tăng rủi ro nếu có điểm dừng lỗ sát.")

    floor_dist_pct = ((last_close - low_120) / max(eps, low_120)) * 100.0
    sc_watsa = 86.0 if (4.0 <= floor_dist_pct <= 22.0 and last_close >= e20) else (66.0 if floor_dist_pct <= 35.0 else 52.0)
    reg("M112", "112. Prem Watsa (Bảo Hiểm Sàn Giá Dưới — Convexity)", "Fairfax Financial — 'Warren Buffett của Canada'", s9, sc_watsa, f"Khoảng cách từ nền đáy 120P = +{floor_dist_pct:.1f}%.", "Cấu trúc lệnh hoàn hảo là khi nền hỗ trợ nằm ngay sát bên dưới nhưng bầu trời tăng giá phía trên hoàn toàn rộng mở.")

    sc_pabrai = 93.0 if asym_rr >= 2.4 else (78.0 if asym_rr >= 1.8 else 40.0)
    reg("M113", "113. Mohnish Pabrai (Triết Lý Dhandho: Ngửa Thắng Lớn, Sấp Lỗ Nhỏ)", "The Dhandho Investor — Bậc thầy cược bất đối xứng rủi ro thấp", s9, sc_pabrai, f"Tỷ số Bất đối xứng Dhandho (Lãi kỳ vọng / Rủi ro sát) = {asym_rr:.2f}x.", "Ngửa thì tôi thắng thật đậm, sấp thì tôi chỉ mất một khoản tiền lẻ không đáng kể!")

    sc_spier = 84.0 if (vcp_ratio <= 0.85 and green_today and rsi14_val <= 66.0) else 55.0
    reg("M114", "114. Guy Spier (Điểm Cạn Kiệt Áp Lực Bán Kiên Nhẫn)", "The Education of a Value Investor — Aquamarine Fund", s9, sc_spier, f"Độ co hẹp biến động bán VCP = {vcp_ratio:.2f}x.", "Đợi bên bán kiệt sức hoàn toàn trước khi giải ngân giúp tránh bắt dao rơi giữa chừng.")

    sc_greenblatt = 87.0 if (undercut_2b or (ret_5 < -0.02 and today_jump >= 2.0)) else (70.0 if last_close > e20 else 50.0)
    reg("M115", "115. Joel Greenblatt (Đảo Chiều Tình Huống Đặc Biệt)", "You Can Be a Stock Market Genius — Gotham Capital (+40%/năm suốt 20 năm)", s9, sc_greenblatt, f"Tín hiệu rũ bỏ đặc biệt rồi kéo ngược: {'Kích hoạt!' if undercut_2b else 'Bình thường'}.", "Các nhịp bán tháo kỹ thuật vô lý luôn mở ra cơ hội sinh lời siêu tốc khi lực cầu quay trở lại.")

    sc_schloss = 82.0 if (last_low >= low_120 * 1.01 and floor_dist_pct <= 18.0 and green_today) else 56.0
    reg("M116", "116. Walter Schloss (Phòng Thủ Vùng Đáy Lịch Sử Đa Tháng)", "WJS Partners — Môn đệ xuất sắc của Benjamin Graham suốt 47 năm", s9, sc_schloss, f"Giữ vững trên đáy dài hạn 120P ({low_120:,.0f}đ).", "Bảo vệ vùng đáy trước tiên, lợi nhuận phía trên sẽ tự khắc tìm đến.")

    sc_whitman = 83.0 if (cmf_20 >= 0.04 and rsi14_val <= 65.0 and last_close >= e20 * 0.99) else 52.0
    reg("M117", "117. Martin Whitman (Nguyên Tắc An Toàn & Rẻ Có Dòng Tiền Đỡ)", "Third Avenue Value Fund — Huyền thoại đầu tư giá trị phòng thủ", s9, sc_whitman, f"Dòng tiền CMF-20 = {cmf_20:+.3f}, RSI = {rsi14_val:.1f}.", "Rẻ thôi chưa đủ, phải có dòng tiền thực sự nâng đỡ mới đảm bảo an toàn vốn.")

    sc_eveillard = 84.0 if (atr_now / max(eps, last_close) <= 0.038 and last_close >= e20) else 54.0
    reg("M118", "118. Jean-Marie Eveillard (Độ Bền Cấu Trúc Chịu Đựng Rung Lắc)", "First Eagle Funds — Nhà quản lý quỹ phòng thủ huyền thoại", s9, sc_eveillard, f"Biên độ dao động chuẩn ATR/Giá = {(atr_now / max(eps, last_close)) * 100:.2f}%.", "Không để một biến cố đơn lẻ nào lấy đi quá 6% vốn tài khoản của bạn.")

    sc_bolton = 90.0 if ((undercut_2b or bull_div_rsi) and rel_vol >= 1.1) else (73.0 if (last_close > e20 and e20 >= e50 * 0.99) else 49.0)
    reg("M119", "119. Anthony Bolton (Chuyên Gia Săn Cổ Phiếu Đảo Chiều Số 1 Châu Âu)", "Investing Against the Tide — Fidelity Special Situations (+19.5%/năm suốt 28 năm)", s9, sc_bolton, f"Hội tụ đảo chiều dòng tiền & biểu đồ: {'Đạt chuẩn Bolton!' if ((undercut_2b or bull_div_rsi) and rel_vol >= 1.1) else 'Đang tích lũy'}.", "Điểm mua đảo chiều vàng xuất hiện khi đồ thị kỹ thuật ngừng giảm ngay cả khi tin xấu vẫn còn trên mặt báo.")

    sc_vic2b = 95.0 if undercut_2b else (72.0 if ema20_u_r else 50.0)
    reg("M120", "120. Trader Vic — Quy Tắc Bắt Đáy 2B (Phá Đáy Giả Rút Chân)", "Trader Vic II: Principles of Professional Speculation", s9, sc_vic2b, f"Mô hình 2B quét thủng đáy 10P ({prev10_low:,.0f}đ) rồi đóng cửa vượt lại: {'TRÚNG ĐÁY 2B!' if undercut_2b else 'Không'}.", "Quy tắc 2B cho điểm bắt đáy có xác suất nổ cao nhất với điểm cắt lỗ siêu ngắn ngay dưới râu nến vừa quét!")

    w_bottom_ok = n >= 15 and abs(float(np.min(l[-7:])) - float(np.min(l[-15:-7]))) / max(eps, last_close) <= 0.025 and last_close > float(np.max(c[-6:-1]))
    sc_bulkowski = 91.0 if w_bottom_ok else (72.0 if last_close > e20 else 51.0)
    reg("M121", "121. Thomas Bulkowski (Thống Kê Mô Hình Hai Đáy W-Bottom)", "Encyclopedia of Chart Patterns — Bách khoa toàn thư thống kê hàng vạn mẫu hình", s9, sc_bulkowski, f"Mẫu hình Hai đáy W-Bottom xác nhận vượt cổ: {'Xác nhận!' if w_bottom_ok else 'Chưa hình thành'}.", "Đáy thứ hai giữ vững ngang đáy thứ nhất kèm nến xanh bứt lên có tỷ lệ thành công vượt 72%.")

    hammer_bar = lower_wick_ratio >= 0.48 and close_loc >= 0.70 and green_today
    sc_nison = 92.0 if hammer_bar else (75.0 if (green_today and close_loc >= 0.72) else 48.0)
    reg("M122", "122. Steve Nison (Nến Nhật Búa Đảo Chiều Hammer & Nhấn Chìm Tăng)", "Japanese Candlestick Charting Techniques — Cha đẻ phân tích Nến Nhật phương Tây", s9, sc_nison, f"Nến Búa rút chân Hammer (râu dưới {lower_wick_ratio * 100:.0f}%): {'Xuất hiện đẹp!' if hammer_bar else 'Nến thường'}.", "Một cây nến Hammer rút chân dài tại vùng hỗ trợ là dấu chân trực tiếp của dòng tiền lớn nhảy vào đỡ giá.")

    bb_mid = mean20_px
    bb_low = bb_mid - 2.0 * std20_px
    bb_w_turn = (float(np.min(l[-5:])) <= bb_low * 1.015) and (last_close > bb_low * 1.01) and green_today
    sc_bollinger_w = 91.0 if (bb_w_turn or (bb_squeeze and last_close > bb_mid and green_today)) else 56.0
    reg("M123", "123. John Bollinger (Đáy Kép Dải Bollinger & Bùng Nổ Nút Thắt)", "Bollinger on Bollinger Bands — Cha đẻ dải băng Bollinger", s9, sc_bollinger_w, f"Chạm dải dưới Bollinger ({bb_low:,.0f}đ) bật lên hoặc mở nút thắt Squeeze: {'Bật mạnh!' if bb_w_turn or bb_squeeze else 'Trung tính'}.", "Chân thứ hai rút lên bên trong dải Bollinger dưới xác nhận áp lực bán đã cạn kiệt.")

    bull_rsi_zone = 40.0 <= rsi14_val <= 68.0 and last_close >= e50 * 0.985 and green_today
    sc_cbrown = 87.0 if bull_rsi_zone else (35.0 if rsi14_val > 78.0 else 50.0)
    reg("M124", "124. Constance Brown (Vùng Đệm Hỗ Trợ RSI 40–45 Trong Sóng Tăng)", "Technical Analysis for the Trading Professional — Chuyên gia CMT", s9, sc_cbrown, f"RSI-14={rsi14_val:.1f} trong kênh hỗ trợ xu hướng tăng.", "Trong xu hướng tăng, nhịp chỉnh đưa RSI lùi về vùng 40–45 rồi vòng lên chính là điểm bắt đáy an toàn nhất.")

    sc_cardwell = 88.0 if (bull_div_rsi or (rsi14_val > rsi14_prev5 + 4.0 and last_close > e20)) else 53.0
    reg("M125", "125. Andrew Cardwell (Đảo Chiều Dương Positive Reversal RSI)", "Bậc thầy hiện đại về xung lượng RSI & dịch chuyển biên độ", s9, sc_cardwell, f"Độ dốc gia tốc RSI 5 phiên = {rsi14_val - rsi14_prev5:+.1f} điểm.", "Khi giá tạo đáy sau cao hơn trong khi RSI rũ sâu hơn rồi bật lên, con sóng kế tiếp sẽ đi rất xa.")

    efi_raw = (c - prev_c_arr) * v
    efi2 = _ema_arr(efi_raw, 2)
    elder_dip_buy = (last_close >= e20 * 0.99) and (float(efi2[-2]) < 0 if n >= 3 else False) and (float(efi2[-1]) > 0)
    sc_elder_dip = 91.0 if elder_dip_buy else (74.0 if float(efi2[-1]) > 0 and last_close > e20 else 48.0)
    return (adr20_pct, asym_rr, elder_dip_buy, ema20_u_r, episodic_piv, fomo_chase, g2p, green_today, lower_wick_ratio, rsi2_val, rsi5_val, s9, sc_dalton, sc_elder_dip, stockbee_burst, today_jump, undercut_2b, win_rate_20, z_px20,)
