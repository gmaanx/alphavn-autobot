from datetime import datetime

import pandas as pd

from backend.ai.cache import AIResponseCache
from backend.ai.context_builder import AIContextAssembler
from backend.ai.llm_router import MultiProviderLLMRouter
from backend.ai.schemas import AIAnalysisEnvelope
from backend.config import Settings
from backend.core.database import SQLiteStateStore
from backend.core.vn_rules import ICT_TZ
from backend.data.vnstock_service import VNStockDataService
from backend.quant.signals import AlphaSignal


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
            message=f"AI Analyst {verdict.decision} on {signal.symbol} via {provider} ({latency_ms:.1f}ms)",
            payload={
                "symbol": signal.symbol,
                "decision": verdict.decision,
                "confidence": verdict.ai_confidence,
                "provider": provider,
                "model": model_name,
            },
        )
        return envelope
