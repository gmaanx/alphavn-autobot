import hashlib
from datetime import datetime
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from backend.core.models import Exchange
from backend.core.vn_rules import ICT_TZ, calculate_price_limits, round_price_to_tick, to_ict
from backend.quant.features import FEATURE_COLUMNS, build_forward_labels, build_shifted_feature_frame, compute_causal_indicators
from backend.quant.model import WalkForwardLGBMModel


class SignalFactorContribution(BaseModel):
    factor_key: str
    label: str
    raw_value: float
    normalized_score: float = Field(ge=0.0, le=100.0)
    weight: float = Field(ge=0.0, le=1.0)
    weighted_points: float
    rationale: str


class AlphaSignal(BaseModel):
    symbol: str
    exchange: Exchange
    as_of: datetime
    action: Literal["BUY", "HOLD", "AVOID"]
    conviction_score: float = Field(ge=0.0, le=100.0)
    ml_probability: float = Field(ge=0.0, le=1.0)
    deterministic_score: float = Field(ge=0.0, le=100.0)
    entry_price_vnd: float = Field(gt=0)
    stop_loss_vnd: float = Field(gt=0)
    take_profit_vnd: float = Field(gt=0)
    risk_reward_ratio: float = Field(ge=0.0)
    atr_vnd: float = Field(gt=0)
    ema_20_vnd: float = Field(gt=0)
    ema_50_vnd: float = Field(gt=0)
    rsi_14: float = Field(ge=0.0, le=100.0)
    rel_volume: float = Field(ge=0.0)
    regime_hash: str
    factor_breakdown: list[SignalFactorContribution] = Field(default_factory=list)


def _clamp(val: float, low: float = 0.0, high: float = 100.0) -> float:
    return float(max(low, min(high, val)))


def _safe_float(val: object, fallback: float = 0.0) -> float:
    try:
        num = float(val)
        return num if np.isfinite(num) else fallback
    except (TypeError, ValueError):
        return fallback


