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
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.preprocessing import RobustScaler

from backend.core.models import Exchange
from backend.core.vn_rules import ICT_TZ
from backend.quant.pillars.intraday_t25_labeler import three_way_purged_embargo_split
from backend.quant.pillars.panel_features import (
    PANEL_FEATURE_COLS,
    ModelComparisonMetric,
    PanelMLStockPrediction,
    PanelMLTrainingSummary,
    _attach_cross_sectional_ranks,
    _build_vni_lookup,
    _extract_single_symbol_frame,
)
from backend.quant.pillars.regime_gate import GLOBAL_MARKET_REGIME_GATE
from backend.quant.pillars.panel_predict_mixin import PanelPredictMixin


class CrossSectionalPanelStacker(PanelPredictMixin):
    def __init__(self, artifact_path: Path | None = None) -> None:
        default_dir = Path(__file__).resolve().parent.parent.parent / "storage"
        default_dir.mkdir(parents=True, exist_ok=True)
        self.artifact_path = artifact_path or (default_dir / "alphavn_panel_qlib_v23.joblib")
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
        bars_15m_by_symbol: dict[str, pd.DataFrame] | None = None,
    ) -> PanelMLTrainingSummary:
        vni_lookup = _build_vni_lookup(vnindex_df)
        frames: list[pd.DataFrame] = []
        distinct_syms = 0
        map_15m = bars_15m_by_symbol or {}
        for sym, df in bars_by_symbol.items():
            if sym == "VNINDEX" or len(df) < 55:
                continue
            exch = exchange_by_symbol.get(sym, Exchange.HOSE)
            sub = _extract_single_symbol_frame(sym, exch, df, vni_map=vni_lookup, compute_targets=True, df_15m=map_15m.get(sym))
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

        if len(valid_labeled) < 300:
            return self._summary

        raw_x_all = valid_labeled[PANEL_FEATURE_COLS]
        missing_rate_pct = float(raw_x_all.isna().mean().mean() * 100.0)

        tr_df, cal_df, te_df, purge_bars = three_way_purged_embargo_split(
            valid_labeled,
            train_frac=0.60,
            val_frac=0.20,
            purge_bars=10,
            embargo_bars=5,
        )
        if len(cal_df) < 50 or len(te_df) < 50:
            return self._summary

        imputer = SimpleImputer(strategy="median")
        scaler = RobustScaler()

        x_tr = scaler.fit_transform(imputer.fit_transform(tr_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)))
        x_cal = scaler.transform(imputer.transform(cal_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)))
        x_te = scaler.transform(imputer.transform(te_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)))

        y_tr_win = tr_df["y_t25_win"].astype(int).to_numpy()
        y_cal_win = cal_df["y_t25_win"].astype(int).to_numpy()
        y_te_win = te_df["y_t25_win"].astype(int).to_numpy()

        y_tr_exp = tr_df["y_explosive"].astype(int).to_numpy()
        y_te_exp = te_df["y_explosive"].astype(int).to_numpy()
        y_tr_spr = tr_df["y_spring"].astype(int).to_numpy()

        y_tr_sup10 = tr_df["y_super_10pct"].fillna(0.0).astype(int).to_numpy()
        y_te_sup10 = te_df["y_super_10pct"].fillna(0.0).astype(int).to_numpy()

        unique_tr_dts = np.sort(tr_df["ts"].unique())
        moon_cutoff_dt = unique_tr_dts[max(5, len(unique_tr_dts) - 38)]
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
        if len(np.unique(y_tr_win)) < 2:
            return self._summary
        log_clf = LogisticRegression(C=0.20, class_weight="balanced", max_iter=300, random_state=42).fit(x_tr, y_tr_win)
        lgbm_clf = LGBMClassifier(
            n_estimators=105, learning_rate=0.035, num_leaves=9, max_depth=4, min_child_samples=lgb_child,
            subsample=0.78, subsample_freq=1, colsample_bytree=0.70, reg_alpha=2.2, reg_lambda=4.0,
            class_weight="balanced", random_state=42, n_jobs=2, verbosity=-1,
        ).fit(x_tr, y_tr_win)
        hgb_clf = HistGradientBoostingClassifier(
            max_iter=105, learning_rate=0.035, max_leaf_nodes=11, min_samples_leaf=lgb_child,
            l2_regularization=3.5, random_state=42,
        ).fit(x_tr, y_tr_win)
        et_clf = ExtraTreesClassifier(
            n_estimators=150, max_depth=8, min_samples_leaf=leaf_sz, max_features="sqrt",
            class_weight="balanced", random_state=42, n_jobs=2,
        ).fit(x_tr, y_tr_win)

        exp_prior = float(np.mean(y_tr_exp)) if len(y_tr_exp) > 0 else 0.0
        spr_prior = float(np.mean(y_tr_spr)) if len(y_tr_spr) > 0 else 0.0
        sup10_prior = float(np.mean(y_tr_sup10)) if len(y_tr_sup10) > 0 else 0.0
        moon50_prior = float(np.mean(y_tr_moon)) if len(y_tr_moon) > 0 else 0.0

        exp_lgbm = (
            LGBMClassifier(
                n_estimators=130, learning_rate=0.045, num_leaves=19, max_depth=5, min_child_samples=35,
                subsample=0.80, colsample_bytree=0.75, reg_alpha=1.2, reg_lambda=2.2,
                class_weight="balanced", random_state=101, n_jobs=2, verbosity=-1,
            ).fit(x_tr, y_tr_exp)
            if len(np.unique(y_tr_exp)) >= 2
            else None
        )
        spr_lgbm = (
            LGBMClassifier(
                n_estimators=125, learning_rate=0.045, num_leaves=19, max_depth=5, min_child_samples=35,
                subsample=0.80, colsample_bytree=0.75, reg_alpha=1.2, reg_lambda=2.2,
                class_weight="balanced", random_state=202, n_jobs=2, verbosity=-1,
            ).fit(x_tr, y_tr_spr)
            if len(np.unique(y_tr_spr)) >= 2
            else None
        )
        super10_lgbm = (
            LGBMClassifier(
                n_estimators=140, learning_rate=0.045, num_leaves=21, max_depth=5, min_child_samples=35,
                subsample=0.80, colsample_bytree=0.75, reg_alpha=1.2, reg_lambda=2.2,
                class_weight="balanced", random_state=303, n_jobs=2, verbosity=-1,
            ).fit(x_tr, y_tr_sup10)
            if len(np.unique(y_tr_sup10)) >= 2
            else None
        )
        moonshot50_lgbm = (
            LGBMClassifier(
                n_estimators=140, learning_rate=0.040, num_leaves=19, max_depth=5, min_child_samples=35,
                subsample=0.80, colsample_bytree=0.75, reg_alpha=1.5, reg_lambda=2.5,
                class_weight="balanced", random_state=505, n_jobs=2, verbosity=-1,
            ).fit(x_tr_moon, y_tr_moon)
            if (len(x_tr_moon) == len(y_tr_moon) and len(np.unique(y_tr_moon)) >= 2)
            else None
        )

        p_cal_exp = exp_lgbm.predict_proba(x_cal)[:, 1] if exp_lgbm is not None else np.full(len(x_cal), exp_prior)
        p_cal_spr = spr_lgbm.predict_proba(x_cal)[:, 1] if spr_lgbm is not None else np.full(len(x_cal), spr_prior)
        base_cal_list = [
            log_clf.predict_proba(x_cal)[:, 1],
            lgbm_clf.predict_proba(x_cal)[:, 1],
            hgb_clf.predict_proba(x_cal)[:, 1],
            et_clf.predict_proba(x_cal)[:, 1],
            p_cal_exp,
            p_cal_spr,
        ]
        prior_weights = np.array(
            [0.12, 0.16, 0.16, 0.38, 0.10 if exp_lgbm is not None else 0.0, 0.08 if spr_lgbm is not None else 0.0],
            dtype=float,
        )
        prior_weights = prior_weights / max(1e-8, float(np.sum(prior_weights)))
        if len(np.unique(y_cal_win)) >= 2:
            skill_scores = [
                max(0.01, (float(roc_auc_score(y_cal_win, cp)) - 0.48) * 2.5 + float(average_precision_score(y_cal_win, cp)) * 0.8)
                * prior_weights[idx_m]
                for idx_m, cp in enumerate(base_cal_list)
            ]
            stack_weights = np.array(skill_scores, dtype=float)
            stack_weights = stack_weights / max(1e-8, float(np.sum(stack_weights)))
        else:
            stack_weights = prior_weights

        cal_raw_prob = np.column_stack(base_cal_list) @ stack_weights
        platt_cal = LogisticRegression(C=1.0, max_iter=300, random_state=42)
        if len(np.unique(y_cal_win)) >= 2:
            platt_cal.fit(cal_raw_prob.reshape(-1, 1), y_cal_win)
            cal_platt = platt_cal.predict_proba(cal_raw_prob.reshape(-1, 1))[:, 1]
            cal_iso_prob = 0.65 * cal_platt + 0.35 * cal_raw_prob if float(platt_cal.coef_[0][0]) > 0 else cal_raw_prob
        else:
            cal_iso_prob = cal_raw_prob

        exp_weights = np.array(
            [0.04, 0.24, 0.24, 0.08, 0.32 if exp_lgbm is not None else 0.0, 0.08 if spr_lgbm is not None else 0.0],
            dtype=float,
        )
        exp_weights = exp_weights / max(1e-8, float(np.sum(exp_weights)))
        non_conf_scores = np.abs(y_cal_win.astype(float) - cal_iso_prob)
        n_cal = len(non_conf_scores)
        alpha_lvl = 0.10
        q_level = min(0.99, np.ceil((n_cal + 1) * (1.0 - alpha_lvl)) / max(1, n_cal))
        q90_half_width = float(np.clip(float(np.quantile(non_conf_scores, q_level)) * 0.22, 0.04, 0.12))

        p_te_log = log_clf.predict_proba(x_te)[:, 1]
        p_te_lgb = lgbm_clf.predict_proba(x_te)[:, 1]
        p_te_hgb = hgb_clf.predict_proba(x_te)[:, 1]
        p_te_et = et_clf.predict_proba(x_te)[:, 1]
        p_te_exp_base = exp_lgbm.predict_proba(x_te)[:, 1] if exp_lgbm is not None else np.full(len(x_te), exp_prior)
        p_te_spr_base = spr_lgbm.predict_proba(x_te)[:, 1] if spr_lgbm is not None else np.full(len(x_te), spr_prior)

        p_te_meta_raw = np.column_stack([p_te_log, p_te_lgb, p_te_hgb, p_te_et, p_te_exp_base, p_te_spr_base]) @ stack_weights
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
            eval_model_slice("Stacked_Conformal_v23", p_te_final),
        ]
        best_cmp = comparisons[-1]

        top_k_te = max(20, int(len(p_te_final) * 0.05))
        top_te_outcomes = y_te_win[np.argsort(p_te_final)[-top_k_te:]]
        rng = np.random.default_rng(42)
        boot_means = [float(np.mean(rng.choice(top_te_outcomes, size=len(top_te_outcomes), replace=True)) * 100.0) for _ in range(200)]
        ci_low = float(np.percentile(boot_means, 2.5))
        ci_high = float(np.percentile(boot_means, 97.5))

        raw_imp = lgbm_clf.feature_importances_.astype(float)
        imp_sum = max(1.0, float(np.sum(raw_imp)))
        feat_pairs = sorted(
            [(col, round(float(val / imp_sum * 100.0), 2)) for col, val in zip(PANEL_FEATURE_COLS, raw_imp)],
            key=lambda x: x[1],
            reverse=True,
        )[:12]

        p_te_sup10 = super10_lgbm.predict_proba(x_te)[:, 1] if super10_lgbm is not None else np.full(len(x_te), sup10_prior)
        oos_sup10_hit = float(np.mean(y_te_sup10[np.argsort(p_te_sup10)[-top_k_te:]]) * 100.0)
        x_te_moon_eval = x_te[te_moon_mask] if int(np.sum(te_moon_mask)) >= 20 else x_te
        p_te_moon = (
            moonshot50_lgbm.predict_proba(x_te_moon_eval)[:, 1]
            if moonshot50_lgbm is not None
            else np.full(len(x_te_moon_eval), moon50_prior)
        )
        top_k_moon = max(10, int(len(p_te_moon) * 0.05))
        oos_moon50_hit = float(np.mean(y_te_moon[np.argsort(p_te_moon)[-top_k_moon:]]) * 100.0) if len(y_te_moon) > 0 else 0.0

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
            "exp_prior": exp_prior,
            "spr_prior": spr_prior,
            "super10_prior": sup10_prior,
            "moonshot50_prior": moon50_prior,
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


GLOBAL_PANEL_STACKER = CrossSectionalPanelStacker()
