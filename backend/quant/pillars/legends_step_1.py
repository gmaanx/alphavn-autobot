from typing import Any, Literal
import numpy as np
import pandas as pd
from backend.quant.pillars.legends_models_utils import (
    LegendSchoolSummary, SignalLiteral, WorldKnowledgeSynthesis, WorldMasterVote,
    _clamp_sc, _ema_arr, _estimate_hurst_np, _rsi_last, _score_to_sig, _wilder_ema, _wma_tail,
)

def _legends_step_1(df, rs_rating) -> Any:
    work = df.sort_values("ts").reset_index(drop=True)
    c = work["close"].to_numpy(dtype=float)
    o = work["open"].to_numpy(dtype=float)
    h = work["high"].to_numpy(dtype=float)
    l = work["low"].to_numpy(dtype=float)
    v = np.maximum(1.0, work["volume"].to_numpy(dtype=float))
    n = len(c)
    eps = 1e-8

    last_close = float(c[-1])
    last_open = float(o[-1])
    last_high = float(h[-1])
    last_low = float(l[-1])
    last_vol = float(v[-1])
    prev_close_val = float(c[-2]) if n >= 2 else last_close

    ema10 = _ema_arr(c, 10)
    ema12 = _ema_arr(c, 12)
    ema13 = _ema_arr(c, 13)
    ema20 = _ema_arr(c, 20)
    ema26 = _ema_arr(c, 26)
    ema50 = _ema_arr(c, 50)
    ema150 = _ema_arr(c, min(150, max(35, n - 1)))

    w200 = min(200, max(30, n))
    csum = np.cumsum(np.insert(c, 0, 0.0))
    sma200_last = float((csum[-1] - csum[-1 - w200]) / w200)
    w200_prev = min(w200, max(15, n - 10))
    sma200_prev = float(np.mean(c[-10 - w200_prev : -10])) if n >= 25 else sma200_last

    e10 = float(ema10[-1])
    e20 = float(ema20[-1])
    e50 = float(ema50[-1])
    e150 = float(ema150[-1])
    s200 = sma200_last
    e50_prev = float(ema50[-6]) if n >= 6 else e50
    e50_rising = e50 > e50_prev * 1.001

    prev_c_arr = np.roll(c, 1)
    prev_c_arr[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c_arr), np.abs(l - prev_c_arr)))
    atr14_arr = _wilder_ema(tr, 14)
    atr_now = max(last_close * 0.01, float(atr14_arr[-1]))
    atr5 = float(np.mean(tr[-min(5, n) :]))
    atr20 = float(np.mean(tr[-min(20, n) :])) + eps
    vcp_ratio = atr5 / atr20

    up_mv = np.diff(h, prepend=h[0])
    dn_mv = -np.diff(l, prepend=l[0])
    up_mv[0] = 0.0
    dn_mv[0] = 0.0
    p_dm = np.where((up_mv > dn_mv) & (up_mv > 0), up_mv, 0.0)
    m_dm = np.where((dn_mv > up_mv) & (dn_mv > 0), dn_mv, 0.0)
    atr_safe = np.maximum(eps, atr14_arr)
    p_di_arr = 100.0 * _wilder_ema(p_dm, 14) / atr_safe
    m_di_arr = 100.0 * _wilder_ema(m_dm, 14) / atr_safe
    dx_arr = 100.0 * np.abs(p_di_arr - m_di_arr) / np.maximum(eps, p_di_arr + m_di_arr)
    adx_arr = _wilder_ema(dx_arr, 14)
    adx_val = float(adx_arr[-1])
    plus_di = float(p_di_arr[-1])
    minus_di = float(m_di_arr[-1])

    high_120 = float(np.max(h[-min(120, n) :]))
    low_120 = float(np.min(l[-min(120, n) :]))
    w20 = min(20, max(5, n - 1))
    w60 = min(60, max(12, n - 1))

    simple_r = np.diff(c, prepend=c[0]) / np.maximum(eps, prev_c_arr)
    simple_r[0] = 0.0
    log_c = np.log(np.maximum(eps, c))
    log_r = np.diff(log_c, prepend=log_c[0])
    log_r[0] = 0.0

    r20_arr = simple_r[-w20:]
    r60_arr = simple_r[-w60:]
    ret_5 = (last_close / float(c[-min(6, n)]) - 1.0) if n >= 6 else 0.0
    ret_20 = (last_close / float(c[-min(21, n)]) - 1.0) if n >= 21 else ret_5
    ret_60 = (last_close / float(c[-min(61, n)]) - 1.0) if n >= 61 else ret_20
    vol_ann_20 = float(np.std(r20_arr) * np.sqrt(252.0)) + eps
    vol_ann_60 = float(np.std(r60_arr) * np.sqrt(252.0)) + eps

    vol_ma20 = float(np.mean(v[-w20:])) + eps
    rel_vol = last_vol / vol_ma20
    close_loc = (last_close - last_low) / max(eps, last_high - last_low)

    clv_arr = ((c - l) - (h - c)) / np.maximum(eps, h - l)
    cmf_20 = float(np.sum(clv_arr[-w20:] * v[-w20:]) / (np.sum(v[-w20:]) + eps))
    obv_arr = np.cumsum(np.sign(np.diff(c, prepend=c[0])) * v)
    obv_ema20 = _ema_arr(obv_arr, 20)
    obv_rising = float(obv_arr[-1]) > float(obv_ema20[-1])

    macd_line = ema12 - ema26
    macd_sig = _ema_arr(macd_line, 9)
    macd_hist = macd_line - macd_sig
    m_now = float(macd_line[-1])
    ms_now = float(macd_sig[-1])
    mh_now = float(macd_hist[-1])
    mh_prev = float(macd_hist[-2]) if n >= 2 else mh_now

    rsi2_val = _rsi_last(c, 2)
    rsi14_val = _rsi_last(c, 14)
    hurst_h = _estimate_hurst_np(c)

    bb_mid = float(np.mean(c[-w20:]))
    bb_std = float(np.std(c[-w20:])) + eps
    bb_upper = bb_mid + 2.0 * bb_std
    bb_lower = bb_mid - 2.0 * bb_std
    bw_now = (bb_upper - bb_lower) / max(eps, bb_mid)
    bw_hist = [
        float(4.0 * np.std(c[max(0, k - 20) : k]) / max(eps, float(np.mean(c[max(0, k - 20) : k]))))
        for k in range(max(21, n - 60), n + 1, 3)
    ]
    bw_q25 = float(np.percentile(bw_hist, 25)) if bw_hist else 0.08
    bb_squeeze = bool(bw_now <= bw_q25 * 1.06)

    box_slice_h = h[-min(16, n) : -1] if n >= 5 else h
    box_slice_l = l[-min(16, n) : -1] if n >= 5 else l
    box_top = float(np.max(box_slice_h))
    box_bottom = float(np.min(box_slice_l))
    box_tight = (box_top - box_bottom) / max(eps, box_bottom) <= 0.14

    turtle_20_high = float(np.max(h[-min(21, n) : -1])) if n >= 5 else last_high
    turtle_55_high = float(np.max(h[-min(56, n) : -1])) if n >= 10 else turtle_20_high
    turtle_10_low = float(np.min(l[-min(11, n) : -1])) if n >= 5 else last_low * 0.95

    hh_22 = float(np.max(h[-min(22, n) :]))
    chandelier_stop = max(last_close * 0.85, hh_22 - 2.8 * atr_now)
    stop_dist = max(atr_now * 2.0, last_close * 0.04)
    upside_swing_target = max(last_close + 3.8 * atr_now, high_120 * 1.02)
    asymmetry_rr = (upside_swing_target - last_close) / stop_dist

    down_mask_10 = c[-min(11, n) : -1] < prev_c_arr[-min(11, n) : -1] if n >= 12 else np.array([False])
    down_vols_10 = v[-min(11, n) : -1][down_mask_10] if n >= 12 and np.any(down_mask_10) else np.array([0.0])
    max_down_vol_10 = float(np.max(down_vols_10)) if len(down_vols_10) > 0 else 0.0
    pocket_pivot = bool(last_close > prev_close_val and last_vol > max_down_vol_10 > 0 and last_close >= e20 * 0.99)

    prior_sup_20 = float(np.min(l[-min(21, n) : -1])) if n >= 6 else last_low
    wyckoff_spring = bool(last_low <= prior_sup_20 * 1.005 and last_close > prior_sup_20 * 1.008 and close_loc >= 0.65)
    no_supply_test = bool(last_close >= e50 and rel_vol < 0.78 and close_loc >= 0.55)
    utad_trap = bool(
        n >= 22
        and last_high > float(np.max(h[-21:-1]))
        and last_close < last_open
        and close_loc <= 0.35
        and rel_vol >= 1.3
    )

    if last_close > e50 and e50_rising and last_close > e20:
        w_stage: Literal[1, 2, 3, 4] = 2
        w_name = "Giai đoạn 2 — Tăng Tốc (Vùng Vàng Để Mua & Gồng Lãi)"
    elif last_close < e50 and not e50_rising and last_close < e20:
        w_stage = 4
        w_name = "Giai đoạn 4 — Suy Thoái Giảm Giá (Cấm Mua Bắt Đáy)"
    elif not e50_rising and last_close >= e50 * 0.98 and float(np.max(c[-w20:])) > last_close * 1.06:
        w_stage = 3
        w_name = "Giai đoạn 3 — Tạo Đỉnh Phân Phối (Canh Chốt Lời Bảo Vệ Thành Quả)"
    else:
        w_stage = 1
        w_name = "Giai đoạn 1 — Đi Ngang Xây Nền (Chờ Vượt Kháng Cự Sang Giai Đoạn 2)"

    e13_up = float(ema13[-1]) > float(ema13[-2]) if n >= 2 else False
    hist_up = mh_now > mh_prev
    if e13_up and hist_up:
        imp_color: Literal["GREEN", "BLUE", "RED"] = "GREEN"
        imp_vi = "Nến Xung Lực XANH (Xu hướng & Động lượng cùng tăng — Cho phép Mua / Gồng Lãi)"
    elif (not e13_up) and (not hist_up):
        imp_color = "RED"
        imp_vi = "Nến Xung Lực ĐỎ (Xu hướng & Động lượng cùng giảm — CẤM MUA theo luật Tiến sĩ Elder)"
    else:
        imp_color = "BLUE"
        imp_vi = "Nến Xung Lực XANH DƯƠNG (Pha chuyển tiếp — Quan sát hoặc khóa lãi một phần)"

    raw_items: list[tuple[str, str, str, str, float, str, str]] = []

    def reg(
        fid: str,
        name: str,
        origin: str,
        school: str,
        score_val: float,
        finding: str,
        lesson: str,
    ) -> None:
        raw_items.append((fid, name, origin, school, _clamp_sc(score_val), finding, lesson))

    s1 = "1. Siêu Tăng Trưởng & Bứt Phá Động Lượng"
    sepa_ok = last_close > e20 > e50 >= e150 * 0.99 and last_close >= low_120 * 1.18 and last_close >= high_120 * 0.78
    sc_minervini = 91.0 if (sepa_ok and vcp_ratio <= 0.85) else (76.0 if sepa_ok else (22.0 if last_close < e50 else 50.0))
    reg("M001", "1. Mark Minervini (SEPA & VCP)", "Trade Like a Stock Market Wizard — 2x Vô địch Đầu tư Mỹ", s1, sc_minervini, f"Cấu trúc SEPA {'đạt chuẩn' if sepa_ok else 'chưa hội tụ'}, độ nén VCP = {vcp_ratio:.2f}x ATR.", "Chỉ mua cổ phiếu Giai đoạn 2 có nền giá thu hẹp biên độ VCP; cắt lỗ nhỏ để nuôi sóng lớn.")

    sc_oneil = 92.0 if (rs_rating >= 80 and pocket_pivot) else (76.0 if (rs_rating >= 70 and last_close > e20) else (24.0 if rs_rating <= 35 else 52.0))
    reg("M002", "2. William J. O'Neil (CAN SLIM)", "How to Make Money in Stocks — Sáng lập nhật báo IBD", s1, sc_oneil, f"Sức mạnh tương đối RS = {rs_rating}/99, điểm mua sớm Pocket Pivot: {'CÓ' if pocket_pivot else 'Chưa nổ'}.", "Luôn chọn cổ phiếu dẫn đầu thị trường (RS >= 80), đừng mua cổ phiếu yếu giá rẻ.")

    piv30 = float(np.max(h[-min(31, n) : -1])) if n >= 6 else last_high
    sc_liv = 92.0 if (last_close > piv30 and rel_vol >= 1.25) else (74.0 if (last_close > e20 and last_close >= piv30 * 0.96) else (22.0 if last_close < e50 else 50.0))
    reg("M003", "3. Jesse Livermore (Pivotal Point)", "Reminiscences of a Stock Operator — Huyền thoại Phố Wall", s1, sc_liv, f"Điểm xoay 30 phiên tại {piv30:,.0f}đ, thanh khoản hiện {rel_vol:.2f}x TB20.", "Tiền lớn kiếm được nhờ kiên nhẫn ngồi im sau khi mua đúng Điểm Xoay bứt phá.")

    sc_darvas = 89.0 if (last_close > box_top and rel_vol >= 1.2) else (71.0 if (box_tight and last_close >= 0.5 * (box_top + box_bottom) and last_close >= e50) else (24.0 if last_close < box_bottom else 49.0))
    reg("M004", "4. Nicolas Darvas (Lý Thuyết Chiếc Hộp)", "How I Made $2,000,000 in the Stock Market", s1, sc_darvas, f"Hộp Darvas [{box_bottom:,.0f}đ – {box_top:,.0f}đ], độ chặt nền {'tốt' if box_tight else 'rộng'}.", "Chỉ mua khi giá phá trần hộp tích lũy kèm khối lượng lớn và đặt cắt lỗ sát đáy hộp.")

    sc_wein = 88.0 if w_stage == 2 else (15.0 if w_stage == 4 else (33.0 if w_stage == 3 else 54.0))
    reg("M005", "5. Stan Weinstein (Chu Kỳ 4 Giai Đoạn)", "Secrets for Profiting in Bull and Bear Markets", s1, sc_wein, f"Định vị chu kỳ: {w_name}.", "Tuyệt đối cấm mua cổ phiếu ở Giai đoạn 4 suy thoái; chỉ giải ngân mạnh ở Giai đoạn 2.")

    zanger_break = last_close >= box_top * 0.995 and rel_vol >= 1.50 and last_close > last_open
    sc_zanger = 93.0 if zanger_break else (72.0 if (rel_vol >= 1.15 and last_close > e20) else (28.0 if last_close < e50 else 50.0))
    reg("M006", "6. Dan Zanger (Bùng Nổ Thanh Khoản Kỷ Lục)", "Chartpattern.com — Kỷ lục thế giới +29.233% lợi suất", s1, sc_zanger, f"Tỷ lệ bùng nổ khối lượng phiên nay đạt {rel_vol:.2f}x trung bình 20 phiên.", "Cổ phiếu muốn nhân bằng lần bắt buộc phải có dòng tiền tổ chức đẩy khối lượng gấp 1,5–2 lần bình thường.")

    up_15 = int(np.sum(simple_r[-min(15, n) :] > 0))
    sc_ryan = 88.0 if (up_15 >= 10 and last_close > e20 and rs_rating >= 70) else (70.0 if (up_15 >= 8 and last_close > e50) else (26.0 if up_15 <= 5 else 51.0))
    reg("M007", "7. David Ryan (Chuỗi Gom Ngầm Ants)", "3 lần Vô địch Đầu tư Hoa Kỳ (USIC) — Đệ tử chân truyền O'Neil", s1, sc_ryan, f"Ghi nhận {up_15}/15 phiên tăng điểm gần nhất (tín hiệu kiến tha lâu đầy tổ).", "Khi cổ phiếu lặng lẽ xanh 10–12 trên 15 phiên liên tiếp, các quỹ lớn đang âm thầm gom vét.")

    flag_surf = last_close >= e10 >= e20 and vcp_ratio <= 0.90 and ret_60 >= 0.08
    sc_qulla = 90.0 if flag_surf else (72.0 if last_close >= e10 >= e20 else (25.0 if last_close < e20 and e10 < e20 else 50.0))
    reg("M008", "8. Kristjan Kullamägi — Qullamaggie (Cờ Cao Lướt EMA10/20)", "Huyền thoại Momentum Thụy Điển biến vài nghìn đô thành gần 100 triệu USD", s1, sc_qulla, f"Cấu trúc lướt sóng EMA10 ({e10:,.0f}đ) / EMA20 ({e20:,.0f}đ), đà 60P {ret_60 * 100:+.1f}%.", "Săn những cổ phiếu tăng mạnh nhất rồi tích lũy hẹp bám sát EMA10/EMA20 để vào lệnh rủi ro cực thấp.")

    wedge_pop = last_close > e10 and last_close > e20 and float(c[-3]) <= float(ema20[-3]) * 1.01 and last_close > prev_close_val if n >= 4 else (last_close > e20)
    sc_kell = 87.0 if (wedge_pop and last_close > e50) else (71.0 if last_close > e10 > e20 else (28.0 if last_close < e20 else 50.0))
    reg("M009", "9. Oliver Kell (Wedge Pop & Chu Kỳ Giá)", "Vô địch Đầu tư Hoa Kỳ 2020 (+941,1%/năm)", s1, sc_kell, f" Tín hiệu lấy lại đường EMA10/EMA20: {'Kích hoạt Wedge Pop' if wedge_pop else 'Đang vận động thường'}.", "Điểm lấy lại đường EMA10/20 sau nhịp rũ nhẹ là nơi kiểm soát cắt lỗ chặt nhất.")

    power_play = ret_20 >= 0.10 and vcp_ratio <= 0.92 and last_close >= high_120 * 0.88
    sc_ritchie = 89.0 if power_play else (70.0 if (ret_20 > 0.02 and last_close > e20) else (28.0 if ret_20 < -0.05 else 51.0))
    reg("M010", "10. Mark Ritchie II (Power Play Tight Flag)", "Vô địch Đầu tư Hoa Kỳ 2010 — Đồng sáng lập Minervini Private Access", s1, sc_ritchie, f"Xung lực 20 phiên {ret_20 * 100:+.1f}%, giữ giá bằng {last_close / max(eps, high_120) * 100:.0f}% đỉnh 120P.", "Sau nhịp bứt phá đầu tiên, cổ phiếu mạnh thật sự sẽ giữ nền cao chứ không trả lại phần lớn đà tăng.")

    sc_morales = 91.0 if pocket_pivot else (72.0 if (last_close > e20 and max_down_vol_10 < vol_ma20 * 1.1) else (27.0 if last_close < e50 else 52.0))
    reg("M011", "11. Gil Morales & Dr. Chris Kacher (Pocket Pivot)", "Trade Like an O'Neil Disciple — Quản lý danh mục O'Neil", s1, sc_morales, f"Khối lượng hôm nay so với phiên giảm mạnh nhất 10 ngày: {'Vượt Pocket Pivot' if pocket_pivot else 'Chưa vượt'}.", "Pocket Pivot cho phép gom vị thế sớm ngay trong nền tích lũy trước khi đám đông thấy điểm nổ.")

    liq_vnd_ma = float(np.mean(c[-w20:] * v[-w20:]))
    sc_loeb = 85.0 if (liq_vnd_ma >= 5e9 and rs_rating >= 75 and last_close > e20) else (68.0 if liq_vnd_ma >= 1e9 and last_close > e50 else 34.0)
    reg("M012", "12. Gerald M. Loeb (Tập Trung Cổ Phiếu Dẫn Dắt Thanh Khoản)", "The Battle for Investment Survival — Phó chủ tịch E.F. Hutton", s1, sc_loeb, f"Giá trị giao dịch bình quân ~{liq_vnd_ma / 1e9:.1f} tỷ đồng/phiên, RS {rs_rating}.", "Bỏ vốn tập trung vào những cổ phiếu dẫn đầu có thanh khoản cao để ra vào lệnh tức thì khi cần.")

    low_w1 = float(np.min(l[-min(5, n) :]))
    low_w2 = float(np.min(l[-min(12, n) : -min(5, n - 1)])) if n >= 12 else low_w1
    low_w3 = float(np.min(l[-min(20, n) : -min(12, n - 1)])) if n >= 20 else low_w2
    higher_lows = low_w1 >= low_w2 * 0.997 >= low_w3 * 0.994
    sc_bulk = 86.0 if (higher_lows and last_close >= box_top * 0.985 and last_close > e50) else (72.0 if (higher_lows and last_close >= e20) else (24.0 if last_close < e50 else 51.0))
    reg("M013", "13. Thomas Bulkowski (Bách Khoa 38.000 Mẫu Hình)", "Encyclopedia of Chart Patterns — Nghiên cứu xác suất mẫu hình thực nghiệm", s1, sc_bulk, f"Cấu trúc 3 đáy ngắn hạn: {'Đáy nâng dần ép kháng cự' if higher_lows else 'Chưa tạo tam giác hướng lên'}.", "Mẫu hình tam giác hướng lên có đáy nâng dần đạt tỷ lệ thắng lịch sử vượt trội trong thị trường giá lên.")

    s2 = "2. Phù Thủy Thị Trường & Vĩ Mô Bất Đối Xứng"
    above_ma200 = last_close >= s200 and s200 >= sma200_prev * 0.995
    sc_ptj = 89.0 if (above_ma200 and asymmetry_rr >= 2.2) else (70.0 if last_close >= s200 else 18.0)
    reg("M014", "14. Paul Tudor Jones (Ranh Giới Sinh Tử MA200 & 5:1)", "Market Wizards — Nhà sáng lập Tudor Investment", s2, sc_ptj, f"Giá so với MA200 ({s200:,.0f}đ): {'Trên MA200' if last_close >= s200 else 'Dưới MA200'}, R:R kỳ vọng {asymmetry_rr:.1f}x.", "Phòng thủ là số 1: Không bao giờ ôm vị thế mua dưới MA200 và luôn đòi hỏi lợi nhuận gấp nhiều lần rủi ro.")

    druck_thrust = ret_20 > 0.04 and cmf_20 > 0.05 and e20 > e50
    sc_druck = 90.0 if druck_thrust else (71.0 if (e20 > e50 and cmf_20 >= 0) else (24.0 if e20 < e50 else 50.0))
    reg("M015", "15. Stanley Druckenmiller (Thanh Khoản + Gia Tốc Sóng)", "Duquesne Capital — 30 năm lãi kép ~30%/năm không một năm thua lỗ", s2, sc_druck, f"Đồng thuận dòng tiền CMF ({cmf_20:+.2f}) và gia tốc xu hướng EMA20/50.", "Chính dòng tiền thanh khoản mới tạo ra sóng lớn; khi thấy kèo xác suất cao nhất, phải quyết đoán ăn trọn sóng.")

    reflex_loop = ret_5 > 0.015 and ret_20 > 0.03 and rel_vol >= 1.05 and rsi14_val <= 76.0
    sc_soros = 86.0 if reflex_loop else (25.0 if rsi14_val > 82.0 or ret_20 < -0.06 else 56.0)
    reg("M016", "16. George Soros (Lý Thuyết Phản Xạ — Reflexivity)", "The Alchemy of Finance — Quỹ Quantum Fund", s2, sc_soros, f"Vòng lặp tự củng cố giá-tiền: {'Đang thuận chiều tăng chưa quá nóng' if reflex_loop else 'Ở pha trung tính/cần dè chừng'}.", "Xu hướng tự nuôi dưỡng chính nó ở giai đoạn đầu nhưng sẽ đảo chiều dữ dội khi định giá đi quá xa thực tế.")

    kovner_floor = (last_close - prior_sup_20) / max(eps, atr_now)
    sc_kovner = 85.0 if (1.0 <= kovner_floor <= 4.2 and last_close > e50) else (68.0 if last_close > prior_sup_20 and last_close > e20 else 28.0)
    reg("M017", "17. Bruce Kovner (Điểm Cắt Lỗ Ngoài Vùng Nhiễu)", "Caxton Associates — Phù thủy Thị trường Vĩ mô", s2, sc_kovner, f"Khoảng đệm tới nền hỗ trợ cứng tương đương {kovner_floor:.1f}x ATR.", "Đặt điểm cắt lỗ ở nơi chứng minh phân tích của bạn đã sai chứ không đặt trong vùng nhiễu ngẫu nhiên hằng ngày.")

    marcus_3 = int(last_close > e20 > e50) + int(cmf_20 > 0.03 or rel_vol > 1.15) + int(box_tight or vcp_ratio < 0.95)
    sc_marcus = 90.0 if marcus_3 == 3 else (73.0 if marcus_3 == 2 else (25.0 if marcus_3 == 0 else 48.0))
    return (adx_val, asymmetry_rr, atr_now, bb_mid, bb_squeeze, bb_std, bb_upper, box_bottom, box_tight, box_top, bw_now, c, chandelier_stop, close_loc, clv_arr, cmf_20, e10, e20, e50, e50_rising, ema10, ema20, ema50, eps, h, hh_22, high_120, higher_lows, hurst_h, imp_color, imp_vi, l, last_close, last_high, last_low, last_open, liq_vnd_ma, log_c, log_r, low_120, low_w2, m_now, marcus_3, mh_now, mh_prev, minus_di, ms_now, n, no_supply_test, o, obv_arr, obv_rising, plus_di, pocket_pivot, prev_c_arr, prev_close_val, r20_arr, r60_arr, raw_items, reg, rel_vol, ret_20, ret_5, ret_60, rsi14_val, rsi2_val, s2, s200, sc_kell, sc_marcus, sc_morales, sc_qulla, simple_r, tr, turtle_10_low, turtle_20_high, turtle_55_high, upside_swing_target, utad_trap, v, vcp_ratio, vol_ann_20, vol_ann_60, vol_ma20, w20, w60, w_name, w_stage, wyckoff_spring,)
