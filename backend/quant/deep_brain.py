from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import gc
import os
import threading
import time
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler

from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.core.vn_rules import BOARD_LOT_SIZE, ICT_TZ, is_covered_warrant_symbol, round_lot_quantity, round_price_to_tick
from backend.data.market_intel_service import MarketIntelligenceService, SymbolOmniIntel
from backend.quant.alpha_500_engine import Alpha500Synthesis, evaluate_alpha_500_ecosystem
from backend.quant.all_weather_4season_engine import compute_rsi_fast, evaluate_all_weather_4season_engine
from backend.quant.barbell_65_35_engine import (
    BarbellDualSleevePlan,
    build_barbell_dual_sleeve_plan,
    estimate_business_days_held,
    load_holding_sleeve_map,
)
from backend.quant.million_vnd_campaign import (
    MillionVndCampaignPlan,
    build_million_vnd_campaign_plan,
)
from backend.quant.evolution_monte_carlo import (
    BlockBootstrapMonteCarloReport,
    GLOBAL_BANDIT_MEMORY,
    ThompsonBanditSnapshot,
    run_1000_monte_carlo_stress_test,
)
from backend.quant.features import (
    FEATURE_COLUMNS,
    build_forward_labels,
    build_shifted_feature_frame,
    compute_causal_indicators,
)
from backend.quant.math_formulas import QuantitativeMathReport, evaluate_108_math_formulas
from backend.quant.model import WalkForwardLGBMModel
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER, PanelMLStockPrediction
from backend.quant.signals import AlphaSignal, build_signal_from_row
from backend.quant.winrate_optimizer import WinRateCalibrationReport, evaluate_empirical_winrate_and_meta_label
from backend.quant.world_knowledge import (
    PositionExitAdvice,
    WorldKnowledgeSynthesis,
    evaluate_when_to_sell_position,
    evaluate_world_masters,
)

RiskProfileType = Literal[
    "AN_TOAN",
    "CAN_BANG",
    "TAP_TRUNG_VON_NHO",
    "BAN_TIA_XAC_SUAT_CAO",
    "SAN_SONG_MANH_BAO",
]


class CandlePatternReading(BaseModel):
    pattern_code: str
    pattern_name_vi: str
    bias: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    strength: float = Field(ge=0.0, le=100.0)
    explanation_vi: str


class AIModelVotes(BaseModel):
    lgbm_prob_pct: float = Field(ge=0.0, le=100.0)
    linear_factor_prob_pct: float = Field(ge=0.0, le=100.0)
    forest_regime_prob_pct: float = Field(ge=0.0, le=100.0)
    ensemble_prob_pct: float = Field(ge=0.0, le=100.0)
    consensus_score_pct: float = Field(ge=0.0, le=100.0)
    kelly_fraction_pct: float = Field(ge=0.0, le=100.0)


class MarketRegimeSnapshot(BaseModel):
    market_phase_vi: str
    breadth_above_ema20_pct: float
    breadth_above_ema50_pct: float
    vnindex_last: float
    vnindex_change_5d_pct: float
    symbol_rs_rating: int = Field(ge=1, le=99)
    symbol_beta_60d: float
    symbol_alpha_20d_pct: float
    trend_efficiency_ratio: float = Field(ge=0.0, le=1.0)
    trend_quality_vi: str


class PeerComparisonItem(BaseModel):
    rank: int
    symbol: str
    company_name: str = ""
    exchange: Exchange
    sector: str
    price_vnd: float
    master_score: float
    math_score: float = 50.0
    confluence_prob_pct: float = 50.0
    conviction_score: float
    rs_rating: int
    risk_reward: float
    min_100_lot_vnd: float
    fits_100_lot_in_budget: bool
    trigger_buy_price_vnd: float = 0.0
    verdict_short_vi: str


class FinalOrderDecision(BaseModel):
    symbol: str
    company_name: str = ""
    sector: str = ""
    exchange: Exchange
    budget_vnd: float
    risk_profile: RiskProfileType
    should_place_order: bool
    verdict_code: Literal["MUA_NGAY", "MUA_THAM_DO", "CHO_THEM", "KHONG_MUA"]
    verdict_title_vi: str
    verdict_summary_vi: str
    entrade_steps_vi: list[str] = Field(default_factory=list)
    master_score: float = Field(ge=0.0, le=100.0)
    confluence_win_prob_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    sniper_tier_vi: str = ""
    parallel_workers_used: int = 1
    recommended_shares: int = Field(ge=0)
    preview_shares_if_triggered: int = Field(ge=0)
    lot_type: Literal["LO_CHAN", "LO_LE", "KHONG_DAT"]
    lot_explanation_vi: str
    recommended_entry_vnd: float
    stop_loss_vnd: float
    take_profit_vnd: float
    big_wave_target_vnd: float = 0.0
    chandelier_Lock_profit_vnd: float = 0.0
    risk_reward_ratio: float
    estimated_total_cost_vnd: float
    estimated_fee_and_slippage_vnd: float
    remaining_budget_vnd: float
    budget_utilization_pct: float
    max_loss_if_stopped_vnd: float
    max_loss_pct_of_budget: float
    expected_profit_at_tp_vnd: float
    expected_profit_pct_of_budget: float
    reasons_vi: list[str] = Field(default_factory=list)
    warnings_vi: list[str] = Field(default_factory=list)
    candle_patterns: list[CandlePatternReading] = Field(default_factory=list)
    ai_votes: AIModelVotes
    market_regime: MarketRegimeSnapshot
    world_knowledge: WorldKnowledgeSynthesis | None = None
    math_report: QuantitativeMathReport | None = None
    omni_intel: SymbolOmniIntel | None = None
    winrate_calibration: WinRateCalibrationReport | None = None
    alpha_500: Alpha500Synthesis | None = None
    panel_ml: PanelMLStockPrediction | None = None
    monte_carlo: BlockBootstrapMonteCarloReport | None = None
    bandit_memory: ThompsonBanditSnapshot | None = None
    execution_tactic_vi: str = "Khớp nhanh chuẩn LO theo Sổ lệnh"
    kelly_conviction_tier_vi: str = "Chuẩn phân bổ tiêu chuẩn"
    symbol_rank: int
    universe_size: int
    top_alternatives: list[PeerComparisonItem] = Field(default_factory=list)
    compute_latency_ms: float


class BeginnerAutopilotPlan(BaseModel):
    budget_vnd: float
    capital_pacing_mode_vi: str = "Đánh gọn 1 nhịp (<350K)"
    market_status_badge_vi: str
    market_advice_plain_vi: str
    has_actionable_buy: bool
    best_pick: FinalOrderDecision
    watchlist_candidates: list[PeerComparisonItem] = Field(default_factory=list)
    holding_sell_advices: list[PositionExitAdvice] = Field(default_factory=list)
    barbell_plan: BarbellDualSleevePlan | None = None
    campaign_1m: MillionVndCampaignPlan | None = None
    compute_latency_ms: float


