from typing import Any, Literal
import numpy as np
import pandas as pd
from backend.quant.pillars.legends_models_utils import (
    LegendSchoolSummary, SignalLiteral, WorldKnowledgeSynthesis, WorldMasterVote,
    _clamp_sc, _ema_arr, _estimate_hurst_np, _rsi_last, _score_to_sig, _wilder_ema, _wma_tail,
)

def _legends_step_4(adr20_pct, adx_val, asym_rr, bb_squeeze, box_bottom, box_top, c, chandelier_stop, close_loc, clv_arr, cmf_20, e10, e20, e50, elder_dip_buy, ema10, ema20, ema20_u_r, ema50, episodic_piv, eps, fomo_chase, g2p, green_today, h, imp_color, imp_vi, l, last_close, last_low, last_open, lower_wick_ratio, minus_di, n, o, plus_di, pocket_pivot, raw_items, reg, rel_vol, rs_rating, rsi14_val, rsi2_val, rsi5_val, s200, s9, sc_carver, sc_connors, sc_dalton, sc_elder_dip, sc_kaufman, sc_kell, sc_morales, sc_prado, sc_qulla, sc_raschke, stockbee_burst, today_jump, turtle_10_low, turtle_20_high, undercut_2b, upside_swing_target, v, vcp_ratio, vol_ann_20, vol_ann_60, w20, w_name, w_stage, win_rate_20, wyckoff_spring, z_px20) -> Any:
    reg("M126", "126. TS. Alexander Elder (Bắt Nhịp Nhúng Đáy Force Index 2 Phiên)", "Come Into My Trading Room — Hệ thống Ba Màn Hình & Force Index", s9, sc_elder_dip, f"Force Index EMA-2 đảo chiều từ âm sang dương trong kênh tăng: {'Điểm mua vàng!' if elder_dip_buy else 'Đang theo dõi'}.", "Màn hình lớn hướng lên, màn hình nhỏ nhúng âm rồi bật dương là điểm kích hoạt có rủi ro thấp nhất.")

    connors_snap = (rsi2_val <= 18.0 and last_close >= s200 * 0.96 and green_today) or (rsi2_val <= 30.0 and ema20_u_r)
    sc_connors = 93.0 if connors_snap else (74.0 if (25.0 <= rsi2_val <= 75.0 and last_close > e20) else 49.0)
    reg("M127", "127. Larry Connors (Chiến Thuật Bắt Đáy Siêu Ngắn RSI-2 < 15)", "Short Term Trading Strategies That Work — Nghiên cứu định lượng hàng triệu lệnh", s9, sc_connors, f"Chỉ báo nhạy cực đại RSI(2) = {rsi2_val:.1f}.", "Cổ phiếu khỏe bị bán quá đà khiến RSI(2) rớt sâu rồi nến xanh bật lại cho xác suất thắng ngắn hạn vượt trội.")

    crsi_approx = 0.5 * rsi2_val + 0.5 * rsi5_val
    sc_alvarez = 89.0 if (crsi_approx <= 28.0 and green_today) else (72.0 if 35.0 <= crsi_approx <= 72.0 and last_close > e20 else 48.0)
    reg("M128", "128. Cesar Alvarez (Chỉ Số ConnorsRSI Đảo Chiều Cực Đoan)", "High Probability ETF & Equity Trading — Giám đốc nghiên cứu định lượng", s9, sc_alvarez, f"Chỉ số tổng hợp ConnorsRSI = {crsi_approx:.1f}.", "Kết hợp tốc độ RSI cực ngắn và chuỗi phiên giảm liên tiếp để định vị chính xác đáy hoảng loạn.")

    prev20_low_ex = float(np.min(l[-min(21, n) : -1])) if n >= 6 else last_low
    turtle_soup_buy = (last_low <= prev20_low_ex * 1.003) and (last_close > prev20_low_ex) and green_today
    holy_grail_buy = (adx_val >= 25.0) and (plus_di > minus_di) and ema20_u_r
    sc_raschke = 95.0 if (turtle_soup_buy or holy_grail_buy) else (72.0 if last_close > e20 else 50.0)
    reg("M129", "129. Linda Bradford Raschke (Súp Rùa Turtle Soup & Chén Thánh ADX)", "Street Smarts — Phù thủy giao dịch ngắn hạn Market Wizards", s9, sc_raschke, f"Bẫy phá đáy Súp Rùa={turtle_soup_buy} | Chén Thánh chạm EMA20 bật={holy_grail_buy}.", "Đánh ngược cú phá vỡ giả (Turtle Soup) hoặc đón nhịp hồi về EMA20 khi ADX > 25 mang lại biên lợi nhuận tức thì.")

    high2_pb = n >= 5 and (last_close > last_open) and (last_close > float(h[-2])) and (last_low >= e50 * 0.98)
    sc_brooks = 88.0 if high2_pb else (68.0 if green_today and last_close >= e20 else 47.0)
    reg("M130", "130. TS. Al Brooks (Đọc Hành Động Giá Từng Thanh Nến — High-2 Pullback)", "Reading Price Charts Bar by Bar — Bậc thầy Price Action thuần túy", s9, sc_brooks, f"Tín hiệu nến xác nhận vượt đỉnh nến trước sau nhịp chỉnh (High-2): {'Xác nhận!' if high2_pb else 'Chờ'}.", "Luôn đặt lệnh mua khi thanh nến tín hiệu đóng cửa gần đỉnh thanh nến để thị trường tự chứng minh phe mua đã thắng.")

    piv_mid = (float(h[-2]) + float(l[-2]) + float(c[-2])) / 3.0 if n >= 2 else last_close
    sc_mfisher = 86.0 if (last_close > piv_mid and rel_vol >= 1.15 and green_today) else 52.0
    reg("M131", "131. Mark Fisher (Hệ Thống Phá Vỡ Vùng Trục Xoay ACD)", "The Logical Trader — Nhà sáng lập MBF Clearing trên sàn NYMEX", s9, sc_mfisher, f"Giá {last_close:,.0f}đ so với Trục xoay Pivot {piv_mid:,.0f}đ.", "Dùng vùng trục xoay mở cửa làm ranh giới sinh tử: giữ trên trục thì tấn công mạnh, thủng trục thì rút quân ngay.")

    lizard_bar = (lower_wick_ratio >= 0.50) and (close_loc >= 0.72) and (last_low <= float(np.min(l[-min(10, n) :])))
    sc_cooper = 92.0 if (lizard_bar or (today_jump >= 3.0 and last_close > e50 and float(c[-2]) <= e50 * 1.01)) else (70.0 if last_close > e20 else 50.0)
    reg("M132", "132. Jeff Cooper (Mô Hình Nến Đảo Chiều Lizard & Expansion Pivot)", "Hit & Run Trading — Bậc thầy đánh nhanh thắng nhanh trong ngày", s9, sc_cooper, f"Mô hình Lizard rút chân đáy 10P hoặc Expansion Pivot vượt MA50: {'Kích hoạt!' if lizard_bar else 'Theo dõi'}.", "Đánh du kích Hit & Run: nhảy vào đúng khoảnh khắc nến bùng nổ thoát nền hoặc rút chân cực đại với cắt lỗ siêu chặt.")

    sc_kell = 94.0 if (ema20_u_r and rel_vol >= 1.1) else (80.0 if (last_close > e10 > e20 and vcp_ratio <= 0.90) else 51.0)
    reg("M133", "133. Oliver Kell (Mô Hình Wedge Pop & Rũ Thủng EMA20 Kéo Ngược)", "Vô địch US Investing Championship 2020 (+941.1%/năm)", s9, sc_kell, f"Rũ thủng EMA20 rồi đóng cửa kéo vượt lại (Undercut & Rally): {'ĐIỂM VÀO VÀNG!' if ema20_u_r else 'Đang vận động'}.", "Cú rũ thủng đường EMA10/20 rũ sạch tay chơi yếu bóng vía rồi kéo xanh trở lại chính là chân con sóng thần.")

    qulla_ok = episodic_piv or (adr20_pct >= 2.6 and last_close > e10 > e20 and vcp_ratio <= 0.85)
    sc_qulla = 95.0 if qulla_ok else (73.0 if adr20_pct >= 2.2 and last_close > e20 else 48.0)
    reg("M134", "134. Kristjan Qullamägi (Săn Siêu Cổ ADR Cao & Episodic Pivot)", "Biến $5,000 thành >$80,000,000 nhờ giao dịch bứt phá xung lực", s9, sc_qulla, f"Biên độ nhiên liệu ADR-20 = {adr20_pct:.2f}%/ngày | Episodic Pivot = {episodic_piv}.", "Muốn tài khoản nhỏ nhân nhanh, phải chọn cổ phiếu có biên độ chạy ADR cao bứt phá khỏi nền phẳng với cắt lỗ ngay đáy phiên.")

    sc_stockbee = 94.0 if stockbee_burst else (72.0 if (today_jump >= 1.8 and rel_vol >= 1.15) else 50.0)
    reg("M135", "135. Pradeep Bonde — StockBee (Cú Nổ Xung Lực 4% Khởi Phát Sóng)", "StockBee Momentum Burst — Người thầy đào tạo các nhà vô địch USIC", s9, sc_stockbee, f"Cú nổ giá {today_jump:+.2f}% kèm Vol {rel_vol:.2f}x: {'NỔ XUNG LỰC!' if stockbee_burst else 'Bình thường'}.", "Mọi siêu sóng 30%–50% đều bắt đầu bằng một thanh nến nổ giá >= 3.5%–4% kèm khối lượng đột biến từ nền yên ắng.")

    u_and_r_combo = undercut_2b or ema20_u_r or pocket_pivot
    sc_morales = 93.0 if u_and_r_combo else (70.0 if last_close >= e20 else 49.0)
    reg("M136", "136. Gil Morales & Chris Kacher (Kỹ Thuật Undercut & Rally Bắt Đáy Sớm)", "In The Trading Cockpit with the O'Neil Disciples", s9, sc_morales, f"Tổ hợp Undercut & Rally / Pocket Pivot mua sớm trong nền: {'Xác nhận!' if u_and_r_combo else 'Chờ tín hiệu'}.", "Thay vì chờ vượt đỉnh dễ dính bẫy giá cao, Undercut & Rally giúp gom hàng ngay chân sóng với rủi ro chưa đầy 5%.")

    s10 = "10. Bắn Tỉa Phái Sinh & Đỉnh Cao Tỷ Lệ Thắng (>70%)"
    rng7 = h[-min(7, n) :] - l[-min(7, n) :]
    nr7_hit = len(rng7) >= 5 and (float(rng7[-1]) <= float(np.min(rng7)) * 1.05 or (n >= 3 and float(rng7[-2]) <= float(np.min(rng7[:-1])) * 1.05 and today_jump > 0.8))
    sma3_arr = pd.Series(c).rolling(3, min_periods=1).mean().to_numpy(dtype=float)
    sma10_arr = pd.Series(c).rolling(10, min_periods=2).mean().to_numpy(dtype=float)
    lbr_3_10 = float(sma3_arr[-1] - sma10_arr[-1])
    lbr_sig = float(pd.Series(sma3_arr - sma10_arr).rolling(16, min_periods=3).mean().iloc[-1])
    ema10_slope = (e10 - float(ema10[-min(4, n)])) / max(eps, e10) * 100.0
    cvd10 = float(np.sum(clv_arr[-min(10, n) :] * v[-min(10, n) :])) / (float(np.sum(v[-min(10, n) :])) + eps)

    sc_crabel = 94.0 if (nr7_hit and green_today and last_close >= e10) else (73.0 if vcp_ratio <= 0.88 and last_close >= e20 else 50.0)
    reg("M137", "137. Toby Crabel (Nén Biên Độ Hẹp NR7 & Phá Vỡ Vùng Mở Cửa ORB)", "Day Trading with Short Term Price Patterns — Kinh thánh giao dịch Phái sinh nội nhật", s10, sc_crabel, f"Tín hiệu nén lò xo NR7 bùng nổ: {'Kích hoạt!' if nr7_hit else 'Bình thường'}.", "Sau thanh nến có biên độ hẹp nhất 7 phiên (NR7), cú bứt phá theo hướng xu hướng chính có tỷ lệ thắng vượt 74%.")

    sc_pitbull = 92.0 if (last_close > e10 and ema10_slope > 0 and green_today and rsi14_val <= 72.0) else 47.0
    reg("M138", "138. Marty Schwartz — 'Pit Bull' (Đường Trung Bình Thần Tốc EMA-10)", "Pit Bull: Lessons from Wall Street's Champion Day Trader (>80% tháng thắng)", s10, sc_pitbull, f"Giá {'trên' if last_close > e10 else 'dưới'} EMA-10 ({e10:,.0f}đ), độ dốc {ema10_slope:+.2f}%.", "Đường EMA-10 là đèn giao thông đỏ-xanh tối thượng: chỉ đánh chiều mua khi giá nằm trên EMA-10 đang hướng lên!")

    sc_unger = 93.0 if (adx_val >= 22.0 and plus_di > minus_di and last_close > e20 and not fomo_chase) else (70.0 if last_close > e20 else 48.0)
    reg("M139", "139. Andrea Unger (Bộ Lọc Chế Độ Thị Trường 4 Lần Vô Địch Thế Giới)", "The Unger Method — Người duy nhất 4 lần vô địch World Cup Trading Futures", s10, sc_unger, f"ADX={adx_val:.1f}, +DI={plus_di:.1f} vs -DI={minus_di:.1f}.", "Bí quyết thắng giải đấu là gắn bộ lọc chế độ thị trường để đứng ngoài khi nhiễu và dồn lực khi sóng rõ ràng.")

    sc_davey = 90.0 if (win_rate_20 >= 55.0 and g2p >= 1.25 and last_close > e20) else (68.0 if g2p >= 1.05 else 46.0)
    reg("M140", "140. Kevin Davey (Kiểm Định Walk-Forward Tỷ Lệ Thắng Thực Chiến)", "Building Winning Algorithmic Trading Systems — Vô địch World Cup Futures (+148%)", s10, sc_davey, f"Tần suất thắng gần đây {win_rate_20:.0f}%, Gain-to-Pain = {g2p:.2f}x.", "Mọi tín hiệu chỉ được cấp vốn khi vượt qua bài kiểm tra Walk-Forward ngoài mẫu trên chính mã đó.")

    sc_volman = 89.0 if (vcp_ratio <= 0.90 and close_loc >= 0.68 and green_today and last_close > e20) else 51.0
    reg("M141", "141. Bob Volman (Nén Áp Lực Sát Cản & Cú Đẩy Giá Xác Suất Cao)", "Understanding Price Action — Bậc thầy bắn tỉa nến ngắn hạn", s10, sc_volman, f"Độ nén trước điểm nổ = {vcp_ratio:.2f}x, đóng cửa ở {close_loc * 100:.0f}% đỉnh nến.", "Đừng mua cú bứt phá từ đáy hộp; hãy mua khi giá đã ép sát trần hộp nhiều nhịp khiến phe bán đầu hàng.")

    sc_rotter = 91.0 if (cvd10 >= 0.12 and rel_vol >= 1.1) else (70.0 if cvd10 > 0 else 44.0)
    reg("M142", "142. Paul Rotter — 'The Flipper' (Đọc Áp Lực Sổ Lệnh Tức Thời)", "Huyền thoại bắn tỉa hợp đồng tương lai Eurex (~$65M/năm)", s10, sc_rotter, f"Áp lực dòng lệnh ròng CVD-10 = {cvd10:+.3f}.", "Đi theo bên đang chủ động quét khớp sổ lệnh và cắt bỏ vị thế trong tích tắc nếu dòng lệnh đảo ngược.")

    va_mid = float(np.median(c[-w20:]))
    sc_dalton = 88.0 if (last_close > va_mid and float(c[-2]) <= va_mid * 1.01 and green_today) else (73.0 if last_close > va_mid else 48.0)
    reg("M143", "143. Jim Dalton (Quy Tắc 80% Vùng Giá Trị Market Profile)", "Mind Over Markets — Chuyên gia số 1 thế giới về Market Profile CBOT", s10, sc_dalton, f"Giá {last_close:,.0f}đ so với Trọng tâm Vùng giá trị {va_mid:,.0f}đ.", "Khi giá quay lại bên trong vùng giá trị kèm khối lượng hấp thụ, xác suất đi xuyên sang bờ bên kia lên tới 80%.")

    sc_prado = 94.0 if (last_close > e20 and cmf_20 > 0.03 and asym_rr >= 1.9 and rsi14_val <= 71.0) else (72.0 if last_close > e20 and cmf_20 >= 0 else 45.0)
    reg("M144", "144. TS. Marcos López de Prado (Siêu Nhãn Meta-Labeling & Rào Chắn Ba Cạnh)", "Advances in Financial Machine Learning — Guggenheim / Abu Dhabi IA", s10, sc_prado, f"Lọc Meta-Labeling (Dòng tiền + R:R {asym_rr:.2f}x + Không quá mua): {'ĐẠT CHUẨN!' if sc_prado >= 90 else 'Trung bình'}.", "Tách riêng mô hình chọn hướng và mô hình Meta-Labeling lọc xác suất thắng giúp loại bỏ tới 70% lệnh thua giả!")

    sc_hougaard = 92.0 if (today_jump >= 1.2 and close_loc >= 0.72 and last_close >= e10 > e20) else (68.0 if last_close >= e20 else 47.0)
    reg("M145", "145. Tom Hougaard (Người Thua Giỏi Nhất Sẽ Thắng — Khóa Hòa Vốn Nhanh)", "Best Loser Wins — Vô địch giao dịch chỉ số châu Âu", s10, sc_hougaard, f"Sức mạnh đóng cửa phiên {close_loc * 100:.0f}%, xu hướng ngắn hạn đồng thuận.", "Cắt lệnh sai không chần chừ và kéo điểm dừng lên hòa vốn ngay khi vị thế chạy đúng hướng để bảo vệ tỷ lệ thắng.")

    sc_mdouglas = 87.0 if (not fomo_chase and last_close >= e20 and 44.0 <= rsi14_val <= 70.0) else 49.0
    reg("M146", "146. Mark Douglas (Tư Duy Xác Suất Lợi Thế 20 Lệnh Liên Tiếp)", "Trading in the Zone — Tác phẩm kinh điển số 1 về tâm lý xác suất", s10, sc_mdouglas, f"Điểm vào nằm trong vùng lợi thế xác suất chuẩn (RSI {rsi14_val:.1f}).", "Bạn không cần đoán chắc từng lệnh đơn lẻ; chỉ cần lặp lại đúng một lợi thế có xác suất thắng >68% qua 20 lệnh.")

    sc_valentini = 93.0 if (cvd10 >= 0.15 and green_today and close_loc >= 0.65) else (71.0 if cvd10 > 0.02 else 46.0)
    reg("M147", "147. Fabio Valentini (Bắn Tỉa Cụm Khối Lượng Chủ Động Orderflow)", "Top 3 World Cup Trading Championship — Chuyên gia Scalping Hợp đồng tương lai", s10, sc_valentini, f"Xung lượng mua chủ động ròng = {cvd10:+.3f}.", "Chỉ bóp cò khi thấy dòng lệnh lớn của tổ chức đã vào cuộc và đặt điểm dừng ngay dưới cụm thanh khoản đó.")

    sc_bella = 91.0 if (rel_vol >= 1.4 and today_jump >= 1.5 and last_close > e20) else (70.0 if rel_vol >= 1.05 and last_close > e20 else 48.0)
    reg("M148", "148. Mike Bellafiore — SMB Capital (Cổ Phiếu Đang Có Sóng — Stocks In Play)", "One Good Trade & The PlayBook — Đồng sáng lập quỹ Prop Trading SMB Phố Wall", s10, sc_bella, f"Khối lượng tương đối RVOL = {rel_vol:.2f}x trung bình 20 phiên.", "Chỉ giao dịch những mã đang có dòng tiền lớn vây quanh (RVOL cao) vì đó là nơi tỷ lệ khớp nhanh và tỷ lệ thắng cao nhất.")

    lw_smash = green_today and last_close > float(h[-2]) and float(c[-2]) < float(o[-2]) if n >= 3 else False
    sc_lw_cup = 95.0 if lw_smash else (75.0 if green_today and last_close > e10 else 50.0)
    reg("M149", "149. Larry Williams — Kỷ Lục Phái Sinh +11,376% (Ngày Đảo Chiều Smash Day)", "How I Made One Million Dollars Last Year Trading Commodities", s10, sc_lw_cup, f"Mô hình Smash Day đóng cửa vượt đỉnh nến đỏ hôm trước: {'NỔ SMASH DAY!' if lw_smash else 'Chưa'}.", "Cú đóng cửa vượt toàn bộ đỉnh của phiên giảm trước đó bẫy toàn bộ phe bán khống phải mua trả lại giá cao.")

    sc_chughes = 90.0 if (ema10[-1] > ema20[-1] > ema50[-1] and rsi14_val >= 52.0 and rsi14_val <= 73.0) else 50.0
    reg("M150", "150. Chuck Hughes (10 Lần Vô Địch Giải Đấu Giao Dịch Quốc Tế)", "Kỷ lục gia 10 lần đăng quang giải đấu giao dịch tiền thật", s10, sc_chughes, f"Tam tuyến EMA 10 > EMA 20 > EMA 50 xếp hàng song song.", "Sự đồng thuận thẳng hàng của 3 đường EMA đảm bảo dòng tiền ngắn, trung và dài hạn cùng đẩy về một phía.")

    vol_target_wt = float(np.clip(0.25 / vol_ann_20, 0.3, 1.5))
    sc_carver = 88.0 if (0.65 <= vol_target_wt <= 1.35 and last_close > e20) else 54.0
    reg("M151", "151. Robert Carver (Điều Tiết Quy Mô Theo Mục Tiêu Biến Động)", "Systematic Trading — Cựu Giám đốc danh mục định lượng quỹ AHL Man Group", s10, sc_carver, f"Hệ số cân bằng biến động tối ưu = {vol_target_wt:.2f}x.", "Giữ mức rủi ro trên mỗi lệnh đồng đều giúp một lệnh xui xẻo không bao giờ xóa sạch thành quả của 4 lệnh thắng.")

    hurst_est = _estimate_hurst_np(c)
    sc_echan = 89.0 if ((hurst_est >= 0.53 and last_close > e20) or (hurst_est < 0.46 and z_px20 <= -1.0 and green_today)) else 56.0
    reg("M152", "152. TS. Ernest Chan (Chuyển Chế Độ Hồi Quy Trung Bình & Theo Xu Hướng)", "Quantitative Trading & Algorithmic Trading — Tiến sĩ Vật lý Cornell", s10, sc_echan, f"Số mũ chế độ Hurst = {hurst_est:.3f}, Z-Score = {z_px20:+.2f}.", "Đo lường số mũ Hurst trước khi vào lệnh để biết lúc nào nên bắt đáy hồi quy và lúc nào nên đánh bứt phá.")

    er10 = abs(last_close - float(c[-min(11, n)])) / (float(np.sum(np.abs(np.diff(c[-min(11, n) :])))) + eps)
    sc_kaufman = 90.0 if (er10 >= 0.38 and last_close > e20) else (66.0 if er10 >= 0.22 and last_close >= e20 else 45.0)
    reg("M153", "153. Perry Kaufman (Tỷ Số Hiệu Suất Nhiễu KAMA Efficiency Ratio)", "Trading Systems and Methods — Kinh thánh hệ thống giao dịch kỹ thuật", s10, sc_kaufman, f"Tỷ số hiệu suất đường đi / độ nhiễu ER-10 = {er10:.2f}.", "ER cao chứng tỏ cổ phiếu đi thẳng một mạch ít giật cục, giúp lệnh chốt lời chạm đích rất nhanh.")

    sc_sinclair = 88.0 if (vcp_ratio <= 0.86 and green_today and close_loc >= 0.60) else 54.0
    reg("M154", "154. Euan Sinclair (Khai Thác Cụm Nén Biến Động Thực Tế)", "Volatility Trading — Chuyên gia định lượng biến động hàng đầu", s10, sc_sinclair, f"Tỷ số co hẹp biên độ thực tế 5P/20P = {vcp_ratio:.2f}x.", "Biến động luôn có tính chu kỳ: mua khi biến động nén cực tiểu sẽ hưởng trọn cú bung biên độ kế tiếp.")

    sc_natenberg = 86.0 if (vol_ann_20 <= vol_ann_60 * 1.05 and last_close >= e20) else 52.0
    reg("M155", "155. Sheldon Natenberg (Định Giá Xác Suất Biên Độ Kỳ Vọng)", "Option Volatility and Pricing — Giáo trình chuẩn của mọi quỹ tạo lập thị trường", s10, sc_natenberg, f"Biến động 20P ({vol_ann_20 * 100:.1f}%) so với 60P ({vol_ann_60 * 100:.1f}%).", "Đặt mục tiêu chốt lời nằm gọn trong biên độ xác suất 1 độ lệch chuẩn giúp lệnh khớp chốt lời dễ dàng.")

    sc_lance = 93.0 if (rs_rating >= 75 and rel_vol >= 1.25 and close_loc >= 0.68) else (72.0 if rs_rating >= 60 and last_close > e20 else 48.0)
    reg("M156", "156. Lance Breitstein (Thẻ Điểm Hạng A+ Trillion Dollar Traders)", "Nhà giao dịch số 1 lịch sử quỹ Trillium Phố Wall (lãi >$30M/năm)", s10, sc_lance, f"Sức mạnh RS={rs_rating}, RVOL={rel_vol:.2f}x, Đóng cửa={close_loc * 100:.0f}%.", "Chỉ dồn vốn lớn vào các kèo hạng A+ hội tụ đủ cả xúc tác, dòng tiền, sức mạnh tương đối và hành động giá.")

    sc_rcameron = 91.0 if (today_jump >= 2.0 and rel_vol >= 1.5 and last_close > e10 > e20 and rsi14_val <= 75.0) else (68.0 if last_close > e10 else 48.0)
    reg("M157", "157. Ross Cameron (Bắn Tỉa Cờ Tăng Xung Lượng Vốn Nhỏ — Micro Pullback)", "Warrior Trading — Biến $583 thành >$10,000,000 có kiểm toán độc lập", s10, sc_rcameron, f"Xung lượng giá {today_jump:+.2f}%, RVOL {rel_vol:.2f}x trên EMA10.", "Với tài khoản nhỏ, tập trung vào cổ phiếu thị giá vừa phải đang tăng kèm khối lượng gấp rưỡi bình thường.")

    sc_lbr310 = 92.0 if (lbr_3_10 > lbr_sig and lbr_3_10 > 0 and green_today) else (70.0 if lbr_3_10 > lbr_sig else 46.0)
    reg("M158", "158. Dao Động Nhanh LBR 3-10 (Bộ Đếm Nhịp Tốc Độ Cao Phái Sinh)", "Linda Raschke Fast 3/10 Oscillator — Chuẩn mực lướt sóng hợp đồng tương lai", s10, sc_lbr310, f"Dao động LBR 3-10 = {lbr_3_10:+.1f} (Đường tín hiệu = {lbr_sig:+.1f}).", "Giao cắt dương của bộ dao động nhanh 3-10 bắt trúng nhịp phóng giá đầu tiên trước các chỉ báo chậm 2–3 thanh nến.")

    poc_near = float(np.median(c[-min(30, n) :]))
    sc_steidl = 87.0 if last_close >= poc_near and green_today else 50.0
    reg("M159", "159. J. Peter Steidlmayer (Cha Đẻ Cấu Trúc Đấu Giá Market Profile)", "Markets & Market Logic — Cựu Giám đốc Sàn Giao dịch Hàng hóa Chicago CBOT", s10, sc_steidl, f"Giá hiện tại {last_close:,.0f}đ phía trên vùng cân bằng đấu giá {poc_near:,.0f}đ.", "Thị trường là một cuộc đấu giá hai chiều: khi giá thoát lên khỏi vùng cân bằng cũ, nó sẽ đi tìm vùng cân bằng cao hơn.")

    sc_seykota_pyr = 91.0 if (last_close > e10 > e20 > e50 and win_rate_20 >= 50.0 and close_loc >= 0.65) else (70.0 if last_close > e20 else 47.0)
    reg("M160", "160. Ed Seykota & Quy Tắc Khóa Thắng Bậc Thang (Win-Rate Ratchet)", "Market Wizards — Tỷ suất sinh lời +250,000% trong 16 năm", s10, sc_seykota_pyr, f"Chuỗi xu hướng đa tầng đồng thuận, khóa thắng ngay khi vị thế xanh.", "Giữ thua lỗ cực nhỏ, khóa chặt phần thắng ban đầu để duy trì tinh thần bất bại và để phần còn lại chạy hết con sóng!")

    total_m = len(raw_items)
    base_wt = round(1.0 / total_m, 8)
    votes: list[WorldMasterVote] = []
    for idx_m, (fid, name, origin, school, sc_v, find_txt, lesson_txt) in enumerate(raw_items):
        wt = base_wt if idx_m < total_m - 1 else round(max(0.0, 1.0 - base_wt * (total_m - 1)), 8)
        votes.append(
            WorldMasterVote(
                framework_id=fid,
                master_name=name,
                origin_book_or_school=origin,
                school_vi=school,
                signal=_score_to_sig(sc_v),
                score=sc_v,
                weight=wt,
                finding_vi=find_txt,
                core_lesson_vi=lesson_txt,
            )
        )

    school_groups: dict[str, list[WorldMasterVote]] = {}
    for mv in votes:
        school_groups.setdefault(mv.school_vi, []).append(mv)

    school_summaries: list[LegendSchoolSummary] = []
    for s_idx, (s_name, m_list) in enumerate(school_groups.items(), start=1):
        school_summaries.append(
            LegendSchoolSummary(
                school_code=f"SCH_{s_idx:02d}",
                school_name_vi=s_name,
                master_count=len(m_list),
                avg_score=round(float(np.mean([m.score for m in m_list])), 1),
                bullish_count=sum(1 for m in m_list if m.signal in ("MUA_MANH", "UNG_HO_MUA")),
                bearish_count=sum(1 for m in m_list if m.signal == "CANH_BAO_BAN"),
            )
        )

    composite = sum(v.score * v.weight for v in votes)
    bull_cnt = sum(1 for v in votes if v.signal in ("MUA_MANH", "UNG_HO_MUA"))
    bear_cnt = sum(1 for v in votes if v.signal == "CANH_BAO_BAN")

    return WorldKnowledgeSynthesis(
        composite_world_score=round(float(np.clip(composite, 5.0, 98.0)), 1),
        bullish_masters_count=bull_cnt,
        bearish_masters_count=bear_cnt,
        total_masters=len(votes),
        weinstein_stage=w_stage,
        weinstein_stage_name_vi=w_name,
        elder_impulse_color=imp_color,
        elder_impulse_vi=imp_vi,
        adx_14=round(adx_val, 1),
        cmf_20=round(cmf_20, 3),
        vcp_contraction_ratio=round(vcp_ratio, 2),
        pocket_pivot_detected=pocket_pivot,
        wyckoff_spring_detected=wyckoff_spring,
        bollinger_squeeze_detected=bb_squeeze,
        darvas_box_top_vnd=round(box_top, 0),
        darvas_box_bottom_vnd=round(box_bottom, 0),
        chandelier_trailing_stop_vnd=round(chandelier_stop, 0),
        turtle_20d_high_vnd=round(turtle_20_high, 0),
        turtle_10d_low_exit_vnd=round(turtle_10_low, 0),
        asymmetric_upside_target_vnd=round(upside_swing_target, 0),
        school_summaries=school_summaries,
        master_votes=votes,
    )
