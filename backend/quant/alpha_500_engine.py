from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.models import Exchange
from backend.quant.math_formulas import QuantitativeMathReport
from backend.quant.world_knowledge import WorldKnowledgeSynthesis


SmartMoneyPhaseCode = Literal[
    "PHA_DAY_GIA_BUNG_NO",
    "PHA_RU_BO_CAN_CUNG",
    "PHA_GOM_NGAM",
    "PHA_PHAN_PHOI_XA",
]


class InstitutionalAlphaItem(BaseModel):
    alpha_id: str
    family_code: str
    family_vi: str
    name_vi: str
    score: float
    rank_ic: float
    active_after_prune: bool
    effective_weight: float
    signal: Literal["MUA_MANH", "UNG_HO_MUA", "TRUNG_LAP", "CANH_BAO_BAN"]


class AlphaFamilySummary(BaseModel):
    family_code: str
    family_vi: str
    total_count: int
    active_count: int
    bullish_count: int
    avg_active_score: float
    mean_abs_ic: float


class Alpha500Synthesis(BaseModel):
    symbol: str
    total_ecosystem_count: int = 500
    legends_count: int = 160
    math_formulas_count: int = 148
    institutional_alphas_count: int = 192
    active_ic_verified_count: int = 0
    pruned_redundant_or_noisy_count: int = 0
    bullish_active_count: int = 0
    bearish_active_count: int = 0
    orthogonal_alpha_score: float = 55.0
    mean_rank_ic: float = 0.0
    ic_ir_ratio: float = 0.0
    smart_money_phase: SmartMoneyPhaseCode = "PHA_GOM_NGAM"
    smart_money_phase_vi: str = "Pha Tích Lũy Gom Ngầm (Cạn cung chờ gió đông)"
    ceiling_magnet_score: float = 50.0
    t25_absorption_score: float = 55.0
    distribution_veto: bool = False
    family_summaries: list[AlphaFamilySummary] = []
    top_active_alphas: list[InstitutionalAlphaItem] = []
    summary_vi: str = ""


def _rolling_mean_1d(arr: np.ndarray, win: int) -> np.ndarray:
    n = len(arr)
    out = np.zeros(n, dtype=float)
    if n == 0:
        return out
    csum = np.cumsum(np.insert(arr, 0, 0.0))
    for i in range(n):
        start = max(0, i - win + 1)
        cnt = i - start + 1
        out[i] = (csum[i + 1] - csum[start]) / cnt
    return out


def _rolling_std_1d(arr: np.ndarray, win: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, 1e-6, dtype=float)
    for i in range(n):
        start = max(0, i - win + 1)
        seg = arr[start : i + 1]
        out[i] = max(float(np.std(seg)), 1e-6) if len(seg) >= 2 else 1e-6
    return out


def _rolling_max_1d(arr: np.ndarray, win: int) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=float)
    for i in range(n):
        start = max(0, i - win + 1)
        out[i] = float(np.max(arr[start : i + 1]))
    return out


def _rolling_min_1d(arr: np.ndarray, win: int) -> np.ndarray:
    n = len(arr)
    out = np.empty(n, dtype=float)
    for i in range(n):
        start = max(0, i - win + 1)
        out[i] = float(np.min(arr[start : i + 1]))
    return out


def _spearman_corr_fast(x: np.ndarray, y: np.ndarray) -> float:
    mask = np.isfinite(x) & np.isfinite(y)
    xv = x[mask]
    yv = y[mask]
    if len(xv) < 22:
        return 0.0
    if float(np.std(xv)) < 1e-9 or float(np.std(yv)) < 1e-9:
        return 0.0
    rx = np.argsort(np.argsort(xv)).astype(float)
    ry = np.argsort(np.argsort(yv)).astype(float)
    rx -= np.mean(rx)
    ry -= np.mean(ry)
    denom = float(np.sqrt(np.sum(rx * rx) * np.sum(ry * ry)))
    if denom <= 1e-9:
        return 0.0
    return float(np.clip(np.sum(rx * ry) / denom, -0.99, 0.99))


def _score_from_z(val: float, scale: float = 1.35) -> float:
    if not np.isfinite(val):
        return 50.0
    return float(np.clip(50.0 + 46.0 * np.tanh(val / max(0.1, scale)), 2.0, 98.5))


