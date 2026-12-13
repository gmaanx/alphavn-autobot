from datetime import datetime

import pandas as pd

from backend.ai.cache import AIResponseCache
from backend.ai.context_builder import AIContextAssembler
from backend.ai.llm_router import (
    SYSTEM_STRUCTURAL_AUDITOR_PROMPT,
    MultiProviderLLMRouter,
    detect_structural_flags_from_text,
)
from backend.ai.schemas import (
    ALLOWED_STRUCTURAL_VETO_FLAGS,
    AIAnalysisEnvelope,
    AIDecisionVerdict,
    StructuralRiskAudit,
    StructuralRiskFlag,
)
from backend.config import Settings
from backend.core.database import SQLiteStateStore
from backend.core.vn_rules import ICT_TZ
from backend.data.vnstock_service import VNStockDataService
from backend.quant.signals import AlphaSignal

SYSTEM_PROMPT_V23_BINARY_VETO = SYSTEM_STRUCTURAL_AUDITOR_PROMPT


def audit_binary_structural_veto(
    raw_decision: str,
    structural_flags: list[str] | None = None,
    evidence_text: str = "",
) -> AIDecisionVerdict:
    explicit_flags: list[StructuralRiskFlag] = [
        fl.strip().upper()
        for fl in (structural_flags or [])
        if fl.strip().upper() in ALLOWED_STRUCTURAL_VETO_FLAGS
    ]
    inferred_flags = detect_structural_flags_from_text(evidence_text)
    for inf in inferred_flags:
        if inf not in explicit_flags:
            explicit_flags.append(inf)

    clean_dec = raw_decision.strip().upper()
    if clean_dec not in ("APPROVE", "WAIT", "VETO"):
        clean_dec = "APPROVE"

    return AIDecisionVerdict(
        decision=clean_dec,
        ai_confidence=90 if explicit_flags else 75,
        catalyst_summary=(
            f"Kiểm toán rủi ro cấu trúc: {', '.join(explicit_flags)}"
            if explicit_flags
            else "Không phát hiện 5 nhóm sự kiện rủi ro cấu trúc (max_score_boost = 0.0)."
        ),
        bull_thesis=["Điểm cộng truyền thông bị khóa cứng = 0.0."],
        risk_red_flags=[f"Cờ cấu trúc: {f}" for f in explicit_flags[:3]] or ["Sạch 5 cờ rủi ro cấu trúc."],
        execution_note="Khóa VETO cấu trúc nhị phân." if explicit_flags else "Cho phép định lượng tự quyết định.",
        structural_flags=explicit_flags,
        score_boost=0.0,
        structural_audit=StructuralRiskAudit(
            structural_flags=explicit_flags,
            max_score_boost=0.0,
            score_boost=0.0,
            macro_pessimism_veto_forbidden=True,
            evidence_summary=evidence_text[:180],
        ),
    )


class AIAnalystService:
    def __init__(
        self,
        settings: Settings,
        state_store: SQLiteStateStore,
        data_service: VNStockDataService,
    ) -> None:
        self.settings = settings
        self.state_store = state_store
        self.cache = AIResponseCache(state_store=state_store, ttl_minutes=settings.ai_cache_ttl_minutes)
        self.context_assembler = AIContextAssembler(data_service=data_service)
        self.router = MultiProviderLLMRouter(settings=settings)

    def get_cached_for_signal(self, signal: AlphaSignal) -> AIAnalysisEnvelope | None:
        exact = self.cache.get(signal.symbol, signal.regime_hash)
        if exact is not None:
            return exact
        return self.cache.get_latest_for_symbol(signal.symbol)

    async def evaluate_signal(
        self,
        signal: AlphaSignal,
        vnindex_df: pd.DataFrame | None = None,
        force_manual: bool = False,
        force_refresh: bool = False,
    ) -> AIAnalysisEnvelope | None:
        if not force_manual and signal.conviction_score < self.settings.ai_conviction_threshold:
            return None

        if not force_refresh:
            cached = self.cache.get(signal.symbol, signal.regime_hash)
            if cached is not None:
                return cached

        dossier = await self.context_assembler.build_dossier(signal=signal, vnindex_df=vnindex_df)
        verdict, provider, model_name, latency_ms = await self.router.evaluate_dossier(dossier)

        envelope = AIAnalysisEnvelope(
            symbol=signal.symbol.upper(),
            regime_hash=signal.regime_hash,
            verdict=verdict,
            provider=provider,
            model=model_name,
            latency_ms=latency_ms,
            cached=False,
            news_sources=dossier.recent_news,
            analyzed_at=datetime.now(tz=ICT_TZ),
        )
        self.cache.put(envelope)
        self.state_store.log_audit(
            category="AI_COMMITTEE",
            severity="WARNING" if verdict.decision == "VETO" else "INFO",
            message=f"Structural Auditor {verdict.decision} on {signal.symbol} via {provider} ({latency_ms:.1f}ms)",
            payload={
                "symbol": signal.symbol,
                "decision": verdict.decision,
                "structural_flags": verdict.structural_flags,
                "score_boost": verdict.score_boost,
                "confidence": verdict.ai_confidence,
                "provider": provider,
                "model": model_name,
            },
        )
        return envelope
