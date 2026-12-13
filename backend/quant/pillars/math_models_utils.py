from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

SignalTag = Literal["MUA_MANH", "UNG_HO_MUA", "TRUNG_LAP", "CANH_BAO_BAN"]


class MathFormulaResult(BaseModel):
    formula_id: str
    name_vi: str
    domain_vi: str
    citation: str
    raw_value: float
    score: float = Field(ge=0.0, le=100.0)
    signal: SignalTag


class MathDomainSummary(BaseModel):
    domain_code: str
    domain_name_vi: str
    formula_count: int
    avg_score: float
    bullish_count: int
    bearish_count: int


class QuantitativeMathReport(BaseModel):
    composite_math_score: float = Field(ge=0.0, le=100.0)
    total_formulas: int
    bullish_formulas_count: int
    bearish_formulas_count: int
    neutral_formulas_count: int
    probabilistic_sharpe_pct: float
    omega_ratio: float
    hurst_exponent: float
    ou_half_life_bars: float
    shannon_entropy_norm: float
    kalman_velocity_pct: float
    vpin_order_toxicity: float
    cvar_95_pct: float
    regression_r2: float
    domain_summaries: list[MathDomainSummary] = Field(default_factory=list)
    formulas: list[MathFormulaResult] = Field(default_factory=list)


def _score_to_signal(score: float) -> SignalTag:
    if score >= 76.0:
        return "MUA_MANH"
    if score >= 60.0:
        return "UNG_HO_MUA"
    if score <= 36.0:
        return "CANH_BAO_BAN"
    return "TRUNG_LAP"


def _clamp_score(val: float) -> float:
    if not np.isfinite(val):
        return 50.0
    return round(float(np.clip(val, 4.0, 98.0)), 1)


def _safe_float(val: float, fallback: float = 0.0) -> float:
    if not np.isfinite(val):
        return fallback
    return round(float(val), 5)


def _ema_np(arr: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=float)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _wma_last(arr: np.ndarray, window: int) -> float:
    w = min(window, len(arr))
    if w <= 1:
        return float(arr[-1])
    sl = arr[-w:]
    weights = np.arange(1.0, w + 1.0)
    return float(np.dot(sl, weights) / weights.sum())


def _normal_cdf_approx(z: float) -> float:
    zc = float(np.clip(z, -6.0, 6.0))
    return float(0.5 * (1.0 + np.tanh(0.7978845608 * (zc + 0.044715 * (zc ** 3)))))
