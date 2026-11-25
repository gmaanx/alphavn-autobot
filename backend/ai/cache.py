from datetime import datetime, timedelta, timezone

from backend.ai.schemas import AIAnalysisEnvelope
from backend.core.database import SQLiteStateStore


class AIResponseCache:
    def __init__(self, state_store: SQLiteStateStore, ttl_minutes: int = 30) -> None:
        self.state_store = state_store
        self.ttl_minutes = max(1, ttl_minutes)

    @staticmethod
    def build_key(symbol: str, regime_hash: str) -> str:
        return f"{symbol.upper().strip()}:{regime_hash.strip()}"

    def get(self, symbol: str, regime_hash: str) -> AIAnalysisEnvelope | None:
        cache_key = self.build_key(symbol, regime_hash)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.state_store._connect() as conn:
            row = conn.execute(
                """
                SELECT response_json
                FROM ai_analysis_cache
                WHERE cache_key = ? AND expires_at > ?
                """,
                (cache_key, now_iso),
            ).fetchone()
        if not row:
            return None
        try:
            envelope = AIAnalysisEnvelope.model_validate_json(row["response_json"])
            return envelope.model_copy(update={"cached": True})
        except Exception:
            return None

    def get_latest_for_symbol(self, symbol: str) -> AIAnalysisEnvelope | None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self.state_store._connect() as conn:
            row = conn.execute(
                """
                SELECT response_json
                FROM ai_analysis_cache
                WHERE symbol = ? AND expires_at > ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (symbol.upper().strip(), now_iso),
            ).fetchone()
        if not row:
            return None
        try:
            envelope = AIAnalysisEnvelope.model_validate_json(row["response_json"])
            return envelope.model_copy(update={"cached": True})
        except Exception:
            return None

    def put(self, envelope: AIAnalysisEnvelope) -> None:
        cache_key = self.build_key(envelope.symbol, envelope.regime_hash)
        now_utc = datetime.now(timezone.utc)
        expires_utc = now_utc + timedelta(minutes=self.ttl_minutes)
        stored_copy = envelope.model_copy(update={"cached": False})
        with self.state_store._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO ai_analysis_cache (
                    cache_key, symbol, regime_hash, provider, latency_ms,
                    response_json, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    cache_key,
                    envelope.symbol.upper().strip(),
                    envelope.regime_hash,
                    envelope.provider,
                    envelope.latency_ms,
                    stored_copy.model_dump_json(),
                    now_utc.isoformat(),
                    expires_utc.isoformat(),
                ),
            )
