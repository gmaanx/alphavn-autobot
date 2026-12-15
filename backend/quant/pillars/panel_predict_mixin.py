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
    _attach_live_snapshot_ranks,
    _build_vni_lookup,
    _extract_single_symbol_frame,
)
from backend.quant.pillars.regime_gate import GLOBAL_MARKET_REGIME_GATE


def _build_universe_signature(
    bars_by_symbol: dict[str, pd.DataFrame],
    vnindex_df: pd.DataFrame | None,
    bundle_obj: Any,
) -> str:
    parts: list[str] = [str(id(bundle_obj))]
    for sym_k in sorted(bars_by_symbol.keys()):
        df_k = bars_by_symbol[sym_k]
        n_rows = len(df_k) if df_k is not None else 0
        if n_rows > 0:
            last_ts = str(df_k["ts"].iloc[-1]) if "ts" in df_k.columns else ""
            last_cl = f"{float(df_k['close'].iloc[-1]):.2f}" if "close" in df_k.columns else ""
        else:
            last_ts, last_cl = "", ""
        parts.append(f"{sym_k}:{n_rows}:{last_ts}:{last_cl}")
    if vnindex_df is not None and len(vnindex_df) > 0:
        v_ts = str(vnindex_df["ts"].iloc[-1]) if "ts" in vnindex_df.columns else ""
        parts.append(f"VNI:{len(vnindex_df)}:{v_ts}")
    return "|".join(parts)


