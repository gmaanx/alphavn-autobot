from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

SignalLiteral = Literal["MUA_MANH", "UNG_HO_MUA", "TRUNG_LAP", "CANH_BAO_BAN"]


class WorldMasterVote(BaseModel):
    framework_id: str
    master_name: str
    origin_book_or_school: str
    school_vi: str = ""
    signal: SignalLiteral
    score: float = Field(ge=0.0, le=100.0)
    weight: float = Field(ge=0.0, le=1.0)
    finding_vi: str
    core_lesson_vi: str


class LegendSchoolSummary(BaseModel):
    school_code: str
    school_name_vi: str
    master_count: int
    avg_score: float
    bullish_count: int
    bearish_count: int


class WorldKnowledgeSynthesis(BaseModel):
    composite_world_score: float = Field(ge=0.0, le=100.0)
    bullish_masters_count: int
    bearish_masters_count: int
    total_masters: int
    weinstein_stage: Literal[1, 2, 3, 4]
    weinstein_stage_name_vi: str
    elder_impulse_color: Literal["GREEN", "BLUE", "RED"]
    elder_impulse_vi: str
    adx_14: float
    cmf_20: float
    vcp_contraction_ratio: float
    pocket_pivot_detected: bool
    wyckoff_spring_detected: bool
    bollinger_squeeze_detected: bool
    darvas_box_top_vnd: float
    darvas_box_bottom_vnd: float
    chandelier_trailing_stop_vnd: float
    turtle_20d_high_vnd: float
    turtle_10d_low_exit_vnd: float
    asymmetric_upside_target_vnd: float
    school_summaries: list[LegendSchoolSummary] = Field(default_factory=list)
    master_votes: list[WorldMasterVote] = Field(default_factory=list)


class PositionExitAdvice(BaseModel):
    symbol: str
    buy_price_vnd: float
    current_price_vnd: float
    quantity: int
    days_held: int
    settled_t25: bool
    gross_pnl_pct: float
    net_pnl_vnd: float
    action_code: Literal[
        "CHO_HANG_VE_T25",
        "CAT_LO_NGAY",
        "SELL_NOW",
        "CHOT_LOI_TOAN_BO",
        "CHOT_LOI_MOT_NUA",
        "GONG_LAI_THEO_SONG",
        "GIU_QUAN_SAT",
    ]
    exit_rule_code: str = ""
    headline_vi: str
    instruction_vi: str
    trailing_stop_vnd: float
    hard_stop_vnd: float
    next_profit_target_vnd: float
    reasons_vi: list[str] = Field(default_factory=list)


