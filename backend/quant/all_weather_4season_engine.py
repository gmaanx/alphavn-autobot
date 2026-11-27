from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.models import Exchange
from backend.core.vn_rules import round_price_to_tick


WeatherSeasonCode = Literal[
    "SEASON_1_BULL_BREAKOUT",
    "SEASON_2_SIDEWAYS_ROTATION",
    "SEASON_3_RED_MEAN_REVERSION",
    "SEASON_4_PANIC_V_BOUNCE",
]


class AllWeatherSignalPick(BaseModel):
    symbol: str
    company_name: str
    exchange: Exchange
    sector: str
    strategy_engine: Literal[
        "CONNORS_RSI2_SPRING",
        "COUNTER_TREND_LEADER",
        "RANGE_POCKET_SWING",
        "MOMENTUM_IGNITION",
    ]
    strategy_title_vi: str
    entry_price_vnd: float
    stop_loss_vnd: float
    quick_harvest_tp_vnd: float
    runner_tp_vnd: float
    expected_quick_gain_pct: float
    rsi_2: float
    rsi_14: float
    rel_volume: float
    all_weather_score: float
    rationale_vi: str


class AllWeatherDispatchReport(BaseModel):
    weather_code: WeatherSeasonCode
    weather_title_vi: str
    active_weapon_vi: str
    breadth_above_ema20_pct: float
    never_idle_mandate_vi: str
    top_picks: list[AllWeatherSignalPick]


def compute_rsi_fast(closes: np.ndarray, period: int = 2) -> float:
    if len(closes) < period + 2:
        return 50.0
    diffs = np.diff(closes[-(period * 4 + 2) :])
    gains = np.where(diffs > 0, diffs, 0.0)
    losses = np.where(diffs < 0, -diffs, 0.0)
    alpha = 1.0 / float(period)
    avg_g = float(gains[0])
    avg_l = float(losses[0]) + 1e-9
    for idx in range(1, len(gains)):
        avg_g = alpha * float(gains[idx]) + (1.0 - alpha) * avg_g
        avg_l = alpha * float(losses[idx]) + (1.0 - alpha) * avg_l
    rs = avg_g / max(1e-9, avg_l)
    return float(100.0 - (100.0 / (1.0 + rs)))