class PanelPredictMixin:
    def predict_universe_batch(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        exchange_by_symbol: dict[str, Exchange],
        vnindex_df: pd.DataFrame | None = None,
    ) -> dict[str, PanelMLStockPrediction]:
        if not bars_by_symbol:
            return {}
        now_m = time.monotonic()
        sig_hash = _build_universe_signature(bars_by_symbol, vnindex_df, self._bundle)
        with self._lock:
            c_ts, c_hash, c_map = self._pred_cache
            if (now_m - c_ts) < 45.0 and c_hash == sig_hash and c_map:
                return c_map

        if self._bundle is None and len(bars_by_symbol) >= 8:
            low_ram = os.getenv("ALPHAVN_LOW_RAM", "").strip().lower() in ("1", "true", "yes")
            if not low_ram:
                self.train_on_panel(bars_by_symbol, exchange_by_symbol, vnindex_df=vnindex_df)

        gate_res = GLOBAL_MARKET_REGIME_GATE.evaluate(
            bars_by_symbol=bars_by_symbol,
            vnindex_df=vnindex_df,
            exchange_by_symbol=exchange_by_symbol,
        )

        vni_lookup = _build_vni_lookup(vnindex_df)
        latest_rows: list[pd.DataFrame] = []
        prev3_flags: list[float] = []
        for sym, df in bars_by_symbol.items():
            if sym == "VNINDEX" or len(df) < 40:
                continue
            exch = exchange_by_symbol.get(sym, Exchange.HOSE)
            tail_df = df.iloc[-95:] if len(df) > 95 else df
            sub = _extract_single_symbol_frame(sym, exch, tail_df, vni_map=vni_lookup, compute_targets=False)
            if not sub.empty:
                latest_rows.append(sub.iloc[[-1]].copy())
                if len(sub) >= 4:
                    prev3_flags.append(1.0 if float(sub.iloc[-4]["ema20_dist_atr"]) > 0 else 0.0)

        if not latest_rows:
            return {}

        prev3_b = float(np.mean(prev3_flags)) if prev3_flags else None
        snap_df = _attach_live_snapshot_ranks(pd.concat(latest_rows, ignore_index=True), prev3_b)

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
                out[sym] = PanelMLStockPrediction(
                    symbol=sym,
                    cross_sectional_ranks=cs_dict,
                    market_regime_v23=gate_res.regime_code,
                    regime_entry_allowed=(gate_res.regime_code != "DISTRIBUTION_DEFENSIVE"),
                )
            return out

        x_live_raw = snap_df[PANEL_FEATURE_COLS].replace([np.inf, -np.inf], np.nan)
        x_live = bundle["scaler"].transform(bundle["imputer"].transform(x_live_raw))

        p_log = bundle["log_clf"].predict_proba(x_live)[:, 1]
        p_lgb = bundle["lgbm_clf"].predict_proba(x_live)[:, 1]
        p_hgb = bundle["hgb_clf"].predict_proba(x_live)[:, 1]
        p_et = bundle["et_clf"].predict_proba(x_live)[:, 1]
        exp_m = bundle.get("exp_lgbm")
        p_exp_b = exp_m.predict_proba(x_live)[:, 1] if exp_m is not None else np.full(len(x_live), float(bundle.get("exp_prior", 0.15)))
        spr_m = bundle.get("spr_lgbm")
        p_spr_b = spr_m.predict_proba(x_live)[:, 1] if spr_m is not None else np.full(len(x_live), float(bundle.get("spr_prior", 0.15)))
        sup10_m = bundle.get("super10_lgbm")
        p_sup10_b = sup10_m.predict_proba(x_live)[:, 1] if sup10_m is not None else np.full(len(x_live), float(bundle.get("super10_prior", 0.05)))
        moon50_m = bundle.get("moonshot50_lgbm")
        p_moon50_b = moon50_m.predict_proba(x_live)[:, 1] if moon50_m is not None else np.full(len(x_live), float(bundle.get("moonshot50_prior", 0.02)))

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
            low_90 = float(np.clip(cal_p - eff_half_pct, 1.0, 92.0))
            up_90 = float(np.clip(cal_p + eff_half_pct, 8.0, 98.5))
            high_cert = bool(low_90 >= 58.0 and (up_90 - low_90) <= 22.0)

            is_pullback = float(row["donchian_pos_20"]) < 0.55 or float(row["ret_5d"]) < 0.0
            if not gate_res.allow_breakout_entries or (is_pullback and spr_p > brk_p + 2.0):
                head_code: Literal["BREAKOUT_HUNTER", "SPRING_REVERSAL"] = "SPRING_REVERSAL"
                head_vi = "Đầu Pullback / Bắt Đáy Wyckoff Spring"
            else:
                head_code = "BREAKOUT_HUNTER"
                head_vi = "Đầu Săn Vượt Đỉnh & Hút Trần"

            ret_3d_pct = float(row["ret_3d"]) * 100.0
            regime_allowed = bool(
                gate_res.regime_code == "BULL_EXPANSION"
                or (gate_res.regime_code == "SIDEWAYS_SELECTIVE" and head_code == "SPRING_REVERSAL" and ret_3d_pct <= 1.5)
                or (gate_res.regime_code == "PANIC_CAPITULATION" and float(row["rsi_2_norm"]) * 50.0 + 50.0 <= 10.0)
            )

            b_odds = 2.15
            p_dec = max(0.01, low_90 / 100.0)
            kelly_raw = (p_dec * b_odds - (1.0 - p_dec)) / b_odds
            kelly_frac = float(np.clip(0.20 * kelly_raw, 0.0, 0.35))

            if not regime_allowed:
                adj = -8.5
            elif low_90 >= 63.0 and exp_p >= 52.0:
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
                f"Stacking AI v23.0 [{gate_res.regime_code}] ({self._summary.total_panel_rows:,} mẫu 13:00 T+2.5): "
                f"Thắng = {cal_p:.1f}% (Conformal 90% p_low={low_90:.1f}%) · {head_vi}"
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
                kelly_fraction_suggested=round(kelly_frac, 4),
                market_regime_v23=gate_res.regime_code,
                regime_entry_allowed=regime_allowed,
                score_adjustment=round(adj, 2),
                summary_vi=sum_vi,
            )

        with self._lock:
            self._pred_cache = (now_m, sig_hash, out)
        return out
