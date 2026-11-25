from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AIDecisionVerdict(BaseModel):
    decision: Literal["APPROVE", "WAIT", "VETO"]
    ai_confidence: int = Field(ge=0, le=100)
    catalyst_summary: str = Field(min_length=3)
    bull_thesis: list[str] = Field(default_factory=list, max_length=3)
    risk_red_flags: list[str] = Field(default_factory=list, max_length=3)
    execution_note: str = Field(min_length=3)

    @field_validator("bull_thesis", "risk_red_flags", mode="before")
    @classmethod
    def _cap_list_items(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item).strip()][:3]


class SanitizedNewsItem(BaseModel):
    source: str
    title: str
    summary: str = ""
    published_at: str = ""
    url: str = ""


class SanitizedMarketDossier(BaseModel):
    symbol: str
    exchange: str
    company_name: str
    sector: str
    current_price_vnd: float
    conviction_score: float
    ml_probability: float
    deterministic_score: float
    trend_alignment_state: str
    relative_volume_ratio: float
    atr_stop_loss_vnd: float
    take_profit_vnd: float
    risk_reward_ratio: float
    rsi_14: float
    vnindex_breadth_state: str
    factor_highlights: list[str] = Field(default_factory=list)
    recent_news: list[SanitizedNewsItem] = Field(default_factory=list)


class AIAnalysisEnvelope(BaseModel):
    symbol: str
    regime_hash: str
    verdict: AIDecisionVerdict
    provider: str
    model: str
    latency_ms: float
    cached: bool = False
    news_sources: list[SanitizedNewsItem] = Field(default_factory=list)
    analyzed_at: datetime