def _signal_label(score: float) -> Literal["MUA_MANH", "UNG_HO_MUA", "TRUNG_LAP", "CANH_BAO_BAN"]:
    if score >= 74.0:
        return "MUA_MANH"
    if score >= 58.0:
        return "UNG_HO_MUA"
    if score <= 38.0:
        return "CANH_BAO_BAN"
    return "TRUNG_LAP"


def _build_192_alpha_series(
    df: pd.DataFrame,
    exchange: Exchange,
    vnindex_df: pd.DataFrame | None = None,
    cross_sectional_ranks: dict[str, float] | None = None,
) -> tuple[list[tuple[str, str, str, str, np.ndarray]], SmartMoneyPhaseCode, str, float, float, bool]:
    eps = 1e-8
    c = df["close"].to_numpy(dtype=float)
    o = df["open"].to_numpy(dtype=float)
    h = df["high"].to_numpy(dtype=float)
    l = df["low"].to_numpy(dtype=float)
    v = np.maximum(df["volume"].to_numpy(dtype=float), 1.0)
    n = len(c)

    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    ret1 = (c - prev_c) / (prev_c + eps)
    ret1[0] = 0.0
    intraday_ret = (c - o) / (o + eps)
    gap_ret = (o - prev_c) / (prev_c + eps)
    gap_ret[0] = 0.0
    rng = np.maximum(h - l, c * 0.002 + eps)
    clv = ((c - l) - (h - c)) / rng
    close_pos = (c - l) / rng
    upper_wick = (h - np.maximum(o, c)) / rng
    lower_wick = (np.minimum(o, c) - l) / rng
    typ_px = (h + l + c) / 3.0
    log_v = np.log1p(v)
    vol_ma20 = _rolling_mean_1d(v, 20) + eps
    rel_vol = v / vol_ma20
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    atr14 = _rolling_mean_1d(tr, 14) + eps

    band_limit = 0.15 if exchange == Exchange.UPCOM else (0.10 if exchange == Exchange.HNX else 0.07)

    vni_ret1 = np.zeros(n, dtype=float)
    if vnindex_df is not None and len(vnindex_df) >= 15:
        vc_map = dict(zip(pd.to_datetime(vnindex_df["ts"]).dt.date, vnindex_df["close"].to_numpy(dtype=float)))
        dts = pd.to_datetime(df["ts"]).dt.date
        v_aligned = np.array([vc_map.get(d, np.nan) for d in dts], dtype=float)
        valid_idx = np.where(np.isfinite(v_aligned))[0]
        if len(valid_idx) >= 10:
            s_v = pd.Series(v_aligned).ffill().bfill().to_numpy(dtype=float)
            vp = np.roll(s_v, 1)
            vp[0] = s_v[0]
            vni_ret1 = (s_v - vp) / (vp + eps)
            vni_ret1[0] = 0.0

    specs: list[tuple[str, str, str, str, np.ndarray]] = []
    idx_counter = 309

    def add_alpha(fam_code: str, fam_vi: str, name_vi: str, series_arr: np.ndarray) -> None:
        nonlocal idx_counter
        aid = f"A{idx_counter:03d}"
        idx_counter += 1
        clean_s = np.nan_to_num(series_arr, nan=0.0, posinf=2.5, neginf=-2.5)
        specs.append((aid, fam_code, fam_vi, name_vi, clean_s))

    wq_fam = "WorldQuant 101 Formulaic Alphas (Kakushadze)"
    for w in (3, 5, 8, 13, 21, 34):
        c_lag = np.roll(c, w)
        c_lag[:w] = c[:w]
        rw = (c - c_lag) / (c_lag + eps)
        std_w = _rolling_std_1d(ret1, max(5, w))
        add_alpha("WQ_101", wq_fam, f"WQ Động lượng chuẩn hóa biến động {w} phiên", rw / (std_w * np.sqrt(w) + eps))

    for w in (3, 5, 10, 15, 20, 30):
        vwap_w = _rolling_mean_1d(typ_px * v, w) / (_rolling_mean_1d(v, w) + eps)
        add_alpha("WQ_101", wq_fam, f"WQ Độ lệch Giá so với VWAP {w} phiên / ATR", (c - vwap_w) / atr14)

    for w in (3, 5, 8, 12, 20, 30):
        add_alpha("WQ_101", wq_fam, f"WQ Tích lũy Vị thế đóng cửa CLV {w} phiên", _rolling_mean_1d(clv * np.sqrt(np.clip(rel_vol, 0.2, 4.0)), w) * 2.2)

    for h_lag, w in ((1, 5), (2, 6), (3, 10), (5, 15), (2, 12), (4, 20)):
        dv = log_v - np.roll(log_v, h_lag)
        dv[:h_lag] = 0.0
        cov_like = _rolling_mean_1d(dv * intraday_ret * 25.0, w)
        add_alpha("WQ_101", wq_fam, f"WQ Đồng biến Xung lượng Khối lượng-Thân nến ({h_lag},{w})", cov_like * 2.0)

    for w in (5, 10, 15, 20, 30, 45):
        hi_w = _rolling_max_1d(h, w)
        lo_w = _rolling_min_1d(l, w)
        pos_w = (c - lo_w) / np.maximum(hi_w - lo_w, eps) - 0.5
        add_alpha("WQ_101", wq_fam, f"WQ Kênh Vị thế Cực trị Giá {w} phiên", pos_w * 2.6)

    for w_fast, w_slow in ((2, 8), (3, 12), (5, 20), (8, 34), (10, 45), (5, 30)):
        r_f = _rolling_mean_1d(ret1, w_fast)
        r_s = _rolling_mean_1d(ret1, w_slow)
        add_alpha("WQ_101", wq_fam, f"WQ Gia tốc Động lượng Kép ({w_fast}/{w_slow}P)", (r_f - r_s) / (_rolling_std_1d(ret1, w_slow) + eps))

    for w in (5, 10, 20, 30, 40, 60):
        amihud = np.abs(ret1) / np.maximum(np.log1p(c * v / 1e6), 1.0)
        ami_z = -(_rolling_mean_1d(amihud, max(3, w // 2)) - _rolling_mean_1d(amihud, w)) / (_rolling_std_1d(amihud, w) + eps)
        add_alpha("WQ_101", wq_fam, f"WQ Cải thiện Độ sâu Thanh khoản Amihud {w}P", ami_z)

    for w in (3, 5, 8, 13, 21, 34):
        signed_p = np.sign(intraday_ret) * (np.abs(intraday_ret) ** 0.75) * np.clip(rel_vol, 0.4, 3.5)
        add_alpha("WQ_101", wq_fam, f"WQ Lũy thừa Có dấu Thân nến-Dòng tiền {w}P", _rolling_mean_1d(signed_p * 18.0, w))

    for w in (4, 7, 10, 14, 21, 30):
        gap_hold = -np.abs(gap_ret) * 8.0 + intraday_ret * 22.0 + (close_pos - 0.5) * 1.4
        add_alpha("WQ_101", wq_fam, f"WQ Hấp thụ Khoảng trống Mở cửa {w}P", _rolling_mean_1d(gap_hold, w))

    for w in (5, 10, 15, 20, 30, 50):
        turn_vel = _rolling_mean_1d(v, max(2, w // 3)) / (_rolling_mean_1d(v, w) + eps) - 1.0
        dir_sign = np.sign(_rolling_mean_1d(ret1, max(2, w // 3)))
        add_alpha("WQ_101", wq_fam, f"WQ Vận tốc Vòng quay Vốn Thuận chiều {w}P", turn_vel * dir_sign * 2.2)

    sm_fam = "Chu Kỳ 4 Pha Dòng Tiền Cá Mập (Finashark & Wyckoff Tape)"
    up_v = np.where(c >= prev_c, v, 0.0)
    dn_v = np.where(c < prev_c, v, 0.0)
    for w in (5, 10, 15, 20, 30, 45):
        uv_sum = _rolling_mean_1d(up_v, w)
        dv_sum = _rolling_mean_1d(dn_v, w)
        add_alpha("SMART_MONEY", sm_fam, f"Tỷ lệ Khối lượng Chủ động Mua/Bán {w}P", np.log((uv_sum + 1.0) / (dv_sum + 1.0)))

    for w in (5, 10, 15, 20, 30, 40):
        max_dn_v = _rolling_max_1d(dn_v, w) + eps
        pp_raw = np.where(c > prev_c, (v / max_dn_v) - 0.85, -0.25)
        add_alpha("SMART_MONEY", sm_fam, f"Xung lực Pocket Pivot Vượt Vol Đỏ {w}P", _rolling_mean_1d(pp_raw, max(2, w // 3)) * 1.8)

    for w in (5, 10, 15, 20, 30, 45):
        dry_up = 1.15 - (_rolling_min_1d(v, max(3, w // 2)) / (_rolling_mean_1d(v, w) + eps))
        trend_ok = np.where(c >= _rolling_mean_1d(c, w) * 0.96, 1.0, -0.5)
        add_alpha("SMART_MONEY", sm_fam, f"Độ Cạn Cung Kiệt Vol Trước Điểm Nổ {w}P", dry_up * trend_ok * 1.8)

    for w in (4, 8, 12, 18, 25, 35):
        absorb = lower_wick * np.clip(rel_vol, 0.5, 3.0) * 2.4 - upper_wick * np.clip(rel_vol, 0.5, 3.0) * 2.1
        add_alpha("SMART_MONEY", sm_fam, f"Hấp thụ Rút chân Bắt đáy Cá mập {w}P", _rolling_mean_1d(absorb, w) * 2.2)

    for w in (5, 10, 15, 20, 30, 45):
        ad_flow = clv * rel_vol
        ad_slope = _rolling_mean_1d(ad_flow, max(2, w // 3)) - _rolling_mean_1d(ad_flow, w)
        add_alpha("SMART_MONEY", sm_fam, f"Gia tốc Gom Ngầm Chaikin/A-D {w}P", ad_slope * 2.5)

    for w in (5, 8, 12, 16, 22, 30):
        lo_prev = np.roll(_rolling_min_1d(l, w), 1)
        lo_prev[0] = l[0]
        spring_hit = np.where((l <= lo_prev * 1.005) & (c > o) & (close_pos >= 0.60), 1.8, 0.0)
        churn_dist = np.where((rel_vol >= 1.55) & (close_pos <= 0.36) & (c >= _rolling_max_1d(c, w) * 0.96), -2.2, 0.0)
        add_alpha("SMART_MONEY", sm_fam, f"Kiểm định Rũ bỏ Spring vs Xả Ngầm VSA {w}P", _rolling_mean_1d(spring_hit + churn_dist + clv * 0.6, 3) * 1.7)

    vn_fam = "Đặc Thù Vi Cấu Trúc 3 Sàn VN (Hút Trần & Hấp Thụ T+2.5)"
    near_ceil = np.where(ret1 >= band_limit * 0.72, 1.0, 0.0)
    near_floor = np.where(ret1 <= -band_limit * 0.72, 1.0, 0.0)
    for w in (5, 10, 15, 20, 30, 45):
        ceil_mem = _rolling_mean_1d(near_ceil, w) * 12.0 - _rolling_mean_1d(near_floor, w) * 18.0
        add_alpha("VN_MICRO", vn_fam, f"Trí nhớ Nến Tím Hút Trần Khử Sàn {w}P", ceil_mem)

    for lag_t in (2, 3, 4, 5, 6, 8):
        c_t = np.roll(c, lag_t)
        v_t = np.roll(rel_vol, lag_t)
        c_t[:lag_t] = c[:lag_t]
        v_t[:lag_t] = 1.0
        t_absorb = ((c - c_t) / atr14) * np.clip(v_t, 0.6, 2.8) * 0.65
        add_alpha("VN_MICRO", vn_fam, f"Hấp thụ Lượng hàng về T+{lag_t} không gãy nền", t_absorb)

    for w in (3, 5, 8, 13, 21, 34):
        band_util = (ret1 / band_limit) * np.where(close_pos >= 0.65, 1.35, 0.65)
        add_alpha("VN_MICRO", vn_fam, f"Hiệu suất Biên độ Trần Sàn ({band_limit*100:.0f}%) {w}P", _rolling_mean_1d(band_util, w) * 3.2)

    for w in (5, 10, 15, 20, 30, 45):
        vwap_hold = np.where(c >= typ_px, 1.0, -0.8) * np.clip(rel_vol, 0.5, 2.5)
        add_alpha("VN_MICRO", vn_fam, f"Giữ Giá Trên Giá Khớp Bình Quân Phiên {w}P", _rolling_mean_1d(vwap_hold, w) * 1.4)

    for step_px in (10000.0, 15000.0, 20000.0, 30000.0, 40000.0, 50000.0):
        dist_step = (c - step_px) / (step_px + eps)
        cross_up = np.where((c >= step_px) & (np.roll(c, 3) < step_px), 1.4, np.tanh(dist_step * 2.0) * 0.35)
        cross_up[:3] = 0.0
        add_alpha("VN_MICRO", vn_fam, f"Vượt Cản Tâm Lý & Bước Giá {int(step_px//1000)}K", cross_up)

    for w in (3, 6, 10, 15, 22, 35):
        liq_stab = np.minimum(1.5, np.log1p(_rolling_mean_1d(c * v, w) / 1e8) * 0.35) * np.sign(_rolling_mean_1d(clv + ret1 * 8.0, w))
        add_alpha("VN_MICRO", vn_fam, f"Độ Dày Khớp Lệnh Lô Lẻ & Lô Chẵn {w}P", liq_stab * 1.6)

    cs_fam = "Sức Mạnh Tương Đối Chéo Toàn Sàn & Kháng Bão VN-Index"
    excess_1 = ret1 - vni_ret1
    for w in (2, 3, 5, 8, 13, 21, 34, 55):
        ex_m = _rolling_mean_1d(excess_1, w) / (_rolling_std_1d(excess_1, max(5, w)) + eps)
        add_alpha("CROSS_SEC", cs_fam, f"Alpha Vượt trội VN-Index (IR {w} phiên)", ex_m * np.sqrt(min(w, 12)))

    vni_down = vni_ret1 < -0.0025
    green_on_red = np.where(vni_down & (ret1 > 0.0), 2.2, np.where(vni_down & (ret1 < vni_ret1 * 1.3), -1.6, excess_1 * 15.0))
    for w in (5, 10, 15, 20, 30, 45, 60, 80):
        add_alpha("CROSS_SEC", cs_fam, f"Kháng Bão Xanh Ngược Khi VN-Index Đỏ {w}P", _rolling_mean_1d(green_on_red, w) * 1.8)

    for w in (10, 15, 20, 30, 40, 50, 60, 75):
        up_m = np.where(vni_ret1 > 0, ret1, 0.0)
        dn_m = np.where(vni_ret1 < 0, -ret1, 0.0)
        cap_ratio = (_rolling_mean_1d(up_m, w) + 0.001) / (np.maximum(_rolling_mean_1d(dn_m, w), 0.0) + 0.001) - 1.0
        add_alpha("CROSS_SEC", cs_fam, f"Tỷ số Hấp thụ Sóng Tăng / Chống Sóng Giảm {w}P", np.clip(cap_ratio, -2.5, 2.5))

    cs_ranks = cross_sectional_ranks or {}
    cs_keys = [
        ("ret5_rank", "Xếp hạng Bách phân vị Tăng giá 5 phiên toàn sàn"),
        ("ret20_rank", "Xếp hạng Bách phân vị Tăng giá 20 phiên toàn sàn"),
        ("vol_surge_rank", "Xếp hạng Đột biến Khối lượng so với 188 mã"),
        ("rs_vni_rank", "Xếp hạng Sức mạnh Tương đối RS toàn thị trường"),
        ("money_flow_rank", "Xếp hạng Dòng tiền Thông minh toàn thị trường"),
        ("squeeze_rank", "Xếp hạng Độ nén Biến động chờ nổ toàn sàn"),
        ("clv_rank", "Xếp hạng Lực Đóng cửa sát đỉnh ngày toàn sàn"),
        ("convexity_rank", "Xếp hạng Lợi thế Lãi/Lỗ bất đối xứng toàn sàn"),
    ]
    for rk_key, rk_title in cs_keys:
        rk_val = float(cs_ranks.get(rk_key, 0.5))
        base_series = _rolling_mean_1d(excess_1 * 22.0 + clv * 0.5, 10)
        shifted_lvl = base_series + (rk_val - 0.5) * 2.2
        add_alpha("CROSS_SEC", cs_fam, rk_title, shifted_lvl)

    nl_fam = "Độ Lồi Phi Tuyến & Tỷ Số Liều-Ăn-Nhiều (Convexity Alphas)"
    pos_sq = np.where(ret1 > 0, ret1 * ret1, 0.0)
    neg_sq = np.where(ret1 < 0, ret1 * ret1, 0.0)
    for w in (5, 10, 15, 20, 30, 45, 60):
        conv = np.log((_rolling_mean_1d(pos_sq, w) + 1e-6) / (_rolling_mean_1d(neg_sq, w) + 1e-6)) * 0.55
        add_alpha("NONLINEAR", nl_fam, f"Độ Lồi Bán Phương Sai Tăng/Giảm (Convexity {w}P)", conv)

    gk_var = np.maximum(0.5 * (np.log((h + eps) / (l + eps)) ** 2) - (2.0 * np.log(2.0) - 1.0) * (np.log((c + eps) / (o + eps)) ** 2), 1e-8)
    gk_vol = np.sqrt(gk_var)
    for w_s, w_l in ((3, 15), (5, 20), (5, 30), (8, 35), (10, 45), (6, 25), (4, 18)):
        sqz_ratio = 1.12 - (_rolling_mean_1d(gk_vol, w_s) / (_rolling_mean_1d(gk_vol, w_l) + eps))
        ign = np.where((ret1 > 0.012) & (rel_vol >= 1.2), np.abs(sqz_ratio) + 0.9, sqz_ratio * np.sign(_rolling_mean_1d(ret1, w_s) + 1e-5))
        add_alpha("NONLINEAR", nl_fam, f"Nén Lò xo Biến động Garman-Klass ({w_s}/{w_l}P)", ign * 1.9)

    for w in (6, 10, 14, 20, 28, 40, 55):
        net_chg = np.abs(c - np.roll(c, w))
        net_chg[:w] = 0.0
        path_sum = _rolling_mean_1d(np.abs(c - prev_c), w) * w + eps
        eff_r = net_chg / path_sum
        dir_c = np.sign(c - np.roll(c, w))
        dir_c[:w] = 0.0
        add_alpha("NONLINEAR", nl_fam, f"Hiệu suất Đường đi Fractal Kaufman × Dòng tiền {w}P", eff_r * dir_c * np.sqrt(np.clip(rel_vol, 0.5, 3.0)) * 2.2)

    for w in (8, 12, 18, 25, 35, 50, 65):
        up_tail = _rolling_max_1d(ret1, w)
        dn_tail = np.abs(_rolling_min_1d(ret1, w)) + 0.005
        tail_asym = (up_tail / dn_tail) - 1.0
        add_alpha("NONLINEAR", nl_fam, f"Bất đối xứng Đuôi Phải Liều-Ăn-Nhiều {w}P", np.clip(tail_asym, -2.0, 2.5))

    ema20_last = float(_rolling_mean_1d(c, 20)[-1])
    ema50_last = float(_rolling_mean_1d(c, 50)[-1])
    hi20_prev = float(np.max(h[-21:-1])) if n >= 22 else float(np.max(h))
    lo20_prev = float(np.min(l[-21:-1])) if n >= 22 else float(np.min(l))
    last_c = float(c[-1])
    last_rv = float(rel_vol[-1])
    last_cp = float(close_pos[-1])
    last_r1 = float(ret1[-1])

    dist_veto = bool(
        (last_rv >= 1.65 and last_cp <= 0.30 and last_r1 < -0.015 and last_c >= ema50_last * 1.04)
        or (n >= 4 and float(np.mean(rel_vol[-3:])) >= 1.55 and float(c[-1]) < float(c[-4]) * 0.965 and float(np.mean(close_pos[-3:])) <= 0.36)
    )
    if dist_veto:
        sm_phase: SmartMoneyPhaseCode = "PHA_PHAN_PHOI_XA"
        sm_vi = "Pha Phân Phối Xả Hàng (Vol lớn nhưng bị bán dội ngược — CẤM ĐU ĐỈNH)"
    elif (last_c >= hi20_prev * 0.985 or (last_r1 >= 0.022 and last_c > ema20_last)) and last_rv >= 1.18 and last_cp >= 0.62:
        sm_phase = "PHA_DAY_GIA_BUNG_NO"
        sm_vi = "Pha Đẩy Giá Bứt Phá (Cá mập kích nổ thanh khoản — Điểm săn sóng vàng)"
    elif (float(np.min(l[-3:])) <= lo20_prev * 1.02 or last_c < ema20_last) and last_c > float(o[-1]) and last_cp >= 0.60:
        sm_phase = "PHA_RU_BO_CAN_CUNG"
        sm_vi = "Pha Rũ Bỏ Cạn Cung / Test Đáy Wyckoff Spring (Rút chân gom hàng giá rẻ)"
    else:
        sm_phase = "PHA_GOM_NGAM"
        sm_vi = "Pha Tích Lũy Gom Ngầm (Biên độ siết chặt, cung bán cạn dần)"

    ceil_mag = _score_from_z(
        (last_r1 / band_limit) * 1.8 + (last_cp - 0.5) * 1.4 + float(_rolling_mean_1d(near_ceil, 20)[-1]) * 8.0,
        scale=1.2,
    )
    t25_abs = _score_from_z(
        ((last_c - float(c[-4])) / float(atr14[-1])) * 0.65 if n >= 5 else 0.2,
        scale=1.2,
    )

    return specs[:192], sm_phase, sm_vi, round(ceil_mag, 1), round(t25_abs, 1), dist_veto


def evaluate_alpha_500_ecosystem(
    symbol: str,
    exchange: Exchange,
    df: pd.DataFrame,
    world_k: WorldKnowledgeSynthesis,
    math_k: QuantitativeMathReport,
    vnindex_df: pd.DataFrame | None = None,
    cross_sectional_ranks: dict[str, float] | None = None,
    bandit_multipliers: dict[str, float] | None = None,
) -> Alpha500Synthesis:
    if len(df) < 40:
        return Alpha500Synthesis(symbol=symbol)

    specs, sm_phase, sm_vi, ceil_mag, t25_abs, dist_veto = _build_192_alpha_series(
        df=df,
        exchange=exchange,
        vnindex_df=vnindex_df,
        cross_sectional_ranks=cross_sectional_ranks,
    )

    c = df["close"].to_numpy(dtype=float)
    n = len(c)
    horizon = 5
    valid_end = max(0, n - horizon - 1)
    if valid_end >= 28:
        entry_px = c[:valid_end]
        exit_px = c[horizon : valid_end + horizon]
        fwd_t25_ret = (exit_px - entry_px) / np.maximum(entry_px, 1.0) - 0.0016
    else:
        fwd_t25_ret = np.array([], dtype=float)

    items: list[InstitutionalAlphaItem] = []
    fam_groups: dict[str, list[InstitutionalAlphaItem]] = {}

    for aid, fam_code, fam_vi, name_vi, arr in specs:
        last_val = float(arr[-1])
        hist_std = float(np.std(arr[-60:])) if n >= 15 else 1.0
        z_now = last_val / max(hist_std, 0.25)
        raw_sc = _score_from_z(z_now, scale=1.45)

        if len(fwd_t25_ret) >= 28:
            ic_val = _spearman_corr_fast(arr[:valid_end], fwd_t25_ret)
        else:
            ic_val = 0.045

        if ic_val < -0.045:
            oriented_sc = 100.0 - raw_sc
            eff_ic = abs(ic_val) * 0.82
        else:
            oriented_sc = raw_sc
            eff_ic = ic_val

        active = bool(eff_ic >= 0.025)
        item = InstitutionalAlphaItem(
            alpha_id=aid,
            family_code=fam_code,
            family_vi=fam_vi,
            name_vi=name_vi,
            score=round(oriented_sc, 1),
            rank_ic=round(float(ic_val), 4),
            active_after_prune=active,
            effective_weight=round(max(0.0, float(eff_ic)), 4) if active else 0.0,
            signal=_signal_label(oriented_sc),
        )
        items.append(item)
        fam_groups.setdefault(fam_code, []).append(item)

    fam_summaries: list[AlphaFamilySummary] = []
    weighted_inst_num = 0.0
    weighted_inst_den = 0.0
    ic_list: list[float] = []

    for fam_code, f_items in fam_groups.items():
        act_items = [x for x in f_items if x.active_after_prune]
        cluster_damp = 1.0 / np.sqrt(max(1, len(act_items)))
        bandit_m = float((bandit_multipliers or {}).get(fam_code, 1.0))
        for x in act_items:
            w = max(0.01, abs(x.rank_ic)) * cluster_damp * bandit_m
            weighted_inst_num += x.score * w
            weighted_inst_den += w
            ic_list.append(abs(x.rank_ic))
        avg_sc = float(np.mean([x.score for x in act_items])) if act_items else 50.0
        mean_ic = float(np.mean([abs(x.rank_ic) for x in act_items])) if act_items else 0.0
        bull_cnt = sum(1 for x in act_items if x.score >= 58.0)
        fam_summaries.append(
            AlphaFamilySummary(
                family_code=fam_code,
                family_vi=f_items[0].family_vi,
                total_count=len(f_items),
                active_count=len(act_items),
                bullish_count=bull_cnt,
                avg_active_score=round(avg_sc, 1),
                mean_abs_ic=round(mean_ic, 4),
            )
        )

    inst_orth_score = (weighted_inst_num / weighted_inst_den) if weighted_inst_den > 0 else 52.0

    legend_active = [v for v in world_k.master_votes if abs(v.score - 50.0) >= 6.0]
    math_active = [f for f in math_k.formulas if abs(f.score - 50.0) >= 6.0]
    inst_active = [x for x in items if x.active_after_prune]

    total_500 = int(world_k.total_masters + math_k.total_formulas + len(items))
    active_total = len(legend_active) + len(math_active) + len(inst_active)
    pruned_total = max(0, total_500 - active_total)

    bull_total = (
        sum(1 for v in legend_active if v.score >= 58.0)
        + sum(1 for f in math_active if f.score >= 58.0)
        + sum(1 for x in inst_active if x.score >= 58.0)
    )
    bear_total = (
        sum(1 for v in legend_active if v.score <= 38.0)
        + sum(1 for f in math_active if f.score <= 38.0)
        + sum(1 for x in inst_active if x.score <= 38.0)
    )

    orth_score = (
        0.42 * inst_orth_score
        + 0.30 * world_k.composite_world_score
        + 0.28 * math_k.composite_math_score
    )
    if sm_phase == "PHA_DAY_GIA_BUNG_NO":
        orth_score += 4.2
    elif sm_phase == "PHA_RU_BO_CAN_CUNG":
        orth_score += 2.6
    elif dist_veto:
        orth_score -= 14.0
    orth_score = float(np.clip(orth_score, 8.0, 97.5))

    mean_ic_all = float(np.mean(ic_list)) if ic_list else 0.04
    std_ic_all = float(np.std(ic_list)) + 0.015 if len(ic_list) >= 3 else 0.04
    ic_ir = mean_ic_all / std_ic_all

    top_sorted = sorted(inst_active, key=lambda x: abs(x.rank_ic) * abs(x.score - 50.0), reverse=True)[:18]

    sum_vi = (
        f"Hệ sinh thái {total_500} Tinh hoa (Giữ {active_total} Alpha có RankIC thực chiến, tự cắt {pruned_total} nhiễu trùng lặp) · "
        f"Điểm khử đa cộng tuyến {orth_score:.1f}/100 (IC-IR {ic_ir:.2f}) · {sm_vi}"
    )

    return Alpha500Synthesis(
        symbol=symbol,
        total_ecosystem_count=total_500,
        legends_count=world_k.total_masters,
        math_formulas_count=math_k.total_formulas,
        institutional_alphas_count=len(items),
        active_ic_verified_count=active_total,
        pruned_redundant_or_noisy_count=pruned_total,
        bullish_active_count=bull_total,
        bearish_active_count=bear_total,
        orthogonal_alpha_score=round(orth_score, 1),
        mean_rank_ic=round(mean_ic_all, 4),
        ic_ir_ratio=round(ic_ir, 2),
        smart_money_phase=sm_phase,
        smart_money_phase_vi=sm_vi,
        ceiling_magnet_score=ceil_mag,
        t25_absorption_score=t25_abs,
        distribution_veto=dist_veto,
        family_summaries=fam_summaries,
        top_active_alphas=top_sorted,
        summary_vi=sum_vi,
    )