def detect_japanese_candles_and_vsa(ind_df: pd.DataFrame) -> tuple[float, list[CandlePatternReading]]:
    if len(ind_df) < 4:
        return 50.0, [
            CandlePatternReading(
                pattern_code="INSUFFICIENT_BARS",
                pattern_name_vi="Đang tích lũy dữ liệu nến",
                bias="NEUTRAL",
                strength=50.0,
                explanation_vi="Chưa đủ số phiên để xác nhận cụm nến đảo chiều.",
            )
        ]

    c0 = ind_df.iloc[-1]
    c1 = ind_df.iloc[-2]
    c2 = ind_df.iloc[-3]

    o0, h0, l0, cl0 = float(c0["open"]), float(c0["high"]), float(c0["low"]), float(c0["close"])
    o1, h1, l1, cl1 = float(c1["open"]), float(c1["high"]), float(c1["low"]), float(c1["close"])
    o2, cl2 = float(c2["open"]), float(c2["close"])

    rng0 = max(1e-6, h0 - l0)
    rng1 = max(1e-6, h1 - l1)
    body0 = abs(cl0 - o0)
    body1 = abs(cl1 - o1)
    lower_wick0 = min(o0, cl0) - l0
    upper_wick0 = h0 - max(o0, cl0)
    close_pos0 = (cl0 - l0) / rng0
    rel_vol0 = float(c0["rel_volume_ratio"]) if pd.notna(c0["rel_volume_ratio"]) else 1.0

    patterns: list[CandlePatternReading] = []
    score = 52.0

    if cl1 < o1 and cl0 > o0 and o0 <= cl1 * 1.002 and cl0 >= o1 * 0.998 and body0 > body1 * 0.9:
        vol_boost = 12.0 if rel_vol0 >= 1.2 else 5.0
        patterns.append(
            CandlePatternReading(
                pattern_code="BULLISH_ENGULFING",
                pattern_name_vi="Nến Nhấn Chìm Tăng (Bullish Engulfing)",
                bias="BULLISH",
                strength=min(95.0, 74.0 + vol_boost),
                explanation_vi=(
                    f"Thân nến xanh hôm nay nuốt trọn nến đỏ hôm qua "
                    f"(khối lượng {rel_vol0:.2f}x TB 20 phiên) — phe mua đảo ngược thế trận."
                ),
            )
        )
        score += 18.0

    if cl1 > o1 and cl0 < o0 and o0 >= cl1 * 0.998 and cl0 <= o1 * 1.002 and body0 > body1 * 0.9:
        patterns.append(
            CandlePatternReading(
                pattern_code="BEARISH_ENGULFING",
                pattern_name_vi="Nến Nhấn Chìm Giảm (Bearish Engulfing)",
                bias="BEARISH",
                strength=82.0,
                explanation_vi="Nến đỏ lớn nuốt trọn nến xanh trước đó — áp lực bán chốt lời mạnh.",
            )
        )
        score -= 20.0

    if lower_wick0 >= 1.8 * max(body0, rng0 * 0.08) and lower_wick0 >= 0.48 * rng0 and close_pos0 >= 0.62:
        patterns.append(
            CandlePatternReading(
                pattern_code="HAMMER_PINBAR",
                pattern_name_vi="Nến Búa Rút Chân (Hammer / Pin Bar)",
                bias="BULLISH",
                strength=78.0,
                explanation_vi="Giá bị đạp xuống trong phiên nhưng tiền lớn vào bắt đáy kéo ngược lên cao.",
            )
        )
        score += 14.0

    if upper_wick0 >= 1.8 * max(body0, rng0 * 0.08) and upper_wick0 >= 0.48 * rng0 and close_pos0 <= 0.38:
        patterns.append(
            CandlePatternReading(
                pattern_code="SHOOTING_STAR",
                pattern_name_vi="Nến Sao Băng Bị Bán Ngược (Shooting Star)",
                bias="BEARISH",
                strength=76.0,
                explanation_vi="Giá kéo lên cao nhưng bị xả ngược về cuối phiên — cẩn thận bẫy tăng giá.",
            )
        )
        score -= 16.0

    if cl2 < o2 and body1 < 0.35 * rng1 and cl0 > o0 and cl0 > (o2 + cl2) * 0.5:
        patterns.append(
            CandlePatternReading(
                pattern_code="MORNING_STAR",
                pattern_name_vi="Cụm 3 Nến Sao Mai Đảo Chiều Tăng (Morning Star)",
                bias="BULLISH",
                strength=84.0,
                explanation_vi="Mô hình 3 nến xác nhận phe bán đã kiệt sức và sóng hồi phục bắt đầu.",
            )
        )
        score += 16.0

    if h0 <= h1 and l0 >= l1:
        patterns.append(
            CandlePatternReading(
                pattern_code="INSIDE_BAR_VCP",
                pattern_name_vi="Nến Nén Lò Xo (Inside Bar / VCP)",
                bias="NEUTRAL",
                strength=65.0,
                explanation_vi="Biên độ dao động thu hẹp nằm gọn trong nến trước — tích lũy chờ nổ.",
            )
        )
        score += 5.0

    if rel_vol0 >= 1.35 and cl0 > o0 and close_pos0 >= 0.72:
        patterns.append(
            CandlePatternReading(
                pattern_code="VSA_DEMAND_SURGE",
                pattern_name_vi="Dòng Tiền Cá Mập Gom Mạnh (VSA Demand)",
                bias="BULLISH",
                strength=86.0,
                explanation_vi=(
                    f"Tiền vào gấp {rel_vol0:.2f} lần bình thường và kéo giá đóng cửa sát đỉnh ngày."
                ),
            )
        )
        score += 15.0
    elif rel_vol0 >= 1.45 and (close_pos0 <= 0.42 or body0 < 0.22 * rng0):
        patterns.append(
            CandlePatternReading(
                pattern_code="VSA_SUPPLY_CHURN",
                pattern_name_vi="Khối Lượng Lớn Nhưng Giá Bị Ghìm (Xả Ngầm VSA)",
                bias="BEARISH",
                strength=79.0,
                explanation_vi=(
                    f"Khớp lệnh rất lớn ({rel_vol0:.2f}x) nhưng giá không tăng nổi — dấu hiệu tay to đang ra hàng."
                ),
            )
        )
        score -= 15.0

    if not patterns:
        if cl0 > o0 and close_pos0 >= 0.6:
            patterns.append(
                CandlePatternReading(
                    pattern_code="BULL_BODY",
                    pattern_name_vi="Nến Xanh Giữ Nhịp Tốt",
                    bias="BULLISH",
                    strength=62.0,
                    explanation_vi="Người mua vẫn chấp nhận trả giá cao hơn về cuối phiên.",
                )
            )
            score += 7.0
        elif cl0 < o0 and close_pos0 <= 0.4:
            patterns.append(
                CandlePatternReading(
                    pattern_code="BEAR_BODY",
                    pattern_name_vi="Nến Đỏ Giảm Ngắn Hạn",
                    bias="BEARISH",
                    strength=60.0,
                    explanation_vi="Phe bán đang lấn lướt trong phiên gần nhất, chưa vội bắt vào.",
                )
            )
            score -= 8.0
        else:
            patterns.append(
                CandlePatternReading(
                    pattern_code="DOJI_BALANCE",
                    pattern_name_vi="Nến Lưỡng Lự Giằng Co (Doji)",
                    bias="NEUTRAL",
                    strength=50.0,
                    explanation_vi="Bên mua và bên bán đang ngang sức, chờ phiên bứt phá rõ ràng.",
                )
            )

    return float(max(5.0, min(98.0, score))), patterns[:3]


def _compute_efficiency_ratio(closes: pd.Series, period: int = 14) -> float:
    if len(closes) < period + 1:
        return 0.35
    tail = closes.iloc[-(period + 1) :].to_numpy(dtype=float)
    net_move = abs(tail[-1] - tail[0])
    path_length = float(np.sum(np.abs(np.diff(tail))))
    if path_length <= 1e-8:
        return 0.0
    return float(max(0.0, min(1.0, net_move / path_length)))


def _compute_composite_rs_raw(closes: pd.Series) -> float:
    if len(closes) < 6:
        return 0.0
    last = float(closes.iloc[-1])
    r5 = (last / float(closes.iloc[-6]) - 1.0) if len(closes) >= 6 else 0.0
    r20 = (last / float(closes.iloc[-21]) - 1.0) if len(closes) >= 21 else r5
    r60 = (last / float(closes.iloc[-61]) - 1.0) if len(closes) >= 61 else r20
    return 0.45 * r5 + 0.35 * r20 + 0.20 * r60


def _compute_confluence_win_probability(
    world_k: WorldKnowledgeSynthesis,
    math_k: QuantitativeMathReport,
    votes_k: AIModelVotes,
    sig_k: AlphaSignal,
    veto_active: bool = False,
) -> float:
    legend_bull_pct = (world_k.bullish_masters_count / max(1, world_k.total_masters)) * 100.0
    math_pillar = 0.55 * math_k.composite_math_score + 0.45 * math_k.probabilistic_sharpe_pct
    ai_pillar = 0.75 * votes_k.ensemble_prob_pct + 0.25 * votes_k.consensus_score_pct
    quant_pillar = sig_k.conviction_score

    raw_prob = (
        0.34 * legend_bull_pct
        + 0.28 * math_pillar
        + 0.20 * ai_pillar
        + 0.18 * quant_pillar
    )
    if world_k.weinstein_stage == 2 and world_k.elder_impulse_color == "GREEN":
        raw_prob += 6.5
    if world_k.pocket_pivot_detected or world_k.wyckoff_spring_detected:
        raw_prob += 3.5
    if math_k.cvar_95_pct <= 4.2 and math_k.vpin_order_toxicity <= 0.58:
        raw_prob += 2.5
    if world_k.weinstein_stage == 4 or world_k.elder_impulse_color == "RED":
        raw_prob -= 16.0
    if veto_active:
        raw_prob -= 22.0
    return round(float(np.clip(raw_prob, 15.0, 94.5)), 1)


def _describe_sniper_tier(prob_pct: float, stage: int) -> str:
    if prob_pct >= 84.0 and stage == 2:
        return "HẠNG S+ (BẮN TỈA DỒN ĐẠN KELLY — 500 Tinh Hoa Alpha + Stacking AI Conformal 90% Đồng Thuận Đỉnh)"
    if prob_pct >= 74.0 and stage == 2:
        return "HẠNG A (ƯU THẾ ÁP ĐẢO — Hệ Sinh Thái 500 Alpha RankIC & AI Toàn Sàn Ủng Hộ)"
    if prob_pct >= 62.0:
        return "HẠNG B (KHÁ TÍCH CỰC — Có Thể Thăm Dò Nhỏ Hoặc Chờ Điểm Nổ Chuẩn)"
    return "HẠNG C (NHIỄU CAO / CHƯA ĐỦ ĐỘ CHẮC THẮNG — Kỷ Luật Bắn Tỉa Yêu Cầu Đứng Ngoài)"


