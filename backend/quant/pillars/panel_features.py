from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.models import Exchange
from backend.core.vn_rules import compute_dynamic_roundtrip_friction, is_covered_warrant_symbol
from backend.quant.pillars.intraday_t25_labeler import compute_intraday_t25_13h00_series


PANEL_FEATURE_COLS: list[str] = [
    "ret_1d", "ret_3d", "ret_5d", "ret_10d", "ret_20d", "ret_60d",
    "intraday_body_pct", "gap_open_pct", "clv_1d", "clv_5d", "upper_wick_ratio", "lower_wick_ratio",
    "rel_vol_20", "vol_accel_5_20", "up_down_vol_log_10", "pocket_pivot_ratio", "vol_dryup_ratio",
    "atr_pct_14", "gk_squeeze_5_25", "ema10_dist_atr", "ema20_dist_atr", "ema50_dist_atr",
    "donchian_pos_20", "donchian_pos_60", "rsi_14_centered", "efficiency_14", "convexity_20",
    "t25_absorb_atr", "ceil_mem_20", "band_limit_pct", "excess_vni_5d", "excess_vni_20d",
    "vni_ret_5d", "vni_above_ema20", "cs_rank_ret5", "cs_rank_ret20", "cs_rank_rel_vol",
    "cs_rank_money_flow", "cs_rank_squeeze", "cs_rank_rs_vni", "rsi_2_norm", "dist_ema100",
    "anti_chase_score", "mkt_breadth_ema20", "mkt_avg_rsi2", "mkt_breadth_chg3",
    "vni_ret_1d", "healthy_pullback", "breadth_turn",
]


class ModelComparisonMetric(BaseModel):
    model_name: str
    roc_auc: float
    pr_auc: float
    brier_score: float
    top_decile_win_rate_pct: float
    top_decile_explosive_rate_pct: float


class PanelMLTrainingSummary(BaseModel):
    trained_at: str = ""
    total_panel_rows: int = 0
    distinct_symbols: int = 0
    feature_count: int = 40
    missing_value_rate_pct: float = 0.0
    train_rows: int = 0
    calibration_rows: int = 0
    test_rows: int = 0
    purge_embargo_bars: int = 15
    oos_roc_auc: float = 0.5
    oos_pr_auc: float = 0.2
    oos_brier_score: float = 0.22
    oos_top_decile_t25_win_rate_pct: float = 55.0
    oos_top_decile_explosive_hit_pct: float = 35.0
    oos_top_decile_super10_hit_pct: float = 22.0
    oos_top_decile_moonshot50_hit_pct: float = 14.0
    oos_ci95_win_low_pct: float = 50.0
    oos_ci95_win_high_pct: float = 60.0
    conformal_alpha_level: float = 0.10
    conformal_q90_width_pct: float = 12.0
    model_comparisons: list[ModelComparisonMetric] = []
    top_features: list[tuple[str, float]] = []
    artifact_path: str = ""


class PanelMLStockPrediction(BaseModel):
    symbol: str
    panel_trained: bool = False
    active_head: Literal["BREAKOUT_HUNTER", "SPRING_REVERSAL"] = "BREAKOUT_HUNTER"
    active_head_vi: str = "Đầu Săn Vượt Đỉnh & Hút Trần"
    lgbm_prob_pct: float = 52.0
    hist_gbdt_prob_pct: float = 52.0
    extra_trees_prob_pct: float = 52.0
    logistic_base_prob_pct: float = 50.0
    breakout_head_prob_pct: float = 52.0
    spring_head_prob_pct: float = 50.0
    calibrated_win_prob_pct: float = 55.0
    explosive_hit_prob_pct: float = 35.0
    super_surge_10pct_prob_pct: float = 25.0
    moonshot_50pct_prob_pct: float = 16.0
    daily_atr_pct: float = 2.5
    conformal_lower_90_pct: float = 45.0
    conformal_upper_90_pct: float = 65.0
    conformal_interval_width_pct: float = 20.0
    conformal_high_certainty: bool = False
    cross_sectional_ranks: dict[str, float] = {}
    kelly_fraction_suggested: float = 0.20
    market_regime_v23: str = "BULL_EXPANSION"
    regime_entry_allowed: bool = True
    score_adjustment: float = 0.0
    summary_vi: str = "Đang khởi tạo Siêu mô hình Học máy Toàn sàn v23.0"


