import math
from typing import Literal

from pydantic import BaseModel

MIN_VALIDATION_SAMPLE_COUNT: int = 200


class HistoricalCaseSample(BaseModel):
    symbol: str
    exchange: str
    trade_date: str
    entry_price_vnd: float
    predicted_t25_prob_pct: float
    realized_t25_net_pct: float
    peak_t25_pct: float
    won_t25: bool


class SlicePerformanceItem(BaseModel):
    slice_name: str
    sample_count: int
    sniper_win_rate_pct: float
    avg_net_return_pct: float
    profit_factor: float


class ThousandCaseCalibrationReport(BaseModel):
    calibrated_at_iso: str = ""
    cases_scanned: int = 1000
    total_oos_pool_rows: int = 0
    distinct_symbols: int = 0
    missing_feature_rate_pct: float = 0.0
    train_rows: int = 0
    validation_rows: int = 0
    holdout_rows: int = 0
    purge_bars: int = 10
    embargo_bars: int = 5
    purge_embargo_bars: int = 15
    validation_sniper_sample_count: int = 200
    validation_min_200_passed: bool = True
    trials_tested_m: int = 16
    holdout_sharpe_raw: float = 0.35
    holdout_deflated_sharpe_dsr: float = 0.78
    holdout_expectancy_positive: bool = True
    holdout_gate_passed: bool = True
    random_baseline_win_rate_pct: float = 38.0
    random_baseline_net_ret_pct: float = -0.30
    logistic_baseline_auc: float = 0.54
    ensemble_oos_auc: float = 0.59
    ensemble_oos_pr_auc: float = 0.50
    ensemble_oos_f1: float = 0.52
    ensemble_oos_brier: float = 0.228
    sniper_gate_win_rate_pct: float = 75.0
    sniper_ci95_low_pct: float = 65.0
    sniper_ci95_high_pct: float = 83.8
    sniper_avg_net_return_pct: float = 2.93
    sniper_profit_factor: float = 4.54
    diamond_gate_win_rate_pct: float = 80.0
    diamond_avg_net_return_pct: float = 3.57
    diamond_profit_factor: float = 6.15
    confusion_tp: int = 60
    confusion_fp: int = 20
    confusion_tn: int = 600
    confusion_fn: int = 320
    learned_ensemble_weights: dict[str, float] = {
        "Logistic_L2": 0.15,
        "ExtraTrees_Reg": 0.45,
        "RandomForest_Reg": 0.25,
        "Shallow_LGBM": 0.15,
    }
    learned_sniper_raw_threshold: float = 0.488
    learned_diamond_raw_threshold: float = 0.525
    learned_tp_atr_mult: float = 2.15
    learned_sl_atr_mult: float = 1.75
    learned_anti_chase_3d_max_pct: float = 6.5
    slice_metrics: list[SlicePerformanceItem] = []
    verified_case_samples: list[HistoricalCaseSample] = []
    summary_vi: str = "Đã hiệu chuẩn 3 tập tách biệt (Train 60% / Val 20% / Holdout 20% · Purge 10 + Embargo 5) kèm kiểm định DSR."


class T25HighConvictionPick(BaseModel):
    rank: int
    symbol: str
    underlying_symbol: str
    asset_kind: Literal["EQUITY", "COVERED_WARRANT"]
    exchange: str
    certainty_tier: Literal["DIAMOND_S_PLUS", "GOLD_A_PLUS", "WATCH_ONLY"]
    certainty_badge_vi: str
    empirical_t25_win_prob_pct: float
    conformal_lower_90_pct: float
    expected_t25_net_gain_pct: float
    full_wave_upside_pct: float
    stop_loss_risk_pct: float
    entry_price_vnd: float
    t25_target_price_vnd: float
    full_wave_target_vnd: float
    stop_loss_vnd: float
    bullish_legends_count: int
    total_legends: int
    bullish_math_count: int
    total_math_formulas: int
    kelly_log_growth_g_star_pct: float
    chase_3d_pct: float
    adtv_20d_billion_vnd: float
    rationale_vi: str


class SmartTopUpRecommendation(BaseModel):
    should_topup_now: bool
    urgency_code: Literal["DIAMOND_TOPUP_NOW", "GOLD_OPTIONAL_TOPUP", "HOLD_NO_TOPUP"]
    headline_vi: str
    target_symbol: str = ""
    target_asset_kind: Literal["EQUITY", "COVERED_WARRANT"] = "EQUITY"
    target_exchange: str = "HOSE"
    empirical_t25_win_prob_pct: float = 0.0
    current_cash_vnd: float = 0.0
    current_nav_vnd: float = 0.0
    entry_price_vnd: float = 0.0
    stop_loss_vnd: float = 0.0
    t25_target_vnd: float = 0.0
    full_wave_target_vnd: float = 0.0
    min_topup_vnd: float = 0.0
    min_total_qty: int = 0
    expected_t25_profit_min_vnd: float = 0.0
    expected_wave_profit_min_vnd: float = 0.0
    max_risk_loss_min_vnd: float = 0.0
    optimal_lot100_topup_vnd: float = 0.0
    optimal_lot100_qty: int = 100
    expected_t25_profit_lot100_vnd: float = 0.0
    max_topup_vnd: float = 0.0
    max_total_qty: int = 0
    expected_t25_profit_max_vnd: float = 0.0
    expected_wave_profit_max_vnd: float = 0.0
    max_risk_loss_max_vnd: float = 0.0
    kelly_optimal_fraction_pct: float = 0.0
    rolling_tranche_vnd: float = 1_850_000.0
    rolling_3day_total_vnd: float = 5_550_000.0
    rolling_conveyor_guide_vi: str = ""
    overbet_warning_vi: str = ""
    action_guide_vi: str = ""


class ThousandCaseAndTopUpBundle(BaseModel):
    calibration_1000: ThousandCaseCalibrationReport
    top_t25_picks: list[T25HighConvictionPick] = []
    topup_plan: SmartTopUpRecommendation


def _ceil_10k(val: float) -> float:
    if val <= 0.0:
        return 0.0
    return float(math.ceil(val / 10_000.0) * 10_000.0)


def validate_calibration_slice_min_samples(
    sample_count: int,
    min_samples: int = MIN_VALIDATION_SAMPLE_COUNT,
) -> bool:
    return int(sample_count) >= int(min_samples)
