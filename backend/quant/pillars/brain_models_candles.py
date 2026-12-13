from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from backend.core.models import Exchange
from backend.data.market_intel_service import SymbolOmniIntel
from backend.quant.alpha_500_engine import Alpha500Synthesis
from backend.quant.barbell_65_35_engine import BarbellDualSleevePlan
from backend.quant.evolution_monte_carlo import (
    BlockBootstrapMonteCarloReport,
    ThompsonBanditSnapshot,
)
from backend.quant.math_formulas import QuantitativeMathReport
from backend.quant.million_vnd_campaign import MillionVndCampaignPlan
from backend.quant.panel_ml_engine import PanelMLStockPrediction
from backend.quant.pillars.orthogonal_pillars import FiveOrthogonalPillarsReport
from backend.quant.pillars.regime_gate import MarketRegimeGateResult
from backend.quant.signals import AlphaSignal
from backend.quant.winrate_optimizer import WinRateCalibrationReport
from backend.quant.world_knowledge import (
    PositionExitAdvice,
    WorldKnowledgeSynthesis,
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
    orthogonal_pillars: FiveOrthogonalPillarsReport | None = None
    regime_gate_v23: MarketRegimeGateResult | None = None
    world_knowledge: WorldKnowledgeSynthesis | None = None
    math_report: QuantitativeMathReport | None = None
    omni_intel: SymbolOmniIntel | None = None
    winrate_calibration: WinRateCalibrationReport | None = None
    alpha_500: Alpha500Synthesis | None = None
    panel_ml: PanelMLStockPrediction | None = None
    monte_carlo: BlockBootstrapMonteCarloReport | None = None
    bandit_memory: ThompsonBanditSnapshot | None = None
    execution_tactic_vi: str = "Khớp nhanh chuẩn LO theo Sổ lệnh"
    kelly_conviction_tier_vi: str = "Chuẩn phân bổ Quarter-Kelly Conformal 90%"
    symbol_rank: int
    universe_size: int
    top_alternatives: list[PeerComparisonItem] = Field(default_factory=list)
    compute_latency_ms: float


class BeginnerAutopilotPlan(BaseModel):
    budget_vnd: float
    capital_pacing_mode_vi: str = "Lô Chẵn G1 v23.0"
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
                explanation_vi=f"Thân nến xanh hôm nay nuốt trọn nến đỏ hôm qua (khối lượng {rel_vol0:.2f}x TB 20 phiên).",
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
                explanation_vi=f"Tiền vào gấp {rel_vol0:.2f} lần bình thường và kéo giá đóng cửa sát đỉnh ngày.",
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
                explanation_vi=f"Khớp lệnh rất lớn ({rel_vol0:.2f}x) nhưng giá không tăng nổi — dấu hiệu tay to đang ra hàng.",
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
    ortho_score_pct: float | None = None,
) -> float:
    ortho_anchor = ortho_score_pct if ortho_score_pct is not None else (world_k.bullish_masters_count / max(1, world_k.total_masters)) * 100.0
    ai_pillar = 0.75 * votes_k.ensemble_prob_pct + 0.25 * votes_k.consensus_score_pct
    raw_prob = 0.65 * ortho_anchor + 0.20 * ai_pillar + 0.15 * sig_k.conviction_score
    if world_k.weinstein_stage == 2 and world_k.elder_impulse_color == "GREEN":
        raw_prob += 4.5
    if math_k.cvar_95_pct <= 4.2 and math_k.vpin_order_toxicity <= 0.58:
        raw_prob += 2.0
    if world_k.weinstein_stage == 4 or world_k.elder_impulse_color == "RED":
        raw_prob -= 15.0
    if veto_active:
        raw_prob -= 22.0
    return round(float(np.clip(raw_prob, 15.0, 94.5)), 1)


def _describe_sniper_tier(prob_pct: float, stage: int) -> str:
    if prob_pct >= 84.0 and stage == 2:
        return "HẠNG S+ (5 TRỤ CỘT TRỰC GIAO GRAM-SCHMIDT + CONFORMAL 90% ĐỒNG THUẬN ĐỈNH)"
    if prob_pct >= 74.0 and stage == 2:
        return "HẠNG A (ƯU THẾ ÁP ĐẢO — 5 TRỤ CỘT TRỰC GIAO <=20%/NHÁNH ỦNG HỘ)"
    if prob_pct >= 62.0:
        return "HẠNG B (KHÁ TÍCH CỰC — Chờ Điểm Nổ Chuẩn Cổng Tầng 1)"
    return "HẠNG C (NHIỄU CAO / CHƯA ĐỦ ĐỘ CHẮC THẮNG — Kỷ Luật Đứng Ngoài)"
