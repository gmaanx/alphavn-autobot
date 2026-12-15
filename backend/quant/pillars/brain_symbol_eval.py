from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler

from backend.core.models import Exchange
from backend.quant.alpha_500_engine import Alpha500Synthesis, evaluate_alpha_500_ecosystem
from backend.quant.evolution_monte_carlo import ThompsonBanditSnapshot
from backend.quant.features import (
    FEATURE_COLUMNS,
    build_forward_labels,
    build_shifted_feature_frame,
    compute_causal_indicators,
)
from backend.quant.math_formulas import QuantitativeMathReport
from backend.quant.model import WalkForwardLGBMModel
from backend.quant.panel_ml_engine import PanelMLStockPrediction
from backend.quant.pillars.brain_models_candles import (
    AIModelVotes,
    RiskProfileType,
    _compute_composite_rs_raw,
    _compute_confluence_win_probability,
    _compute_efficiency_ratio,
    detect_japanese_candles_and_vsa,
)
from backend.quant.pillars.orthogonal_pillars import (
    FiveOrthogonalPillarsReport,
    build_universe_five_orthogonal_pillars,
)
from backend.quant.pillars.regime_gate import MarketRegimeGateResult
from backend.quant.signals import AlphaSignal, build_signal_from_row
from backend.quant.winrate_optimizer import (
    WinRateCalibrationReport,
    evaluate_empirical_winrate_and_meta_label,
)
from backend.quant.world_knowledge import WorldKnowledgeSynthesis


def evaluate_single_symbol_multi_ai(
    symbol: str,
    exchange: Exchange,
    df: pd.DataFrame,
    horizon_bars: int = 7,
) -> dict[str, Any] | None:
    if len(df) < 40:
        return None
    shifted_df = build_shifted_feature_frame(df, shift_bars=1)
    labels = build_forward_labels(shifted_df, horizon_bars=horizon_bars, round_trip_friction_pct=0.0016)
    purge_end = max(0, len(shifted_df) - horizon_bars)

    live_ind = compute_causal_indicators(df)
    latest_row = live_ind.iloc[-1]
    latest_x = live_ind.iloc[[-1]][FEATURE_COLUMNS]

    lgbm_model = WalkForwardLGBMModel(n_estimators=75, max_depth=4, num_leaves=11)
    prob_lgbm = 0.50
    prob_linear = 0.50
    prob_forest = 0.50
    models_fitted = False

    if purge_end >= 50:
        x_tr = shifted_df.iloc[:purge_end]
        y_tr = labels.iloc[:purge_end]
        valid_mask = y_tr.notna() & x_tr[FEATURE_COLUMNS].notna().any(axis=1)
        x_clean = x_tr.loc[valid_mask, FEATURE_COLUMNS]
        y_clean = y_tr.loc[valid_mask].astype(int)

        if len(x_clean) >= 45 and len(np.unique(y_clean.to_numpy())) >= 2:
            lgbm_model.fit(x_tr, y_tr)
            prob_lgbm = float(lgbm_model.predict_proba_up(latest_x)[0])

            lin_pipe = Pipeline(
                steps=[
                    ("imputer", SimpleImputer(strategy="median")),
                    ("scaler", RobustScaler()),
                    ("clf", LogisticRegression(C=0.4, class_weight="balanced", max_iter=300, random_state=42)),
                ]
            )
            lin_pipe.fit(x_clean, y_clean)
            prob_linear = float(np.clip(lin_pipe.predict_proba(latest_x)[:, 1][0], 0.03, 0.97))

            rf_pipe = Pipeline(
                steps=[
                    ("imputer", SimpleImputer(strategy="median")),
                    (
                        "clf",
                        ExtraTreesClassifier(
                            n_estimators=55,
                            max_depth=5,
                            min_samples_leaf=8,
                            class_weight="balanced",
                            random_state=42,
                            n_jobs=1,
                        ),
                    ),
                ]
            )
            rf_pipe.fit(x_clean, y_clean)
            prob_forest = float(np.clip(rf_pipe.predict_proba(latest_x)[:, 1][0], 0.03, 0.97))
            models_fitted = True

    ensemble_prob = 0.45 * prob_lgbm + 0.30 * prob_linear + 0.25 * prob_forest
    spread_std = float(np.std([prob_lgbm, prob_linear, prob_forest]))
    consensus_pct = float(np.clip((1.0 - spread_std * 2.8) * 100.0, 20.0, 99.0)) if models_fitted else 0.0

    as_of_dt = latest_row["ts"].to_pydatetime()
    alpha_signal: AlphaSignal = build_signal_from_row(
        symbol=symbol,
        exchange=exchange,
        as_of=as_of_dt,
        reference_close_vnd=float(latest_row["close"]),
        feature_row=latest_row,
        ml_probability=ensemble_prob,
        ml_fitted=models_fitted,
    )

    rr = max(0.5, alpha_signal.risk_reward_ratio)
    raw_kelly = ensemble_prob - (1.0 - ensemble_prob) / rr
    q_kelly_pct = float(np.clip(raw_kelly * 0.20 * 100.0, 0.0, 35.0))

    candle_score, candle_patterns = detect_japanese_candles_and_vsa(live_ind)
    closes = df["close"].astype(float)
    er_14 = _compute_efficiency_ratio(closes, period=14)
    rs_raw = _compute_composite_rs_raw(closes)
    ema20_above = bool(float(latest_row["close"]) > float(latest_row["ema_20_raw"])) if pd.notna(latest_row["ema_20_raw"]) else False
    ema50_above = bool(float(latest_row["close"]) > float(latest_row["ema_50_raw"])) if pd.notna(latest_row["ema_50_raw"]) else False

    return {
        "signal": alpha_signal,
        "ai_votes": AIModelVotes(
            lgbm_prob_pct=round(prob_lgbm * 100.0, 1),
            linear_factor_prob_pct=round(prob_linear * 100.0, 1),
            forest_regime_prob_pct=round(prob_forest * 100.0, 1),
            ensemble_prob_pct=round(ensemble_prob * 100.0, 1),
            consensus_score_pct=round(consensus_pct, 1),
            kelly_fraction_pct=round(q_kelly_pct, 1),
        ),
        "candle_score": candle_score,
        "candle_patterns": candle_patterns,
        "er_14": er_14,
        "rs_raw": rs_raw,
        "ema20_above": ema20_above,
        "ema50_above": ema50_above,
    }


