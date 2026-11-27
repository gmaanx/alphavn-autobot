from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

SignalLiteral = Literal["MUA_MANH", "UNG_HO_MUA", "TRUNG_LAP", "CANH_BAO_BAN"]


class WorldMasterVote(BaseModel):
    framework_id: str
    master_name: str
    origin_book_or_school: str
    school_vi: str = ""
    signal: SignalLiteral
    score: float = Field(ge=0.0, le=100.0)
    weight: float = Field(ge=0.0, le=1.0)
    finding_vi: str
    core_lesson_vi: str


class LegendSchoolSummary(BaseModel):
    school_code: str
    school_name_vi: str
    master_count: int
    avg_score: float
    bullish_count: int
    bearish_count: int


class WorldKnowledgeSynthesis(BaseModel):
    composite_world_score: float = Field(ge=0.0, le=100.0)
    bullish_masters_count: int
    bearish_masters_count: int
    total_masters: int
    weinstein_stage: Literal[1, 2, 3, 4]
    weinstein_stage_name_vi: str
    elder_impulse_color: Literal["GREEN", "BLUE", "RED"]
    elder_impulse_vi: str
    adx_14: float
    cmf_20: float
    vcp_contraction_ratio: float
    pocket_pivot_detected: bool
    wyckoff_spring_detected: bool
    bollinger_squeeze_detected: bool
    darvas_box_top_vnd: float
    darvas_box_bottom_vnd: float
    chandelier_trailing_stop_vnd: float
    turtle_20d_high_vnd: float
    turtle_10d_low_exit_vnd: float
    asymmetric_upside_target_vnd: float
    school_summaries: list[LegendSchoolSummary] = Field(default_factory=list)
    master_votes: list[WorldMasterVote] = Field(default_factory=list)


class PositionExitAdvice(BaseModel):
    symbol: str
    buy_price_vnd: float
    current_price_vnd: float
    quantity: int
    days_held: int
    settled_t25: bool
    gross_pnl_pct: float
    net_pnl_vnd: float
    action_code: Literal[
        "CHO_HANG_VE_T25",
        "CAT_LO_NGAY",
        "CHOT_LOI_TOAN_BO",
        "CHOT_LOI_MOT_NUA",
        "GONG_LAI_THEO_SONG",
        "GIU_QUAN_SAT",
    ]
    headline_vi: str
    instruction_vi: str
    trailing_stop_vnd: float
    hard_stop_vnd: float
    next_profit_target_vnd: float
    reasons_vi: list[str] = Field(default_factory=list)


WORLD_PLAYBOOK_SUMMARY_FOR_LLM: str = (
    "Áp dụng đồng thời Hội đồng 104 Huyền thoại Đầu tư, Giải Nobel Kinh tế & Quỹ Định lượng Hàng đầu Thế giới "
    "kết hợp 108 Công thức Toán học & Kinh tế lượng thích nghi với luật T+2.5 Việt Nam trên 8 trường phái: "
    "(1) Siêu tăng trưởng & Điểm xoay động lượng (Minervini SEPA/VCP, O'Neil CAN SLIM, Livermore, Darvas, Weinstein, Zanger, Ryan, Qullamaggie, Oliver Kell, Morales-Kacher, Bulkowski); "
    "(2) Phù thủy Thị trường & Vĩ mô (Paul Tudor Jones MA200, Druckenmiller, Soros Reflexivity, Kovner, Seykota, Dennis-Eckhardt Turtle, Marty Schwartz, Ray Dalio); "
    "(3) Hệ thống CTA theo xu hướng (Donchian, Parker, Dunn, Harding Winton, Carver EWMAC, Clenow R², Kaufman KAMA, Charles Dow, Ned Davis, Zweig); "
    "(4) Quỹ Định lượng Toán học (Jim Simons Medallion, Berlekamp, Mercer-Brown, Ed Thorp Kelly, Cliff Asness AQR, Lopez de Prado PSR, Ernest Chan OU, Bouchaud CFM, D.E. Shaw, Citadel, Millennium); "
    "(5) Học thuật & Giải Nobel Kinh tế (Markowitz, Sharpe, Fama-French, Shiller, Kahneman-Tversky, Thaler, Engle GARCH, Merton-Scholes, Andrew Lo, Jegadeesh-Titman, Moskowitz TSMOM, Amihud, Pastor-Stambaugh); "
    "(6) Cha đẻ Chỉ báo & Xử lý tín hiệu DSP (Wilder ADX/ATR, Bollinger Squeeze, Appel MACD, Elder Impulse, Larry Williams, Raschke Holy Grail, Connors RSI-2, Ehlers DSP, Chaikin, Granville, Hosoda Ichimoku, Homma, Hull-Chande); "
    "(7) Đọc bảng điện, VSA & Market Profile (Wyckoff Spring/UTAD, Tom Williams VSA, Coulling, Steidlmayer POC, Dalton, Brian Shannon AVWAP, Lowry, Arms, Klinger, MFI, Bob Farrell, David Weis); "
    "(8) Quản trị rủi ro đuôi & Kỷ luật bắn tỉa (Taleb Convexity, Mandelbrot Fractal, Van Tharp SQN, Ralph Vince, LeBeau Chandelier, Schwager Gain-to-Pain, Howard Marks, Klarman, Peter Brandt, Trader Vic, Gil Blake, Steenbarger)."
)