def score_deterministic_factors(row: pd.Series) -> tuple[float, list[SignalFactorContribution]]:
    mtf = _safe_float(row.get("mtf_trend_alignment"), 0.0)
    mtf_score = _clamp((mtf + 1.0) * 50.0)

    ema20_slope = _safe_float(row.get("ema_20_slope"), 0.0)
    breakout = _safe_float(row.get("breakout_distance_20"), -0.5)
    donchian = _safe_float(row.get("donchian_pos_20"), 0.5)
    momentum_raw = 0.45 * np.tanh(ema20_slope * 0.7) + 0.35 * np.tanh((breakout + 0.3) * 0.8) + 0.20 * (donchian * 2.0 - 1.0)
    momentum_score = _clamp((float(momentum_raw) + 1.0) * 50.0)

    rel_vol = _safe_float(row.get("rel_volume_ratio"), 1.0)
    body_sign = 1.0 if _safe_float(row.get("candle_body_to_range"), 0.0) >= 0 else 0.45
    vol_score = _clamp(35.0 + (min(rel_vol, 3.0) - 0.8) * 28.0 * body_sign)

    rsi_norm = _safe_float(row.get("rsi_14_norm"), 0.0)
    macd_norm = _safe_float(row.get("macd_hist_norm"), 0.0)
    rsi_div = _safe_float(row.get("rsi_divergence_proxy"), 0.0)
    macd_div = _safe_float(row.get("macd_divergence_proxy"), 0.0)
    sweet_rsi = 1.0 - abs(rsi_norm - 0.22) * 1.4
    osc_raw = 0.35 * sweet_rsi + 0.35 * float(np.tanh(macd_norm * 1.2)) + 0.30 * float(np.tanh((rsi_div + macd_div) * 0.6))
    osc_score = _clamp((osc_raw + 1.0) * 50.0)

    atr_z = _safe_float(row.get("atr_regime_zscore"), 0.0)
    if momentum_score >= 60.0 and rel_vol >= 1.15 and -0.4 <= atr_z <= 1.8:
        vol_regime_score = _clamp(80.0 - max(0.0, atr_z - 1.2) * 14.0)
    else:
        vol_regime_score = _clamp(75.0 - abs(atr_z - 0.25) * 18.0)

    body_ratio = _safe_float(row.get("candle_body_to_range"), 0.0)
    wick_skew = _safe_float(row.get("candle_wick_skew"), 0.0)
    candle_score = _clamp(50.0 + 32.0 * body_ratio + 18.0 * wick_skew)

    specs = [
        (
            "mtf_trend",
            "Xu hướng Đa Khung Thời Gian (EMA 10/20/50/100)",
            mtf,
            mtf_score,
            0.25,
            "Các đường trung bình động xếp lớp tăng giá đồng thuận" if mtf > 0.2 else "Cấu trúc xu hướng giằng co hoặc dưới đường trung bình lớn",
        ),
        (
            "breakout_slope",
            "Độ dốc EMA & Xung lực Vượt Đỉnh 20 Phiên",
            ema20_slope,
            momentum_score,
            0.20,
            "Đường EMA-20 hướng lên mạnh, giá áp sát/vượt vùng cản 20 phiên" if momentum_score >= 60 else "Giá đang tích lũy bên dưới vùng kháng cự 20 phiên",
        ),
        (
            "relative_volume",
            "Đột biến Dòng tiền Khớp lệnh (Relative Volume)",
            rel_vol,
            vol_score,
            0.18,
            f"Thanh khoản bùng nổ ({rel_vol:.2f}x trung bình 20 phiên)" if rel_vol >= 1.2 else f"Thanh khoản ở mức trung bình/thấp ({rel_vol:.2f}x TB 20 phiên)",
        ),
        (
            "oscillator_divergence",
            "Động lượng & Phân kỳ RSI / MACD",
            macd_norm,
            osc_score,
            0.17,
            "Xung lực MACD/RSI tích cực, chưa rơi vào vùng quá mua" if osc_score >= 58 else "Động lượng trung tính hoặc đang chững lại",
        ),
        (
            "volatility_regime",
            "Độ ổn định Biên độ Biến động ATR",
            atr_z,
            vol_regime_score,
            0.10,
            "Biên độ dao động ổn định, dễ đặt điểm cắt lỗ chặt" if vol_regime_score >= 55 else "Biến động biên độ rộng, cần giảm khối lượng để giữ an toàn",
        ),
        (
            "candle_structure",
            "Cấu trúc Thân Nến & Lực Rút Chân Cầu Đỡ",
            body_ratio,
            candle_score,
            0.10,
            "Thân nến đóng cửa khỏe kèm bóng dưới rút chân cầu đỡ" if candle_score >= 58 else "Có bóng nến trên cản giá hoặc thân nến lưỡng lự",
        ),
    ]

    breakdown: list[SignalFactorContribution] = []
    total_score = 0.0
    for key, label, raw_val, norm_val, weight, rationale in specs:
        pts = norm_val * weight
        total_score += pts
        breakdown.append(
            SignalFactorContribution(
                factor_key=key,
                label=label,
                raw_value=round(raw_val, 4),
                normalized_score=round(norm_val, 2),
                weight=weight,
                weighted_points=round(pts, 2),
                rationale=rationale,
            )
        )
    return _clamp(total_score), breakdown


