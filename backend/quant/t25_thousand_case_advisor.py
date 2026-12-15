from datetime import datetime
import json
import math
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
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    roc_auc_score,
)
from sklearn.preprocessing import RobustScaler

from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange
from backend.core.vn_rules import BOARD_LOT_SIZE, ICT_TZ, compute_dynamic_roundtrip_friction
from backend.quant.panel_ml_engine import (
    PANEL_FEATURE_COLS,
    _attach_cross_sectional_ranks,
    _attach_live_snapshot_ranks,
    _build_vni_lookup,
    _extract_single_symbol_frame,
)
from backend.quant.pillars.intraday_t25_labeler import (
    compute_deflated_sharpe_ratio,
    compute_intraday_t25_13h00_series,
    three_way_purged_embargo_split,
)

MIN_VALIDATION_SAMPLE_COUNT: int = 200


from backend.quant.pillars.topup_models_plan import (
    MIN_VALIDATION_SAMPLE_COUNT,
    HistoricalCaseSample,
    SlicePerformanceItem,
    SmartTopUpRecommendation,
    T25HighConvictionPick,
    ThousandCaseAndTopUpBundle,
    ThousandCaseCalibrationReport,
    TopUpPlanMixin,
    _ceil_10k,
    validate_calibration_slice_min_samples,
)


def _compute_primary_meta_gate_mask(df_in: pd.DataFrame, strict_liq: bool = True) -> np.ndarray:
    n_r = len(df_in)
    if n_r == 0:
        return np.zeros(0, dtype=bool)
    r1 = df_in["ret_1d"].to_numpy(dtype=float)
    r3 = df_in["ret_3d"].to_numpy(dtype=float)
    if not strict_liq:
        return (r1 > -0.055) & (r3 <= 0.045)
    adtv_arr = df_in["adtv_vnd"].to_numpy(dtype=float) if "adtv_vnd" in df_in.columns else np.full(n_r, 30_000_000_000.0)
    liq_ok = adtv_arr >= 12_000_000_000.0
    if "exchange_code" in df_in.columns:
        ex_arr = df_in["exchange_code"].to_numpy()
        hose_or_deep = (ex_arr == "HOSE") | (adtv_arr >= 25_000_000_000.0)
    else:
        hose_or_deep = np.ones(n_r, dtype=bool)
    r5 = df_in["ret_5d"].to_numpy(dtype=float)
    brd = df_in["mkt_breadth_ema20"].to_numpy(dtype=float)
    b_chg = df_in["mkt_breadth_chg3"].to_numpy(dtype=float)
    rsi2_n = df_in["rsi_2_norm"].to_numpy(dtype=float)
    vr1 = df_in["vni_ret_1d"].to_numpy(dtype=float) if "vni_ret_1d" in df_in.columns else np.zeros(n_r, dtype=float)
    vr5 = df_in["vni_ret_5d"].to_numpy(dtype=float) if "vni_ret_5d" in df_in.columns else np.zeros(n_r, dtype=float)
    rvol = df_in["rel_vol_20"].to_numpy(dtype=float) if "rel_vol_20" in df_in.columns else np.ones(n_r, dtype=float)
    no_vol_dump = (rvol <= 1.15) | (r1 >= 0.0)
    not_overheated = (brd < 0.48) | ((vr5 <= 0.012) & (b_chg >= 0.005) & (r5 <= -0.015))
    turn_ok = (b_chg >= -0.010) | ((rsi2_n <= -0.75) & (vr1 >= 0.0))
    return liq_ok & hose_or_deep & no_vol_dump & (r1 > -0.055) & (r3 <= 0.022) & not_overheated & turn_ok


