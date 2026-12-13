from datetime import datetime
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.models import Exchange
from backend.core.vn_rules import ICT_TZ, round_price_to_tick
from backend.quant.pillars.regime_gate import (
    GLOBAL_MARKET_REGIME_GATE,
    MarketRegimeGateResult,
)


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
    regime_gate: MarketRegimeGateResult | None = None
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
    hose_turnover_vs_ma20_override: float | None = None,
    usdvnd_10d_roc_pct: float = 0.0,
    foreign_5d_net_vnd: float = 0.0,
    upcom_morning_turnover_billion_vnd: float = 200.0,
) -> AllWeatherDispatchReport:
    excluded = {s.upper() for s in (excluded_symbols or set())}
    exch_lookup = {s: meta_by_symbol.get(s, (Exchange.HOSE, s, ""))[0] for s in bars_by_symbol if s != "VNINDEX"}

    gate_res = GLOBAL_MARKET_REGIME_GATE.evaluate(
        bars_by_symbol=bars_by_symbol,
        vnindex_df=vnindex_df,
        exchange_by_symbol=exch_lookup,
        hose_turnover_vs_ma20_override=hose_turnover_vs_ma20_override,
        usdvnd_10d_roc_pct=usdvnd_10d_roc_pct,
        foreign_5d_net_vnd=foreign_5d_net_vnd,
        upcom_morning_turnover_billion_vnd=upcom_morning_turnover_billion_vnd,
    )

    above20 = 0
    oversold_rsi2_cnt = 0
    total_valid = 0
    adtv_by_sym: dict[str, float] = {}
    sector_flows: dict[str, list[float]] = {}

    for sym, df in bars_by_symbol.items():
        if sym == "VNINDEX" or len(df) < 35:
            continue
        c = df["close"].to_numpy(dtype=float)
        v = df["volume"].to_numpy(dtype=float)
        ema20 = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
        total_valid += 1
        if c[-1] >= ema20:
            above20 += 1
        if compute_rsi_fast(c, 2) <= 16.0:
            oversold_rsi2_cnt += 1
        adtv20 = float(np.mean(c[-20:] * v[-20:]))
        adtv_by_sym[sym.upper()] = adtv20
        sec_n = meta_by_symbol.get(sym, (Exchange.HOSE, sym, "Cổ phiếu VN"))[2] or "Cổ phiếu VN"
        r5_flow = ((c[-1] / max(1.0, c[-6])) - 1.0) * (float(v[-1]) / max(1.0, float(np.mean(v[-20:]))))
        sector_flows.setdefault(sec_n, []).append(float(r5_flow))

    sorted_sectors = sorted(sector_flows.keys(), key=lambda s_k: float(np.mean(sector_flows[s_k])), reverse=True)
    sector_rank_map = {sec_k: idx_s + 1 for idx_s, sec_k in enumerate(sorted_sectors)}
    sorted_adtv_syms = sorted(adtv_by_sym.keys(), key=lambda k_s: adtv_by_sym[k_s], reverse=True)
    top30_largecaps = set(sorted_adtv_syms[:30])

    breadth20 = (above20 / max(1, total_valid)) * 100.0
    vni_5d = 0.0
    if vnindex_df is not None and len(vnindex_df) >= 7:
        vc = vnindex_df["close"].to_numpy(dtype=float)
        vni_5d = (vc[-1] / max(1.0, vc[-6]) - 1.0) * 100.0

    if gate_res.regime_code == "BULL_EXPANSION":
        w_code: WeatherSeasonCode = "SEASON_1_BULL_BREAKOUT"
        w_title = f"MÙA 1: {gate_res.regime_title_vi}"
        weapon_vi = "Mở 100% hạn mức: Đánh Vượt Đỉnh Breakout + Pullback EMA20 + Pháo CW <= 12% NAV"
    elif gate_res.regime_code == "PANIC_CAPITULATION":
        w_code = "SEASON_4_PANIC_V_BOUNCE"
        w_title = f"MÙA 4: {gate_res.regime_title_vi}"
        weapon_vi = "Đóng băng Xu hướng: Chỉ bắt đáy hoảng loạn Connors RSI(2) <= 10 kèm nến rút chân Vol lớn rổ Top-30 ADTV >= 80 tỷ"
    elif gate_res.regime_code == "DISTRIBUTION_DEFENSIVE":
        w_code = "SEASON_3_RED_MEAN_REVERSION"
        w_title = f"MÙA 3: {gate_res.regime_title_vi}"
        weapon_vi = "Phòng thủ Chặt: Hạ trần <= 25% NAV, siết Chandelier 1.20x ATR, ngừng toàn bộ mô hình xu hướng"
    else:
        w_code = "SEASON_2_SIDEWAYS_ROTATION"
        w_title = f"MÙA 2: {gate_res.regime_title_vi}"
        weapon_vi = "Chỉ mở Pullback EMA20 / VSA No Supply ở 2 nhóm ngành dẫn đầu dòng tiền · Cấm mua đuổi >+1.5%/3D · Trần 50% NAV"

    picks: list[AllWeatherSignalPick] = []
    eff_cap = max(budget_vnd, 120_000.0)
    now_ict = datetime.now(tz=ICT_TZ)
    today_d = now_ict.date()
    cur_mins = now_ict.hour * 60 + now_ict.minute
    if 555 <= cur_mins <= 690:
        elapsed_tr_mins = float(max(20, cur_mins - 555))
    elif 690 < cur_mins < 780:
        elapsed_tr_mins = 135.0
    elif 780 <= cur_mins <= 885:
        elapsed_tr_mins = float(135 + max(5, cur_mins - 780))
    else:
        elapsed_tr_mins = 240.0
    intraday_vol_scale = 240.0 / max(24.0, min(240.0, elapsed_tr_mins))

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

        val20 = adtv_by_sym.get(sym.upper(), float(np.mean(c[-20:] * v[-20:])))
        if val20 < 900_000_000.0 and len(bars_by_symbol) > 25:
            continue

        exch, comp_name, sec_name = meta_by_symbol.get(sym, (Exchange.HOSE, sym, "Cổ phiếu VN"))
        sec_rank = sector_rank_map.get(sec_name or "Cổ phiếu VN", 99)
        rsi2 = compute_rsi_fast(c, 2)
        rsi14 = compute_rsi_fast(c, 14)
        ema20 = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(pd.Series(c).ewm(span=50, adjust=False).mean().iloc[-1])
        ema100 = float(pd.Series(c).ewm(span=100, adjust=False).mean().iloc[-1])
        vol_ma20 = float(np.mean(v[-20:])) + 1.0
        is_today_bar = False
        if "ts" in df.columns and len(df) > 0:
            try:
                is_today_bar = pd.to_datetime(df["ts"].iloc[-1]).date() == today_d
            except Exception:
                is_today_bar = False
        eff_last_vol = float(v[-1]) * (intraday_vol_scale if (is_today_bar and now_ict.weekday() < 5 and cur_mins < 885) else 1.0)
        rel_v = float(eff_last_vol / vol_ma20)
        tr14 = np.maximum(
            h[-14:] - l[-14:],
            np.maximum(np.abs(h[-14:] - c[-15:-1]), np.abs(l[-14:] - c[-15:-1])),
        )
        atr14 = float(np.mean(tr14))
        atr_pct = atr14 / max(1.0, last_px) * 100.0
        rng_last = max(1.0, float(h[-1] - l[-1]))
        clv = (last_px - float(l[-1])) / rng_last
        lower_wick = min(float(o[-1]), last_px) - float(l[-1])
        is_hammer_hv = bool((lower_wick >= 0.35 * rng_last or clv >= 0.62) and clv >= 0.52 and rel_v >= 1.10)
        ret_1d = (last_px / max(1.0, c[-2]) - 1.0) * 100.0
        ret_3d = (last_px / max(1.0, c[-4]) - 1.0) * 100.0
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
        if gate_res.regime_code in ("PANIC_CAPITULATION", "DISTRIBUTION_DEFENSIVE"):
            ok_panic, _ = GLOBAL_MARKET_REGIME_GATE.validate_candidate_entry(
                gate=gate_res,
                strategy_type="CONNORS_PANIC_HAMMER",
                exchange=exch,
                chase_3d_pct=ret_3d,
                sector_rank=sec_rank,
                rsi_2=rsi2,
                is_hammer_high_vol=is_hammer_hv,
                adtv20_vnd=val20,
                is_top30_largecap=(sym.upper() in top30_largecaps),
            )
            if ok_panic:
                eng = "CONNORS_RSI2_SPRING"
                eng_vi = "Bắt Đáy Hoảng Loạn Connors RSI(2) <= 10 Rút Chân Vol Lớn (Top-30 Vốn Hóa ADTV >= 80 Tỷ)"
                aw_score = 80.0 + (10.0 - rsi2) * 1.2 + min(10.0, rel_v * 2.5)
        elif gate_res.regime_code == "SIDEWAYS_SELECTIVE":
            vsa_no_supply_or_pullback = bool(
                last_px >= ema50 * 0.97
                and abs(last_px - ema20) / max(1.0, ema20) <= 0.032
                and (rel_v <= 0.85 or (clv >= 0.52 and rsi2 <= 32.0))
                and ret_3d <= gate_res.max_chase_3d_pct
            )
            ok_sw, _ = GLOBAL_MARKET_REGIME_GATE.validate_candidate_entry(
                gate=gate_res,
                strategy_type="PULLBACK_VSA",
                exchange=exch,
                chase_3d_pct=ret_3d,
                sector_rank=sec_rank,
                rsi_2=rsi2,
                is_hammer_high_vol=is_hammer_hv,
                adtv20_vnd=val20,
                is_top30_largecap=(sym.upper() in top30_largecaps),
            )
            if ok_sw and vsa_no_supply_or_pullback:
                eng = "RANGE_POCKET_SWING"
                eng_vi = f"Pullback EMA20 / VSA No Supply (Ngành Top #{sec_rank} · Không Mua Đuổi)"
                aw_score = 72.0 + (32.0 - min(32.0, rsi2)) * 0.4 + clv * 8.0
        else:
            if (
                is_structural_ok
                and rsi2 <= 18.0
                and rsi14 <= 48.0
                and (last_px <= bb_lower * 1.025 or clv >= 0.42 or last_px > o[-1])
                and ret_5d >= -11.5
            ):
                eng = "CONNORS_RSI2_SPRING"
                eng_vi = "Bắt Đáy Lò Xo Larry Connors RSI(2) Cực Quá Bán & Rút Chân"
                aw_score = 72.0 + (18.0 - rsi2) * 0.85 + (6.5 if clv >= 0.50 else 0.0) + (4.5 if last_px >= ema50 * 0.96 else 0.0)
            elif (
                last_px >= ema20 * 0.99
                and ema20 >= ema50 * 0.985
                and rel_v >= 1.25
                and last_px > o[-1]
                and 45.0 <= rsi14 <= 74.0
                and ret_3d <= gate_res.max_chase_3d_pct + 2.0
            ):
                eng = "MOMENTUM_IGNITION" if ret_1d >= 2.2 else "RANGE_POCKET_SWING"
                eng_vi = "Kích Nổ Xung Lực Breakout Thuận Sóng" if eng == "MOMENTUM_IGNITION" else "Pocket Pivot Tích Lũy Băng Chuyền"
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
                        f"Đích T+2.5 +{q_gain:.1f}% (Gồng mở rộng tới {r_tp:,.0f}đ)."
                    ),
                )
            )

    picks.sort(key=lambda x: x.all_weather_score, reverse=True)
    mandate = gate_res.rationale_vi
    return AllWeatherDispatchReport(
        weather_code=w_code,
        weather_title_vi=w_title,
        active_weapon_vi=weapon_vi,
        breadth_above_ema20_pct=round(breadth20, 1),
        never_idle_mandate_vi=mandate,
        regime_gate=gate_res,
        top_picks=picks[:8],
    )