def _ema_arr(arr: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=float)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _wilder_ema(arr: np.ndarray, period: int) -> np.ndarray:
    alpha = 1.0 / max(1, period)
    out = np.empty_like(arr, dtype=float)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _wma_tail(arr: np.ndarray, window: int) -> float:
    w = min(window, len(arr))
    if w <= 1:
        return float(arr[-1])
    sl = arr[-w:]
    wts = np.arange(1.0, w + 1.0)
    return float(np.dot(sl, wts) / np.sum(wts))


def _rsi_last(c: np.ndarray, period: int) -> float:
    if len(c) < period + 2:
        return 50.0
    diff = np.diff(c, prepend=c[0])
    diff[0] = 0.0
    gains = np.maximum(0.0, diff)
    losses = np.maximum(0.0, -diff)
    avg_g = _wilder_ema(gains, period)[-1]
    avg_l = _wilder_ema(losses, period)[-1] + 1e-9
    rs = avg_g / avg_l
    return float(100.0 - 100.0 / (1.0 + rs))


def _score_to_sig(score: float) -> SignalLiteral:
    if score >= 78.0:
        return "MUA_MANH"
    if score >= 62.0:
        return "UNG_HO_MUA"
    if score <= 36.0:
        return "CANH_BAO_BAN"
    return "TRUNG_LAP"


def _clamp_sc(val: float) -> float:
    if not np.isfinite(val):
        return 50.0
    return round(float(np.clip(val, 5.0, 98.0)), 1)


def _estimate_hurst_np(c: np.ndarray) -> float:
    tail = np.log(np.maximum(1e-8, c[-min(80, len(c)) :]))
    if len(tail) < 30:
        return 0.50
    valid_lags: list[float] = []
    tau: list[float] = []
    for lag in (2, 4, 8, 16):
        if len(tail) <= lag + 2:
            continue
        sd = float(np.std(tail[lag:] - tail[:-lag]))
        if sd > 1e-9:
            valid_lags.append(float(np.log(lag)))
            tau.append(float(np.log(sd)))
    if len(valid_lags) < 3:
        return 0.50
    slope = float(np.polyfit(valid_lags, tau, 1)[0])
    return float(np.clip(slope, 0.20, 0.85))


def evaluate_world_masters(df: pd.DataFrame, rs_rating: int = 50) -> WorldKnowledgeSynthesis:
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