def score_universe_with_five_orthogonal_pillars(
    target_sym: str,
    evaluated_universe: dict[str, dict[str, Any]],
    df_by_sym: dict[str, pd.DataFrame],
    syn_results: dict[str, tuple[WorldKnowledgeSynthesis, QuantitativeMathReport]],
    rs_rating_by_sym: dict[str, int],
    panel_preds_by_sym: dict[str, PanelMLStockPrediction],
    bandit_snap: ThompsonBanditSnapshot,
    vnindex_df: pd.DataFrame | None,
    regime_gate: MarketRegimeGateResult,
    risk_profile: RiskProfileType,
    ai_committee_decision: str | None,
) -> tuple[
    dict[str, WorldKnowledgeSynthesis],
    dict[str, QuantitativeMathReport],
    dict[str, WinRateCalibrationReport],
    dict[str, Alpha500Synthesis],
    dict[str, FiveOrthogonalPillarsReport],
    dict[str, float],
    dict[str, float],
]:
    world_by_sym: dict[str, WorldKnowledgeSynthesis] = {}
    math_by_sym: dict[str, QuantitativeMathReport] = {}
    winrate_by_sym: dict[str, WinRateCalibrationReport] = {}
    alpha500_by_sym: dict[str, Alpha500Synthesis] = {}

    for k, ev in evaluated_universe.items():
        sig_k: AlphaSignal = ev["signal"]
        local_votes: AIModelVotes = ev["ai_votes"]
        p_ml = panel_preds_by_sym.get(k)
        if p_ml is not None and p_ml.panel_trained:
            blend_lgb = 0.70 * p_ml.lgbm_prob_pct + 0.30 * local_votes.lgbm_prob_pct
            blend_lin = 0.65 * p_ml.hist_gbdt_prob_pct + 0.35 * local_votes.linear_factor_prob_pct
            blend_for = 0.70 * p_ml.extra_trees_prob_pct + 0.30 * local_votes.forest_regime_prob_pct
            blend_ens = 0.72 * p_ml.calibrated_win_prob_pct + 0.28 * local_votes.ensemble_prob_pct
            std_3 = float(np.std([blend_lgb, blend_lin, blend_for]))
            cons_pct = float(np.clip(100.0 - std_3 * 2.2, 25.0, 99.0))
            ev["ai_votes"] = AIModelVotes(
                lgbm_prob_pct=round(float(np.clip(blend_lgb, 2.0, 98.0)), 1),
                linear_factor_prob_pct=round(float(np.clip(blend_lin, 2.0, 98.0)), 1),
                forest_regime_prob_pct=round(float(np.clip(blend_for, 2.0, 98.0)), 1),
                ensemble_prob_pct=round(float(np.clip(blend_ens, 2.0, 98.0)), 1),
                consensus_score_pct=round(cons_pct, 1),
                kelly_fraction_pct=round(float(p_ml.kelly_fraction_suggested * 100.0), 1),
            )

        world_k, math_k = syn_results[k]
        wr_k = evaluate_empirical_winrate_and_meta_label(k, df_by_sym[k], horizon_bars=6)
        a500_k = evaluate_alpha_500_ecosystem(
            symbol=k,
            exchange=sig_k.exchange,
            df=df_by_sym[k],
            world_k=world_k,
            math_k=math_k,
            vnindex_df=vnindex_df,
            cross_sectional_ranks=p_ml.cross_sectional_ranks if p_ml is not None else None,
            bandit_multipliers=bandit_snap.arm_multipliers,
        )
        world_by_sym[k] = world_k
        math_by_sym[k] = math_k
        winrate_by_sym[k] = wr_k
        alpha500_by_sym[k] = a500_k

    syms_list = list(evaluated_universe.keys())
    ortho_by_sym = build_universe_five_orthogonal_pillars(
        symbols=syms_list,
        world_by_sym=world_by_sym,
        math_by_sym=math_by_sym,
        alpha500_by_sym=alpha500_by_sym,
        rs_rating_by_sym=rs_rating_by_sym,
    )

    regime_bonus = (
        4.0
        if regime_gate.regime_code == "BULL_EXPANSION"
        else (0.0 if regime_gate.regime_code == "SIDEWAYS_SELECTIVE" else -9.0)
    )
    master_score_by_sym: dict[str, float] = {}
    confluence_by_sym: dict[str, float] = {}

    for k in syms_list:
        ev = evaluated_universe[k]
        sig_k = ev["signal"]
        votes_k: AIModelVotes = ev["ai_votes"]
        world_k = world_by_sym[k]
        math_k = math_by_sym[k]
        wr_k = winrate_by_sym[k]
        a500_k = alpha500_by_sym[k]
        ortho_k = ortho_by_sym[k]
        p_ml = panel_preds_by_sym.get(k)

        raw_master = (
            0.56 * ortho_k.composite_orthogonal_score_pct
            + 0.16 * votes_k.ensemble_prob_pct
            + 0.12 * sig_k.conviction_score
            + 0.10 * wr_k.bayesian_win_rate_pct
            + 0.06 * float(ev["candle_score"])
            + wr_k.score_adjustment * 0.5
            + regime_bonus
        )
        if a500_k.distribution_veto:
            raw_master -= 15.0
        if world_k.weinstein_stage == 4 or world_k.elder_impulse_color == "RED":
            raw_master -= 10.0
        if math_k.vpin_order_toxicity > 0.68:
            raw_master -= 4.0
        if sig_k.rsi_14 > 74.0:
            raw_master -= (sig_k.rsi_14 - 74.0) * 1.5
        if risk_profile == "SAN_SONG_MANH_BAO" and p_ml is not None and p_ml.daily_atr_pct >= 2.35 and not a500_k.distribution_veto:
            raw_master += min(4.5, (p_ml.super_surge_10pct_prob_pct - 35.0) * 0.06)

        master_score_by_sym[k] = round(float(np.clip(raw_master, 5.0, 98.0)), 1)
        base_conf_k = _compute_confluence_win_probability(
            world_k=world_k,
            math_k=math_k,
            votes_k=votes_k,
            sig_k=sig_k,
            veto_active=(k == target_sym and (ai_committee_decision or "").upper() == "VETO"),
            ortho_score_pct=ortho_k.composite_orthogonal_score_pct,
        )
        panel_anchor = p_ml.calibrated_win_prob_pct if (p_ml is not None and p_ml.panel_trained) else wr_k.bayesian_win_rate_pct
        confluence_by_sym[k] = round(
            float(np.clip(0.45 * base_conf_k + 0.30 * wr_k.bayesian_win_rate_pct + 0.25 * panel_anchor, 15.0, 95.5)),
            1,
        )

    return (
        world_by_sym,
        math_by_sym,
        winrate_by_sym,
        alpha500_by_sym,
        ortho_by_sym,
        master_score_by_sym,
        confluence_by_sym,
    )