WORLD_PLAYBOOK_SUMMARY_FOR_LLM: str = (
    "Áp dụng đồng thời Hội đồng 104 Huyền thoại Đầu tư, Giải Nobel Kinh tế & Quỹ Định lượng Hàng đầu Thế giới "
    "kết hợp 108 Công thức Toán học & Kinh tế lượng thích nghi với luật T+2.5 Việt Nam trên 8 trường phái: "
    "(1) Siêu tăng trưởng & Điểm xoay động lượng (Minervini SEPA/VCP, O'Neil CAN SLIM, Livermore, Darvas, Weinstein, Zanger, Ryan, Qullamaggie, Oliver Kell, Morales-Kacher, Bulkowski); "
    "(2) Phù thủy Thị trường & Vĩ mô (Paul Tudor Jones MA200, Druckenmiller, Soros Reflexivity, Kovner, Seykota, Dennis-Eckhardt Turtle, Marty Schwartz, Ray Dalio); "
    "(3) Hệ thống CTA theo xu hướng (Donchian, Parker, Dunn, Harding Winton, Carver EWMAC, Clenow R², Kaufman KAMA, Charles Dow, Ned Davis, Zweig); "
    "(4) Quỹ Định lượng Toán học (Jim Simons Medallion, Berlekamp, Mercer-Brown, Ed Thorp Kelly, Cliff Asness AQR, Lopez de Prado PSR, Ernest Chan OU, Bouchaud CFM, D.E. Shaw, Citadel, Millennium); "
    "(5) Học thuật & Giải Nobel Kinh tế (Markowitz, Sharpe, Fama-French, Shiller, Kahneman-Tversky, Thaler, Engle GARCH, Merton-Scholes, Andrew Lo, Jegadeesh-Titman, Moskowitz TSMOM, Amihud, Pastor-Stambaugh); "
    "(6) Cha đẻ Chỉ báo & Xử lý tín hiệu DSP (Wilder ADX/ATR, Bollinger Squeeze, Appel MACD, Elder Impulse, Larry Williams, Raschke Holy Grail, Connors RSI-2, Ehlers DSP, Chaikin, Granville, Hosoda Ichimoku, Homma, Hull-Chande); "
    "(7) Đọc bảng điện, VSA & Market Profile (Wyckoff Spring/UTAD, Tom Williams VSA, Coulling, Steidlmayer POC, Dalton, Brian Shannon AVWAP, Lowry, Arms, Klinger, MFI, Bob Farrell, David Weis); "
    "(8) Quản trị rủi ro đuôi & Kỷ luật bắn tỉa (Taleb Convexity, Mandelbrot Fractal, Van Tharp SQN, Ralph Vince, LeBeau Chandelier, Schwager Gain-to-Pain, Howard Marks, Klarman, Peter Brandt, Trader Vic, Gil Blake, Steenbarger)."
)


def _ema_arr(arr: np.ndarray, span: int) -> np.ndarray:
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=float)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _wilder_ema(arr: np.ndarray, period: int) -> np.ndarray:
    alpha = 1.0 / max(1, period)
    out = np.empty_like(arr, dtype=float)
    out[0] = arr[0]
    for i in range(1, len(arr)):
        out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return out


def _wma_tail(arr: np.ndarray, window: int) -> float:
    w = min(window, len(arr))
    if w <= 1:
        return float(arr[-1])
    sl = arr[-w:]
    wts = np.arange(1.0, w + 1.0)
    return float(np.dot(sl, wts) / np.sum(wts))


def _rsi_last(c: np.ndarray, period: int) -> float:
    if len(c) < period + 2:
        return 50.0
    diff = np.diff(c, prepend=c[0])
    diff[0] = 0.0
    gains = np.maximum(0.0, diff)
    losses = np.maximum(0.0, -diff)
    avg_g = _wilder_ema(gains, period)[-1]
    avg_l = _wilder_ema(losses, period)[-1] + 1e-9
    rs = avg_g / avg_l
    return float(100.0 - 100.0 / (1.0 + rs))


def _score_to_sig(score: float) -> SignalLiteral:
    if score >= 78.0:
        return "MUA_MANH"
    if score >= 62.0:
        return "UNG_HO_MUA"
    if score <= 36.0:
        return "CANH_BAO_BAN"
    return "TRUNG_LAP"


def _clamp_sc(val: float) -> float:
    if not np.isfinite(val):
        return 50.0
    return round(float(np.clip(val, 5.0, 98.0)), 1)


def _estimate_hurst_np(c: np.ndarray) -> float:
    tail = np.log(np.maximum(1e-8, c[-min(80, len(c)) :]))
    if len(tail) < 30:
        return 0.50
    valid_lags: list[float] = []
    tau: list[float] = []
    for lag in (2, 4, 8, 16):
        if len(tail) <= lag + 2:
            continue
        sd = float(np.std(tail[lag:] - tail[:-lag]))
        if sd > 1e-9:
            valid_lags.append(float(np.log(lag)))
            tau.append(float(np.log(sd)))
    if len(valid_lags) < 3:
        return 0.50
    slope = float(np.polyfit(valid_lags, tau, 1)[0])
    return float(np.clip(slope, 0.20, 0.85))