def evaluate_when_to_sell_position(
    symbol: str,
    df: pd.DataFrame,
    buy_price_vnd: float,
    quantity: int = 10,
    days_held: int = 3,
    rs_rating: int = 60,
    sleeve_mode: Literal["MOONSHOT_50_PLUS", "ROCKET_10_25", "INCOME_RESERVE"] = "ROCKET_10_25",
    market_breadth_pct: float = 50.0,
) -> PositionExitAdvice:
    world = evaluate_world_masters(df, rs_rating=rs_rating)
    c = df["close"].to_numpy(dtype=float)
    last_px = float(c[-1])
    rsi_now = _rsi_last(c, 14)

    settled = days_held >= 3
    gross_pct = ((last_px - buy_price_vnd) / buy_price_vnd) * 100.0 if buy_price_vnd > 0 else 0.0
    net_pnl = (last_px * 0.9987 - buy_price_vnd * 1.0003) * quantity

    if sleeve_mode == "INCOME_RESERVE":
        hard_stop = round(buy_price_vnd * 0.960 / 50.0) * 50.0
        smart_trailing = round(
            max(
                hard_stop,
                min(world.chandelier_trailing_stop_vnd, last_px * 0.988),
                buy_price_vnd * 1.005 if gross_pct >= 2.2 else hard_stop,
            )
            / 50.0
        ) * 50.0
        next_target = round(max(buy_price_vnd * 1.045, min(buy_price_vnd * 1.065, world.asymmetric_upside_target_vnd)) / 50.0) * 50.0
    elif sleeve_mode == "MOONSHOT_50_PLUS":
        hard_stop = round(buy_price_vnd * 0.925 / 50.0) * 50.0
        if gross_pct >= 38.0:
            smart_trailing = round(
                max(
                    buy_price_vnd * 1.250,
                    min(world.chandelier_trailing_stop_vnd, last_px * 0.965),
                )
                / 50.0
            ) * 50.0
        elif gross_pct >= 22.0:
            smart_trailing = round((buy_price_vnd * 1.120) / 50.0) * 50.0
        elif gross_pct >= 8.0:
            smart_trailing = round((buy_price_vnd * 1.018) / 50.0) * 50.0
        else:
            smart_trailing = hard_stop
        next_target = round(max(buy_price_vnd * 1.520, world.asymmetric_upside_target_vnd) / 50.0) * 50.0
    else:
        hard_stop = round(buy_price_vnd * 0.940 / 50.0) * 50.0
        if gross_pct >= 10.5:
            smart_trailing = round(
                max(
                    buy_price_vnd * 1.065,
                    min(world.chandelier_trailing_stop_vnd, last_px * 0.985),
                )
                / 50.0
            ) * 50.0
        elif gross_pct >= 4.5:
            smart_trailing = round((buy_price_vnd * 1.008) / 50.0) * 50.0
        else:
            smart_trailing = hard_stop
        next_target = round(max(buy_price_vnd * 1.135, world.asymmetric_upside_target_vnd) / 50.0) * 50.0

    reasons: list[str] = []

    if not settled:
        reasons.append(
            f"Bạn mới giữ {days_held} ngày làm việc — theo luật bù trừ VSD Việt Nam (T+2.5), cổ phiếu phải chờ tới 13:00 chiều ngày làm việc thứ 2 sau ngày mua mới bán được."
        )
        reasons.append(
            f"Mốc bảo vệ vốn cần ghi nhớ ngay khi hàng về là {hard_stop:,.0f}đ; mục tiêu gồng lãi là {next_target:,.0f}đ."
        )
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=False,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CHO_HANG_VE_T25",
            headline_vi=f"CHỜ HÀNG VỀ T+2.5 — Hiện đang {gross_pct:+.2f}% ({net_pnl:+,.0f}đ)",
            instruction_vi="Hiện chưa thể đặt lệnh bán do vướng luật T+2.5. Robot sẽ tự động canh bán khi hàng về đủ điều kiện.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if last_px <= hard_stop or (gross_pct < -2.0 and world.weinstein_stage == 4):
        reasons.append(
            f"Giá hiện tại ({last_px:,.0f}đ) đã xuyên thủng ngưỡng bảo vệ vốn Minervini ({hard_stop:,.0f}đ) hoặc rơi vào Giai đoạn 4 suy thoái."
        )
        reasons.append("Bài học sống còn của Hội đồng Huyền thoại: Cắt lỗ khi còn nhỏ để giữ tiền cho cơ hội thắng lớn kế tiếp.")
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CAT_LO_NGAY",
            headline_vi=f"BÁN BẢO VỆ VỐN NGAY — Tránh Để Khoản Lỗ Phình To ({gross_pct:+.2f}%)",
            instruction_vi=f"BÁN toàn bộ {quantity} cp {symbol.upper()} quanh giá {last_px:,.0f}đ trong phiên khớp lệnh liên tục.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if sleeve_mode == "INCOME_RESERVE":
        if gross_pct >= 3.6:
            reasons.append(
                f"Ngăn Dự Phòng Lắt Nhắt (32% vốn) đã đạt mục tiêu thu hoạch nhanh ({gross_pct:+.2f}% >= +3.6%)."
            )
            reasons.append("Kỷ luật Tạ Đôi v14.0: Đút túi tiền mặt ngay lập tức và xoay vòng sang kèo mới trong 60 giây để lãi kép liên hoàn.")
            return PositionExitAdvice(
                symbol=symbol.upper(),
                buy_price_vnd=buy_price_vnd,
                current_price_vnd=last_px,
                quantity=quantity,
                days_held=days_held,
                settled_t25=True,
                gross_pnl_pct=round(gross_pct, 2),
                net_pnl_vnd=round(net_pnl, 0),
                action_code="CHOT_LOI_TOAN_BO",
                headline_vi=f"CHỐT LỜI NGĂN DỰ PHÒNG — Đút Túi Lắt Nhắt & Đảo Hàng 60s ({gross_pct:+.2f}% / {net_pnl:+,.0f}đ)",
                instruction_vi=f"BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để thu hoạch lãi nhanh và xoay vòng.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            )
        if days_held >= 4 and gross_pct < 1.5 and world.elder_impulse_color != "GREEN":
            reasons.append(
                f"Ngăn Dự Phòng đã giữ {days_held} phiên nhưng chỉ nhích {gross_pct:+.2f}% (< +1.5%) — vi phạm tốc độ quay vòng vốn."
            )
            reasons.append("Thu hồi tiền mặt ngay để đảo sang cổ phiếu có xung lực dòng tiền mạnh hơn.")
            return PositionExitAdvice(
                symbol=symbol.upper(),
                buy_price_vnd=buy_price_vnd,
                current_price_vnd=last_px,
                quantity=quantity,
                days_held=days_held,
                settled_t25=True,
                gross_pnl_pct=round(gross_pct, 2),
                net_pnl_vnd=round(net_pnl, 0),
                action_code="CHOT_LOI_TOAN_BO",
                headline_vi=f"ĐẢO VỐN NGĂN DỰ PHÒNG (TIME-STOP 4 PHIÊN) — Xoay Sang Kèo Nhanh Hơn ({gross_pct:+.2f}%)",
                instruction_vi=f"BÁN toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để giải phóng vốn dự phòng.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            )

    if sleeve_mode == "MOONSHOT_50_PLUS":
        if gross_pct >= 45.0 and (last_px <= smart_trailing or world.weinstein_stage in (3, 4)):
            reasons.append(
                f"Nấc 3 Siêu Đột Biến (>50%) đã bùng nổ lớn ({gross_pct:+.2f}%) và vừa chạm sàn khóa siêu lãi ({smart_trailing:,.0f}đ) hoặc sang Giai đoạn 3."
            )
            reasons.append("Thu hoạch toàn bộ siêu cổ nhân tài khoản về ví an toàn.")
            return PositionExitAdvice(
                symbol=symbol.upper(),
                buy_price_vnd=buy_price_vnd,
                current_price_vnd=last_px,
                quantity=quantity,
                days_held=days_held,
                settled_t25=True,
                gross_pnl_pct=round(gross_pct, 2),
                net_pnl_vnd=round(net_pnl, 0),
                action_code="CHOT_LOI_TOAN_BO",
                headline_vi=f"CHỐT SIÊU SÓNG ĐỘT BIẾN >50% — Khóa Trọn Đại Thắng ({gross_pct:+.2f}% / {net_pnl:+,.0f}đ)",
                instruction_vi=f"BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để thu hoạch siêu sóng.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            )
        if gross_pct >= 52.0 and rsi_now >= 83.0:
            half_qty = max(1, quantity // 2)
            reasons.append(
                f"Nấc 3 Siêu Đột Biến đã vượt mốc +50% ({gross_pct:+.2f}%) và RSI chạm {rsi_now:.1f}."
            )
            reasons.append(
                f"Luật O'Neil & Livermore: Đút túi 1/2 ({half_qty} cp) khóa chắc thành quả >50%, giữ 1/2 còn lại gồng tới +80%..+100% với sàn {smart_trailing:,.0f}đ!"
            )
            return PositionExitAdvice(
                symbol=symbol.upper(),
                buy_price_vnd=buy_price_vnd,
                current_price_vnd=last_px,
                quantity=quantity,
                days_held=days_held,
                settled_t25=True,
                gross_pnl_pct=round(gross_pct, 2),
                net_pnl_vnd=round(net_pnl, 0),
                action_code="CHOT_LOI_MOT_NUA",
                headline_vi=f"KHÓA 1/2 SIÊU SÓNG >50% ({half_qty} CP) — Nửa Còn Lại Gồng Tới +100%!",
                instruction_vi=f"Bán {half_qty} cp {symbol.upper()} quanh {last_px:,.0f}đ; phần còn lại giữ chặt trên {smart_trailing:,.0f}đ.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            )
        if days_held >= 8 and -3.5 <= gross_pct < 3.0 and world.elder_impulse_color != "GREEN":
            reasons.append(
                f"Nấc 3 Siêu Đột Biến đã giữ {days_held} phiên nhưng vẫn dậm chân ({gross_pct:+.2f}% < +3.0%) và thiếu xung lực xanh."
            )
            reasons.append("Giải phóng vốn khỏi mã chậm để đảo sang hạt giống siêu sóng >50% mới.")
            return PositionExitAdvice(
                symbol=symbol.upper(),
                buy_price_vnd=buy_price_vnd,
                current_price_vnd=last_px,
                quantity=quantity,
                days_held=days_held,
                settled_t25=True,
                gross_pnl_pct=round(gross_pct, 2),
                net_pnl_vnd=round(net_pnl, 0),
                action_code="CHOT_LOI_TOAN_BO",
                headline_vi=f"TIME-STOP 8 PHIÊN NẤC SIÊU SÓNG — Đảo Vốn Sang Hạt Giống >50% Mới ({gross_pct:+.2f}%)",
                instruction_vi=f"BÁN toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để xoay vốn.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            )

    if (
        sleeve_mode == "ROCKET_10_25"
        and market_breadth_pct < 34.0
        and gross_pct >= 3.8
        and world.elder_impulse_color != "GREEN"
    ):
        reasons.append(
            f"Chế độ Đa Thời Tiết All-Weather: Thị trường chung đang yếu/phân hóa ({market_breadth_pct:.0f}% trên EMA20) và đà tăng ngắn hạn chững lại ở mức lãi {gross_pct:+.2f}%."
        )
        reasons.append(
            "Kỷ luật Tích Tiểu Thành Đại: Đút túi tiền thật ngay lúc này thay vì để cổ phiếu trả lại hết lãi, sau đó đảo sang kèo Lò Xo RSI(2) mới trong 60 giây!"
        )
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CHOT_LOI_TOAN_BO",
            headline_vi=f"CHỐT LỜI LINH HOẠT MÙA SÀN ĐỎ — Tích Tiểu Thành Đại ({gross_pct:+.2f}% / {net_pnl:+,.0f}đ)",
            instruction_vi=f"BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để khóa lãi vào ví và xoay vòng mới.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if sleeve_mode != "MOONSHOT_50_PLUS" and gross_pct >= 10.5 and (last_px <= world.chandelier_trailing_stop_vnd or world.weinstein_stage in (3, 4)):
        reasons.append(
            f"Ngăn Tên Lửa đã vượt ngưỡng đại sóng >+10% ({gross_pct:+.2f}%) và vừa chạm mốc khóa lãi Chandelier ({world.chandelier_trailing_stop_vnd:,.0f}đ) hoặc sang Giai đoạn 3."
        )
        reasons.append("Khóa trọn thành quả đại sóng >10% vào túi trước khi thị trường điều chỉnh.")
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CHOT_LOI_TOAN_BO",
            headline_vi=f"BÁN KHÓA ĐẠI SÓNG >10% — Thu Trọn Lãi Lớn Vào Túi ({gross_pct:+.2f}% / {net_pnl:+,.0f}đ)",
            instruction_vi=f"Đặt lệnh BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để khóa đại sóng.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if gross_pct >= 14.0 and rsi_now >= 78.0:
        half_qty = max(1, quantity // 2)
        reasons.append(
            f"Ngăn Tên Lửa đang lãi cực đậm ({gross_pct:+.2f}%) và chỉ báo RSI đạt {rsi_now:.1f} (hưng phấn cao độ)."
        )
        reasons.append(
            f"Chiến thuật Mark Minervini & Dan Zanger: Chốt lời 1/2 ({half_qty} cp) đút túi đại sóng, giữ 1/2 còn lại gồng tiếp hướng tới +20%..+25% với chặn lãi {smart_trailing:,.0f}đ!"
        )
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CHOT_LOI_MOT_NUA",
            headline_vi=f"CHỐT LỜI 1/2 ĐẠI SÓNG ({half_qty} CP) — Nửa Còn Lại Gồng Tới +20%..+25%!",
            instruction_vi=f"Bán {half_qty} cp {symbol.upper()} quanh {last_px:,.0f}đ khóa lãi; phần còn lại gồng tiếp với chặn lãi {smart_trailing:,.0f}đ.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if days_held >= 5 and -2.8 <= gross_pct < 3.0 and world.elder_impulse_color != "GREEN":
        reasons.append(
            f"Luật Time-Stop 5 Phiên của Dan Zanger: Đã giữ {days_held} ngày làm việc nhưng cổ phiếu chỉ bò ngang ({gross_pct:+.2f}% < +3.0%) và thiếu xung lực xanh."
        )
        reasons.append(
            "Siêu cổ phiếu thật sự phải nổ ngay sau điểm mua — kiên quyết trảm mã rùa bò để lấy tiền múc siêu cổ Tên Lửa mới!"
        )
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CHOT_LOI_TOAN_BO",
            headline_vi=f"TIME-STOP 5 PHIÊN TRẢM RÙA BÒ — Đảo Vốn Sang Tên Lửa Mới ({gross_pct:+.2f}%)",
            instruction_vi=f"BÁN toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để thu hồi vốn xoay sang siêu cổ bùng nổ.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if world.weinstein_stage == 2 and world.elder_impulse_color != "RED":
        reasons.append(
            f"Cổ phiếu vẫn đang ở Giai đoạn 2 Tăng tốc ({world.bullish_masters_count}/{world.total_masters} huyền thoại thế giới ủng hộ) — ĐỪNG BÁN NON!"
        )
        reasons.append(
            f"Bí quyết thắng to: Kiên nhẫn ngồi yên gồng lãi, nâng mức chặn lãi động lên {smart_trailing:,.0f}đ và hướng tới mục tiêu {next_target:,.0f}đ."
        )
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="GONG_LAI_THEO_SONG",
            headline_vi=f"GIỮ TIẾP ĐỂ THẮNG LỚN — Sóng Tăng Còn Khỏe ({gross_pct:+.2f}%)",
            instruction_vi=f"Hôm nay KHÔNG BÁN. Chỉ bán khi giá đóng cửa rơi xuống dưới mốc chặn lãi động {smart_trailing:,.0f}đ.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    reasons.append(
        f"Giá đang đi ngang tích lũy ({gross_pct:+.2f}%), chưa chạm điểm cắt lỗ ({hard_stop:,.0f}đ) và cũng chưa bứt phá hết sóng."
    )
    reasons.append(
        f"Nếu giá thủng {smart_trailing:,.0f}đ thì bán ra bảo vệ vốn; nếu vượt {world.darvas_box_top_vnd:,.0f}đ sẽ bước vào nhịp tăng mới."
    )
    return PositionExitAdvice(
        symbol=symbol.upper(),
        buy_price_vnd=buy_price_vnd,
        current_price_vnd=last_px,
        quantity=quantity,
        days_held=days_held,
        settled_t25=True,
        gross_pnl_pct=round(gross_pct, 2),
        net_pnl_vnd=round(net_pnl, 0),
        action_code="GIU_QUAN_SAT",
        headline_vi=f"GIỮ QUAN SÁT THÊM — Tuân Thủ Mốc Bảo Vệ {smart_trailing:,.0f}đ",
        instruction_vi=f"Tiếp tục nắm giữ có kỷ luật, đặt cảnh báo nếu giá lùi về {smart_trailing:,.0f}đ.",
        trailing_stop_vnd=smart_trailing,
        hard_stop_vnd=hard_stop,
        next_profit_target_vnd=next_target,
        reasons_vi=reasons,
    )
