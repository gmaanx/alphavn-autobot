from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


StructuralRiskFlag = Literal[
    "EXECUTIVE_ARREST_OR_FRAUD",
    "QUALIFIED_OR_DISCLAIMER_AUDIT",
    "BOND_OR_DEBT_DEFAULT",
    "EXCHANGE_RESTRICTION_OR_DELISTING",
    "MASSIVE_DILUTIVE_ISSUANCE",
]

ALLOWED_STRUCTURAL_VETO_FLAGS: frozenset[str] = frozenset(
    {
        "EXECUTIVE_ARREST_OR_FRAUD",
        "QUALIFIED_OR_DISCLAIMER_AUDIT",
        "BOND_OR_DEBT_DEFAULT",
        "EXCHANGE_RESTRICTION_OR_DELISTING",
        "MASSIVE_DILUTIVE_ISSUANCE",
    }
)


class StructuralRiskAudit(BaseModel):
    structural_flags: list[StructuralRiskFlag] = Field(default_factory=list)
    max_score_boost: float = Field(default=0.0, ge=0.0, le=0.0)
    score_boost: float = Field(default=0.0, ge=0.0, le=0.0)
    macro_pessimism_veto_forbidden: bool = True
    evidence_summary: str = ""

    @field_validator("structural_flags", mode="before")
    @classmethod
    def _filter_allowed_structural_flags(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        valid: list[str] = []
        for item in value:
            code = str(item).strip().upper()
            if code in ALLOWED_STRUCTURAL_VETO_FLAGS and code not in valid:
                valid.append(code)
        return valid

    @field_validator("max_score_boost", "score_boost", mode="before")
    @classmethod
    def _zero_score_boost(cls, _value: object) -> float:
        return 0.0


class AIDecisionVerdict(BaseModel):
    decision: Literal["APPROVE", "WAIT", "VETO"]
    ai_confidence: int = Field(ge=0, le=100)
    catalyst_summary: str = Field(min_length=3)
    bull_thesis: list[str] = Field(default_factory=list, max_length=3)
    risk_red_flags: list[str] = Field(default_factory=list, max_length=3)
    execution_note: str = Field(min_length=3)
    structural_flags: list[StructuralRiskFlag] = Field(default_factory=list)
    score_boost: float = Field(default=0.0, ge=0.0, le=0.0)
    structural_audit: StructuralRiskAudit = Field(default_factory=StructuralRiskAudit)

    @field_validator("bull_thesis", "risk_red_flags", mode="before")
    @classmethod
    def _cap_list_items(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item).strip()][:3]

    @field_validator("structural_flags", mode="before")
    @classmethod
    def _validate_top_flags(cls, value: object) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(it).strip().upper() for it in value if str(it).strip().upper() in ALLOWED_STRUCTURAL_VETO_FLAGS]

    @field_validator("score_boost", mode="before")
    @classmethod
    def _clamp_zero_boost(cls, _value: object) -> float:
        return 0.0

    @model_validator(mode="after")
    def _enforce_binary_structural_veto(self) -> "AIDecisionVerdict":
        combined: list[StructuralRiskFlag] = list(self.structural_flags)
        for fl in self.structural_audit.structural_flags:
            if fl not in combined:
                combined.append(fl)
        self.structural_flags = combined
        self.structural_audit.structural_flags = combined
        self.score_boost = 0.0
        self.structural_audit.score_boost = 0.0
        self.structural_audit.max_score_boost = 0.0

        if self.decision == "VETO" and len(combined) == 0:
            self.decision = "APPROVE"
            self.execution_note = (
                "Cầu chì Kiểm toán Rủi ro Cấu trúc v23.0: Bác bỏ VETO cảm tính/vĩ mô chung (không phát hiện 5 cờ rủi ro cấu trúc)."
            )
        elif len(combined) > 0:
            self.decision = "VETO"
        return self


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