def evaluate_all_weather_4season_engine(
    bars_by_symbol: dict[str, pd.DataFrame],
    meta_by_symbol: dict[str, tuple[Exchange, str, str]],
    vnindex_df: pd.DataFrame | None = None,
    budget_vnd: float = 300_000.0,
    excluded_symbols: set[str] | None = None,
) -> AllWeatherDispatchReport:
    excluded = {s.upper() for s in (excluded_symbols or set())}
    above20 = 0
    oversold_rsi2_cnt = 0
    total_valid = 0

    for sym, df in bars_by_symbol.items():
        if sym == "VNINDEX" or len(df) < 35:
            continue
        c = df["close"].to_numpy(dtype=float)
        ema20 = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
        total_valid += 1
        if c[-1] >= ema20:
            above20 += 1
        if compute_rsi_fast(c, 2) <= 16.0:
            oversold_rsi2_cnt += 1

    breadth20 = (above20 / max(1, total_valid)) * 100.0
    panic_ratio = (oversold_rsi2_cnt / max(1, total_valid)) * 100.0
    vni_5d = 0.0
    if vnindex_df is not None and len(vnindex_df) >= 7:
        vc = vnindex_df["close"].to_numpy(dtype=float)
        vni_5d = (vc[-1] / max(1.0, vc[-6]) - 1.0) * 100.0

    if breadth20 >= 48.0 and vni_5d >= -0.5:
        w_code: WeatherSeasonCode = "SEASON_1_BULL_BREAKOUT"
        w_title = f"MÙA 1: THUẬN GIÓ ĐẠI SÓNG ({breadth20:.0f}% mã giữ xu hướng tăng)"
        weapon_vi = "Đánh Vượt Đỉnh Momentum + Gồng Lãi >15%..+50% + Pháo Chứng Quyền CW"
    elif panic_ratio >= 38.0 or vni_5d <= -3.2:
        w_code = "SEASON_4_PANIC_V_BOUNCE"
        w_title = f"MÙA 4: RŨ BỎ QUÁ BÁN CỰC ĐỘ ({panic_ratio:.0f}% mã chạm RSI-2 đáy lò xo)"
        weapon_vi = "Bắt Cú Nảy Chữ V Larry Connors RSI(2) < 12 + CW Chiết Khấu Ăn Nhịp Hồi Nhanh +5%..+20%"
    elif breadth20 < 28.0:
        w_code = "SEASON_3_RED_MEAN_REVERSION"
        w_title = f"MÙA 3: THỊ TRƯỜNG ĐỎ / PHÂN HÓA MẠNH (Chỉ {breadth20:.0f}% mã trên EMA20)"
        weapon_vi = "KHÔNG Ủ TIỀN! Chuyển sang Săn Siêu Cổ Ngược Dòng + Bắt Nhịp Hồi Lò Xo RSI(2) Thu Hoạch +3.8%..+8% T+2.5"
    else:
        w_code = "SEASON_2_SIDEWAYS_ROTATION"
        w_title = f"MÙA 2: ĐI NGANG LUÂN CHUYỂN ({breadth20:.0f}% mã trên EMA20)"
        weapon_vi = "Đánh Băng Chuyền Pocket Pivot & Cạn Cung VCP — Chốt Gọn Đảo Vòng 60 Giây"

    picks: list[AllWeatherSignalPick] = []
    eff_cap = max(budget_vnd, 120_000.0)

    for sym, df in bars_by_symbol.items():
        if sym == "VNINDEX" or sym.upper() in excluded or len(df) < 45:
            continue
        c = df["close"].to_numpy(dtype=float)
        o = df["open"].to_numpy(dtype=float)
        h = df["high"].to_numpy(dtype=float)
        l = df["low"].to_numpy(dtype=float)
        v = df["volume"].to_numpy(dtype=float)
        last_px = float(c[-1])
        if last_px < 4_800.0 or last_px * 1.005 > eff_cap * 0.99:
            continue

        val20 = float(np.mean(c[-20:] * v[-20:]))
        if val20 < 900_000_000.0 and len(bars_by_symbol) > 25:
            continue

        exch, comp_name, sec_name = meta_by_symbol.get(sym, (Exchange.HOSE, sym, "Cổ phiếu VN"))
        rsi2 = compute_rsi_fast(c, 2)
        rsi14 = compute_rsi_fast(c, 14)
        ema20 = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(pd.Series(c).ewm(span=50, adjust=False).mean().iloc[-1])
        ema100 = float(pd.Series(c).ewm(span=100, adjust=False).mean().iloc[-1])
        vol_ma20 = float(np.mean(v[-20:])) + 1.0
        rel_v = float(v[-1] / vol_ma20)
        tr14 = np.maximum(
            h[-14:] - l[-14:],
            np.maximum(np.abs(h[-14:] - c[-15:-1]), np.abs(l[-14:] - c[-15:-1])),
        )
        atr14 = float(np.mean(tr14))
        atr_pct = atr14 / max(1.0, last_px) * 100.0
        clv = (last_px - l[-1]) / max(1.0, h[-1] - l[-1])
        ret_1d = (last_px / max(1.0, c[-2]) - 1.0) * 100.0
        ret_5d = (last_px / max(1.0, c[-6]) - 1.0) * 100.0
        lo20 = float(np.min(l[-20:]))
        bb_mid = float(np.mean(c[-20:]))
        bb_std = float(np.std(c[-20:])) + 1.0
        bb_lower = bb_mid - 2.0 * bb_std

        eng: Literal[
            "CONNORS_RSI2_SPRING",
            "COUNTER_TREND_LEADER",
            "RANGE_POCKET_SWING",
            "MOMENTUM_IGNITION",
        ] | None = None
        eng_vi = ""
        aw_score = 0.0

        is_structural_ok = last_px >= ema100 * 0.88 and atr_pct >= 1.45
        if (
            is_structural_ok
            and rsi2 <= 18.0
            and rsi14 <= 48.0
            and (last_px <= bb_lower * 1.025 or clv >= 0.42 or last_px > o[-1])
            and ret_5d >= -11.5
        ):
            eng = "CONNORS_RSI2_SPRING"
            eng_vi = "Bắt Đáy Lò Xo Larry Connors RSI(2) Cực Quá Bán & Rút Chân"
            aw_score = (
                72.0
                + (18.0 - rsi2) * 0.85
                + (6.5 if clv >= 0.50 else 0.0)
                + (4.5 if last_px >= ema50 * 0.96 else 0.0)
                + (5.0 if w_code in ("SEASON_3_RED_MEAN_REVERSION", "SEASON_4_PANIC_V_BOUNCE") else 0.0)
            )
        elif (
            w_code in ("SEASON_2_SIDEWAYS_ROTATION", "SEASON_3_RED_MEAN_REVERSION", "SEASON_4_PANIC_V_BOUNCE")
            and ret_1d >= 1.5
            and ret_5d > vni_5d + 3.0
            and last_px >= ema20
            and rel_v >= 1.30
            and clv >= 0.55
        ):
            eng = "COUNTER_TREND_LEADER"
            eng_vi = "Siêu Cổ Ngược Dòng Thị Trường Đỏ (RS Áp Đảo + Tiền Thật Đẩy Giá)"
            aw_score = 74.0 + min(14.0, (ret_5d - vni_5d) * 1.3) + min(8.0, rel_v * 2.5)
        elif (
            last_px >= ema20 * 0.99
            and ema20 >= ema50 * 0.985
            and rel_v >= 1.25
            and last_px > o[-1]
            and 45.0 <= rsi14 <= 74.0
        ):
            eng = "MOMENTUM_IGNITION" if ret_1d >= 2.2 else "RANGE_POCKET_SWING"
            eng_vi = "Kích Nổ Xung Lực Thuận Xu Hướng" if eng == "MOMENTUM_IGNITION" else "Pocket Pivot Tích Lũy Băng Chuyền"
            aw_score = 68.0 + min(12.0, rel_v * 3.0) + min(10.0, atr_pct * 2.2) + (4.0 if exch != Exchange.HOSE else 0.0)
        elif last_px >= lo20 * 1.01 and rsi2 <= 28.0 and clv >= 0.52 and atr_pct >= 1.8:
            eng = "RANGE_POCKET_SWING"
            eng_vi = "Đánh Biên Hỗ Trợ Hộp Tích Lũy Thu Hoạch Nhanh"
            aw_score = 63.0 + (28.0 - rsi2) * 0.4 + clv * 6.0

        if eng is not None:
            band_convexity_bonus = (
                5.5
                if (exch == Exchange.UPCOM and atr_pct >= 2.2)
                else (3.5 if (exch == Exchange.HNX and atr_pct >= 2.0) else 0.0)
            )
            aw_score += band_convexity_bonus
            sl_mult = 0.952 if eng == "CONNORS_RSI2_SPRING" else 0.945
            sl_px = round_price_to_tick(last_px * sl_mult, exch, direction="down")
            q_mult = 1.055 if exch == Exchange.HOSE else (1.082 if exch == Exchange.HNX else 1.115)
            r_mult = 1.140 if exch == Exchange.HOSE else (1.195 if exch == Exchange.HNX else 1.265)
            q_tp = round_price_to_tick(max(last_px * q_mult, ema20 * 1.015 if eng == "CONNORS_RSI2_SPRING" else last_px * q_mult), exch, direction="up")
            r_tp = round_price_to_tick(last_px * r_mult, exch, direction="up")
            q_gain = (q_tp - last_px) / max(1.0, last_px) * 100.0
            band_tag = " · Biên ±15% UPCOM" if exch == Exchange.UPCOM else (" · Biên ±10% HNX" if exch == Exchange.HNX else "")
            picks.append(
                AllWeatherSignalPick(
                    symbol=sym,
                    company_name=comp_name,
                    exchange=exch,
                    sector=sec_name,
                    strategy_engine=eng,
                    strategy_title_vi=eng_vi,
                    entry_price_vnd=round(last_px, 0),
                    stop_loss_vnd=sl_px,
                    quick_harvest_tp_vnd=q_tp,
                    runner_tp_vnd=r_tp,
                    expected_quick_gain_pct=round(q_gain, 1),
                    rsi_2=round(rsi2, 1),
                    rsi_14=round(rsi14, 1),
                    rel_volume=round(rel_v, 2),
                    all_weather_score=round(min(98.5, aw_score), 1),
                    rationale_vi=(
                        f"{eng_vi}{band_tag} · RSI(2)={rsi2:.1f} · Vol {rel_v:.2f}x · "
                        f"Đích băng chuyền T+2.5 +{q_gain:.1f}% (Gồng mở rộng tới {r_tp:,.0f}đ)."
                    ),
                )
            )

    picks.sort(key=lambda x: x.all_weather_score, reverse=True)
    mandate = (
        "Triết lý Jim Simons & Larry Connors: Cấm ủ tiền chết chờ sóng lớn! "
        "Thị trường xanh đánh Vượt Đỉnh, thị trường đỏ đánh Lò Xo Quá Bán RSI(2) & Cổ Ngược Dòng — quay vòng vốn liên tục mỗi 3 ngày để cán KPI +1.000.000 đ."
    )
    return AllWeatherDispatchReport(
        weather_code=w_code,
        weather_title_vi=w_title,
        active_weapon_vi=weapon_vi,
        breadth_above_ema20_pct=round(breadth20, 1),
        never_idle_mandate_vi=mandate,
        top_picks=picks[:8],
    )
