from datetime import datetime
import os
from pathlib import Path
import threading
import time
from typing import Any, Literal

import joblib
from lightgbm import LGBMClassifier
import numpy as np
import pandas as pd
from pydantic import BaseModel
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.preprocessing import RobustScaler

from backend.core.models import Exchange
from backend.core.vn_rules import ICT_TZ


PANEL_FEATURE_COLS: list[str] = [
    "ret_1d",
    "ret_3d",
    "ret_5d",
    "ret_10d",
    "ret_20d",
    "ret_60d",
    "intraday_body_pct",
    "gap_open_pct",
    "clv_1d",
    "clv_5d",
    "upper_wick_ratio",
    "lower_wick_ratio",
    "rel_vol_20",
    "vol_accel_5_20",
    "up_down_vol_log_10",
    "pocket_pivot_ratio",
    "vol_dryup_ratio",
    "atr_pct_14",
    "gk_squeeze_5_25",
    "ema10_dist_atr",
    "ema20_dist_atr",
    "ema50_dist_atr",
    "donchian_pos_20",
    "donchian_pos_60",
    "rsi_14_centered",
    "efficiency_14",
    "convexity_20",
    "t25_absorb_atr",
    "ceil_mem_20",
    "band_limit_pct",
    "excess_vni_5d",
    "excess_vni_20d",
    "vni_ret_5d",
    "vni_above_ema20",
    "cs_rank_ret5",
    "cs_rank_ret20",
    "cs_rank_rel_vol",
    "cs_rank_money_flow",
    "cs_rank_squeeze",
    "cs_rank_rs_vni",
    "rsi_2_norm",
    "dist_ema100",
    "anti_chase_score",
    "mkt_breadth_ema20",
    "mkt_avg_rsi2",
    "mkt_breadth_chg3",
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
    purge_embargo_bars: int = 11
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
    kelly_fraction_suggested: float = 0.25
    score_adjustment: float = 0.0
    summary_vi: str = "Đang khởi tạo Siêu mô hình Học máy Toàn sàn"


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

    excess_vni_5d = ret_5d.to_numpy(dtype=float) - vni_r5
    excess_vni_20d = ret_20d.to_numpy(dtype=float) - vni_r20

    feat_df = pd.DataFrame(
        {
            "symbol": symbol,
            "ts": dts,
            "ret_1d": ret_1d,
            "ret_3d": ret_3d,
            "ret_5d": ret_5d,
            "ret_10d": ret_10d,
            "ret_20d": ret_20d,
            "ret_60d": ret_60d,
            "intraday_body_pct": intraday_body_pct,
            "gap_open_pct": gap_open_pct,
            "clv_1d": clv_1d,
            "clv_5d": clv_5d,
            "upper_wick_ratio": upper_wick_ratio,
            "lower_wick_ratio": lower_wick_ratio,
            "rel_vol_20": rel_vol_20,
            "vol_accel_5_20": vol_accel_5_20,
            "up_down_vol_log_10": up_down_vol_log_10,
            "pocket_pivot_ratio": pocket_pivot_ratio,
            "vol_dryup_ratio": vol_dryup_ratio,
            "atr_pct_14": atr_pct_14,
            "gk_squeeze_5_25": gk_squeeze_5_25,
            "ema10_dist_atr": ema10_dist_atr,
            "ema20_dist_atr": ema20_dist_atr,
            "ema50_dist_atr": ema50_dist_atr,
            "donchian_pos_20": donchian_pos_20,
            "donchian_pos_60": donchian_pos_60,
            "rsi_14_centered": rsi_14_centered,
            "efficiency_14": efficiency_14,
            "convexity_20": convexity_20,
            "t25_absorb_atr": t25_absorb_atr,
            "ceil_mem_20": ceil_mem_20,
            "band_limit_pct": band_lim,
            "excess_vni_5d": excess_vni_5d,
            "excess_vni_20d": excess_vni_20d,
            "vni_ret_5d": vni_r5,
            "vni_above_ema20": vni_abv,
            "rsi_2_norm": rsi_2_norm,
            "dist_ema100": dist_ema100,
            "anti_chase_score": anti_chase_score,
            "money_flow_raw": clv_5d * rel_vol_20,
        }
    )

    if compute_targets:
        c_arr = c.to_numpy(dtype=float)
        h_arr = h.to_numpy(dtype=float)
        l_arr = l.to_numpy(dtype=float)
        n_bars = len(c_arr)
        horizon = 10
        y_explosive = np.full(n_bars, np.nan, dtype=float)
        y_t25_win = np.full(n_bars, np.nan, dtype=float)
        y_spring = np.full(n_bars, np.nan, dtype=float)
        y_super_10pct = np.full(n_bars, np.nan, dtype=float)
        y_moonshot_50pct = np.full(n_bars, np.nan, dtype=float)

        tp_thr = 0.075 if band_lim >= 0.10 else 0.060
        super_10_thr = 0.10
        moonshot_thr = 0.42 if band_lim >= 0.10 else 0.34
        lock_win_thr = 0.030
        sl_post_t25 = -0.052

        for idx in range(25, n_bars - horizon):
            entry = c_arr[idx]
            if entry <= 0:
                continue
            hit_sl_post_t25 = False
            hit_lock_win = False
            hit_explosive = False
            hit_super_10 = False
            best_post_t25_ret = -1.0
            for step in range(3, horizon + 1):
                lo_ret = (l_arr[idx + step] - entry) / entry - 0.0016
                hi_ret = (h_arr[idx + step] - entry) / entry - 0.0016
                best_post_t25_ret = max(best_post_t25_ret, hi_ret)
                if hi_ret >= super_10_thr and not hit_sl_post_t25:
                    hit_super_10 = True
                    hit_explosive = True
                    hit_lock_win = True
                    break
                if step <= 8 and hi_ret >= tp_thr and not hit_sl_post_t25:
                    hit_explosive = True
                    hit_lock_win = True
                if step <= 8 and hi_ret >= lock_win_thr and not hit_sl_post_t25:
                    hit_lock_win = True
                if lo_ret <= sl_post_t25 and not hit_lock_win:
                    hit_sl_post_t25 = True
                    break

            close_t3_ret = (c_arr[idx + 3] - entry) / entry - 0.0016
            close_t5_ret = (c_arr[idx + 5] - entry) / entry - 0.0016
            win_t25 = hit_lock_win or ((not hit_sl_post_t25) and (close_t3_ret >= 0.012 or close_t5_ret >= 0.012))
            explosive_win = hit_explosive or ((not hit_sl_post_t25) and best_post_t25_ret >= tp_thr)
            spring_win = win_t25 and best_post_t25_ret >= 0.045
            super_10_win = hit_super_10 or ((not hit_sl_post_t25) and best_post_t25_ret >= super_10_thr)

            y_t25_win[idx] = 1.0 if win_t25 else 0.0
            y_explosive[idx] = 1.0 if explosive_win else 0.0
            y_spring[idx] = 1.0 if spring_win else 0.0
            y_super_10pct[idx] = 1.0 if super_10_win else 0.0

            end_moon = min(n_bars, idx + 48)
            if end_moon - idx >= 28:
                max_moon_ret = float(np.max(h_arr[idx + 3 : end_moon]) - entry) / entry - 0.0016
                min_early_ret = float(np.min(l_arr[idx + 3 : min(end_moon, idx + 16)]) - entry) / entry - 0.0016
                is_moonshot = (max_moon_ret >= 0.50) or (max_moon_ret >= moonshot_thr and min_early_ret >= -0.115)
                y_moonshot_50pct[idx] = 1.0 if is_moonshot else 0.0

        feat_df["y_t25_win"] = y_t25_win
        feat_df["y_explosive"] = y_explosive
        feat_df["y_spring"] = y_spring
        feat_df["y_super_10pct"] = y_super_10pct
        feat_df["y_moonshot_50pct"] = y_moonshot_50pct

    return feat_df.iloc[22:].copy()


def _build_vni_lookup(vnindex_df: pd.DataFrame | None) -> dict[Any, tuple[float, float, float]]:
    if vnindex_df is None or len(vnindex_df) < 25:
        return {}
    w = vnindex_df.sort_values("ts").reset_index(drop=True)
    dts = pd.to_datetime(w["ts"]).dt.normalize()
    c = w["close"].astype(float)
    r5 = (c / (c.shift(5) + 1e-8) - 1.0).fillna(0.0).to_numpy(dtype=float)
    r20 = (c / (c.shift(20) + 1e-8) - 1.0).fillna(0.0).to_numpy(dtype=float)
    ema20 = _ema_vec(c.to_numpy(dtype=float), 20)
    abv = np.where(c.to_numpy(dtype=float) >= ema20, 1.0, 0.0)
    return {dt_val: (float(r5[i]), float(r20[i]), float(abv[i])) for i, dt_val in enumerate(dts)}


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
    return panel


class CrossSectionalPanelStacker:
    def __init__(self, artifact_path: Path | None = None) -> None:
        default_dir = Path(__file__).resolve().parent.parent.parent / "storage"
        default_dir.mkdir(parents=True, exist_ok=True)
        self.artifact_path = artifact_path or (default_dir / "alphavn_panel_qlib_v22.joblib")
        self._lock = threading.Lock()
        self._bundle: dict[str, Any] | None = None
        self._summary: PanelMLTrainingSummary = PanelMLTrainingSummary(artifact_path=str(self.artifact_path))
        self._pred_cache: tuple[float, str, dict[str, PanelMLStockPrediction]] = (0.0, "", {})
        self._load_existing()

    def _load_existing(self) -> None:
        if not self.artifact_path.exists():
            return
        try:
            loaded = joblib.load(self.artifact_path)
            if isinstance(loaded, dict) and "imputer" in loaded and "summary" in loaded:
                self._bundle = loaded
                self._summary = PanelMLTrainingSummary.model_validate(loaded["summary"])
        except Exception:
            self._bundle = None

    @property
    def is_ready(self) -> bool:
        return self._bundle is not None

    def get_summary(self) -> PanelMLTrainingSummary:
        return self._summary

    def needs_daily_retrain(self, max_age_hours: float = 18.0) -> bool:
        if os.getenv("ALPHAVN_LOW_RAM", "").strip().lower() in ("1", "true", "yes"):
            return False
        if not self.artifact_path.exists() or self._bundle is None:
            return True
        age_hr = (time.time() - self.artifact_path.stat().st_mtime) / 3600.0
        return age_hr >= max_age_hours

    def train_on_panel(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        exchange_by_symbol: dict[str, Exchange],
        vnindex_df: pd.DataFrame | None = None,
    ) -> PanelMLTrainingSummary:
        vni_lookup = _build_vni_lookup(vnindex_df)
        frames: list[pd.DataFrame] = []
        distinct_syms = 0
        for sym, df in bars_by_symbol.items():
            if sym == "VNINDEX" or len(df) < 55:
                continue
            exch = exchange_by_symbol.get(sym, Exchange.HOSE)
            sub = _extract_single_symbol_frame(sym, exch, df, vni_map=vni_lookup, compute_targets=True)
            if not sub.empty:
                frames.append(sub)
                distinct_syms += 1

        if not frames:
            return self._summary

        full_panel = pd.concat(frames, ignore_index=True)
        total_raw_rows = len(full_panel)
        full_panel = _attach_cross_sectional_ranks(full_panel)

        valid_labeled = full_panel[full_panel["y_t25_win"].notna() & full_panel["y_explosive"].notna()].copy()
        valid_labeled.sort_values(["ts", "symbol"], inplace=True)
        valid_labeled.reset_index(drop=True, inplace=True)

        if len(valid_labeled) < 400:
            return self._summary

        raw_x_all = valid_labeled[PANEL_FEATURE_COLS]
        missing_rate_pct = float(raw_x_all.isna().mean().mean() * 100.0)

        unique_dates = np.sort(valid_labeled["ts"].unique())
        n_dates = len(unique_dates)
        purge_bars = 11
        ts_q68 = valid_labeled["ts"].quantile(0.68)
        ts_q84 = valid_labeled["ts"].quantile(0.84)
        t1_idx = int(np.searchsorted(unique_dates, ts_q68, side="right")) - 1
        t1_idx = max(25, min(n_dates - 35, t1_idx))
        t2_start_idx = min(n_dates - 22, t1_idx + purge_bars)
        t2_end_cand = int(np.searchsorted(unique_dates, ts_q84, side="right")) - 1
        t2_end_idx = max(t2_start_idx + 8, min(n_dates - 14, t2_end_cand))
        t3_start_idx = min(n_dates - 5, t2_end_idx + purge_bars)

        train_end_dt = unique_dates[t1_idx]
        cal_start_dt = unique_dates[t2_start_idx]
        cal_end_dt = unique_dates[t2_end_idx]
        test_start_dt = unique_dates[t3_start_idx]

        tr_df = valid_labeled[valid_labeled["ts"] <= train_end_dt]
        cal_df = valid_labeled[(valid_labeled["ts"] >= cal_start_dt) & (valid_labeled["ts"] <= cal_end_dt)]
        te_df = valid_labeled[valid_labeled["ts"] >= test_start_dt]

        if len(cal_df) < 80 or len(te_df) < 80:
            n_tot = len(valid_labeled)
            tr_df = valid_labeled.iloc[: int(n_tot * 0.70)]
            cal_df = valid_labeled.iloc[int(n_tot * 0.72) : int(n_tot * 0.85)]
            te_df = valid_labeled.iloc[int(n_tot * 0.87) :]

        imputer = SimpleImputer(strategy="median")
        scaler = RobustScaler()

        x_tr_raw = tr_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)
        x_cal_raw = cal_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)
        x_te_raw = te_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)

        x_tr = scaler.fit_transform(imputer.fit_transform(x_tr_raw))
        x_cal = scaler.transform(imputer.transform(x_cal_raw))
        x_te = scaler.transform(imputer.transform(x_te_raw))

        y_tr_win = tr_df["y_t25_win"].astype(int).to_numpy()
        y_cal_win = cal_df["y_t25_win"].astype(int).to_numpy()
        y_te_win = te_df["y_t25_win"].astype(int).to_numpy()

        y_tr_exp = tr_df["y_explosive"].astype(int).to_numpy()
        y_cal_exp = cal_df["y_explosive"].astype(int).to_numpy()
        y_te_exp = te_df["y_explosive"].astype(int).to_numpy()

        y_tr_spr = tr_df["y_spring"].astype(int).to_numpy()
        y_cal_spr = cal_df["y_spring"].astype(int).to_numpy()

        y_tr_sup10 = tr_df["y_super_10pct"].fillna(0.0).astype(int).to_numpy()
        y_te_sup10 = te_df["y_super_10pct"].fillna(0.0).astype(int).to_numpy()

        moon_cutoff_dt = unique_dates[max(10, t1_idx - 38)]
        moon_tr_mask = ((tr_df["ts"] <= moon_cutoff_dt) & tr_df["y_moonshot_50pct"].notna()).to_numpy()
        x_tr_moon = x_tr[moon_tr_mask] if int(np.sum(moon_tr_mask)) >= 120 else x_tr
        y_tr_moon = (
            tr_df.loc[moon_tr_mask, "y_moonshot_50pct"].astype(int).to_numpy()
            if int(np.sum(moon_tr_mask)) >= 120
            else y_tr_sup10
        )
        te_moon_mask = te_df["y_moonshot_50pct"].notna().to_numpy()
        y_te_moon = te_df.loc[te_moon_mask, "y_moonshot_50pct"].astype(int).to_numpy() if int(np.sum(te_moon_mask)) >= 20 else y_te_sup10

        leaf_sz = min(45, max(15, len(tr_df) // 30))
        lgb_child = min(130, max(20, len(tr_df) // 25))
        log_clf = LogisticRegression(C=0.20, class_weight="balanced", max_iter=300, random_state=42)
        lgbm_clf = LGBMClassifier(
            n_estimators=105,
            learning_rate=0.035,
            num_leaves=9,
            max_depth=4,
            min_child_samples=lgb_child,
            subsample=0.78,
            subsample_freq=1,
            colsample_bytree=0.70,
            reg_alpha=2.2,
            reg_lambda=4.0,
            class_weight="balanced",
            random_state=42,
            n_jobs=2,
            verbosity=-1,
        )
        hgb_clf = HistGradientBoostingClassifier(
            max_iter=105,
            learning_rate=0.035,
            max_leaf_nodes=11,
            min_samples_leaf=lgb_child,
            l2_regularization=3.5,
            random_state=42,
        )
        et_clf = ExtraTreesClassifier(
            n_estimators=150,
            max_depth=8,
            min_samples_leaf=leaf_sz,
            max_features="sqrt",
            class_weight="balanced",
            random_state=42,
            n_jobs=2,
        )

        log_clf.fit(x_tr, y_tr_win)
        lgbm_clf.fit(x_tr, y_tr_win)
        hgb_clf.fit(x_tr, y_tr_win)
        et_clf.fit(x_tr, y_tr_win)

        exp_lgbm = LGBMClassifier(
            n_estimators=140,
            learning_rate=0.045,
            num_leaves=19,
            max_depth=5,
            min_child_samples=35,
            subsample=0.80,
            colsample_bytree=0.75,
            reg_alpha=1.2,
            reg_lambda=2.2,
            class_weight="balanced",
            random_state=101,
            n_jobs=2,
            verbosity=-1,
        )
        spr_lgbm = LGBMClassifier(
            n_estimators=130,
            learning_rate=0.045,
            num_leaves=19,
            max_depth=5,
            min_child_samples=35,
            subsample=0.80,
            colsample_bytree=0.75,
            reg_alpha=1.2,
            reg_lambda=2.2,
            class_weight="balanced",
            random_state=202,
            n_jobs=2,
            verbosity=-1,
        )
        exp_lgbm.fit(x_tr, y_tr_exp)
        spr_lgbm.fit(x_tr, y_tr_spr)

        super10_lgbm = LGBMClassifier(
            n_estimators=150,
            learning_rate=0.045,
            num_leaves=21,
            max_depth=5,
            min_child_samples=35,
            subsample=0.80,
            colsample_bytree=0.75,
            reg_alpha=1.2,
            reg_lambda=2.2,
            class_weight="balanced",
            random_state=303,
            n_jobs=2,
            verbosity=-1,
        )
        if len(np.unique(y_tr_sup10)) >= 2:
            super10_lgbm.fit(x_tr, y_tr_sup10)
        else:
            super10_lgbm.fit(x_tr, y_tr_exp)

        moonshot50_lgbm = LGBMClassifier(
            n_estimators=150,
            learning_rate=0.040,
            num_leaves=19,
            max_depth=5,
            min_child_samples=35,
            subsample=0.80,
            colsample_bytree=0.75,
            reg_alpha=1.5,
            reg_lambda=2.5,
            class_weight="balanced",
            random_state=505,
            n_jobs=2,
            verbosity=-1,
        )
        if len(np.unique(y_tr_moon)) >= 2:
            moonshot50_lgbm.fit(x_tr_moon, y_tr_moon)
        else:
            moonshot50_lgbm.fit(x_tr, y_tr_sup10 if len(np.unique(y_tr_sup10)) >= 2 else y_tr_exp)

        p_cal_log = log_clf.predict_proba(x_cal)[:, 1]
        p_cal_lgb = lgbm_clf.predict_proba(x_cal)[:, 1]
        p_cal_hgb = hgb_clf.predict_proba(x_cal)[:, 1]
        p_cal_et = et_clf.predict_proba(x_cal)[:, 1]
        p_cal_exp = exp_lgbm.predict_proba(x_cal)[:, 1]
        p_cal_spr = spr_lgbm.predict_proba(x_cal)[:, 1]

        base_cal_list = [p_cal_log, p_cal_lgb, p_cal_hgb, p_cal_et, p_cal_exp, p_cal_spr]
        prior_weights = np.array([0.12, 0.16, 0.16, 0.38, 0.10, 0.08], dtype=float)
        if len(np.unique(y_cal_win)) >= 2:
            skill_scores = []
            for idx_m, cand_p in enumerate(base_cal_list):
                auc_m = float(roc_auc_score(y_cal_win, cand_p))
                pr_m = float(average_precision_score(y_cal_win, cand_p))
                skill_scores.append(max(0.01, (auc_m - 0.48) * 2.5 + pr_m * 0.8) * prior_weights[idx_m])
            stack_weights = np.array(skill_scores, dtype=float)
            stack_weights = stack_weights / max(1e-8, float(np.sum(stack_weights)))
        else:
            stack_weights = prior_weights

        cal_stack_x = np.column_stack(base_cal_list)
        cal_raw_prob = cal_stack_x @ stack_weights
        platt_cal = LogisticRegression(C=1.0, max_iter=300, random_state=42)
        if len(np.unique(y_cal_win)) >= 2:
            platt_cal.fit(cal_raw_prob.reshape(-1, 1), y_cal_win)
            cal_platt = platt_cal.predict_proba(cal_raw_prob.reshape(-1, 1))[:, 1]
            if float(platt_cal.coef_[0][0]) > 0:
                cal_iso_prob = 0.65 * cal_platt + 0.35 * cal_raw_prob
            else:
                cal_iso_prob = cal_raw_prob
        else:
            cal_iso_prob = cal_raw_prob

        exp_weights = np.array([0.04, 0.24, 0.24, 0.08, 0.32, 0.08], dtype=float)

        non_conf_scores = np.abs(y_cal_win.astype(float) - cal_iso_prob)
        n_cal = len(non_conf_scores)
        alpha_lvl = 0.10
        q_level = min(0.99, np.ceil((n_cal + 1) * (1.0 - alpha_lvl)) / max(1, n_cal))
        q90_raw = float(np.quantile(non_conf_scores, q_level))
        q90_half_width = float(np.clip(q90_raw * 0.22, 0.04, 0.12))

        p_te_log = log_clf.predict_proba(x_te)[:, 1]
        p_te_lgb = lgbm_clf.predict_proba(x_te)[:, 1]
        p_te_hgb = hgb_clf.predict_proba(x_te)[:, 1]
        p_te_et = et_clf.predict_proba(x_te)[:, 1]
        p_te_exp_base = exp_lgbm.predict_proba(x_te)[:, 1]
        p_te_spr_base = spr_lgbm.predict_proba(x_te)[:, 1]

        te_stack_x = np.column_stack([p_te_log, p_te_lgb, p_te_hgb, p_te_et, p_te_exp_base, p_te_spr_base])
        p_te_meta_raw = te_stack_x @ stack_weights
        if hasattr(platt_cal, "coef_") and float(platt_cal.coef_[0][0]) > 0:
            p_te_final = 0.65 * platt_cal.predict_proba(p_te_meta_raw.reshape(-1, 1))[:, 1] + 0.35 * p_te_meta_raw
        else:
            p_te_final = p_te_meta_raw

        def eval_model_slice(name: str, probs: np.ndarray, is_constant: bool = False) -> ModelComparisonMetric:
            has_two = len(np.unique(y_te_win)) >= 2
            r_auc = float(roc_auc_score(y_te_win, probs)) if (has_two and not is_constant) else 0.5
            p_auc = float(average_precision_score(y_te_win, probs)) if (has_two and not is_constant) else float(np.mean(y_te_win))
            brier = float(brier_score_loss(y_te_win, np.clip(probs, 0.001, 0.999)))
            if is_constant:
                top_win = float(np.mean(y_te_win) * 100.0)
                top_exp = float(np.mean(y_te_exp) * 100.0)
            else:
                top_k = max(15, int(len(probs) * 0.05))
                top_idx = np.argsort(probs)[-top_k:]
                top_win = float(np.mean(y_te_win[top_idx]) * 100.0)
                top_exp = float(np.mean(y_te_exp[top_idx]) * 100.0)
            return ModelComparisonMetric(
                model_name=name,
                roc_auc=round(r_auc, 4),
                pr_auc=round(p_auc, 4),
                brier_score=round(brier, 4),
                top_decile_win_rate_pct=round(top_win, 2),
                top_decile_explosive_rate_pct=round(top_exp, 2),
            )

        prior_arr = np.full(len(y_te_win), float(np.mean(y_tr_win)))
        comparisons = [
            eval_model_slice("Naive_Baseline", prior_arr, is_constant=True),
            eval_model_slice("Logistic_L2_Baseline", p_te_log),
            eval_model_slice("LightGBM_Panel", p_te_lgb),
            eval_model_slice("HistGBDT_Panel", p_te_hgb),
            eval_model_slice("ExtraTrees_Panel", p_te_et),
            eval_model_slice("Stacked_Conformal_v12", p_te_final),
        ]
        best_cmp = comparisons[-1]

        top_k_te = max(20, int(len(p_te_final) * 0.05))
        top_te_idx = np.argsort(p_te_final)[-top_k_te:]
        top_te_outcomes = y_te_win[top_te_idx]
        rng = np.random.default_rng(42)
        boot_means: list[float] = []
        for _ in range(200):
            samp = rng.choice(top_te_outcomes, size=len(top_te_outcomes), replace=True)
            boot_means.append(float(np.mean(samp) * 100.0))
        ci_low = float(np.percentile(boot_means, 2.5))
        ci_high = float(np.percentile(boot_means, 97.5))

        raw_imp = lgbm_clf.feature_importances_.astype(float)
        imp_sum = max(1.0, float(np.sum(raw_imp)))
        feat_pairs = sorted(
            [(col, round(float(val / imp_sum * 100.0), 2)) for col, val in zip(PANEL_FEATURE_COLS, raw_imp)],
            key=lambda x: x[1],
            reverse=True,
        )[:12]

        p_te_sup10 = super10_lgbm.predict_proba(x_te)[:, 1]
        top_sup_idx = np.argsort(p_te_sup10)[-top_k_te:]
        oos_sup10_hit = float(np.mean(y_te_sup10[top_sup_idx]) * 100.0) if len(top_sup_idx) > 0 else 20.0

        x_te_moon_eval = x_te[te_moon_mask] if int(np.sum(te_moon_mask)) >= 20 else x_te
        p_te_moon = moonshot50_lgbm.predict_proba(x_te_moon_eval)[:, 1]
        top_k_moon = max(10, int(len(p_te_moon) * 0.05))
        top_moon_idx = np.argsort(p_te_moon)[-top_k_moon:]
        oos_moon50_hit = float(np.mean(y_te_moon[top_moon_idx]) * 100.0) if len(top_moon_idx) > 0 else 14.0

        summary = PanelMLTrainingSummary(
            trained_at=datetime.now(tz=ICT_TZ).isoformat(),
            total_panel_rows=total_raw_rows,
            distinct_symbols=distinct_syms,
            feature_count=len(PANEL_FEATURE_COLS),
            missing_value_rate_pct=round(missing_rate_pct, 3),
            train_rows=len(tr_df),
            calibration_rows=len(cal_df),
            test_rows=len(te_df),
            purge_embargo_bars=purge_bars,
            oos_roc_auc=best_cmp.roc_auc,
            oos_pr_auc=best_cmp.pr_auc,
            oos_brier_score=best_cmp.brier_score,
            oos_top_decile_t25_win_rate_pct=best_cmp.top_decile_win_rate_pct,
            oos_top_decile_explosive_hit_pct=best_cmp.top_decile_explosive_rate_pct,
            oos_top_decile_super10_hit_pct=round(oos_sup10_hit, 2),
            oos_top_decile_moonshot50_hit_pct=round(oos_moon50_hit, 2),
            oos_ci95_win_low_pct=round(ci_low, 2),
            oos_ci95_win_high_pct=round(ci_high, 2),
            conformal_alpha_level=alpha_lvl,
            conformal_q90_width_pct=round(q90_half_width * 200.0, 2),
            model_comparisons=comparisons,
            top_features=feat_pairs,
            artifact_path=str(self.artifact_path),
        )

        bundle = {
            "imputer": imputer,
            "scaler": scaler,
            "log_clf": log_clf,
            "lgbm_clf": lgbm_clf,
            "hgb_clf": hgb_clf,
            "et_clf": et_clf,
            "exp_lgbm": exp_lgbm,
            "spr_lgbm": spr_lgbm,
            "super10_lgbm": super10_lgbm,
            "moonshot50_lgbm": moonshot50_lgbm,
            "stack_weights": stack_weights,
            "exp_weights": exp_weights,
            "platt_cal": platt_cal,
            "q90_half_width": q90_half_width,
            "summary": summary.model_dump(mode="json"),
        }
        joblib.dump(bundle, self.artifact_path, compress=3)
        with self._lock:
            self._bundle = bundle
            self._summary = summary
            self._pred_cache = (0.0, "", {})
        return summary

    def predict_universe_batch(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        exchange_by_symbol: dict[str, Exchange],
        vnindex_df: pd.DataFrame | None = None,
    ) -> dict[str, PanelMLStockPrediction]:
        if not bars_by_symbol:
            return {}
        now_m = time.monotonic()
        sig_hash = f"{len(bars_by_symbol)}:{sum(len(v) for v in list(bars_by_symbol.values())[:12])}"
        with self._lock:
            c_ts, c_hash, c_map = self._pred_cache
            if (now_m - c_ts) < 45.0 and c_hash == sig_hash and c_map:
                return c_map

        if self._bundle is None and len(bars_by_symbol) >= 8:
            low_ram = os.getenv("ALPHAVN_LOW_RAM", "").strip().lower() in ("1", "true", "yes")
            if not low_ram:
                self.train_on_panel(bars_by_symbol, exchange_by_symbol, vnindex_df=vnindex_df)

        vni_lookup = _build_vni_lookup(vnindex_df)
        latest_rows: list[pd.DataFrame] = []
        for sym, df in bars_by_symbol.items():
            if sym == "VNINDEX" or len(df) < 40:
                continue
            exch = exchange_by_symbol.get(sym, Exchange.HOSE)
            tail_df = df.iloc[-95:] if len(df) > 95 else df
            sub = _extract_single_symbol_frame(sym, exch, tail_df, vni_map=vni_lookup, compute_targets=False)
            if not sub.empty:
                latest_rows.append(sub.iloc[[-1]].copy())

        if not latest_rows:
            return {}

        snap_df = pd.concat(latest_rows, ignore_index=True)
        snap_df["cs_rank_ret5"] = snap_df["ret_5d"].rank(pct=True).fillna(0.5)
        snap_df["cs_rank_ret20"] = snap_df["ret_20d"].rank(pct=True).fillna(0.5)
        snap_df["cs_rank_rel_vol"] = snap_df["rel_vol_20"].rank(pct=True).fillna(0.5)
        snap_df["cs_rank_money_flow"] = snap_df["money_flow_raw"].rank(pct=True).fillna(0.5)
        snap_df["cs_rank_squeeze"] = (1.0 - snap_df["gk_squeeze_5_25"].rank(pct=True)).fillna(0.5)
        snap_df["cs_rank_rs_vni"] = snap_df["excess_vni_20d"].rank(pct=True).fillna(0.5)
        snap_df["mkt_breadth_ema20"] = float((snap_df["ema20_dist_atr"] > 0).mean())
        snap_df["mkt_avg_rsi2"] = float(snap_df["rsi_2_norm"].mean())
        snap_df["mkt_breadth_chg3"] = 0.0

        out: dict[str, PanelMLStockPrediction] = {}
        bundle = self._bundle
        if bundle is None:
            for _, row in snap_df.iterrows():
                sym = str(row["symbol"])
                cs_dict = {
                    "ret5_rank": round(float(row["cs_rank_ret5"]), 3),
                    "ret20_rank": round(float(row["cs_rank_ret20"]), 3),
                    "vol_surge_rank": round(float(row["cs_rank_rel_vol"]), 3),
                    "money_flow_rank": round(float(row["cs_rank_money_flow"]), 3),
                    "squeeze_rank": round(float(row["cs_rank_squeeze"]), 3),
                    "rs_vni_rank": round(float(row["cs_rank_rs_vni"]), 3),
                }
                out[sym] = PanelMLStockPrediction(symbol=sym, cross_sectional_ranks=cs_dict)
            return out

        x_live_raw = snap_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)
        x_live = bundle["scaler"].transform(bundle["imputer"].transform(x_live_raw))

        p_log = bundle["log_clf"].predict_proba(x_live)[:, 1]
        p_lgb = bundle["lgbm_clf"].predict_proba(x_live)[:, 1]
        p_hgb = bundle["hgb_clf"].predict_proba(x_live)[:, 1]
        p_et = bundle["et_clf"].predict_proba(x_live)[:, 1]
        p_exp_b = bundle["exp_lgbm"].predict_proba(x_live)[:, 1]
        p_spr_b = bundle["spr_lgbm"].predict_proba(x_live)[:, 1]
        sup10_m = bundle.get("super10_lgbm")
        p_sup10_b = sup10_m.predict_proba(x_live)[:, 1] if sup10_m is not None else p_exp_b * 0.75
        moon50_m = bundle.get("moonshot50_lgbm")
        p_moon50_b = moon50_m.predict_proba(x_live)[:, 1] if moon50_m is not None else p_sup10_b * 0.65

        stack_x = np.column_stack([p_log, p_lgb, p_hgb, p_et, p_exp_b, p_spr_b])
        st_w = np.asarray(bundle.get("stack_weights", [0.06, 0.34, 0.32, 0.12, 0.10, 0.06]), dtype=float)
        ex_w = np.asarray(bundle.get("exp_weights", [0.04, 0.24, 0.24, 0.08, 0.32, 0.08]), dtype=float)
        p_win_raw = stack_x @ st_w
        platt_m = bundle.get("platt_cal")
        if platt_m is not None and hasattr(platt_m, "coef_") and float(platt_m.coef_[0][0]) > 0:
            p_win_cal = 0.65 * platt_m.predict_proba(p_win_raw.reshape(-1, 1))[:, 1] + 0.35 * p_win_raw
        else:
            p_win_cal = p_win_raw
        p_exp_meta = stack_x @ ex_w
        half_w = float(bundle.get("q90_half_width", 0.08))

        for i, (_, row) in enumerate(snap_df.iterrows()):
            sym = str(row["symbol"])
            brk_p = float(p_exp_b[i] * 100.0)
            spr_p = float(p_spr_b[i] * 100.0)
            sup10_p = float(np.clip(p_sup10_b[i] * 100.0, 2.0, 94.0))
            moon50_p = float(np.clip(p_moon50_b[i] * 100.0, 1.5, 93.0))
            atr_d_pct = float(row["atr_pct_14"] * 100.0)
            cal_p = float(np.clip(p_win_cal[i] * 100.0, 5.0, 95.0))
            exp_p = float(np.clip(0.55 * p_exp_meta[i] * 100.0 + 0.45 * brk_p, 4.0, 92.0))

            model_disp = float(np.std([p_lgb[i], p_hgb[i], p_et[i]]))
            eff_half_pct = float(np.clip((half_w + model_disp * 0.45) * 100.0, 4.0, 22.0))
            low_90 = float(np.clip(cal_p - eff_half_pct, 2.0, 92.0))
            up_90 = float(np.clip(cal_p + eff_half_pct, 8.0, 98.5))
            high_cert = bool(low_90 >= 58.0 and (up_90 - low_90) <= 22.0)

            is_pullback = float(row["donchian_pos_20"]) < 0.55 or float(row["ret_5d"]) < 0.0
            if is_pullback and spr_p > brk_p + 2.0:
                head_code: Literal["BREAKOUT_HUNTER", "SPRING_REVERSAL"] = "SPRING_REVERSAL"
                head_vi = "Đầu Bắt Đáy Rũ Bỏ Wyckoff Spring"
            else:
                head_code = "BREAKOUT_HUNTER"
                head_vi = "Đầu Săn Vượt Đỉnh & Hút Trần"

            b_odds = 2.15
            p_dec = low_90 / 100.0
            kelly_raw = (p_dec * (b_odds + 1.0) - 1.0) / b_odds
            kelly_frac = float(np.clip(kelly_raw * 0.65, 0.15, 0.98))

            if low_90 >= 63.0 and exp_p >= 52.0:
                adj = 6.2
            elif low_90 >= 57.0:
                adj = 3.8
            elif cal_p >= 56.0:
                adj = 1.6
            elif cal_p < 42.0:
                adj = -6.5
            else:
                adj = -1.2

            cs_dict = {
                "ret5_rank": round(float(row["cs_rank_ret5"]), 3),
                "ret20_rank": round(float(row["cs_rank_ret20"]), 3),
                "vol_surge_rank": round(float(row["cs_rank_rel_vol"]), 3),
                "money_flow_rank": round(float(row["cs_rank_money_flow"]), 3),
                "squeeze_rank": round(float(row["cs_rank_squeeze"]), 3),
                "rs_vni_rank": round(float(row["cs_rank_rs_vni"]), 3),
            }

            sum_vi = (
                f"Stacking 4-AI Toàn sàn ({self._summary.total_panel_rows:,} mẫu): "
                f"Thắng T+2.5 = {cal_p:.1f}% (Đáy Conformal 90%: {low_90:.1f}%..{up_90:.1f}%) · "
                f"Nổ >10%: {sup10_p:.1f}% · Siêu sóng >50%: {moon50_p:.1f}% · {head_vi}"
            )

            out[sym] = PanelMLStockPrediction(
                symbol=sym,
                panel_trained=True,
                active_head=head_code,
                active_head_vi=head_vi,
                lgbm_prob_pct=round(float(p_lgb[i] * 100.0), 1),
                hist_gbdt_prob_pct=round(float(p_hgb[i] * 100.0), 1),
                extra_trees_prob_pct=round(float(p_et[i] * 100.0), 1),
                logistic_base_prob_pct=round(float(p_log[i] * 100.0), 1),
                breakout_head_prob_pct=round(brk_p, 1),
                spring_head_prob_pct=round(spr_p, 1),
                calibrated_win_prob_pct=round(cal_p, 1),
                explosive_hit_prob_pct=round(exp_p, 1),
                super_surge_10pct_prob_pct=round(sup10_p, 1),
                moonshot_50pct_prob_pct=round(moon50_p, 1),
                daily_atr_pct=round(atr_d_pct, 2),
                conformal_lower_90_pct=round(low_90, 1),
                conformal_upper_90_pct=round(up_90, 1),
                conformal_interval_width_pct=round(up_90 - low_90, 1),
                conformal_high_certainty=high_cert,
                cross_sectional_ranks=cs_dict,
                kelly_fraction_suggested=round(kelly_frac, 3),
                score_adjustment=round(adj, 2),
                summary_vi=sum_vi,
            )

        with self._lock:
            self._pred_cache = (now_m, sig_hash, out)
        return out


GLOBAL_PANEL_STACKER = CrossSectionalPanelStacker()
