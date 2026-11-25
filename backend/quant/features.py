import numpy as np
import pandas as pd


FEATURE_COLUMNS: list[str] = [
    "mtf_trend_alignment",
    "ema_20_slope",
    "ema_50_slope",
    "atr_pct",
    "atr_regime_zscore",
    "rel_volume_ratio",
    "breakout_distance_20",
    "donchian_pos_20",
    "rsi_14_norm",
    "macd_hist_norm",
    "rsi_divergence_proxy",
    "macd_divergence_proxy",
    "candle_body_to_range",
    "candle_wick_skew",
    "ret_5_atr_norm",
]


def _wilder_atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    prev_close = close.shift(1)
    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()
    true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    return true_range.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def _causal_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def compute_causal_indicators(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    work = df.sort_values("ts").reset_index(drop=True).copy()
    eps = 1e-8

    close = work["close"].astype(float)
    open_px = work["open"].astype(float)
    high = work["high"].astype(float)
    low = work["low"].astype(float)
    volume = work["volume"].astype(float)

    ema_10 = close.ewm(span=10, min_periods=10, adjust=False).mean()
    ema_20 = close.ewm(span=20, min_periods=20, adjust=False).mean()
    ema_50 = close.ewm(span=50, min_periods=35, adjust=False).mean()
    ema_100 = close.ewm(span=100, min_periods=50, adjust=False).mean()

    atr_14 = _wilder_atr(high, low, close, period=14)
    atr_safe = atr_14.replace(0.0, np.nan)

    short_align = np.where(ema_10 > ema_20, 1.0, -1.0)
    med_align = np.where(ema_20 > ema_50, 1.0, -1.0)
    long_align = np.where(ema_50 > ema_100, 1.0, -1.0)
    htf_5d_mean = close.rolling(5, min_periods=5).mean()
    htf_20d_mean = close.rolling(20, min_periods=20).mean()
    htf_align = np.where(htf_5d_mean > htf_20d_mean, 1.0, -1.0)

    mtf_trend_alignment = (
        0.30 * pd.Series(short_align, index=work.index)
        + 0.30 * pd.Series(med_align, index=work.index)
        + 0.20 * pd.Series(long_align, index=work.index)
        + 0.20 * pd.Series(htf_align, index=work.index)
    )
    mtf_trend_alignment = mtf_trend_alignment.where(ema_50.notna(), np.nan)

    atr_denom = atr_safe.fillna(close * 0.02)
    ema_20_slope = (ema_20 - ema_20.shift(5)) / (atr_denom + eps)
    ema_50_slope = (ema_50 - ema_50.shift(5)) / (atr_denom + eps)

    atr_pct = atr_14 / (close + eps)
    atr_roll_mean = atr_pct.rolling(60, min_periods=20).mean()
    atr_roll_std = atr_pct.rolling(60, min_periods=20).std().replace(0.0, np.nan)
    atr_regime_zscore = ((atr_pct - atr_roll_mean) / (atr_roll_std + eps)).clip(-4.0, 4.0)

    vol_ma_20 = volume.rolling(20, min_periods=10).mean().replace(0.0, np.nan)
    rel_volume_ratio = (volume / (vol_ma_20 + eps)).clip(0.0, 10.0)

    prior_high_20 = high.shift(1).rolling(20, min_periods=15).max()
    prior_low_20 = low.shift(1).rolling(20, min_periods=15).min()
    breakout_distance_20 = ((close - prior_high_20) / (atr_denom + eps)).clip(-6.0, 6.0)
    donchian_pos_20 = ((close - prior_low_20) / ((prior_high_20 - prior_low_20) + eps)).clip(0.0, 1.5)

    rsi_14 = _causal_rsi(close, period=14)
    rsi_14_norm = (rsi_14 - 50.0) / 50.0

    ema_12 = close.ewm(span=12, min_periods=12, adjust=False).mean()
    ema_26 = close.ewm(span=26, min_periods=26, adjust=False).mean()
    macd_line = ema_12 - ema_26
    macd_signal = macd_line.ewm(span=9, min_periods=9, adjust=False).mean()
    macd_hist = macd_line - macd_signal
    macd_hist_norm = (macd_hist / (atr_denom + eps)).clip(-4.0, 4.0)

    price_chg_5 = (close - close.shift(5)) / (atr_denom + eps)
    rsi_chg_5 = (rsi_14 - rsi_14.shift(5)) / 15.0
    macd_chg_5 = macd_hist_norm - macd_hist_norm.shift(5)
    rsi_divergence_proxy = (rsi_chg_5 - 0.5 * price_chg_5).clip(-4.0, 4.0)
    macd_divergence_proxy = (macd_chg_5 - 0.35 * price_chg_5).clip(-4.0, 4.0)

    bar_range = (high - low).replace(0.0, np.nan)
    candle_body_to_range = ((close - open_px) / (bar_range + eps)).fillna(0.0).clip(-1.0, 1.0)
    lower_wick = np.minimum(open_px, close) - low
    upper_wick = high - np.maximum(open_px, close)
    candle_wick_skew = ((lower_wick - upper_wick) / (bar_range + eps)).fillna(0.0).clip(-1.0, 1.0)
    ret_5_atr_norm = price_chg_5.clip(-6.0, 6.0)

    work["ema_20_raw"] = ema_20
    work["ema_50_raw"] = ema_50
    work["atr_14_raw"] = atr_14
    work["rsi_14_raw"] = rsi_14

    work["mtf_trend_alignment"] = mtf_trend_alignment
    work["ema_20_slope"] = ema_20_slope
    work["ema_50_slope"] = ema_50_slope
    work["atr_pct"] = atr_pct
    work["atr_regime_zscore"] = atr_regime_zscore
    work["rel_volume_ratio"] = rel_volume_ratio
    work["breakout_distance_20"] = breakout_distance_20
    work["donchian_pos_20"] = donchian_pos_20
    work["rsi_14_norm"] = rsi_14_norm
    work["macd_hist_norm"] = macd_hist_norm
    work["rsi_divergence_proxy"] = rsi_divergence_proxy
    work["macd_divergence_proxy"] = macd_divergence_proxy
    work["candle_body_to_range"] = candle_body_to_range
    work["candle_wick_skew"] = candle_wick_skew
    work["ret_5_atr_norm"] = ret_5_atr_norm

    return work


def build_shifted_feature_frame(
    df: pd.DataFrame,
    shift_bars: int = 1,
) -> pd.DataFrame:
    if shift_bars < 0:
        raise ValueError("shift_bars cannot be negative")
    indicators = compute_causal_indicators(df)
    if indicators.empty:
        return indicators

    shifted_cols = FEATURE_COLUMNS + ["ema_20_raw", "ema_50_raw", "atr_14_raw", "rsi_14_raw"]
    if shift_bars > 0:
        for col in shifted_cols:
            indicators[col] = indicators[col].shift(shift_bars)
    return indicators


def build_forward_labels(
    feature_df: pd.DataFrame,
    horizon_bars: int = 7,
    round_trip_friction_pct: float = 0.0016,
    min_atr_hurdle: float = 0.65,
) -> pd.Series:
    if not (5 <= horizon_bars <= 10):
        raise ValueError("horizon_bars must be between 5 and 10")
    entry_open = feature_df["open"].astype(float)
    close = feature_df["close"].astype(float)
    low = feature_df["low"].astype(float)
    atr_ref = feature_df["atr_14_raw"].astype(float).replace(0.0, np.nan)

    n = len(feature_df)
    labels = np.full(n, np.nan, dtype=float)
    entry_arr = entry_open.to_numpy()
    close_arr = close.to_numpy()
    low_arr = low.to_numpy()
    atr_arr = atr_ref.to_numpy()

    for idx in range(n - horizon_bars):
        px_in = entry_arr[idx]
        atr_val = atr_arr[idx]
        if not np.isfinite(px_in) or px_in <= 0 or not np.isfinite(atr_val) or atr_val <= 0:
            continue
        future_closes = close_arr[idx : idx + horizon_bars]
        future_lows = low_arr[idx : idx + horizon_bars]
        terminal_ret = (future_closes[-1] - px_in) / px_in - round_trip_friction_pct
        worst_dip = (np.min(future_lows) - px_in) / px_in
        atr_pct_here = atr_val / px_in
        risk_adj_score = (terminal_ret + 0.35 * worst_dip) / max(atr_pct_here, 0.005)
        labels[idx] = 1.0 if (terminal_ret > min_atr_hurdle * atr_pct_here and risk_adj_score > 0.20) else 0.0

    return pd.Series(labels, index=feature_df.index, name="target_risk_adj_up")