def _ema_vec(arr: np.ndarray, span: int) -> np.ndarray:
    n = len(arr)
    if n == 0:
        return arr
    alpha = 2.0 / (span + 1.0)
    out = np.empty(n, dtype=float)
    out[0] = float(arr[0])
    for i in range(1, n):
        out[i] = alpha * float(arr[i]) + (1.0 - alpha) * out[i - 1]
    return out


def _roll_mean(s: pd.Series, w: int) -> pd.Series:
    return s.rolling(w, min_periods=max(2, w // 2)).mean()


def _extract_single_symbol_frame(
    symbol: str,
    exchange: Exchange,
    df: pd.DataFrame,
    vni_map: dict[Any, tuple[float, float, float]] | None = None,
    compute_targets: bool = True,
    df_15m: pd.DataFrame | None = None,
) -> pd.DataFrame:
    if len(df) < 40:
        return pd.DataFrame()
    eps = 1e-8
    wdf = df.sort_values("ts").reset_index(drop=True)
    dts = pd.to_datetime(wdf["ts"]).dt.normalize()
    c = wdf["close"].astype(float)
    o = wdf["open"].astype(float)
    h = wdf["high"].astype(float)
    l = wdf["low"].astype(float)
    v = wdf["volume"].astype(float).clip(lower=1.0)

    prev_c = c.shift(1)
    ret_1d = (c - prev_c) / (prev_c + eps)
    ret_3d = c / (c.shift(3) + eps) - 1.0
    ret_5d = c / (c.shift(5) + eps) - 1.0
    ret_10d = c / (c.shift(10) + eps) - 1.0
    ret_20d = c / (c.shift(20) + eps) - 1.0
    ret_60d = c / (c.shift(60) + eps) - 1.0

    rng = (h - l).clip(lower=c * 0.002 + eps)
    intraday_body_pct = (c - o) / (o + eps)
    gap_open_pct = (o - prev_c) / (prev_c + eps)
    clv_1d = ((c - l) - (h - c)) / rng
    clv_5d = _roll_mean(clv_1d, 5)
    upper_wick_ratio = (h - np.maximum(o, c)) / rng
    lower_wick_ratio = (np.minimum(o, c) - l) / rng

    vol_ma20 = _roll_mean(v, 20) + eps
    vol_ma5 = _roll_mean(v, 5) + eps
    rel_vol_20 = (v / vol_ma20).clip(0.05, 8.0)
    vol_accel_5_20 = (vol_ma5 / vol_ma20 - 1.0).clip(-0.9, 4.0)

    up_vol = pd.Series(np.where(c >= prev_c, v, 0.0), index=wdf.index)
    dn_vol = pd.Series(np.where(c < prev_c, v, 0.0), index=wdf.index)
    up_down_vol_log_10 = np.log((_roll_mean(up_vol, 10) + 1.0) / (_roll_mean(dn_vol, 10) + 1.0))
    max_dn_10 = dn_vol.rolling(10, min_periods=3).max() + eps
    pocket_pivot_ratio = (v / max_dn_10).clip(0.0, 6.0)
    vol_dryup_ratio = (v.rolling(5, min_periods=2).min() / vol_ma20).clip(0.05, 3.0)

    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    atr14 = tr.ewm(alpha=1.0 / 14.0, min_periods=8, adjust=False).mean() + eps
    atr_pct_14 = (atr14 / (c + eps)).clip(0.002, 0.20)

    gk_var = (0.5 * (np.log((h + eps) / (l + eps)) ** 2) - (2.0 * np.log(2.0) - 1.0) * (np.log((c + eps) / (o + eps)) ** 2)).clip(lower=1e-8)
    gk_vol = np.sqrt(gk_var)
    gk_squeeze_5_25 = (_roll_mean(gk_vol, 5) / (_roll_mean(gk_vol, 25) + eps)).clip(0.2, 3.5)

    ema10 = pd.Series(_ema_vec(c.to_numpy(dtype=float), 10), index=wdf.index)
    ema20 = pd.Series(_ema_vec(c.to_numpy(dtype=float), 20), index=wdf.index)
    ema50 = pd.Series(_ema_vec(c.to_numpy(dtype=float), 50), index=wdf.index)
    ema10_dist_atr = ((c - ema10) / atr14).clip(-8.0, 8.0)
    ema20_dist_atr = ((c - ema20) / atr14).clip(-8.0, 8.0)
    ema50_dist_atr = ((c - ema50) / atr14).clip(-10.0, 10.0)

    hi20 = h.rolling(20, min_periods=10).max()
    lo20 = l.rolling(20, min_periods=10).min()
    donchian_pos_20 = ((c - lo20) / (hi20 - lo20 + eps)).clip(0.0, 1.0)

    hi60 = h.rolling(60, min_periods=20).max()
    lo60 = l.rolling(60, min_periods=20).min()
    donchian_pos_60 = ((c - lo60) / (hi60 - lo60 + eps)).clip(0.0, 1.0)

    delta = c.diff()
    gain = delta.clip(lower=0.0).ewm(alpha=1.0 / 14.0, min_periods=8, adjust=False).mean()
    loss = (-delta).clip(lower=0.0).ewm(alpha=1.0 / 14.0, min_periods=8, adjust=False).mean() + eps
    rsi14 = 100.0 - (100.0 / (1.0 + gain / loss))
    rsi_14_centered = (rsi14 - 50.0) / 50.0

    gain2 = delta.clip(lower=0.0).ewm(alpha=0.5, min_periods=2, adjust=False).mean()
    loss2 = (-delta).clip(lower=0.0).ewm(alpha=0.5, min_periods=2, adjust=False).mean() + eps
    rsi2 = 100.0 - (100.0 / (1.0 + gain2 / loss2))
    rsi_2_norm = (rsi2 - 50.0) / 50.0

    ema100 = pd.Series(_ema_vec(c.to_numpy(dtype=float), 100), index=wdf.index)
    dist_ema100 = ((c - ema100) / (ema100 + eps)).clip(-0.5, 0.8)
    anti_chase_score = (-ret_3d).clip(-0.25, 0.15)

    net_14 = (c - c.shift(14)).abs()
    path_14 = c.diff().abs().rolling(14, min_periods=7).sum() + eps
    efficiency_14 = (net_14 / path_14).clip(0.0, 1.0) * np.sign(c - c.shift(14))

    pos_sq = pd.Series(np.where(ret_1d > 0, ret_1d**2, 0.0), index=wdf.index)
    neg_sq = pd.Series(np.where(ret_1d < 0, ret_1d**2, 0.0), index=wdf.index)
    convexity_20 = np.log((_roll_mean(pos_sq, 20) + 1e-6) / (_roll_mean(neg_sq, 20) + 1e-6)).clip(-4.0, 4.0)

    t25_absorb_atr = ((c - c.shift(3)) / atr14).clip(-6.0, 6.0)
    band_lim = 0.15 if exchange == Exchange.UPCOM else (0.10 if exchange == Exchange.HNX else 0.07)
    near_ceil = pd.Series(np.where(ret_1d >= band_lim * 0.72, 1.0, 0.0), index=wdf.index)
    near_flr = pd.Series(np.where(ret_1d <= -band_lim * 0.72, 1.0, 0.0), index=wdf.index)
    ceil_mem_20 = _roll_mean(near_ceil, 20) * 10.0 - _roll_mean(near_flr, 20) * 14.0

    vni_r1 = np.zeros(len(wdf), dtype=float)
    vni_r5 = np.zeros(len(wdf), dtype=float)
    vni_r20 = np.zeros(len(wdf), dtype=float)
    vni_abv = np.ones(len(wdf), dtype=float)
    if vni_map:
        for i, dt_val in enumerate(dts):
            tup = vni_map.get(dt_val)
            if tup is not None:
                vni_r5[i] = tup[0]
                vni_r20[i] = tup[1]
                vni_abv[i] = tup[2]
                vni_r1[i] = tup[3] if len(tup) > 3 else 0.0

    excess_vni_5d = ret_5d.to_numpy(dtype=float) - vni_r5
    excess_vni_20d = ret_20d.to_numpy(dtype=float) - vni_r20
    adtv_vnd_20 = (c * v).rolling(20, min_periods=5).mean().fillna(c * v)

    feat_df = pd.DataFrame(
        {
            "symbol": symbol, "ts": dts, "ret_1d": ret_1d, "ret_3d": ret_3d, "ret_5d": ret_5d,
            "ret_10d": ret_10d, "ret_20d": ret_20d, "ret_60d": ret_60d,
            "intraday_body_pct": intraday_body_pct, "gap_open_pct": gap_open_pct,
            "clv_1d": clv_1d, "clv_5d": clv_5d, "upper_wick_ratio": upper_wick_ratio, "lower_wick_ratio": lower_wick_ratio,
            "rel_vol_20": rel_vol_20, "vol_accel_5_20": vol_accel_5_20, "up_down_vol_log_10": up_down_vol_log_10,
            "pocket_pivot_ratio": pocket_pivot_ratio, "vol_dryup_ratio": vol_dryup_ratio, "atr_pct_14": atr_pct_14,
            "gk_squeeze_5_25": gk_squeeze_5_25, "ema10_dist_atr": ema10_dist_atr, "ema20_dist_atr": ema20_dist_atr,
            "ema50_dist_atr": ema50_dist_atr, "donchian_pos_20": donchian_pos_20, "donchian_pos_60": donchian_pos_60,
            "rsi_14_centered": rsi_14_centered, "efficiency_14": efficiency_14, "convexity_20": convexity_20,
            "t25_absorb_atr": t25_absorb_atr, "ceil_mem_20": ceil_mem_20, "band_limit_pct": band_lim,
            "excess_vni_5d": excess_vni_5d, "excess_vni_20d": excess_vni_20d,
            "vni_ret_5d": vni_r5, "vni_above_ema20": vni_abv, "vni_ret_1d": vni_r1,
            "rsi_2_norm": rsi_2_norm, "dist_ema100": dist_ema100, "anti_chase_score": anti_chase_score,
            "money_flow_raw": clv_5d * rel_vol_20, "adtv_vnd": adtv_vnd_20,
        }
    )

    if compute_targets:
        c_arr = c.to_numpy(dtype=float)
        h_arr = h.to_numpy(dtype=float)
        l_arr = l.to_numpy(dtype=float)
        v_arr = v.to_numpy(dtype=float)
        n_bars = len(c_arr)
        horizon = 10
        y_t25_win, _, y_t25_peak = compute_intraday_t25_13h00_series(
            symbol=symbol,
            exchange=exchange,
            df_1d=wdf,
            df_15m=df_15m,
        )
        y_explosive = np.full(n_bars, np.nan, dtype=float)
        y_spring = np.full(n_bars, np.nan, dtype=float)
        y_super_10pct = np.full(n_bars, np.nan, dtype=float)
        y_moonshot_50pct = np.full(n_bars, np.nan, dtype=float)

        tp_thr = 0.075 if band_lim >= 0.10 else 0.060
        super_10_thr = 0.10
        moonshot_thr = 0.42 if band_lim >= 0.10 else 0.34
        sl_post_t25 = -0.052
        is_cw = is_covered_warrant_symbol(symbol)

        for idx in range(25, n_bars - horizon):
            entry = c_arr[idx]
            if entry <= 0 or np.isnan(y_t25_win[idx]):
                continue
            adtv20 = float(np.mean(c_arr[idx - 19 : idx + 1] * v_arr[idx - 19 : idx + 1]))
            rt_f = compute_dynamic_roundtrip_friction(entry, exchange, is_cw, max(2_000_000.0, entry * 100.0), adtv20)
            hit_sl_post_t25 = False
            hit_explosive = False
            hit_super_10 = False
            best_post_t25_ret = (y_t25_peak[idx] / 100.0) if np.isfinite(y_t25_peak[idx]) else -1.0
            for step in range(3, horizon + 1):
                lo_ret = (l_arr[idx + step] - entry) / entry - rt_f
                hi_ret = (h_arr[idx + step] - entry) / entry - rt_f
                best_post_t25_ret = max(best_post_t25_ret, hi_ret)
                if lo_ret <= sl_post_t25:
                    hit_sl_post_t25 = True
                    break
                if hi_ret >= super_10_thr:
                    hit_super_10 = True
                    hit_explosive = True
                    break
                if step <= 8 and hi_ret >= tp_thr:
                    hit_explosive = True

            win_t25 = bool(y_t25_win[idx] >= 0.5)
            y_explosive[idx] = 1.0 if (hit_explosive or (not hit_sl_post_t25 and best_post_t25_ret >= tp_thr)) else 0.0
            y_spring[idx] = 1.0 if (win_t25 and best_post_t25_ret >= 0.045) else 0.0
            y_super_10pct[idx] = 1.0 if (hit_super_10 or (not hit_sl_post_t25 and best_post_t25_ret >= super_10_thr)) else 0.0

            end_moon = min(n_bars, idx + 48)
            if end_moon - idx >= 28:
                max_moon_ret = float(np.max(h_arr[idx + 3 : end_moon]) - entry) / entry - rt_f
                min_early_ret = float(np.min(l_arr[idx + 3 : min(end_moon, idx + 16)]) - entry) / entry - rt_f
                is_moonshot = (max_moon_ret >= 0.50) or (max_moon_ret >= moonshot_thr and min_early_ret >= -0.115)
                y_moonshot_50pct[idx] = 1.0 if is_moonshot else 0.0

        feat_df["y_t25_win"] = y_t25_win
        feat_df["y_explosive"] = y_explosive
        feat_df["y_spring"] = y_spring
        feat_df["y_super_10pct"] = y_super_10pct
        feat_df["y_moonshot_50pct"] = y_moonshot_50pct

    return feat_df.iloc[22:].copy()


def _build_vni_lookup(vnindex_df: pd.DataFrame | None) -> dict[Any, tuple[float, float, float, float]]:
    if vnindex_df is None or len(vnindex_df) < 25:
        return {}
    w = vnindex_df.sort_values("ts").reset_index(drop=True)
    dts = pd.to_datetime(w["ts"]).dt.normalize()
    c = w["close"].astype(float)
    r1 = c.pct_change().fillna(0.0).to_numpy(dtype=float)
    r5 = (c / (c.shift(5) + 1e-8) - 1.0).fillna(0.0).to_numpy(dtype=float)
    r20 = (c / (c.shift(20) + 1e-8) - 1.0).fillna(0.0).to_numpy(dtype=float)
    ema20 = _ema_vec(c.to_numpy(dtype=float), 20)
    abv = np.where(c.to_numpy(dtype=float) >= ema20, 1.0, 0.0)
    return {dt_val: (float(r5[i]), float(r20[i]), float(abv[i]), float(r1[i])) for i, dt_val in enumerate(dts)}


def _populate_interaction_features(df: pd.DataFrame) -> pd.DataFrame:
    df["healthy_pullback"] = (df["dist_ema100"] > -0.05).astype(float) * (-df["ret_5d"].clip(-0.08, 0.02)) * (1.0 / (df["vol_dryup_ratio"] + 0.30))
    df["breadth_turn"] = (df["mkt_breadth_chg3"] > -0.01).astype(float) * (df["vni_ret_1d"] > -0.005).astype(float)
    return df


def _attach_cross_sectional_ranks(panel: pd.DataFrame) -> pd.DataFrame:
    if panel.empty:
        return panel
    grp = panel.groupby("ts")
    panel["cs_rank_ret5"] = grp["ret_5d"].rank(pct=True).fillna(0.5)
    panel["cs_rank_ret20"] = grp["ret_20d"].rank(pct=True).fillna(0.5)
    panel["cs_rank_rel_vol"] = grp["rel_vol_20"].rank(pct=True).fillna(0.5)
    panel["cs_rank_money_flow"] = grp["money_flow_raw"].rank(pct=True).fillna(0.5)
    panel["cs_rank_squeeze"] = (1.0 - grp["gk_squeeze_5_25"].rank(pct=True)).fillna(0.5)
    panel["cs_rank_rs_vni"] = grp["excess_vni_20d"].rank(pct=True).fillna(0.5)
    panel["mkt_breadth_ema20"] = grp["ema20_dist_atr"].transform(lambda s: (s > 0).mean()).fillna(0.5)
    panel["mkt_avg_rsi2"] = grp["rsi_2_norm"].transform("mean").fillna(0.0)
    panel["mkt_breadth_chg3"] = panel.groupby("symbol")["mkt_breadth_ema20"].diff(3).fillna(0.0)
    return _populate_interaction_features(panel)


def _attach_live_snapshot_ranks(snap_df: pd.DataFrame, prev3_breadth: float | None = None) -> pd.DataFrame:
    if snap_df.empty:
        return snap_df
    snap_df["cs_rank_ret5"] = snap_df["ret_5d"].rank(pct=True).fillna(0.5)
    snap_df["cs_rank_ret20"] = snap_df["ret_20d"].rank(pct=True).fillna(0.5)
    snap_df["cs_rank_rel_vol"] = snap_df["rel_vol_20"].rank(pct=True).fillna(0.5)
    snap_df["cs_rank_money_flow"] = snap_df["money_flow_raw"].rank(pct=True).fillna(0.5)
    snap_df["cs_rank_squeeze"] = (1.0 - snap_df["gk_squeeze_5_25"].rank(pct=True)).fillna(0.5)
    snap_df["cs_rank_rs_vni"] = snap_df["excess_vni_20d"].rank(pct=True).fillna(0.5)
    cur_brd = float((snap_df["ema20_dist_atr"] > 0).mean())
    snap_df["mkt_breadth_ema20"] = cur_brd
    snap_df["mkt_avg_rsi2"] = float(snap_df["rsi_2_norm"].mean())
    snap_df["mkt_breadth_chg3"] = (cur_brd - float(prev3_breadth)) if prev3_breadth is not None else 0.0
    return _populate_interaction_features(snap_df)
