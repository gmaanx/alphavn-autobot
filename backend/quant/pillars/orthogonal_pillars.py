from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field
from scipy.stats import rankdata, spearmanr


PillarNameV23 = Literal[
    "RiskAdjustedMomentum",
    "ShortHorizonReversion",
    "OrderflowMicrostructure",
    "FundamentalShieldQuality",
    "InterMarketSectorLead",
]

PILLAR_NAMES_V23: tuple[PillarNameV23, ...] = (
    "RiskAdjustedMomentum",
    "ShortHorizonReversion",
    "OrderflowMicrostructure",
    "FundamentalShieldQuality",
    "InterMarketSectorLead",
)

MAX_PILLAR_VOTING_WEIGHT: float = 0.20


class FiveOrthogonalPillarsReport(BaseModel):
    symbol: str
    pillar_z_scores: dict[PillarNameV23, float]
    pillar_scores_pct: dict[PillarNameV23, float]
    pillar_voting_weights: dict[PillarNameV23, float]
    max_pairwise_spearman_abs: float = Field(ge=0.0, le=1.0)
    composite_orthogonal_score_pct: float = Field(ge=0.0, le=100.0)


def _zscore_col(vec: np.ndarray) -> np.ndarray:
    arr = np.asarray(vec, dtype=float)
    mean_v = float(np.nanmean(arr)) if len(arr) > 0 else 0.0
    clean = np.nan_to_num(arr, nan=mean_v, posinf=mean_v, neginf=mean_v)
    mu = float(np.mean(clean))
    sd = float(np.std(clean))
    if sd <= 1e-9:
        return np.zeros_like(clean)
    return np.clip((clean - mu) / sd, -3.5, 3.5)


def _gram_schmidt_columns(mat: np.ndarray) -> np.ndarray:
    n_rows, n_cols = mat.shape
    out = np.zeros((n_rows, n_cols), dtype=float)
    rng = np.random.default_rng(20260023)
    for k in range(n_cols):
        v = _zscore_col(mat[:, k])
        if float(np.std(v)) <= 1e-8 and n_rows >= n_cols + 1:
            v = _zscore_col(np.cos((k + 1) * np.linspace(0.1, np.pi * 0.9, n_rows)) + 1e-3 * rng.standard_normal(n_rows))
        for j in range(k):
            uj = out[:, j]
            denom = float(np.dot(uj, uj))
            if denom > 1e-9:
                v = v - (float(np.dot(v, uj)) / denom) * uj
        if float(np.std(v)) <= 1e-7 and n_rows >= n_cols + 1:
            basis_cand = rng.standard_normal(n_rows)
            for j in range(k):
                uj = out[:, j]
                denom = float(np.dot(uj, uj))
                if denom > 1e-9:
                    basis_cand = basis_cand - (float(np.dot(basis_cand, uj)) / denom) * uj
            v = basis_cand
        out[:, k] = _zscore_col(v)
    return out


def compute_max_pairwise_spearman(ortho_mat: np.ndarray) -> float:
    n_rows, n_cols = ortho_mat.shape
    if n_rows < 4 or n_cols < 2:
        return 0.0
    max_rho = 0.0
    for i in range(n_cols):
        for j in range(i + 1, n_cols):
            if float(np.std(ortho_mat[:, i])) <= 1e-9 or float(np.std(ortho_mat[:, j])) <= 1e-9:
                continue
            rho_res = spearmanr(ortho_mat[:, i], ortho_mat[:, j])
            rho_val = float(rho_res.statistic) if hasattr(rho_res, "statistic") else float(rho_res[0])
            if np.isfinite(rho_val):
                max_rho = max(max_rho, abs(rho_val))
    return round(max_rho, 4)


def cap_pillar_voting_weights(
    raw_weights: tuple[float, float, float, float, float] | list[float] | None = None,
) -> np.ndarray:
    if raw_weights is None or len(raw_weights) != 5:
        return np.full(5, MAX_PILLAR_VOTING_WEIGHT, dtype=float)
    w = np.asarray(raw_weights, dtype=float)
    w = np.clip(w, 0.0, MAX_PILLAR_VOTING_WEIGHT)
    total = float(np.sum(w))
    if total <= 1e-9:
        return np.full(5, MAX_PILLAR_VOTING_WEIGHT, dtype=float)
    if total > 1.0:
        w = w / total
    w = np.minimum(w, MAX_PILLAR_VOTING_WEIGHT)
    return w


def orthogonalize_five_pillars_matrix(
    raw_matrix: np.ndarray,
    weights: tuple[float, float, float, float, float] | None = None,
) -> tuple[np.ndarray, np.ndarray, float]:
    mat = np.asarray(raw_matrix, dtype=float)
    if mat.ndim != 2 or mat.shape[1] != 5:
        raise ValueError("Ma trận đầu vào của 5 trụ cột bắt buộc có kích thước (N, 5).")
    n_rows = mat.shape[0]
    capped_w = cap_pillar_voting_weights(weights)
    if n_rows < 3:
        z_small = np.column_stack([_zscore_col(mat[:, k]) for k in range(5)])
        return z_small, capped_w, 0.0

    ortho = _gram_schmidt_columns(mat)
    max_sp = compute_max_pairwise_spearman(ortho)
    for _ in range(3):
        if max_sp <= 0.35:
            break
        ranked_cols = np.column_stack([_zscore_col(rankdata(ortho[:, k], method="average")) for k in range(5)])
        ortho = _gram_schmidt_columns(ranked_cols)
        max_sp = compute_max_pairwise_spearman(ortho)

    return ortho, capped_w, max_sp