def build_signal_from_row(
    symbol: str,
    exchange: Exchange,
    as_of: datetime,
    reference_close_vnd: float,
    feature_row: pd.Series,
    ml_probability: float,
    ml_fitted: bool = True,
    stop_atr_mult: float = 2.0,
    tp_atr_mult: float = 3.6,
    buy_threshold: float = 65.0,
) -> AlphaSignal:
    det_score, breakdown = score_deterministic_factors(feature_row)
    mtf_val = _safe_float(feature_row.get("mtf_trend_alignment"), 0.0)
    rsi_raw = _clamp(_safe_float(feature_row.get("rsi_14_raw"), 50.0))
    if mtf_val < 0.0:
        det_score = det_score * 0.78
    if rsi_raw > 74.0:
        det_score = det_score - (rsi_raw - 74.0) * 1.2
    det_score = _clamp(det_score)

    ml_score = _clamp(ml_probability * 100.0)
    conviction = 0.55 * det_score + 0.45 * ml_score if ml_fitted else det_score
    conviction = round(_clamp(conviction), 2)

    entry_px = round_price_to_tick(reference_close_vnd, exchange, direction="nearest")
    raw_atr = _safe_float(feature_row.get("atr_14_raw"), entry_px * 0.022)
    atr_vnd = max(entry_px * 0.008, raw_atr)

    raw_stop = max(entry_px * 0.70, entry_px - stop_atr_mult * atr_vnd)
    stop_px = round_price_to_tick(raw_stop, exchange, direction="down")
    if stop_px >= entry_px:
        limits = calculate_price_limits(entry_px, exchange)
        stop_px = max(limits.floor_price, round_price_to_tick(entry_px * 0.96, exchange, direction="down"))

    raw_tp = entry_px + tp_atr_mult * atr_vnd
    tp_px = round_price_to_tick(raw_tp, exchange, direction="up")

    risk_per_share = max(1.0, entry_px - stop_px)
    reward_per_share = max(0.0, tp_px - entry_px)
    rr_ratio = round(reward_per_share / risk_per_share, 2)

    if conviction >= buy_threshold and rr_ratio >= 1.4 and mtf_val >= 0.15 and rsi_raw <= 74.0:
        action: Literal["BUY", "HOLD", "AVOID"] = "BUY"
    elif conviction >= 45.0 and mtf_val >= -0.25:
        action = "HOLD"
    else:
        action = "AVOID"

    ema_20 = _safe_float(feature_row.get("ema_20_raw"), entry_px)
    ema_50 = _safe_float(feature_row.get("ema_50_raw"), entry_px)
    rsi_14 = _clamp(_safe_float(feature_row.get("rsi_14_raw"), 50.0))
    rel_vol = max(0.0, _safe_float(feature_row.get("rel_volume_ratio"), 1.0))

    ict_ts = to_ict(as_of)
    regime_fingerprint = (
        f"{symbol.upper()}|{ict_ts.strftime('%Y-%m-%d')}|"
        f"{int(conviction // 5)}|{int(round(_safe_float(feature_row.get('mtf_trend_alignment'), 0.0) * 4))}|"
        f"{int(round(_safe_float(feature_row.get('atr_regime_zscore'), 0.0)))}"
    )
    regime_hash = hashlib.sha256(regime_fingerprint.encode("utf-8")).hexdigest()[:16]

    return AlphaSignal(
        symbol=symbol.upper(),
        exchange=exchange,
        as_of=ict_ts,
        action=action,
        conviction_score=conviction,
        ml_probability=round(_clamp(ml_probability, 0.0, 1.0), 4),
        deterministic_score=round(det_score, 2),
        entry_price_vnd=entry_px,
        stop_loss_vnd=stop_px,
        take_profit_vnd=tp_px,
        risk_reward_ratio=rr_ratio,
        atr_vnd=round(atr_vnd, 2),
        ema_20_vnd=round(ema_20, 2),
        ema_50_vnd=round(ema_50, 2),
        rsi_14=round(rsi_14, 2),
        rel_volume=round(rel_vol, 2),
        regime_hash=regime_hash,
        factor_breakdown=breakdown,
    )


class EnsembleSignalEngine:
    def __init__(
        self,
        horizon_bars: int = 7,
        round_trip_friction_pct: float = 0.0016,
        stop_atr_mult: float = 2.0,
        tp_atr_mult: float = 3.6,
        buy_threshold: float = 65.0,
    ) -> None:
        self.horizon_bars = horizon_bars
        self.round_trip_friction_pct = round_trip_friction_pct
        self.stop_atr_mult = stop_atr_mult
        self.tp_atr_mult = tp_atr_mult
        self.buy_threshold = buy_threshold

    def generate_latest_signal(
        self,
        df: pd.DataFrame,
        symbol: str,
        exchange: Exchange = Exchange.HOSE,
    ) -> AlphaSignal | None:
        if len(df) < 35:
            return None
        shifted_train_df = build_shifted_feature_frame(df, shift_bars=1)
        labels = build_forward_labels(
            shifted_train_df,
            horizon_bars=self.horizon_bars,
            round_trip_friction_pct=self.round_trip_friction_pct,
        )
        purge_cutoff = max(0, len(shifted_train_df) - self.horizon_bars)
        model = WalkForwardLGBMModel()
        if purge_cutoff >= 45:
            model.fit(shifted_train_df.iloc[:purge_cutoff], labels.iloc[:purge_cutoff])

        live_indicators = compute_causal_indicators(df)
        latest_row = live_indicators.iloc[-1]
        latest_x = live_indicators.iloc[[-1]][FEATURE_COLUMNS]
        ml_prob = float(model.predict_proba_up(latest_x)[0])

        raw_ts = latest_row["ts"]
        as_of_dt = raw_ts.to_pydatetime() if hasattr(raw_ts, "to_pydatetime") else datetime.now(tz=ICT_TZ)

        return build_signal_from_row(
            symbol=symbol,
            exchange=exchange,
            as_of=as_of_dt,
            reference_close_vnd=float(latest_row["close"]),
            feature_row=latest_row,
            ml_probability=ml_prob,
            ml_fitted=model.is_fitted,
            stop_atr_mult=self.stop_atr_mult,
            tp_atr_mult=self.tp_atr_mult,
            buy_threshold=self.buy_threshold,
        )