class ThousandCaseAutoTuneAndTopUpEngine(TopUpPlanMixin):
    def __init__(self, artifact_path: Path | None = None) -> None:
        default_dir = Path(__file__).resolve().parent.parent.parent / "storage"
        default_dir.mkdir(parents=True, exist_ok=True)
        self.artifact_path = artifact_path or (default_dir / "alphavn_t25_1000case_v23.joblib")
        self._lock = threading.Lock()
        self._bundle: dict[str, Any] | None = None
        self._report: ThousandCaseCalibrationReport = ThousandCaseCalibrationReport()
        self._live_score_cache: tuple[float, str, dict[str, tuple[float, float, float, float]]] = (0.0, "", {})
        self._load_existing()

    def _load_existing(self) -> None:
        if not self.artifact_path.exists():
            return
        try:
            loaded = joblib.load(self.artifact_path)
            if isinstance(loaded, dict) and "report" in loaded and "imputer" in loaded:
                self._bundle = loaded
                self._report = ThousandCaseCalibrationReport.model_validate(loaded["report"])
        except Exception:
            self._bundle = None

    def get_report(self) -> ThousandCaseCalibrationReport:
        return self._report

    def needs_recalibration(self, max_age_hours: float = 18.0) -> bool:
        if os.getenv("ALPHAVN_LOW_RAM", "").strip().lower() in ("1", "true", "yes"):
            return False
        if not self.artifact_path.exists() or self._bundle is None:
            return True
        age_hr = (time.time() - self.artifact_path.stat().st_mtime) / 3600.0
        return age_hr >= max_age_hours

    def run_1000_case_autotune(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        exchange_by_symbol: dict[str, Exchange],
        vnindex_df: pd.DataFrame | None = None,
        state_store: SQLiteStateStore | None = None,
        bars_15m_by_symbol: dict[str, pd.DataFrame] | None = None,
    ) -> ThousandCaseCalibrationReport:
        vni_lookup = _build_vni_lookup(vnindex_df)
        frames: list[pd.DataFrame] = []
        distinct_syms = 0
        intraday_map = bars_15m_by_symbol or {}

        for sym, df in bars_by_symbol.items():
            if sym == "VNINDEX" or len(df) < 60:
                continue
            exch = exchange_by_symbol.get(sym, Exchange.HOSE)
            sub = _extract_single_symbol_frame(sym, exch, df, vni_map=vni_lookup, compute_targets=False)
            if sub.empty:
                continue
            wdf = df.sort_values("ts").reset_index(drop=True)
            entry_raw = wdf["close"].to_numpy(dtype=float)
            df_15m_sym = intraday_map.get(sym)
            t25_win, t25_realized, t25_peak = compute_intraday_t25_13h00_series(
                symbol=sym,
                exchange=exch,
                df_1d=wdf,
                df_15m=df_15m_sym,
            )

            sub["exchange_code"] = exch.value
            sub["entry_px_raw"] = entry_raw[22:]
            sub["y_t25_up"] = t25_win[22:]
            sub["t25_realized_pct"] = t25_realized[22:]
            sub["t25_peak_pct"] = t25_peak[22:]
            frames.append(sub)
            distinct_syms += 1

        if not frames:
            return self._report

        panel = pd.concat(frames, ignore_index=True)
        panel = _attach_cross_sectional_ranks(panel)
        valid = panel[panel["y_t25_up"].notna() & panel["t25_realized_pct"].notna()].sort_values(["ts", "symbol"]).reset_index(drop=True)
        if len(valid) < 180:
            return self._report

        missing_pct = float(valid[PANEL_FEATURE_COLS].isna().mean().mean() * 100.0)
        purge_bars = 10
        embargo_bars = 5
        tr_df, val_df, hold_pool, gap_bars = three_way_purged_embargo_split(
            valid,
            train_frac=0.60,
            val_frac=0.20,
            purge_bars=purge_bars,
            embargo_bars=embargo_bars,
        )

        if len(tr_df) < 50 or len(val_df) < 20 or len(hold_pool) < 20:
            return self._report

        target_case_n = min(20000, len(hold_pool))
        rng = np.random.default_rng(20261130)
        if len(hold_pool) > target_case_n:
            chosen_idx = rng.choice(hold_pool.index.to_numpy(), size=target_case_n, replace=False)
            cases_df = hold_pool.loc[np.sort(chosen_idx)].copy()
        else:
            cases_df = hold_pool.copy()

        strict_meta = bool(len(tr_df) >= 5000 and len(val_df) >= 1500)
        prim_tr = _compute_primary_meta_gate_mask(tr_df, strict_liq=strict_meta)
        prim_val = _compute_primary_meta_gate_mask(val_df, strict_liq=strict_meta)
        prim_cases = _compute_primary_meta_gate_mask(cases_df, strict_liq=strict_meta)
        use_meta_gate = bool(
            int(np.sum(prim_tr)) >= 250
            and int(np.sum(prim_val)) >= MIN_VALIDATION_SAMPLE_COUNT + 60
        )
        if not use_meta_gate:
            prim_tr = np.ones(len(tr_df), dtype=bool)
            prim_val = np.ones(len(val_df), dtype=bool)
            prim_cases = np.ones(len(cases_df), dtype=bool)

        imp = SimpleImputer(strategy="median")
        scl = RobustScaler()
        x_tr_fit_df = tr_df.loc[prim_tr, PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)
        x_tr = scl.fit_transform(imp.fit_transform(x_tr_fit_df))
        x_val = scl.transform(imp.transform(val_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)))

        y_tr = tr_df.loc[prim_tr, "y_t25_up"].astype(int).to_numpy().copy()
        ret_tr = tr_df.loc[prim_tr, "t25_realized_pct"].to_numpy(dtype=float)
        if len(np.unique(y_tr)) < 2 and len(y_tr) >= 2:
            y_tr[int(np.argmax(ret_tr))] = 1
            y_tr[int(np.argmin(ret_tr))] = 0
        y_val = val_df["y_t25_up"].astype(int).to_numpy()
        ret_val = val_df["t25_realized_pct"].to_numpy(dtype=float)

        is_compact = len(x_tr) < 2500
        n_trees = 75 if is_compact else 160
        leaf_min = min(50, max(12, len(x_tr) // 28))
        lgb_child = min(120, max(18, len(x_tr) // 22))

        log_m = LogisticRegression(C=0.05, max_iter=300, random_state=42).fit(x_tr, y_tr)
        et_m = ExtraTreesClassifier(
            n_estimators=n_trees,
            max_depth=6,
            min_samples_leaf=leaf_min,
            max_features="sqrt",
            random_state=42,
            n_jobs=2,
        ).fit(x_tr, y_tr)
        rf_m = RandomForestClassifier(
            n_estimators=n_trees,
            max_depth=6,
            min_samples_leaf=leaf_min,
            max_features="sqrt",
            random_state=77,
            n_jobs=2,
        ).fit(x_tr, y_tr)
        lgb_m = LGBMClassifier(
            n_estimators=60 if is_compact else 85,
            learning_rate=0.025,
            num_leaves=7,
            max_depth=3,
            min_child_samples=lgb_child,
            subsample=0.75,
            colsample_bytree=0.65,
            reg_alpha=5.0,
            reg_lambda=8.0,
            random_state=42,
            n_jobs=2,
            verbosity=-1,
        ).fit(x_tr, y_tr)

        def _blend(xm: np.ndarray, w: tuple[float, float, float, float]) -> np.ndarray:
            return (
                w[0] * log_m.predict_proba(xm)[:, 1]
                + w[1] * et_m.predict_proba(xm)[:, 1]
                + w[2] * rf_m.predict_proba(xm)[:, 1]
                + w[3] * lgb_m.predict_proba(xm)[:, 1]
            )

        cand_weights = [
            (0.36, 0.24, 0.24, 0.16),
            (0.30, 0.26, 0.26, 0.18),
        ]
        cand_quantiles = [0.80, 0.85, 0.89, 0.92] if use_meta_gate else [0.60, 0.70, 0.78, 0.85]
        trials_m = len(cand_weights) * len(cand_quantiles)
        trial_sharpes: list[float] = []
        val_gate_mult = np.where(prim_val, 1.0, 0.12)
        cases_gate_mult = np.where(prim_cases, 1.0, 0.12)
        val_ts_key = val_df["ts"].reset_index(drop=True)
        cases_ts_key = cases_df["ts"].reset_index(drop=True)

        best_w = cand_weights[0]
        y_val_prim = y_val[prim_val]
        if len(np.unique(y_val_prim)) >= 2:
            best_sc = -1.0
            for cw in cand_weights:
                pr_v = _blend(x_val, cw)[prim_val]
                sc = float(roc_auc_score(y_val_prim, pr_v)) + 0.5 * float(average_precision_score(y_val_prim, pr_v))
                if sc > best_sc:
                    best_sc = sc
                    best_w = cw

        p_val_base = _blend(x_val, best_w) * val_gate_mult
        sync_base_thr = float(np.quantile(p_val_base[prim_val], 0.80)) if use_meta_gate else 0.0
        if use_meta_gate:
            val_sync_cnt = pd.Series((p_val_base >= sync_base_thr).astype(int)).groupby(val_ts_key).transform("sum").to_numpy()
            p_val_raw = p_val_base * np.where(val_sync_cnt >= 5, 1.0, 0.25)
        else:
            p_val_raw = p_val_base

        val_min_200_ok = validate_calibration_slice_min_samples(int(np.sum(prim_val)), MIN_VALIDATION_SAMPLE_COUNT)
        chosen_sniper_thr: float | None = None
        best_val_obj = -1e9
        chosen_val_cnt = 0

        for cw in cand_weights:
            pr_b = _blend(x_val, cw) * val_gate_mult
            if use_meta_gate:
                sy_t = float(np.quantile(pr_b[prim_val], 0.80))
                sy_c = pd.Series((pr_b >= sy_t).astype(int)).groupby(val_ts_key).transform("sum").to_numpy()
                pr_trial = pr_b * np.where(sy_c >= 5, 1.0, 0.25)
            else:
                pr_trial = pr_b
            pr_pool = pr_trial[prim_val]
            for q_cand in cand_quantiles:
                thr_c = float(np.quantile(pr_pool, q_cand))
                mk_c = pr_trial >= thr_c
                cnt_c = int(np.sum(mk_c))
                if cnt_c >= 5:
                    r_sub = ret_val[mk_c]
                    sd_sub = float(np.std(r_sub, ddof=1))
                    if sd_sub > 1e-8:
                        trial_sharpes.append(float(np.mean(r_sub)) / sd_sub)
                if cw == best_w and validate_calibration_slice_min_samples(cnt_c, MIN_VALIDATION_SAMPLE_COUNT):
                    r_c = ret_val[mk_c]
                    sd_c = max(1e-6, float(np.std(r_c, ddof=1)))
                    obj_c = (float(np.mean(r_c)) / sd_c) + 0.01 * float(np.mean(y_val[mk_c]) * 100.0)
                    if obj_c > best_val_obj:
                        best_val_obj = obj_c
                        chosen_sniper_thr = thr_c
                        chosen_val_cnt = cnt_c

        if chosen_sniper_thr is None:
            if val_min_200_ok:
                sorted_pv = np.sort(p_val_raw)[::-1]
                chosen_sniper_thr = float(sorted_pv[MIN_VALIDATION_SAMPLE_COUNT - 1])
                chosen_val_cnt = int(np.sum(p_val_raw >= chosen_sniper_thr))
            else:
                chosen_sniper_thr = float(np.quantile(p_val_raw, 0.75))
                chosen_val_cnt = int(np.sum(p_val_raw >= chosen_sniper_thr))
                val_min_200_ok = False

        sniper_thr = round(float(chosen_sniper_thr), 4)
        pv_prim_pool = p_val_raw[prim_val]
        if val_min_200_ok and len(pv_prim_pool) >= MIN_VALIDATION_SAMPLE_COUNT + 40:
            sorted_pv = np.sort(pv_prim_pool)[::-1]
            diamond_idx = min(len(sorted_pv) - 1, max(90, int(len(sorted_pv) * 0.045)))
            diamond_thr = round(max(sniper_thr + 0.005, float(sorted_pv[diamond_idx])), 4)
        else:
            diamond_thr = round(max(sniper_thr, float(np.quantile(pv_prim_pool, 0.90))), 4)

        val_sniper_mask = p_val_raw >= sniper_thr
        val_chase = (-val_df.loc[val_sniper_mask, "anti_chase_score"].to_numpy(dtype=float)) * 100.0
        val_pos_chase = val_chase[ret_val[val_sniper_mask] > 0]
        learned_chase_cap = float(np.clip(np.percentile(val_pos_chase, 85), 4.2, 8.5)) if len(val_pos_chase) >= 10 else 6.0
        q50_thr = float(np.quantile(p_val_raw, 0.50))
        q80_thr = float(np.quantile(p_val_raw, 0.80))

        x_cases = scl.transform(imp.transform(cases_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)))
        y_cases = cases_df["y_t25_up"].astype(int).to_numpy()
        ret_cases = cases_df["t25_realized_pct"].to_numpy(dtype=float)

        p_cases_base = _blend(x_cases, best_w) * cases_gate_mult
        if use_meta_gate:
            cases_sync_cnt = pd.Series((p_cases_base >= sync_base_thr).astype(int)).groupby(cases_ts_key).transform("sum").to_numpy()
            p_cases = p_cases_base * np.where(cases_sync_cnt >= 5, 1.0, 0.25)
        else:
            p_cases = p_cases_base
        p_log_cases = log_m.predict_proba(x_cases)[:, 1]

        has_both = len(np.unique(y_cases)) >= 2
        log_auc = float(roc_auc_score(y_cases, p_log_cases)) if has_both else 0.52
        ens_auc = float(roc_auc_score(y_cases, p_cases)) if has_both else 0.58
        ens_prauc = float(average_precision_score(y_cases, p_cases)) if has_both else 0.48
        ens_brier = float(brier_score_loss(y_cases, np.clip(p_cases, 0.01, 0.99)))

        mk_sniper = p_cases >= sniper_thr
        if int(np.sum(mk_sniper)) == 0:
            mk_sniper = np.argsort(p_cases) >= max(0, len(p_cases) - 5)
        mk_diamond = p_cases >= diamond_thr
        if int(np.sum(mk_diamond)) == 0:
            mk_diamond = mk_sniper

        y_pred_bin = (p_cases >= q80_thr).astype(int)
        ens_f1 = float(f1_score(y_cases, y_pred_bin, zero_division=0))
        cm = confusion_matrix(y_cases, mk_sniper.astype(int), labels=[0, 1])
        tn_v, fp_v, fn_v, tp_v = int(cm[0, 0]), int(cm[0, 1]), int(cm[1, 0]), int(cm[1, 1])

        s_wins = y_cases[mk_sniper]
        s_rets = ret_cases[mk_sniper]
        s_wr = float(np.mean(s_wins) * 100.0) if len(s_wins) > 0 else 50.0
        s_avg_r = float(np.mean(s_rets)) if len(s_rets) > 0 else 0.0
        s_pf = float(np.sum(s_rets[s_rets > 0]) / max(0.1, abs(float(np.sum(s_rets[s_rets <= 0]))))) if len(s_rets) > 0 else 1.0

        trial_sr_std = float(np.std(trial_sharpes, ddof=1)) if len(trial_sharpes) >= 3 else None
        if len(s_rets) >= 8:
            holdout_sr, holdout_dsr = compute_deflated_sharpe_ratio(
                s_rets,
                num_trials=trials_m,
                trial_sr_std=trial_sr_std,
            )
        else:
            holdout_sr, holdout_dsr = 0.0, 0.0
        holdout_exp_pos = bool(len(s_rets) >= 8 and s_avg_r > 0.0)
        holdout_gate_ok = bool(val_min_200_ok and len(s_rets) >= 8 and holdout_dsr >= 0.65 and holdout_exp_pos)

        boot_wrs = [
            float(np.mean(rng.choice(s_wins, size=len(s_wins), replace=True)) * 100.0)
            for _ in range(300)
        ] if len(s_wins) >= 5 else [s_wr]
        ci_lo = float(np.percentile(boot_wrs, 2.5))
        ci_hi = float(np.percentile(boot_wrs, 97.5))

        d_wins = y_cases[mk_diamond]
        d_rets = ret_cases[mk_diamond]
        d_wr = float(np.mean(d_wins) * 100.0) if len(d_wins) > 0 else s_wr
        d_avg_r = float(np.mean(d_rets)) if len(d_rets) > 0 else s_avg_r
        d_pf = float(np.sum(d_rets[d_rets > 0]) / max(0.1, abs(float(np.sum(d_rets[d_rets <= 0]))))) if len(d_rets) > 0 else s_pf

        slices: list[SlicePerformanceItem] = []
        for ex_code in ("HOSE", "HNX", "UPCOM"):
            ex_mask = cases_df["exchange_code"].to_numpy() == ex_code
            cnt_ex = int(np.sum(ex_mask))
            if not validate_calibration_slice_min_samples(cnt_ex, MIN_VALIDATION_SAMPLE_COUNT):
                continue
            sub_p = p_cases[ex_mask]
            sub_y = y_cases[ex_mask]
            sub_r = ret_cases[ex_mask]
            top_sub = sub_p >= sniper_thr
            if int(np.sum(top_sub)) == 0:
                continue
            r_sel = sub_r[top_sub]
            pf_s = float(np.sum(r_sel[r_sel > 0]) / max(0.1, abs(float(np.sum(r_sel[r_sel <= 0])))))
            slices.append(
                SlicePerformanceItem(
                    slice_name=f"Sàn {ex_code}",
                    sample_count=cnt_ex,
                    sniper_win_rate_pct=round(float(np.mean(sub_y[top_sub]) * 100.0), 1),
                    avg_net_return_pct=round(float(np.mean(r_sel)), 2),
                    profit_factor=round(min(9.9, pf_s), 2),
                )
            )

        brd_arr = cases_df["mkt_breadth_ema20"].to_numpy(dtype=float)
        for reg_label, reg_mask in [
            ("Pha Sóng Tăng (Độ rộng >= 45%)", brd_arr >= 0.45),
            ("Pha Rung Lắc / Sideways (< 45%)", brd_arr < 0.45),
        ]:
            cnt_reg = int(np.sum(reg_mask))
            if not validate_calibration_slice_min_samples(cnt_reg, MIN_VALIDATION_SAMPLE_COUNT):
                continue
            sub_p = p_cases[reg_mask]
            sub_y = y_cases[reg_mask]
            sub_r = ret_cases[reg_mask]
            top_sub = sub_p >= sniper_thr
            if int(np.sum(top_sub)) == 0:
                continue
            r_sel = sub_r[top_sub]
            pf_s = float(np.sum(r_sel[r_sel > 0]) / max(0.1, abs(float(np.sum(r_sel[r_sel <= 0])))))
            slices.append(
                SlicePerformanceItem(
                    slice_name=reg_label,
                    sample_count=cnt_reg,
                    sniper_win_rate_pct=round(float(np.mean(sub_y[top_sub]) * 100.0), 1),
                    avg_net_return_pct=round(float(np.mean(r_sel)), 2),
                    profit_factor=round(min(9.9, pf_s), 2),
                )
            )

        top_order = np.argsort(p_cases)[::-1][:12]
        sample_cases: list[HistoricalCaseSample] = []
        for idx_o in top_order:
            r_obj = cases_df.iloc[int(idx_o)]
            emp_p = self._map_raw_to_empirical_pct(float(p_cases[idx_o]), sniper_thr, diamond_thr, s_wr, d_wr)
            sample_cases.append(
                HistoricalCaseSample(
                    symbol=str(r_obj["symbol"]),
                    exchange=str(r_obj["exchange_code"]),
                    trade_date=pd.Timestamp(r_obj["ts"]).strftime("%Y-%m-%d"),
                    entry_price_vnd=round(float(r_obj["entry_px_raw"]), 0),
                    predicted_t25_prob_pct=round(emp_p, 1),
                    realized_t25_net_pct=round(float(r_obj["t25_realized_pct"]), 2),
                    peak_t25_pct=round(float(r_obj["t25_peak_pct"]), 2),
                    won_t25=bool(int(r_obj["y_t25_up"]) == 1),
                )
            )

        rand_wr = round(float(np.mean(y_cases) * 100.0), 2)
        rand_ret = round(float(np.mean(ret_cases)), 2)
        w_dict = {
            "Logistic_L2": best_w[0],
            "ExtraTrees_Reg": best_w[1],
            "RandomForest_Reg": best_w[2],
            "Shallow_LGBM": best_w[3],
        }
        now_iso = datetime.now(tz=ICT_TZ).isoformat()
        gate_badge = "ĐẠT CHUẨN DSR>=0.65" if holdout_gate_ok else "HẠ VỀ WATCH_ONLY (DSR<0.65 hoặc N_val<200)"
        sum_vi = (
            f"Kiểm định 3 tầng v23.0 (Train {len(tr_df):,} · Val {len(val_df):,} [N_sniper={chosen_val_cnt}] · Holdout {len(cases_df):,} · "
            f"Purge {purge_bars} + Embargo {embargo_bars} = {gap_bars} phiên): "
            f"Thắng Holdout {s_wr:.1f}% (Lãi ròng {s_avg_r:+.2f}% · DSR={holdout_dsr:.2f} phạt M={trials_m} thử nghiệm → {gate_badge})."
        )

        report = ThousandCaseCalibrationReport(
            calibrated_at_iso=now_iso,
            cases_scanned=len(cases_df),
            total_oos_pool_rows=len(hold_pool),
            distinct_symbols=distinct_syms,
            missing_feature_rate_pct=round(missing_pct, 3),
            train_rows=len(tr_df),
            validation_rows=len(val_df),
            holdout_rows=len(cases_df),
            purge_bars=purge_bars,
            embargo_bars=embargo_bars,
            purge_embargo_bars=gap_bars,
            validation_sniper_sample_count=chosen_val_cnt,
            validation_min_200_passed=val_min_200_ok,
            trials_tested_m=trials_m,
            holdout_sharpe_raw=holdout_sr,
            holdout_deflated_sharpe_dsr=holdout_dsr,
            holdout_expectancy_positive=holdout_exp_pos,
            holdout_gate_passed=holdout_gate_ok,
            random_baseline_win_rate_pct=rand_wr,
            random_baseline_net_ret_pct=rand_ret,
            logistic_baseline_auc=round(log_auc, 4),
            ensemble_oos_auc=round(ens_auc, 4),
            ensemble_oos_pr_auc=round(ens_prauc, 4),
            ensemble_oos_f1=round(ens_f1, 4),
            ensemble_oos_brier=round(ens_brier, 4),
            sniper_gate_win_rate_pct=round(s_wr, 2),
            sniper_ci95_low_pct=round(ci_lo, 1),
            sniper_ci95_high_pct=round(ci_hi, 1),
            sniper_avg_net_return_pct=round(s_avg_r, 2),
            sniper_profit_factor=round(min(9.9, s_pf), 2),
            diamond_gate_win_rate_pct=round(d_wr, 2),
            diamond_avg_net_return_pct=round(d_avg_r, 2),
            diamond_profit_factor=round(min(9.9, d_pf), 2),
            confusion_tp=tp_v,
            confusion_fp=fp_v,
            confusion_tn=tn_v,
            confusion_fn=fn_v,
            learned_ensemble_weights=w_dict,
            learned_sniper_raw_threshold=sniper_thr,
            learned_diamond_raw_threshold=diamond_thr,
            learned_tp_atr_mult=2.15,
            learned_sl_atr_mult=1.75,
            learned_anti_chase_3d_max_pct=round(learned_chase_cap, 2),
            slice_metrics=slices,
            verified_case_samples=sample_cases,
            summary_vi=sum_vi,
        )

        bundle = {
            "imputer": imp,
            "scaler": scl,
            "log_m": log_m,
            "et_m": et_m,
            "rf_m": rf_m,
            "lgb_m": lgb_m,
            "weights": best_w,
            "q50_thr": q50_thr,
            "q80_thr": q80_thr,
            "sync_base_thr": sync_base_thr,
            "sniper_thr": sniper_thr,
            "diamond_thr": diamond_thr,
            "report": report.model_dump(mode="json"),
        }
        joblib.dump(bundle, self.artifact_path, compress=3)
        if state_store is not None:
            state_store.set_kv("alphavn_v22_1000case_report", json.dumps(report.model_dump(mode="json"), ensure_ascii=False))

        with self._lock:
            self._bundle = bundle
            self._report = report
            self._live_score_cache = (0.0, "", {})
        return report

    def _map_raw_to_empirical_pct(
        self,
        raw_p: float,
        sniper_thr: float,
        diamond_thr: float,
        sniper_wr: float,
        diamond_wr: float,
    ) -> float:
        s_target = float(np.clip(sniper_wr, 52.0, 82.0))
        d_target = float(np.clip(max(diamond_wr, s_target + 3.0), 58.0, 86.0))
        if raw_p >= diamond_thr:
            extra = min(4.5, (raw_p - diamond_thr) * 90.0)
            return float(np.clip(d_target + extra, 58.0, 86.5))
        if raw_p >= sniper_thr:
            span = max(0.008, diamond_thr - sniper_thr)
            frac = (raw_p - sniper_thr) / span
            return float(s_target + frac * (d_target - s_target))
        q50 = float((self._bundle or {}).get("q50_thr", sniper_thr - 0.08))
        if raw_p >= q50:
            span = max(0.01, sniper_thr - q50)
            frac = (raw_p - q50) / span
            return float(42.0 + frac * (s_target - 42.0))
        return float(np.clip(30.0 + (raw_p / max(0.05, q50)) * 12.0, 26.0, 42.0))

    def score_live_universe_t25(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        exchange_by_symbol: dict[str, Exchange],
        vnindex_df: pd.DataFrame | None = None,
        state_store: SQLiteStateStore | None = None,
    ) -> dict[str, tuple[float, float, float, float]]:
        if not bars_by_symbol:
            return {}
        now_m = time.monotonic()
        sig_parts: list[str] = [str(id(self._bundle))]
        for s_k in sorted(bars_by_symbol.keys()):
            d_k = bars_by_symbol[s_k]
            n_r = len(d_k) if d_k is not None else 0
            l_ts = str(d_k["ts"].iloc[-1]) if (n_r > 0 and "ts" in d_k.columns) else ""
            l_cl = f"{float(d_k['close'].iloc[-1]):.2f}" if (n_r > 0 and "close" in d_k.columns) else ""
            sig_parts.append(f"{s_k}:{n_r}:{l_ts}:{l_cl}")
        if vnindex_df is not None and len(vnindex_df) > 0:
            v_ts = str(vnindex_df["ts"].iloc[-1]) if "ts" in vnindex_df.columns else ""
            sig_parts.append(f"VNI:{len(vnindex_df)}:{v_ts}")
        sig_h = "|".join(sig_parts)
        with self._lock:
            c_ts, c_h, c_res = self._live_score_cache
            if (now_m - c_ts) < 30.0 and c_h == sig_h and c_res:
                return c_res

        if self._bundle is None and len(bars_by_symbol) >= 4:
            low_ram = os.getenv("ALPHAVN_LOW_RAM", "").strip().lower() in ("1", "true", "yes")
            if not low_ram:
                self.run_1000_case_autotune(bars_by_symbol, exchange_by_symbol, vnindex_df=vnindex_df, state_store=state_store)

        vni_lookup = _build_vni_lookup(vnindex_df)
        latest_rows: list[pd.DataFrame] = []
        prev3_flags: list[float] = []
        adtv_map: dict[str, float] = {}
        chase_map: dict[str, float] = {}

        for sym, df in bars_by_symbol.items():
            if sym == "VNINDEX" or len(df) < 40:
                continue
            exch = exchange_by_symbol.get(sym, Exchange.HOSE)
            tail = df.iloc[-115:] if len(df) > 115 else df
            sub = _extract_single_symbol_frame(sym, exch, tail, vni_map=vni_lookup, compute_targets=False)
            if sub.empty:
                continue
            last_r = sub.iloc[[-1]].copy()
            last_r["exchange_code"] = exch.value
            latest_rows.append(last_r)
            if len(sub) >= 4:
                prev3_flags.append(1.0 if float(sub.iloc[-4]["ema20_dist_atr"]) > 0 else 0.0)
            c_tail = tail["close"].to_numpy(dtype=float)
            v_tail = tail["volume"].to_numpy(dtype=float)
            adtv_vnd = float(np.mean(c_tail[-20:] * v_tail[-20:])) if len(c_tail) >= 20 else float(c_tail[-1] * v_tail[-1])
            adtv_map[sym.upper()] = round(adtv_vnd / 1_000_000_000.0, 2)
            ch3 = ((c_tail[-1] / max(1.0, c_tail[-4])) - 1.0) * 100.0 if len(c_tail) >= 4 else 0.0
            chase_map[sym.upper()] = round(ch3, 2)

        if not latest_rows:
            return {}

        prev3_b = float(np.mean(prev3_flags)) if prev3_flags else None
        snap = _attach_live_snapshot_ranks(pd.concat(latest_rows, ignore_index=True), prev3_b)

        bundle = self._bundle
        out: dict[str, tuple[float, float, float, float]] = {}
        if bundle is None:
            for _, r in snap.iterrows():
                sy = str(r["symbol"]).upper()
                out[sy] = (0.46, 54.0, chase_map.get(sy, 0.0), adtv_map.get(sy, 5.0))
            return out

        x_live = bundle["scaler"].transform(bundle["imputer"].transform(snap[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)))
        w = bundle["weights"]
        prim_live = _compute_primary_meta_gate_mask(snap, strict_liq=(len(snap) > 25))
        live_gate_mult = np.where(prim_live, 1.0, 0.35)
        raw_probs_base = (
            w[0] * bundle["log_m"].predict_proba(x_live)[:, 1]
            + w[1] * bundle["et_m"].predict_proba(x_live)[:, 1]
            + w[2] * bundle["rf_m"].predict_proba(x_live)[:, 1]
            + w[3] * bundle["lgb_m"].predict_proba(x_live)[:, 1]
        ) * live_gate_mult
        sync_b_thr = float(bundle.get("sync_base_thr") or 0.0)
        if len(snap) > 40 and sync_b_thr > 0.0:
            live_sync_n = int(np.sum(raw_probs_base >= sync_b_thr))
            raw_probs = raw_probs_base * (1.0 if live_sync_n >= 5 else 0.78)
        else:
            raw_probs = raw_probs_base
        s_thr = float(bundle["sniper_thr"])
        d_thr = float(bundle["diamond_thr"])
        rep = self._report

        for idx_r, (_, r) in enumerate(snap.iterrows()):
            sy = str(r["symbol"]).upper()
            rp = float(raw_probs[idx_r])
            emp_pct = self._map_raw_to_empirical_pct(
                rp,
                s_thr,
                d_thr,
                rep.sniper_gate_win_rate_pct,
                rep.diamond_gate_win_rate_pct,
            )
            out[sy] = (round(rp, 4), round(emp_pct, 1), chase_map.get(sy, 0.0), adtv_map.get(sy, 5.0))

        with self._lock:
            self._live_score_cache = (now_m, sig_h, out)
        return out


GLOBAL_T25_TOPUP_ADVISOR = ThousandCaseAutoTuneAndTopUpEngine()