class DeepMarketBrain:
    def __init__(self, horizon_bars: int = 7) -> None:
        self.horizon_bars = horizon_bars
        env_workers = int(os.getenv("ALPHAVN_MAX_WORKERS", "0") or "0")
        default_workers = min(8, max(2, os.cpu_count() or 4))
        self._max_workers = max(1, min(8, env_workers)) if env_workers > 0 else default_workers
        self._executor = ThreadPoolExecutor(max_workers=self._max_workers, thread_name_prefix="alphavn_brain")
        self._cache_lock = threading.Lock()
        self._symbol_cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
        self._synthesis_cache: dict[tuple[Any, ...], tuple[float, tuple[WorldKnowledgeSynthesis, QuantitativeMathReport]]] = {}
        self._cache_ttl_sec: float = 90.0

    def invalidate_symbol(self, symbol: str) -> None:
        sym_up = symbol.upper().strip()
        with self._cache_lock:
            stale_keys = [k for k in self._symbol_cache if k and k[0] == sym_up]
            for k in stale_keys:
                self._symbol_cache.pop(k, None)
            stale_syn = [k for k in self._synthesis_cache if k and k[0] == sym_up]
            for k in stale_syn:
                self._synthesis_cache.pop(k, None)

    def _evaluate_multi_ai_for_symbol(
        self,
        symbol: str,
        exchange: Exchange,
        df: pd.DataFrame,
    ) -> dict[str, Any] | None:
        if len(df) < 40:
            return None
        last_ts_str = str(df["ts"].iloc[-1])
        last_px_key = round(float(df["close"].iloc[-1]), 2)
        cache_key = (symbol.upper(), exchange.value, last_ts_str, last_px_key, len(df))
        now = time.monotonic()
        with self._cache_lock:
            cached = self._symbol_cache.get(cache_key)
            if cached is not None and (now - cached[0]) < self._cache_ttl_sec:
                return cached[1]

        shifted_df = build_shifted_feature_frame(df, shift_bars=1)
        labels = build_forward_labels(shifted_df, horizon_bars=self.horizon_bars, round_trip_friction_pct=0.0016)
        purge_end = max(0, len(shifted_df) - self.horizon_bars)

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
        consensus_pct = float(np.clip((1.0 - spread_std * 2.8) * 100.0, 20.0, 99.0))

        raw_ts = latest_row["ts"]
        as_of_dt = raw_ts.to_pydatetime()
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
        win_p = ensemble_prob
        raw_kelly = win_p - (1.0 - win_p) / rr
        half_kelly_pct = float(np.clip(raw_kelly * 0.5 * 100.0, 0.0, 35.0))

        candle_score, candle_patterns = detect_japanese_candles_and_vsa(live_ind)
        closes = df["close"].astype(float)
        er_14 = _compute_efficiency_ratio(closes, period=14)
        rs_raw = _compute_composite_rs_raw(closes)
        ema20_above = bool(float(latest_row["close"]) > float(latest_row["ema_20_raw"])) if pd.notna(latest_row["ema_20_raw"]) else False
        ema50_above = bool(float(latest_row["close"]) > float(latest_row["ema_50_raw"])) if pd.notna(latest_row["ema_50_raw"]) else False

        result = {
            "signal": alpha_signal,
            "ai_votes": AIModelVotes(
                lgbm_prob_pct=round(prob_lgbm * 100.0, 1),
                linear_factor_prob_pct=round(prob_linear * 100.0, 1),
                forest_regime_prob_pct=round(prob_forest * 100.0, 1),
                ensemble_prob_pct=round(ensemble_prob * 100.0, 1),
                consensus_score_pct=round(consensus_pct, 1),
                kelly_fraction_pct=round(half_kelly_pct, 1),
            ),
            "candle_score": candle_score,
            "candle_patterns": candle_patterns,
            "er_14": er_14,
            "rs_raw": rs_raw,
            "ema20_above": ema20_above,
            "ema50_above": ema50_above,
        }
        max_cache_items = 28 if self._max_workers <= 1 else 120
        with self._cache_lock:
            if len(self._symbol_cache) >= max_cache_items:
                oldest_k = min(self._symbol_cache.keys(), key=lambda key_i: self._symbol_cache[key_i][0])
                self._symbol_cache.pop(oldest_k, None)
            self._symbol_cache[cache_key] = (now, result)
        return result

    def _evaluate_masters_and_math(
        self,
        symbol: str,
        df: pd.DataFrame,
        rs_rating: int,
        vnindex_df: pd.DataFrame | None,
    ) -> tuple[WorldKnowledgeSynthesis, QuantitativeMathReport]:
        last_ts_str = str(df["ts"].iloc[-1])
        last_px_key = round(float(df["close"].iloc[-1]), 2)
        vni_key = str(vnindex_df["ts"].iloc[-1]) if vnindex_df is not None and len(vnindex_df) > 0 else "NO_VNI"
        syn_key = (symbol.upper(), last_ts_str, last_px_key, len(df), rs_rating, vni_key)
        now = time.monotonic()
        with self._cache_lock:
            cached = self._synthesis_cache.get(syn_key)
            if cached is not None and (now - cached[0]) < self._cache_ttl_sec:
                return cached[1]

        world_k = evaluate_world_masters(df, rs_rating=rs_rating)
        math_k = evaluate_108_math_formulas(df, vnindex_df=vnindex_df)
        pair = (world_k, math_k)
        max_syn_items = 28 if self._max_workers <= 1 else 120
        with self._cache_lock:
            if len(self._synthesis_cache) >= max_syn_items:
                oldest_s = min(self._synthesis_cache.keys(), key=lambda key_i: self._synthesis_cache[key_i][0])
                self._synthesis_cache.pop(oldest_s, None)
            self._synthesis_cache[syn_key] = (now, pair)
        return pair

    def analyze_symbol_and_budget(
        self,
        target_symbol: str,
        budget_vnd: float,
        bars_by_symbol: dict[str, pd.DataFrame],
        meta_by_symbol: dict[str, tuple[Exchange, str, str]],
        vnindex_df: pd.DataFrame | None = None,
        risk_profile: RiskProfileType = "CAN_BANG",
        allow_odd_lot: bool = True,
        ai_committee_decision: str | None = None,
        market_intel: MarketIntelligenceService | None = None,
        enable_live_intel: bool = False,
    ) -> FinalOrderDecision:
        t0 = time.perf_counter()
        sym = target_symbol.upper().strip()

        all_valid_items: list[tuple[str, Exchange, pd.DataFrame]] = []
        for u_sym, u_df in bars_by_symbol.items():
            if u_sym == "VNINDEX" or len(u_df) < 40:
                continue
            exch = meta_by_symbol.get(u_sym, (Exchange.HOSE, u_sym, ""))[0]
            all_valid_items.append((u_sym, exch, u_df))

        total_market_pool = max(1, len(all_valid_items))
        fast_rs_all: dict[str, float] = {}
        fast_ema20_all: dict[str, bool] = {}
        fast_ema50_all: dict[str, bool] = {}
        stage1_priority: list[tuple[float, str, Exchange, pd.DataFrame]] = []

        for u_sym, exch, u_df in all_valid_items:
            c_np = u_df["close"].to_numpy(dtype=float)
            v_np = u_df["volume"].to_numpy(dtype=float)
            last_c = float(c_np[-1])
            r5 = (last_c / float(c_np[-6]) - 1.0) if len(c_np) >= 6 else 0.0
            r20 = (last_c / float(c_np[-21]) - 1.0) if len(c_np) >= 21 else r5
            r60 = (last_c / float(c_np[-61]) - 1.0) if len(c_np) >= 61 else r20
            rs_val = 0.45 * r5 + 0.35 * r20 + 0.20 * r60
            fast_rs_all[u_sym] = rs_val
            e20_approx = float(np.mean(c_np[-min(20, len(c_np)) :]))
            e50_approx = float(np.mean(c_np[-min(50, len(c_np)) :]))
            fast_ema20_all[u_sym] = last_c > e20_approx
            fast_ema50_all[u_sym] = last_c > e50_approx
            vol_spike = float(v_np[-1]) / (float(np.mean(v_np[-20:])) + 1.0)
            afford_bonus = 0.04 if (last_c * 2.02 <= budget_vnd * 0.96) else 0.0
            exch_amp_bonus = 0.025 if exch in (Exchange.HNX, Exchange.UPCOM) and risk_profile == "SAN_SONG_MANH_BAO" else 0.0
            prio = rs_val + 0.03 * min(3.5, vol_spike) + afford_bonus + exch_amp_bonus
            stage1_priority.append((prio, u_sym, exch, u_df))

        if len(stage1_priority) > 48:
            stage1_priority.sort(key=lambda x: x[0], reverse=True)
            top_slice = stage1_priority[:48]
            chosen_names = {item[1] for item in top_slice}
            if sym not in chosen_names:
                sym_entry = next((it for it in stage1_priority if it[1] == sym), None)
                if sym_entry is not None:
                    top_slice[-1] = sym_entry
            candidate_items = [(it[1], it[2], it[3]) for it in top_slice]
        else:
            candidate_items = [(it[1], it[2], it[3]) for it in stage1_priority]

        workers_used = min(self._max_workers, max(1, len(candidate_items)))
        evaluated_universe: dict[str, dict[str, Any]] = {}
        df_by_sym: dict[str, pd.DataFrame] = {u_sym: u_df for u_sym, _, u_df in candidate_items}
        if len(candidate_items) > 1 and self._max_workers > 1:
            futures = {
                u_sym: self._executor.submit(self._evaluate_multi_ai_for_symbol, u_sym, exch, u_df)
                for u_sym, exch, u_df in candidate_items
            }
            for u_sym, fut in futures.items():
                ev = fut.result()
                if ev is not None:
                    evaluated_universe[u_sym] = ev
        else:
            for u_sym, exch, u_df in candidate_items:
                ev = self._evaluate_multi_ai_for_symbol(u_sym, exch, u_df)
                if ev is not None:
                    evaluated_universe[u_sym] = ev

        if sym not in evaluated_universe:
            raise ValueError(f"Không đủ dữ liệu lịch sử để phân tích chuyên sâu mã {sym}")

        total_u = total_market_pool
        breadth_ema20 = (sum(1 for flag in fast_ema20_all.values() if flag) / total_u) * 100.0
        breadth_ema50 = (sum(1 for flag in fast_ema50_all.values() if flag) / total_u) * 100.0

        vni_last = 1_250.0
        vni_chg_5d = 0.0
        vni_rets: pd.Series | None = None
        if vnindex_df is not None and len(vnindex_df) >= 25:
            vni_closes = vnindex_df["close"].astype(float)
            vni_last = float(vni_closes.iloc[-1])
            vni_chg_5d = (vni_last / float(vni_closes.iloc[-6]) - 1.0) * 100.0 if len(vni_closes) >= 6 else 0.0
            vni_rets = vni_closes.pct_change().dropna()

        if breadth_ema20 >= 58.0 and vni_chg_5d >= -0.5:
            market_phase = "TĂNG TRƯỞNG ĐỒNG THUẬN (Dòng tiền lan tỏa mạnh — Thời điểm vàng kiếm tiền)"
            breadth_bonus = 6.0
        elif breadth_ema20 >= 35.0:
            market_phase = "PHÂN HÓA CHỌN LỌC (Chỉ đánh các cổ phiếu khỏe nhất dẫn đầu ngành)"
            breadth_bonus = 0.0
        else:
            market_phase = "THỊ TRƯỜNG YẾU / PHÒNG THỦ (Đa số cổ phiếu đang giảm — Ưu tiên giữ tiền mặt)"
            breadth_bonus = -8.0

        sorted_rs_syms = sorted(fast_rs_all.keys(), key=lambda k: fast_rs_all[k])
        rs_rating_all: dict[str, int] = {}
        for idx, k in enumerate(sorted_rs_syms):
            pct_rank = int(round(1 + (idx / max(1, len(sorted_rs_syms) - 1)) * 98))
            rs_rating_all[k] = max(1, min(99, pct_rank))
        rs_rating_by_sym: dict[str, int] = {k: rs_rating_all.get(k, 50) for k in evaluated_universe}

        world_by_sym: dict[str, WorldKnowledgeSynthesis] = {}
        math_by_sym: dict[str, QuantitativeMathReport] = {}
        master_score_by_sym: dict[str, float] = {}
        confluence_by_sym: dict[str, float] = {}

        if len(evaluated_universe) > 1 and self._max_workers > 1:
            syn_futures = {
                k: self._executor.submit(self._evaluate_masters_and_math, k, df_by_sym[k], rs_rating_by_sym[k], vnindex_df)
                for k in evaluated_universe
            }
            syn_results = {k: fut.result() for k, fut in syn_futures.items()}
        else:
            syn_results = {
                k: self._evaluate_masters_and_math(k, df_by_sym[k], rs_rating_by_sym[k], vnindex_df)
                for k in evaluated_universe
            }

        exch_by_sym_eval: dict[str, Exchange] = {
            k: evaluated_universe[k]["signal"].exchange for k in evaluated_universe
        }
        panel_preds_by_sym: dict[str, PanelMLStockPrediction] = GLOBAL_PANEL_STACKER.predict_universe_batch(
            bars_by_symbol={k: df_by_sym[k] for k in evaluated_universe},
            exchange_by_symbol=exch_by_sym_eval,
            vnindex_df=vnindex_df,
        )

        bandit_snap = GLOBAL_BANDIT_MEMORY.evaluate_weekly_bandit(df_by_sym, vnindex_df=vnindex_df)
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
                votes_k = AIModelVotes(
                    lgbm_prob_pct=round(float(np.clip(blend_lgb, 2.0, 98.0)), 1),
                    linear_factor_prob_pct=round(float(np.clip(blend_lin, 2.0, 98.0)), 1),
                    forest_regime_prob_pct=round(float(np.clip(blend_for, 2.0, 98.0)), 1),
                    ensemble_prob_pct=round(float(np.clip(blend_ens, 2.0, 98.0)), 1),
                    consensus_score_pct=round(cons_pct, 1),
                    kelly_fraction_pct=round(float(p_ml.kelly_fraction_suggested * 100.0), 1),
                )
                ev["ai_votes"] = votes_k
            else:
                votes_k = local_votes

            c_score = float(ev["candle_score"])
            rs_k = rs_rating_by_sym[k]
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

            head_mult = float(bandit_snap.arm_multipliers.get(p_ml.active_head, 1.0)) if p_ml is not None else 1.0
            panel_adj = (p_ml.score_adjustment * head_mult) if (p_ml is not None and p_ml.panel_trained) else 0.0
            raw_master = (
                0.16 * sig_k.conviction_score
                + 0.20 * world_k.composite_world_score
                + 0.16 * math_k.composite_math_score
                + 0.22 * a500_k.orthogonal_alpha_score
                + 0.12 * votes_k.ensemble_prob_pct
                + 0.04 * c_score
                + 0.04 * float(rs_k)
                + 0.06 * wr_k.bayesian_win_rate_pct
                + wr_k.score_adjustment
                + panel_adj * 0.45
                + breadth_bonus
            )
            if a500_k.distribution_veto:
                raw_master -= 15.0
            elif a500_k.smart_money_phase == "PHA_DAY_GIA_BUNG_NO":
                raw_master += 3.2
            elif a500_k.smart_money_phase == "PHA_RU_BO_CAN_CUNG":
                raw_master += 2.0
            if risk_profile == "SAN_SONG_MANH_BAO" and p_ml is not None:
                if p_ml.daily_atr_pct >= 2.35 and not a500_k.distribution_veto:
                    raw_master += min(5.5, (p_ml.super_surge_10pct_prob_pct - 35.0) * 0.08 + (3.2 if sig_k.exchange == Exchange.UPCOM else (2.0 if sig_k.exchange == Exchange.HNX else 0.8)))
                elif p_ml.daily_atr_pct < 1.55 and sig_k.exchange == Exchange.HOSE:
                    raw_master -= 4.2
            if world_k.weinstein_stage == 4 or world_k.elder_impulse_color == "RED":
                raw_master -= 10.0
            if math_k.vpin_order_toxicity > 0.68:
                raw_master -= 4.0
            if world_k.pocket_pivot_detected or world_k.wyckoff_spring_detected:
                raw_master += 4.0
            if sig_k.rsi_14 > 74.0:
                raw_master -= (sig_k.rsi_14 - 74.0) * 1.5
            master_score_by_sym[k] = round(float(np.clip(raw_master, 5.0, 98.0)), 1)
            base_conf_k = _compute_confluence_win_probability(
                world_k=world_k,
                math_k=math_k,
                votes_k=votes_k,
                sig_k=sig_k,
                veto_active=(k == sym and (ai_committee_decision or "").upper() == "VETO"),
            )
            panel_win_anchor = p_ml.calibrated_win_prob_pct if (p_ml is not None and p_ml.panel_trained) else wr_k.bayesian_win_rate_pct
            confluence_by_sym[k] = round(
                float(np.clip(0.45 * base_conf_k + 0.30 * wr_k.bayesian_win_rate_pct + 0.25 * panel_win_anchor, 15.0, 95.5)),
                1,
            )

        ranked_syms = sorted(
            evaluated_universe.keys(),
            key=lambda k: (master_score_by_sym[k], confluence_by_sym[k], alpha500_by_sym[k].orthogonal_alpha_score),
            reverse=True,
        )
        symbol_rank = ranked_syms.index(sym) + 1

        target_ev = evaluated_universe[sym]
        target_sig: AlphaSignal = target_ev["signal"]
        target_votes: AIModelVotes = target_ev["ai_votes"]
        target_world = world_by_sym[sym]
        target_math = math_by_sym[sym]
        target_wr = winrate_by_sym[sym]
        target_a500 = alpha500_by_sym[sym]
        target_panel = panel_preds_by_sym.get(sym, PanelMLStockPrediction(symbol=sym))
        target_master = master_score_by_sym[sym]
        target_conf_prob = confluence_by_sym[sym]
        sym_meta = meta_by_symbol.get(sym, (target_sig.exchange, sym, "Cổ phiếu Việt Nam"))

        veto_active = (ai_committee_decision or "").upper() == "VETO"
        if veto_active:
            target_master = round(max(10.0, target_master - 18.0), 1)

        omni_obj: SymbolOmniIntel | None = None
        if enable_live_intel and market_intel is not None:
            omni_obj = market_intel.inspect_symbol_omni_sync(
                symbol=sym,
                universe_symbols=list(evaluated_universe.keys()),
                meta_by_symbol=meta_by_symbol,
            )
            target_master = round(float(np.clip(target_master + omni_obj.total_score_adjustment, 5.0, 98.5)), 1)
            if omni_obj.hard_blocked:
                veto_active = True

        sym_closes: pd.Series = df_by_sym[sym]["close"].astype(float)
        beta_60 = 1.0
        alpha_20_pct = 0.0
        if vni_rets is not None and vnindex_df is not None and len(sym_closes) >= 25:
            sym_rets = sym_closes.pct_change().dropna()
            min_len = min(60, len(sym_rets), len(vni_rets))
            if min_len >= 20:
                s_tail = sym_rets.iloc[-min_len:].to_numpy(dtype=float)
                m_tail = vni_rets.iloc[-min_len:].to_numpy(dtype=float)
                m_var = float(np.var(m_tail))
                if m_var > 1e-10:
                    cov = float(np.cov(s_tail, m_tail)[0, 1])
                    beta_60 = float(np.clip(cov / m_var, 0.2, 2.5))
                s_20 = (float(sym_closes.iloc[-1]) / float(sym_closes.iloc[-21]) - 1.0) * 100.0
                v_20 = (float(vnindex_df["close"].iloc[-1]) / float(vnindex_df["close"].iloc[-21]) - 1.0) * 100.0
                alpha_20_pct = s_20 - beta_60 * v_20

        er_val = float(target_ev["er_14"])
        if er_val >= 0.40:
            trend_quality_vi = "Sóng tăng mượt, ít bị nhiễu (Dễ giữ gồng lãi lớn)"
        elif er_val >= 0.22:
            trend_quality_vi = "Dao động vừa phải, có xen kẽ các phiên rung lắc"
        else:
            trend_quality_vi = "Đường giá giật cục răng cưa (Mua đuổi rất dễ lỗ ngắn hạn)"

        regime_snap = MarketRegimeSnapshot(
            market_phase_vi=market_phase,
            breadth_above_ema20_pct=round(breadth_ema20, 1),
            breadth_above_ema50_pct=round(breadth_ema50, 1),
            vnindex_last=round(vni_last, 2),
            vnindex_change_5d_pct=round(vni_chg_5d, 2),
            symbol_rs_rating=rs_rating_by_sym[sym],
            symbol_beta_60d=round(beta_60, 2),
            symbol_alpha_20d_pct=round(alpha_20_pct, 2),
            trend_efficiency_ratio=round(er_val, 3),
            trend_quality_vi=trend_quality_vi,
        )

        has_bear_candle = any(p.bias == "BEARISH" and p.strength >= 75.0 for p in target_ev["candle_patterns"])
        stage4_or_red = target_world.weinstein_stage == 4 or target_world.elder_impulse_color == "RED"
        total_m = max(1, target_world.total_masters)
        total_f = max(1, target_math.total_formulas)
        is_sniper_mode = risk_profile == "BAN_TIA_XAC_SUAT_CAO"
        is_aggressive_wave = risk_profile == "SAN_SONG_MANH_BAO"

        whale_dump_veto = bool(
            omni_obj is not None
            and omni_obj.board.whale_lot_asymmetry_ratio <= 0.50
            and omni_obj.board.order_book_imbalance_3lvl <= -0.22
        )
        if omni_obj is not None and omni_obj.hard_blocked:
            verdict_code = "KHONG_MUA"
            should_place = False
            verdict_title = f"CHẶN CỨNG CỔ PHIẾU RỦI RO {sym} — {omni_obj.hard_block_reason_vi}"
            alloc_scale = 0.0
        elif target_a500.distribution_veto or whale_dump_veto:
            verdict_code = "KHONG_MUA"
            should_place = False
            verdict_title = f"KHÓA TAY BẢO VỆ {sym} — Phát Hiện Cá Mập Đang Pha Phân Phối Xả Hàng!"
            alloc_scale = 0.0
        elif is_aggressive_wave:
            dom10_avg = next(
                (d.avg_score for d in target_math.domain_summaries if d.domain_code == "DOM_10"),
                55.0,
            )
            has_bull_reversal_candle = any(p.bias == "BULLISH" and p.strength >= 72.0 for p in target_ev["candle_patterns"])
            bottom_reversal_hit = (
                (dom10_avg >= 66.0 or target_world.wyckoff_spring_detected)
                and (has_bull_reversal_candle or target_world.wyckoff_spring_detected or target_world.pocket_pivot_detected)
                and target_sig.rsi_14 <= 56.0
            )
            speculative_ok = True
            if omni_obj is not None and omni_obj.fundamental.tier_code == "DAU_CO_HOI_SINH":
                speculative_ok = (
                    omni_obj.pulse_15m.intraday_breakout
                    or omni_obj.sector_wave.is_leading_sector
                    or target_master >= 57.0
                )
            rsi_2_now = compute_rsi_fast(sym_closes.to_numpy(dtype=float), 2)
            connors_rsi2_spring = bool(
                rsi_2_now <= 18.5
                and target_sig.rsi_14 <= 50.0
                and target_world.weinstein_stage != 4
                and float(df_by_sym[sym]["close"].iloc[-1]) >= float(df_by_sym[sym]["open"].iloc[-1]) * 0.992
            )
            counter_trend_alpha = bool(alpha_20_pct >= 3.2 and bool(target_ev["ema20_above"]))
            wave_catalyst = (
                target_world.pocket_pivot_detected
                or target_world.wyckoff_spring_detected
                or target_world.bollinger_squeeze_detected
                or bottom_reversal_hit
                or connors_rsi2_spring
                or counter_trend_alpha
                or (omni_obj is not None and omni_obj.pulse_15m.intraday_breakout)
                or target_world.bullish_masters_count >= int(round(total_m * 0.36))
            )
            agg_hit = (
                not veto_active
                and speculative_ok
                and (target_wr.meta_label_approved or connors_rsi2_spring or counter_trend_alpha)
                and (
                    target_master >= 50.0
                    or (target_master >= 45.0 and (target_world.pocket_pivot_detected or bottom_reversal_hit or connors_rsi2_spring or counter_trend_alpha))
                )
                and wave_catalyst
                and target_sig.risk_reward_ratio >= 1.22
                and target_sig.rsi_14 <= 78.0
            )
            if agg_hit:
                verdict_code: Literal["MUA_NGAY", "MUA_THAM_DO", "CHO_THEM", "KHONG_MUA"] = "MUA_NGAY"
                should_place = True
                if connors_rsi2_spring:
                    mode_tag = f"Bắt Đáy Lò Xo Connors RSI(2)={rsi_2_now:.0f}"
                elif counter_trend_alpha and breadth_ema20 < 35.0:
                    mode_tag = f"Siêu Cổ Ngược Dòng Sàn Đỏ (Alpha +{alpha_20_pct:.1f}%)"
                elif bottom_reversal_hit and target_sig.rsi_14 < 50.0:
                    mode_tag = "Bắt Đáy Rút Chân Đảo Chiều"
                else:
                    mode_tag = "Bắt Nhịp Nổ Sóng Toàn Sàn"
                verdict_title = (
                    f"ĐA THỜI TIẾT XUNG KÍCH {sym} ({target_sig.exchange.value}) — "
                    f"Điểm {target_master:.1f}/100 · {mode_tag}!"
                )
                alloc_scale = 1.0
            elif not veto_active and target_master >= 43.0:
                verdict_code = "CHO_THEM"
                should_place = False
                verdict_title = f"CANH SÁT NỔ SÓNG {sym} — Chờ Dòng Tiền Bứt Qua {target_world.darvas_box_top_vnd:,.0f}đ"
                alloc_scale = 0.80
            else:
                verdict_code = "KHONG_MUA"
                should_place = False
                verdict_title = f"BỎ QUA {sym} — Chuyển Sang Mã Khác Nhạy Sóng Hơn"
                alloc_scale = 0.0
        elif is_sniper_mode:
            sniper_hit = (
                not veto_active
                and not has_bear_candle
                and target_world.weinstein_stage == 2
                and target_world.elder_impulse_color != "RED"
                and target_master >= 68.0
                and target_world.bullish_masters_count >= int(round(total_m * 0.64))
                and target_math.composite_math_score >= 60.0
                and target_math.bullish_formulas_count > int(target_math.bearish_formulas_count * 1.5)
                and target_votes.ensemble_prob_pct >= 56.0
                and target_sig.risk_reward_ratio >= 1.65
                and target_sig.rsi_14 <= 72.0
            )
            if sniper_hit:
                verdict_code: Literal["MUA_NGAY", "MUA_THAM_DO", "CHO_THEM", "KHONG_MUA"] = "MUA_NGAY"
                should_place = True
                verdict_title = (
                    f"BẮN TỈA TRÚNG ĐÍCH {sym} — {target_world.bullish_masters_count}/{total_m} Huyền Thoại & "
                    f"{target_math.bullish_formulas_count}/{total_f} Công Thức Toán Hội Tụ!"
                )
                alloc_scale = 1.0
            elif not veto_active and target_master >= 52.0 and target_world.weinstein_stage != 4:
                verdict_code = "CHO_THEM"
                should_place = False
                verdict_title = (
                    f"CHẾ ĐỘ BẮN TỈA TẠM NHỊN {sym} — Chờ Hội Tụ Đỉnh (Hiện đạt {target_conf_prob:.1f}% độ đồng thuận)"
                )
                alloc_scale = 0.60
            else:
                verdict_code = "KHONG_MUA"
                should_place = False
                verdict_title = f"BẮN TỈA LOẠI BỎ {sym} — Giữ 100% Tiền Mặt Chờ Siêu Cơ Hội"
                alloc_scale = 0.0
        else:
            if (
                not veto_active
                and not has_bear_candle
                and not stage4_or_red
                and target_master >= 64.0
                and target_world.bullish_masters_count >= int(round(total_m * 0.56))
                and target_math.composite_math_score >= 56.0
                and target_sig.risk_reward_ratio >= 1.5
                and target_sig.rsi_14 <= 74.0
            ):
                verdict_code = "MUA_NGAY"
                should_place = True
                verdict_title = (
                    f"NÊN ĐẶT MUA {sym} — {target_world.bullish_masters_count}/{total_m} Huyền Thoại & "
                    f"{target_math.bullish_formulas_count}/{total_f} Toán Định Lượng Đồng Thuận!"
                )
                alloc_scale = 1.0
            elif (
                not veto_active
                and not has_bear_candle
                and not stage4_or_red
                and target_master >= 54.0
                and target_world.bullish_masters_count >= int(round(total_m * 0.42))
                and target_sig.risk_reward_ratio >= 1.4
                and target_sig.rsi_14 <= 73.0
            ):
                verdict_code = "MUA_THAM_DO"
                should_place = True
                verdict_title = f"NÊN MUA THĂM DÒ {sym} — Điểm Khởi Đầu Sóng Tốt ({target_world.bullish_masters_count}/{total_m} Ủng Hộ)"
                alloc_scale = 0.65
            elif not veto_active and target_master >= 45.0 and target_world.weinstein_stage != 4:
                verdict_code = "CHO_THEM"
                should_place = False
                verdict_title = f"CHƯA MUA {sym} LÚC NÀY — Kiên Nhẫn Chờ Vượt {target_world.darvas_box_top_vnd:,.0f}đ"
                alloc_scale = 0.55
            else:
                verdict_code = "KHONG_MUA"
                should_place = False
                verdict_title = f"TUYỆT ĐỐI CHƯA MUA {sym} — Giữ Tiền Mặt An Toàn 100%"
                alloc_scale = 0.0

        entry_px = target_sig.entry_price_vnd
        stop_px = target_sig.stop_loss_vnd
        tp_px = target_sig.take_profit_vnd

        exec_tactic_vi = "Khớp nhanh chuẩn LO theo Sổ lệnh liên tục"
        now_ict_local = datetime.now(tz=ICT_TZ)
        in_morning_fomo_window = now_ict_local.hour == 9 and 15 <= now_ict_local.minute <= 30
        if omni_obj is not None and omni_obj.pulse_15m.vwap_15m_vnd > 0 and omni_obj.board.match_price_vnd > 0:
            vwap_px = omni_obj.pulse_15m.vwap_15m_vnd
            live_mtc = omni_obj.board.match_price_vnd
            tape_ceil_ign = bool(omni_obj.active_tape is not None and omni_obj.active_tape.ceiling_ignition_tape)
            if tape_ceil_ign or omni_obj.board.ceiling_proximity_pct >= 85.0:
                exec_tactic_vi = "CƯỚP TÀU KÉO TRẦN (Mua chủ động [BU >= 68%] áp đảo — Khớp LO thẳng ngay lập tức!)"
            elif in_morning_fomo_window and live_mtc > vwap_px * 1.022:
                pullback_anchor = max(vwap_px * 1.004, (omni_obj.board.ref_price_vnd or vwap_px) * 1.005)
                if omni_obj.board.floor_price_vnd > 0:
                    pullback_anchor = max(pullback_anchor, omni_obj.board.floor_price_vnd)
                entry_px = round_price_to_tick(min(entry_px, pullback_anchor), target_sig.exchange, direction="down")
                exec_tactic_vi = f"CHỐNG FOMO 09:15–09:30 — Kê Lệnh Đón Nhịp Test VWAP ({entry_px:,.0f}đ, tiết kiệm ~1.5% giá vốn)"
            elif omni_obj.active_tape is not None and omni_obj.active_tape.poc_price_vnd > 0 and live_mtc > omni_obj.active_tape.poc_price_vnd * 1.035:
                exec_tactic_vi = f"Canh sát vùng hỗ trợ VWAP {vwap_px:,.0f}đ / POC {omni_obj.active_tape.poc_price_vnd:,.0f}đ"

        mc_report = run_1000_monte_carlo_stress_test(
            symbol=sym,
            exchange=target_sig.exchange,
            df=df_by_sym[sym],
            stop_loss_pct=max(0.035, (entry_px - stop_px) / max(1.0, entry_px)),
            big_wave_target_pct=0.095 if target_sig.exchange != Exchange.HOSE else 0.075,
        )
        target_master = round(float(np.clip(target_master + mc_report.score_adjustment * 0.5, 5.0, 98.5)), 1)
        if not mc_report.stress_passed and risk_profile != "SAN_SONG_MANH_BAO":
            should_place = False
            verdict_code = "CHO_THEM"
            verdict_title = f"MONTE CARLO 1.000 KỊCH BẢN CẢNH BÁO RỦI RO {sym} — Tạm Chờ Cân Bằng"
        if risk_profile == "SAN_SONG_MANH_BAO":
            recent_swing_low = float(df_by_sym[sym]["low"].tail(3).min()) * 0.994
            tight_floor = round_price_to_tick(entry_px * 0.938, target_sig.exchange, direction="down")
            tight_ceil_stop = round_price_to_tick(entry_px * 0.976, target_sig.exchange, direction="down")
            candidate_stop = max(stop_px, round_price_to_tick(recent_swing_low, target_sig.exchange, direction="down"), tight_floor)
            stop_px = min(candidate_stop, tight_ceil_stop)
            exch_tp_mult = 1.18 if target_sig.exchange == Exchange.UPCOM else (1.14 if target_sig.exchange == Exchange.HNX else 1.11)
            big_wave_tp = max(tp_px, target_world.asymmetric_upside_target_vnd, round_price_to_tick(entry_px * exch_tp_mult, target_sig.exchange, direction="up"))
        else:
            big_wave_tp = max(tp_px, target_world.asymmetric_upside_target_vnd)
        min_100_lot_cost = entry_px * BOARD_LOT_SIZE * 1.001

        is_micro_budget = budget_vnd < 10_000_000.0
        if risk_profile == "AN_TOAN":
            risk_pct_cap = 0.025 if is_micro_budget else 0.010
            max_alloc_pct = 0.70 if is_micro_budget else 0.18
        elif risk_profile == "SAN_SONG_MANH_BAO":
            risk_pct_cap = 0.088 if is_micro_budget else 0.028
            max_alloc_pct = 0.97 if is_micro_budget else 0.35
        elif risk_profile == "TAP_TRUNG_VON_NHO":
            risk_pct_cap = 0.060 if is_micro_budget else 0.020
            max_alloc_pct = 0.96 if is_micro_budget else 0.28
        elif risk_profile == "BAN_TIA_XAC_SUAT_CAO":
            risk_pct_cap = 0.045 if is_micro_budget else 0.016
            max_alloc_pct = 0.94 if is_micro_budget else 0.25
        else:
            risk_pct_cap = 0.040 if is_micro_budget else 0.015
            max_alloc_pct = 0.88 if is_micro_budget else 0.22

        is_s_plus_kelly = bool(
            should_place
            and target_master >= 70.0
            and target_a500.smart_money_phase in ("PHA_DAY_GIA_BUNG_NO", "PHA_RU_BO_CAN_CUNG")
            and not target_a500.distribution_veto
            and (target_panel.conformal_lower_90_pct >= 40.0 or target_wr.bayesian_win_rate_pct >= 62.0)
            and (omni_obj is None or omni_obj.board.whale_lot_asymmetry_ratio >= 0.85)
        )
        if not should_place and (target_a500.distribution_veto or whale_dump_veto):
            kelly_tier_vi = "KHÓA TAY BẢO VỆ — CÁ MẬP PHÂN PHỐI / XẢ LỆNH LỚN"
        elif is_s_plus_kelly:
            kelly_tier_vi = "HẠNG S+ DỒN ĐẠN KELLY BẤT ĐỐI XỨNG (500 Alpha + Conformal 90% Hội Tụ)"
            max_alloc_pct = 0.985 if is_micro_budget else min(0.55, max_alloc_pct * 1.35)
            s_plus_tp_mult = 1.21 if target_sig.exchange == Exchange.UPCOM else (1.17 if target_sig.exchange == Exchange.HNX else 1.14)
            big_wave_tp = max(big_wave_tp, round_price_to_tick(entry_px * s_plus_tp_mult, target_sig.exchange, direction="up"))
        elif should_place:
            kelly_tier_vi = f"Phân bổ Kelly Thích nghi ({target_panel.active_head_vi})"
        else:
            kelly_tier_vi = "Giữ 100% Đạn Tiền Mặt — Chờ Kèo Hội Tụ Cao Hơn"

        effective_alloc_pct = max_alloc_pct * (alloc_scale if alloc_scale > 0 else 0.65)
        max_spend_vnd = budget_vnd * effective_alloc_pct

        is_odd_lot_needed = max_spend_vnd < min_100_lot_cost
        slippage_rate = 0.0015 if is_odd_lot_needed else 0.0005
        buy_fee_rate = 0.0003
        sell_fee_tax_rate = 0.0013

        unit_all_in_buy = entry_px * (1.0 + buy_fee_rate + slippage_rate)
        per_share_stop_loss = max(entry_px * 0.018, (entry_px - stop_px) + entry_px * (0.0016 + slippage_rate))
        risk_budget_vnd = budget_vnd * risk_pct_cap

        qty_by_spend = int(max_spend_vnd // unit_all_in_buy)
        qty_by_risk = int(risk_budget_vnd // per_share_stop_loss)
        raw_target_qty = max(0, min(qty_by_spend, max(1 if qty_by_spend >= 1 and is_micro_budget else 0, qty_by_risk)))

        if raw_target_qty >= BOARD_LOT_SIZE:
            sized_preview_qty = round_lot_quantity(raw_target_qty, BOARD_LOT_SIZE)
            lot_type_used: Literal["LO_CHAN", "LO_LE", "KHONG_DAT"] = "LO_CHAN"
            lot_exp = f"Mua Lô chẵn chuẩn ({sized_preview_qty} cổ phiếu — khớp nhanh và sát giá nhất)."
        elif allow_odd_lot and raw_target_qty >= 1:
            sized_preview_qty = min(99, raw_target_qty)
            lot_type_used = "LO_LE"
            lot_exp = (
                f"Vì 100 cp {sym} cần ~{min_100_lot_cost:,.0f}đ, hệ thống tự động tính mua Lô lẻ ({sized_preview_qty} cổ phiếu) "
                f"vừa khít túi tiền {budget_vnd:,.0f}đ của bạn trên Entrade X."
            )
        else:
            sized_preview_qty = 0
            lot_type_used = "KHONG_DAT"
            lot_exp = f"Ngân sách {budget_vnd:,.0f}đ chưa đủ mua 100 cp ({min_100_lot_cost:,.0f}đ). Hãy bật Cho phép Lô lẻ."

        final_qty = sized_preview_qty if should_place else 0
        calc_qty = final_qty if final_qty > 0 else sized_preview_qty

        gross_buy = calc_qty * entry_px
        est_fee_slip = calc_qty * entry_px * (buy_fee_rate + slippage_rate)
        total_cost = gross_buy + est_fee_slip if final_qty > 0 else 0.0
        rem_budget = max(0.0, budget_vnd - total_cost)
        util_pct = (total_cost / budget_vnd * 100.0) if budget_vnd > 0 else 0.0

        loss_vnd = calc_qty * per_share_stop_loss
        net_tp_per_share = max(0.0, (big_wave_tp - entry_px) - big_wave_tp * sell_fee_tax_rate - entry_px * (buy_fee_rate + slippage_rate))
        profit_vnd = calc_qty * net_tp_per_share

        entrade_steps: list[str] = []
        if should_place and final_qty > 0:
            entrade_steps = [
                "Bước 1: Đảm bảo đã mở khóa OTP Giao Dịch (8 tiếng) ở đầu màn hình trong giờ sàn chạy (09:15–11:30 hoặc 13:00–14:30).",
                "Bước 2: Bấm ĐẶT LỆNH MUA THẬT hoặc để Robot Tự Động thực thi (gói Tiền mặt 100% không nợ Margin, loại lệnh LO).",
                f"Bước 3: Giá đặt = {entry_px:,.0f} đ · Khối lượng = {final_qty} cp {sym} (Tổng ~{total_cost:,.0f}đ, còn dư {rem_budget:,.0f}đ).",
                f"Bước 4 (Khóa Rủi Ro Đuôi & Nuôi Sóng): Ngay khi hàng về T+2.5, Robot tự gài lệnh điều kiện STOP trên máy chủ DNSE tại {stop_px:,.0f}đ (-{loss_vnd:,.0f}đ) và gồng lãi tới {tp_px:,.0f}đ – {big_wave_tp:,.0f}đ (+{profit_vnd:,.0f}đ)!",
            ]
        else:
            entrade_steps = [
                "Bước 1: Hôm nay KHÔNG đặt lệnh mua mã này — giữ nguyên 100% tiền mặt thật trong tài khoản Entrade X.",
                f"Bước 2: Kỷ luật bắn tỉa: Chỉ giải ngân khi {sym} vượt dứt khoát {target_world.darvas_box_top_vnd:,.0f}đ kèm đồng thuận đa trụ cột.",
                "Bước 3: Để Robot AI tự động quét đa luồng ngầm và báo tin nhắn về ntfy ngay khi xuất hiện kèo hội tụ đỉnh.",
            ]

        reasons: list[str] = [
            f"Trụ cột 1 — Hệ sinh thái {target_a500.total_ecosystem_count} Tinh hoa Alpha ({total_m} Huyền thoại + {total_f} Toán + {target_a500.institutional_alphas_count} WorldQuant/VN Alphas): Giữ {target_a500.active_ic_verified_count} Alpha có RankIC thực chiến, tự cắt {target_a500.pruned_redundant_or_noisy_count} nhiễu trùng lặp · Điểm {target_a500.orthogonal_alpha_score:.1f}/100 · {target_a500.smart_money_phase_vi}.",
            f"Trụ cột 2 — Siêu mô hình Stacking Đa tầng Toàn sàn (Qlib + Conformal 90%): {target_panel.summary_vi}.",
            f"Trụ cột 3 — Hội đồng Huyền thoại & Toán học: {target_world.bullish_masters_count}/{total_m} Huyền thoại ủng hộ ({target_world.weinstein_stage_name_vi}) · Toán PSR = {target_math.probabilistic_sharpe_pct:.1f}% · Omega = {target_math.omega_ratio:.2f}.",
            f"Trụ cột 4 — Hiệu chuẩn Xác suất Thắng Bayes & Kelly ({kelly_tier_vi}): {target_wr.summary_vi} | Cắt lỗ chặt tại {stop_px:,.0f}đ (-{loss_vnd:,.0f}đ) để săn sóng lớn {big_wave_tp:,.0f}đ (+{profit_vnd:,.0f}đ).",
        ]

        if omni_obj is not None:
            tape_str = f" | {omni_obj.active_tape.summary_vi}" if omni_obj.active_tape is not None else ""
            ev_str = f" | {omni_obj.event_shield.summary_vi}" if omni_obj.event_shield is not None else ""
            macro_str = f" | {omni_obj.macro_compass.summary_vi}" if omni_obj.macro_compass is not None else ""
            reasons.append(
                f"Trụ cột 5 — Chống Spoofing & La Bàn Liên Thị Trường: {omni_obj.board.whale_signal_vi}{tape_str}{ev_str}{macro_str}."
            )
        reasons.append(
            f"Trụ cột 6 — Trí Nhớ Tiến Hóa Thompson & 1.000 Kịch Bản Monte Carlo: {mc_report.summary_vi} | Chiến thuật vào lệnh: {exec_tactic_vi}."
        )

        warnings: list[str] = [
            f"Nguyên tắc trung thực định lượng: Không có hệ thống nào thắng tuyệt đối 100% trước thiên nga đen; bộ lọc {total_m} Huyền thoại + {total_f} Công thức Toán + Mắt Thần Đa Tầng loại bỏ >90% nhiễu và tự gài lệnh STOP 3 bậc trên máy chủ DNSE để khóa rủi ro."
        ]
        if lot_type_used == "LO_LE":
            warnings.append(
                "Mẹo đặt Lô lẻ (1–99 cp) trên Entrade X: Chỉ khớp lệnh LO trong khung giờ liên tục 09:15–11:30 sáng hoặc 13:00–14:30 chiều."
            )
        if target_world.weinstein_stage == 4:
            warnings.append("Cảnh báo Stan Weinstein: Cổ phiếu đang ở Giai đoạn 4 (Rơi tự do) — bắt đáy lúc này cực kỳ nguy hiểm!")
        if target_world.elder_impulse_color == "RED":
            warnings.append("Cảnh báo TS. Alexander Elder: Nến Xung Lực đang màu ĐỎ — đà giảm chưa dừng, cấm mua sớm.")
        if breadth_ema20 < 40.0:
            warnings.append(
                f"Toàn thị trường chỉ có {breadth_ema20:.0f}% mã giữ được xu hướng tăng — giữ tiền mặt chờ sóng mới tối ưu hơn cố mua ép."
            )

        top_peers: list[PeerComparisonItem] = []
        for idx, p_sym in enumerate(ranked_syms[:12], start=1):
            p_ev = evaluated_universe[p_sym]
            p_sig: AlphaSignal = p_ev["signal"]
            p_world = world_by_sym[p_sym]
            p_math = math_by_sym[p_sym]
            p_meta = meta_by_symbol.get(p_sym, (Exchange.HOSE, p_sym, "Cổ phiếu VN"))
            p_score = master_score_by_sym[p_sym]
            p_conf = confluence_by_sym[p_sym]
            p_min_100 = p_sig.entry_price_vnd * 100.0 * 1.001
            p_bad = p_world.weinstein_stage == 4 or p_world.elder_impulse_color == "RED"
            p_tot_m = max(1, p_world.total_masters)
            if not p_bad and p_score >= 65.0 and p_world.bullish_masters_count >= int(round(p_tot_m * 0.56)) and p_sig.risk_reward_ratio >= 1.5:
                p_verdict = "NÊN MUA"
            elif not p_bad and p_score >= 54.0 and p_world.bullish_masters_count >= int(round(p_tot_m * 0.42)) and p_sig.risk_reward_ratio >= 1.4:
                p_verdict = "THĂM DÒ"
            elif p_world.weinstein_stage != 4 and p_score >= 45.0:
                p_verdict = "CANH MUA"
            else:
                p_verdict = "ĐỨNG NGOÀI"
            top_peers.append(
                PeerComparisonItem(
                    rank=idx,
                    symbol=p_sym,
                    company_name=p_meta[1],
                    exchange=p_meta[0],
                    sector=p_meta[2],
                    price_vnd=p_sig.entry_price_vnd,
                    master_score=p_score,
                    math_score=p_math.composite_math_score,
                    confluence_prob_pct=p_conf,
                    conviction_score=p_sig.conviction_score,
                    rs_rating=rs_rating_by_sym[p_sym],
                    risk_reward=p_sig.risk_reward_ratio,
                    min_100_lot_vnd=round(p_min_100, 0),
                    fits_100_lot_in_budget=(budget_vnd >= p_min_100),
                    trigger_buy_price_vnd=p_world.darvas_box_top_vnd,
                    verdict_short_vi=p_verdict,
                )
            )

        if should_place and final_qty > 0:
            summary_vi = (
                f"MUA {final_qty} cổ phiếu {sym} quanh giá {entry_px:,.0f}đ (Tổng ~{total_cost:,.0f}đ / ngân sách {budget_vnd:,.0f}đ · "
                f"Độ hội tụ xác suất đạt {target_conf_prob:.1f}%). Cắt lỗ bảo vệ tại {stop_px:,.0f}đ (-{loss_vnd:,.0f}đ) và gồng lãi tới {tp_px:,.0f}đ – {big_wave_tp:,.0f}đ (+{profit_vnd:,.0f}đ)."
            )
        else:
            summary_vi = (
                f"Hôm nay CHƯA MUA {sym} (Điểm tổng hợp {target_master:.1f}/100 · Độ hội tụ {target_conf_prob:.1f}% · "
                f"{target_world.bullish_masters_count}/{total_m} Huyền thoại & {target_math.bullish_formulas_count}/{total_f} Công thức Toán ủng hộ). "
                f"Kỷ luật bắn tỉa: Giữ nguyên tiền mặt khi chưa hội tụ đủ lợi thế áp đảo!"
            )

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if self._max_workers <= 1:
            gc.collect()

        return FinalOrderDecision(
            symbol=sym,
            company_name=sym_meta[1],
            sector=sym_meta[2],
            exchange=target_sig.exchange,
            budget_vnd=budget_vnd,
            risk_profile=risk_profile,
            should_place_order=bool(should_place and final_qty > 0),
            verdict_code=verdict_code if (not should_place or final_qty > 0) else "KHONG_MUA",
            verdict_title_vi=verdict_title,
            verdict_summary_vi=summary_vi,
            entrade_steps_vi=entrade_steps,
            master_score=target_master,
            confluence_win_prob_pct=target_conf_prob,
            sniper_tier_vi=_describe_sniper_tier(target_conf_prob, target_world.weinstein_stage),
            parallel_workers_used=workers_used,
            recommended_shares=final_qty,
            preview_shares_if_triggered=sized_preview_qty,
            lot_type=lot_type_used if final_qty > 0 else ("LO_LE" if 0 < sized_preview_qty < 100 else lot_type_used),
            lot_explanation_vi=lot_exp,
            recommended_entry_vnd=entry_px,
            stop_loss_vnd=stop_px,
            take_profit_vnd=tp_px,
            big_wave_target_vnd=round(big_wave_tp, 0),
            chandelier_Lock_profit_vnd=target_world.chandelier_trailing_stop_vnd,
            risk_reward_ratio=target_sig.risk_reward_ratio,
            estimated_total_cost_vnd=round(total_cost, 0),
            estimated_fee_and_slippage_vnd=round(est_fee_slip if final_qty > 0 else 0.0, 0),
            remaining_budget_vnd=round(rem_budget, 0),
            budget_utilization_pct=round(util_pct, 1),
            max_loss_if_stopped_vnd=round(loss_vnd, 0),
            max_loss_pct_of_budget=round((loss_vnd / budget_vnd * 100.0) if budget_vnd > 0 else 0.0, 2),
            expected_profit_at_tp_vnd=round(profit_vnd, 0),
            expected_profit_pct_of_budget=round((profit_vnd / budget_vnd * 100.0) if budget_vnd > 0 else 0.0, 2),
            reasons_vi=reasons,
            warnings_vi=warnings,
            candle_patterns=target_ev["candle_patterns"],
            ai_votes=target_votes,
            market_regime=regime_snap,
            world_knowledge=target_world,
            math_report=target_math,
            omni_intel=omni_obj,
            winrate_calibration=target_wr,
            alpha_500=target_a500,
            panel_ml=target_panel,
            monte_carlo=mc_report,
            bandit_memory=bandit_snap,
            execution_tactic_vi=exec_tactic_vi,
            kelly_conviction_tier_vi=kelly_tier_vi,
            symbol_rank=symbol_rank,
            universe_size=total_u,
            top_alternatives=top_peers,
            compute_latency_ms=latency_ms,
        )

    def build_beginner_autopilot_plan(
        self,
        budget_vnd: float,
        bars_by_symbol: dict[str, pd.DataFrame],
        meta_by_symbol: dict[str, tuple[Exchange, str, str]],
        vnindex_df: pd.DataFrame | None,
        current_holdings: list[TickerHoldingBreakdown],
        risk_profile: RiskProfileType = "CAN_BANG",
        allow_odd_lot: bool = True,
        market_intel: MarketIntelligenceService | None = None,
        enable_live_intel: bool = False,
        capital_pacing_mode_vi: str = "Đánh gọn 1 nhịp (<350K)",
    ) -> BeginnerAutopilotPlan:
        t0 = time.perf_counter()
        seed_sym = next((s for s in bars_by_symbol.keys() if s != "VNINDEX"), "HPG")
        probe = self.analyze_symbol_and_budget(
            target_symbol=seed_sym,
            budget_vnd=budget_vnd,
            bars_by_symbol=bars_by_symbol,
            meta_by_symbol=meta_by_symbol,
            vnindex_df=vnindex_df,
            risk_profile=risk_profile,
            allow_odd_lot=allow_odd_lot,
            market_intel=market_intel,
            enable_live_intel=False,
        )
        held_syms = {h.symbol.upper() for h in current_holdings if h.total_qty > 0}
        aw_dispatch = evaluate_all_weather_4season_engine(
            bars_by_symbol=bars_by_symbol,
            meta_by_symbol=meta_by_symbol,
            vnindex_df=vnindex_df,
            budget_vnd=budget_vnd,
            excluded_symbols=held_syms,
        )
        aw_syms = [p.symbol for p in aw_dispatch.top_picks if p.entry_price_vnd * 1.015 <= budget_vnd * 0.99]
        candidate_pool = [p for p in probe.top_alternatives if p.symbol.upper() not in held_syms] or list(probe.top_alternatives)
        affordable_multi = [
            p.symbol
            for p in candidate_pool
            if p.price_vnd * 2.02 <= budget_vnd * 0.96
        ]
        affordable_single = [
            p.symbol
            for p in candidate_pool
            if p.price_vnd * 1.015 <= budget_vnd * 0.985
        ]
        ordered_syms = list(dict.fromkeys(aw_syms[:4] + affordable_multi + affordable_single + aw_syms[4:]))
        if not ordered_syms:
            ordered_syms = [candidate_pool[0].symbol] if candidate_pool else [seed_sym]

        best_decision: FinalOrderDecision | None = None
        fallback_decision: FinalOrderDecision | None = None
        for idx_c, cand_sym in enumerate(ordered_syms[:12]):
            use_live_i = enable_live_intel and idx_c < 4
            cand_dec = (
                probe
                if (cand_sym == seed_sym and not use_live_i)
                else self.analyze_symbol_and_budget(
                    target_symbol=cand_sym,
                    budget_vnd=budget_vnd,
                    bars_by_symbol=bars_by_symbol,
                    meta_by_symbol=meta_by_symbol,
                    vnindex_df=vnindex_df,
                    risk_profile=risk_profile,
                    allow_odd_lot=allow_odd_lot,
                    market_intel=market_intel,
                    enable_live_intel=use_live_i,
                )
            )
            if fallback_decision is None or cand_dec.master_score > fallback_decision.master_score:
                fallback_decision = cand_dec
            if cand_dec.should_place_order:
                best_decision = cand_dec
                break
        if best_decision is None:
            best_decision = fallback_decision or probe

        breadth20 = best_decision.market_regime.breadth_above_ema20_pct
        tot_m = best_decision.world_knowledge.total_masters if best_decision.world_knowledge else 104
        tot_f = best_decision.math_report.total_formulas if best_decision.math_report else 108
        if best_decision.should_place_order:
            badge = "ĐÈN XANH ĐA THỜI TIẾT (ALL-WEATHER) — BẮT NHỊP SINH LỜI NGAY HÔM NAY!"
            advice = (
                f"{aw_dispatch.weather_title_vi} · Đã quét đa luồng {best_decision.universe_size} mã ({tot_m} Huyền thoại + {tot_f} Toán + All-Weather RSI2): "
                f"Mũi nhọn giải ngân ngay là {best_decision.symbol} ({best_decision.master_score:.1f}/100 điểm · Hội tụ {best_decision.confluence_win_prob_pct:.1f}%)."
            )
        elif breadth20 >= 35.0:
            badge = "ĐÈN VÀNG BĂNG CHUYỀN — ĐANG RÌNH ĐIỂM NỔ QUAY VÒNG VỐN"
            advice = (
                f"Đã quét đa luồng {best_decision.universe_size} mã: Ứng viên số #1 là {best_decision.symbol} ({best_decision.master_score:.1f}/100 · Hội tụ {best_decision.confluence_win_prob_pct:.1f}%) "
                f"— Robot đang rình khớp ngay khi dòng tiền xác nhận vượt {best_decision.world_knowledge.darvas_box_top_vnd if best_decision.world_knowledge else best_decision.recommended_entry_vnd:,.0f}đ!"
            )
        else:
            badge = "CHẾ ĐỘ ĐA THỜI TIẾT SÀN ĐỎ — SĂN LÒ XO QUÁ BÁN RSI(2) & CỔ NGƯỢC DÒNG!"
            advice = (
                f"{aw_dispatch.weather_title_vi}: Không ủ tiền chết chờ sóng lớn! Robot chuyển sang chế độ Bắt Đáy Lò Xo Connors RSI(2) & Siêu Cổ Ngược Dòng "
                f"(Đang rình sát #{best_decision.symbol} · {best_decision.master_score:.1f}/100đ) để tích tiểu thành đại liên tục."
            )

        state_ref = market_intel.state_store if market_intel is not None else None
        sleeve_map = load_holding_sleeve_map(state_ref)
        held_mkt_val = sum(h.market_value_vnd for h in current_holdings if h.total_qty > 0)
        barbell_obj = build_barbell_dual_sleeve_plan(
            total_budget_vnd=budget_vnd + held_mkt_val,
            available_cash_vnd=budget_vnd,
            bars_by_symbol=bars_by_symbol,
            meta_by_symbol=meta_by_symbol,
            vnindex_df=vnindex_df,
            current_holdings=current_holdings,
            state_store=state_ref,
            market_intel=market_intel if enable_live_intel else None,
        )

        campaign_obj = build_million_vnd_campaign_plan(
            current_nav_vnd=budget_vnd + held_mkt_val,
            available_cash_vnd=budget_vnd,
            bars_by_symbol=bars_by_symbol,
            meta_by_symbol=meta_by_symbol,
            vnindex_df=vnindex_df,
            current_holdings=current_holdings,
            state_store=state_ref,
            allow_network_cw=enable_live_intel,
        )

        sell_advices: list[PositionExitAdvice] = []
        for h in current_holdings:
            if h.total_qty <= 0:
                continue
            settled_flag = h.sellable_qty > 0
            approx_days = estimate_business_days_held(
                state_ref, h.symbol, settled_flag, h.pending_t2, h.pending_t1
            )
            if is_covered_warrant_symbol(h.symbol):
                cw_cur = h.market_price_vnd if h.market_price_vnd > 0 else h.avg_cost_vnd
                cw_gross = ((cw_cur - h.avg_cost_vnd) / max(1.0, h.avg_cost_vnd)) * 100.0
                cw_net = (cw_cur * 0.9985 - h.avg_cost_vnd) * h.total_qty
                cw_hard = max(10.0, round((h.avg_cost_vnd * 0.885) / 10.0) * 10.0)
                if cw_gross >= 40.0:
                    cw_trail = max(
                        round((h.avg_cost_vnd * 1.30) / 10.0) * 10.0,
                        round((cw_cur * 0.91) / 10.0) * 10.0,
                    )
                elif cw_gross >= 22.0:
                    cw_trail = max(
                        round((h.avg_cost_vnd * 1.15) / 10.0) * 10.0,
                        round((cw_cur * 0.90) / 10.0) * 10.0,
                    )
                elif cw_gross >= 9.0:
                    cw_trail = max(cw_hard, round((h.avg_cost_vnd * 1.03) / 10.0) * 10.0)
                else:
                    cw_trail = cw_hard
                cw_tp = round((max(h.avg_cost_vnd * 1.65, cw_cur * 1.18)) / 10.0) * 10.0
                if not settled_flag:
                    cw_act = "CHO_HANG_VE_T25"
                    cw_head = f"CHỜ CHỨNG QUYỀN T+2.5 VỀ — Đang {cw_gross:+.2f}% ({cw_net:+,.0f}đ)"
                    cw_inst = "Chứng quyền HOSE tuân thủ T+2.5 như cổ phiếu; Robot sẽ tự canh bán hoặc gồng siêu sóng khi hàng về."
                elif cw_cur <= cw_hard:
                    cw_act = "CAT_LO_NGAY"
                    cw_head = f"CẮT LỖ KỶ LUẬT CHỨNG QUYỀN ({cw_gross:+.2f}%) — Giữ Vốn Cho Nhịp Mới"
                    cw_inst = f"BÁN toàn bộ {h.total_qty} CW {h.symbol} @ {cw_cur:,.0f}đ bảo vệ vốn."
                elif cw_gross >= 95.0 or (cw_gross >= 16.0 and cw_cur <= cw_trail) or (approx_days >= 6 and cw_gross < 6.0):
                    cw_act = "CHOT_LOI_TOAN_BO"
                    cw_head = f"CHỐT LỜI ĐÒN BẨY CHỨNG QUYỀN ({cw_gross:+.2f}% / {cw_net:+,.0f}đ)"
                    cw_inst = f"BÁN LO toàn bộ {h.total_qty} CW {h.symbol} @ {cw_cur:,.0f}đ khóa trọn lãi kép & đảo vòng."
                else:
                    cw_act = "GONG_LAI_THEO_SONG"
                    cw_head = f"GỒNG SIÊU SÓNG CHỨNG QUYỀN ({cw_gross:+.2f}%) — Khóa Sàn {cw_trail:,.0f}đ · Hướng Tới {cw_tp:,.0f}đ!"
                    cw_inst = f"Đang nâng tự động sàn khóa lãi lên {cw_trail:,.0f}đ để nuôi siêu sóng +50%..+100%!"
                sell_advices.append(
                    PositionExitAdvice(
                        symbol=h.symbol.upper(),
                        buy_price_vnd=h.avg_cost_vnd,
                        current_price_vnd=cw_cur,
                        quantity=h.total_qty,
                        days_held=approx_days,
                        settled_t25=settled_flag,
                        gross_pnl_pct=round(cw_gross, 2),
                        net_pnl_vnd=round(cw_net, 0),
                        action_code=cw_act,
                        headline_vi=cw_head,
                        instruction_vi=cw_inst,
                        trailing_stop_vnd=cw_trail,
                        hard_stop_vnd=cw_hard,
                        next_profit_target_vnd=cw_tp,
                        reasons_vi=[cw_inst],
                    )
                )
                continue
            if h.symbol not in bars_by_symbol:
                continue
            peer_match = next((p for p in best_decision.top_alternatives if p.symbol == h.symbol), None)
            rs_val = peer_match.rs_rating if peer_match else 55
            h_sleeve = sleeve_map.get(h.symbol.upper(), "ROCKET_10_25")
            df_hold = bars_by_symbol[h.symbol]
            if h.market_price_vnd > 0 and len(df_hold) > 0:
                df_hold = df_hold.copy()
                last_idx = df_hold.index[-1]
                df_hold.at[last_idx, "close"] = float(h.market_price_vnd)
                df_hold.at[last_idx, "high"] = max(float(df_hold.at[last_idx, "high"]), float(h.market_price_vnd))
                df_hold.at[last_idx, "low"] = min(float(df_hold.at[last_idx, "low"]), float(h.market_price_vnd))
            adv = evaluate_when_to_sell_position(
                symbol=h.symbol,
                df=df_hold,
                buy_price_vnd=h.avg_cost_vnd,
                quantity=h.total_qty,
                days_held=approx_days,
                rs_rating=rs_val,
                sleeve_mode=h_sleeve,
                market_breadth_pct=breadth20,
            )
            sell_advices.append(adv)

        return BeginnerAutopilotPlan(
            budget_vnd=budget_vnd,
            capital_pacing_mode_vi=capital_pacing_mode_vi,
            market_status_badge_vi=badge,
            market_advice_plain_vi=advice,
            has_actionable_buy=best_decision.should_place_order,
            best_pick=best_decision,
            watchlist_candidates=best_decision.top_alternatives[:4],
            holding_sell_advices=sell_advices,
            barbell_plan=barbell_obj,
            campaign_1m=campaign_obj,
            compute_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