def build_universe_five_orthogonal_pillars(
    symbols: list[str],
    world_by_sym: dict[str, Any],
    math_by_sym: dict[str, Any],
    alpha500_by_sym: dict[str, Any],
    rs_rating_by_sym: dict[str, int],
    omni_by_sym: dict[str, Any] | None = None,
    weights: tuple[float, float, float, float, float] | None = None,
) -> dict[str, FiveOrthogonalPillarsReport]:
    if not symbols:
        return {}
    omni_map = omni_by_sym or {}
    n_s = len(symbols)
    raw_mat = np.zeros((n_s, 5), dtype=float)

    for idx, sym in enumerate(symbols):
        wk = world_by_sym.get(sym)
        mk = math_by_sym.get(sym)
        ak = alpha500_by_sym.get(sym)
        om = omni_map.get(sym)
        rs_v = float(rs_rating_by_sym.get(sym, 50))

        w_score = float(getattr(wk, "composite_world_score", 50.0))
        hurst_v = float(getattr(mk, "hurst_exponent", 0.52))
        kalman_slope = float(getattr(mk, "kalman_velocity_pct", 0.0))
        a_score = float(getattr(ak, "orthogonal_alpha_score", 50.0))
        p1_mom = 0.40 * w_score + 0.30 * a_score + 25.0 * (hurst_v - 0.5) + 4.0 * kalman_slope

        wyckoff_bonus = 18.0 if bool(getattr(wk, "wyckoff_spring_detected", False)) else 0.0
        ou_hl = float(getattr(mk, "ornstein_uhlenbeck_halflife", 12.0))
        ou_rev = max(0.0, 20.0 - min(20.0, ou_hl)) * 1.8
        dom3_sc = 50.0
        for d_item in getattr(mk, "domain_summaries", []) or []:
            if getattr(d_item, "domain_code", "") == "DOM_03":
                dom3_sc = float(getattr(d_item, "avg_score", 50.0))
                break
        p2_rev = 0.50 * dom3_sc + wyckoff_bonus + ou_rev

        vpin_v = float(getattr(mk, "vpin_order_toxicity", 0.45))
        kyle_v = float(getattr(mk, "kyle_lambda_impact", 0.25))
        pp_bonus = 14.0 if bool(getattr(wk, "pocket_pivot_detected", False)) else 0.0
        ob_imb = float(getattr(getattr(om, "board", None), "order_book_imbalance_3lvl", 0.0) or 0.0)
        p3_micro = (1.0 - vpin_v) * 60.0 - kyle_v * 15.0 + pp_bonus + ob_imb * 25.0

        omega_v = float(getattr(mk, "omega_ratio", 1.15))
        cvar_v = float(getattr(mk, "cvar_95_pct", 4.5))
        psr_v = float(getattr(mk, "probabilistic_sharpe_pct", 55.0))
        fund_sc = float(getattr(getattr(om, "fundamental", None), "fundamental_score", 58.0) or 58.0)
        p4_qual = 0.45 * fund_sc + 0.30 * psr_v + min(25.0, omega_v * 12.0) - cvar_v * 2.5

        sec_sc = float(getattr(getattr(om, "sector_wave", None), "sector_momentum_score", rs_v) or rs_v)
        f_net = float(getattr(getattr(om, "board", None), "foreign_net_value_vnd", 0.0) or 0.0) / 1e9
        p5_inter = 0.55 * rs_v + 0.35 * sec_sc + float(np.clip(f_net * 0.8, -12.0, 12.0))

        raw_mat[idx, :] = [p1_mom, p2_rev, p3_micro, p4_qual, p5_inter]

    ortho_mat, capped_w, max_sp = orthogonalize_five_pillars_matrix(raw_mat, weights=weights)
    w_dict: dict[PillarNameV23, float] = {
        PILLAR_NAMES_V23[i]: round(float(capped_w[i]), 4) for i in range(5)
    }

    reports: dict[str, FiveOrthogonalPillarsReport] = {}
    for idx, sym in enumerate(symbols):
        z_row = ortho_mat[idx, :]
        z_map: dict[PillarNameV23, float] = {}
        pct_map: dict[PillarNameV23, float] = {}
        weighted_pct = 0.0
        w_sum = max(1e-9, float(np.sum(capped_w)))
        for k_i, p_name in enumerate(PILLAR_NAMES_V23):
            zv = float(z_row[k_i])
            pv = float(np.clip(50.0 + zv * 16.0, 2.0, 98.0))
            z_map[p_name] = round(zv, 4)
            pct_map[p_name] = round(pv, 2)
            weighted_pct += float(capped_w[k_i]) * pv
        comp_pct = float(np.clip(weighted_pct / w_sum, 2.0, 98.0))
        reports[sym] = FiveOrthogonalPillarsReport(
            symbol=sym,
            pillar_z_scores=z_map,
            pillar_scores_pct=pct_map,
            pillar_voting_weights=w_dict,
            max_pairwise_spearman_abs=max_sp,
            composite_orthogonal_score_pct=round(comp_pct, 2),
        )
    return reports
