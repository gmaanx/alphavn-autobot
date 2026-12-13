from datetime import datetime, timedelta
import json
import math
from typing import Any, Literal

from pydantic import BaseModel, Field

from backend.core.database import SQLiteStateStore
from backend.core.vn_rules import ICT_TZ

SOVEREIGN_PROVIDER_ID = "ANTIGRAVITY_CARBON_4_HIGH"
SOVEREIGN_KV_KEY = "v27_sovereign_blackboard_state"
DELTA_AI_MIN = -0.85
DELTA_AI_MAX = 0.25

SovereignSymbolVerdict = Literal["APPROVE", "CAUTION", "VETO"]
SovereignPositionAction = Literal[
    "HOLD_RUNNER",
    "HARVEST_INTO_STRENGTH",
    "HARVEST_HALF",
    "TIGHTEN_STOP",
    "ROTATE_ON_SETTLEMENT",
    "EMERGENCY_EXIT",
]


class SovereignSymbolDirective(BaseModel):
    symbol: str
    verdict: SovereignSymbolVerdict = "APPROVE"
    delta_ai: float = Field(default=0.0, ge=DELTA_AI_MIN, le=DELTA_AI_MAX)
    hard_veto: bool = False
    fast_velocity_boost: float = Field(default=1.0, ge=0.70, le=1.35)
    target_override_vnd: float = Field(default=0.0, ge=0.0)
    stop_override_vnd: float = Field(default=0.0, ge=0.0)
    thesis_vi: str = ""
    provider_used: str = SOVEREIGN_PROVIDER_ID
    created_at_iso: str = ""
    valid_until_iso: str = ""
    ttl_minutes: int = Field(default=1440, ge=5, le=10080)


class SovereignPositionDirective(BaseModel):
    symbol: str
    action: SovereignPositionAction = "HOLD_RUNNER"
    min_harvest_price_vnd: float = Field(default=0.0, ge=0.0)
    target_harvest_price_vnd: float = Field(default=0.0, ge=0.0)
    ratchet_stop_vnd: float = Field(default=0.0, ge=0.0)
    max_hold_until_iso: str = ""
    enable_t0_intraday_cushion: bool = False
    urgency_score: float = Field(default=50.0, ge=0.0, le=100.0)
    reason_vi: str = ""
    provider_used: str = SOVEREIGN_PROVIDER_ID
    created_at_iso: str = ""
    valid_until_iso: str = ""
    ttl_minutes: int = Field(default=1440, ge=5, le=10080)


class SovereignMasterPayload(BaseModel):
    goal_mode: str | None = None
    favored_sectors: list[str] = Field(default_factory=list)
    market_posture_note_vi: str = ""
    symbol_directives: list[SovereignSymbolDirective] = Field(default_factory=list)
    position_directives: list[SovereignPositionDirective] = Field(default_factory=list)
    trigger_scan_now: bool = False


class SovereignBlackboardSnapshot(BaseModel):
    provider_id: str = SOVEREIGN_PROVIDER_ID
    updated_at_iso: str = ""
    favored_sectors: list[str] = Field(default_factory=list)
    market_posture_note_vi: str = ""
    symbol_directives: dict[str, SovereignSymbolDirective] = Field(default_factory=dict)
    position_directives: dict[str, SovereignPositionDirective] = Field(default_factory=dict)


def apply_bounded_bayesian_log_odds(p_prior: float, delta_ai: float, hard_veto: bool = False) -> float:
    p_clamped = min(0.96, max(0.04, float(p_prior)))
    d_clamped = min(DELTA_AI_MAX, max(DELTA_AI_MIN, float(delta_ai)))
    log_odds = math.log(p_clamped / (1.0 - p_clamped)) + d_clamped
    p_post = 1.0 / (1.0 + math.exp(-max(-8.0, min(8.0, log_odds))))
    if hard_veto:
        return min(p_post, 0.05)
    return round(float(p_post), 4)


class SovereignCIOBlackboard:
    def __init__(self) -> None:
        self._cache: SovereignBlackboardSnapshot | None = None

    def _is_valid(self, valid_until_iso: str, now_ict: datetime) -> bool:
        if not valid_until_iso:
            return True
        try:
            exp_dt = datetime.fromisoformat(valid_until_iso)
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=ICT_TZ)
            return now_ict <= exp_dt
        except Exception:
            return False

    def load_snapshot(
        self,
        state_store: SQLiteStateStore | None = None,
        now_override: datetime | None = None,
    ) -> SovereignBlackboardSnapshot:
        now_ict = now_override or datetime.now(tz=ICT_TZ)
        snap = self._cache
        if snap is None and state_store is not None:
            raw = state_store.get_kv(SOVEREIGN_KV_KEY)
            if raw:
                try:
                    snap = SovereignBlackboardSnapshot.model_validate_json(raw)
                    self._cache = snap
                except Exception:
                    snap = SovereignBlackboardSnapshot()
        if snap is None:
            snap = SovereignBlackboardSnapshot()

        active_syms = {
            k.upper(): v
            for k, v in snap.symbol_directives.items()
            if self._is_valid(v.valid_until_iso, now_ict)
        }
        active_pos = {
            k.upper(): v
            for k, v in snap.position_directives.items()
            if self._is_valid(v.valid_until_iso, now_ict)
        }
        return snap.model_copy(
            update={
                "symbol_directives": active_syms,
                "position_directives": active_pos,
            }
        )

    def apply_master_payload(
        self,
        payload: SovereignMasterPayload,
        state_store: SQLiteStateStore | None = None,
        now_override: datetime | None = None,
    ) -> SovereignBlackboardSnapshot:
        now_ict = now_override or datetime.now(tz=ICT_TZ)
        cur = self.load_snapshot(state_store=state_store, now_override=now_ict)
        sym_map = dict(cur.symbol_directives)
        pos_map = dict(cur.position_directives)
        now_iso = now_ict.isoformat()

        for sd in payload.symbol_directives:
            sym_u = sd.symbol.strip().upper()
            if not sym_u:
                continue
            exp_iso = (now_ict + timedelta(minutes=int(sd.ttl_minutes))).isoformat()
            verdict_u: SovereignSymbolVerdict = "VETO" if sd.hard_veto else sd.verdict
            sym_map[sym_u] = sd.model_copy(
                update={
                    "symbol": sym_u,
                    "verdict": verdict_u,
                    "delta_ai": min(DELTA_AI_MAX, max(DELTA_AI_MIN, float(sd.delta_ai))),
                    "provider_used": SOVEREIGN_PROVIDER_ID,
                    "created_at_iso": now_iso,
                    "valid_until_iso": exp_iso,
                }
            )

        for pd_item in payload.position_directives:
            sym_u = pd_item.symbol.strip().upper()
            if not sym_u:
                continue
            exp_iso = (now_ict + timedelta(minutes=int(pd_item.ttl_minutes))).isoformat()
            pos_map[sym_u] = pd_item.model_copy(
                update={
                    "symbol": sym_u,
                    "provider_used": SOVEREIGN_PROVIDER_ID,
                    "created_at_iso": now_iso,
                    "valid_until_iso": exp_iso,
                }
            )

        updated = SovereignBlackboardSnapshot(
            provider_id=SOVEREIGN_PROVIDER_ID,
            updated_at_iso=now_iso,
            favored_sectors=[s.strip() for s in (payload.favored_sectors or cur.favored_sectors) if s.strip()],
            market_posture_note_vi=payload.market_posture_note_vi.strip() or cur.market_posture_note_vi,
            symbol_directives=sym_map,
            position_directives=pos_map,
        )
        self._cache = updated
        if state_store is not None:
            state_store.set_kv(SOVEREIGN_KV_KEY, json.dumps(updated.model_dump(mode="json"), ensure_ascii=False))
            state_store.log_audit(
                category="SOVEREIGN_CIO",
                severity="INFO",
                message=f"Applied Antigravity Carbon 4 High directive ({len(payload.symbol_directives)} syms, {len(payload.position_directives)} positions)",
                payload=updated.model_dump(mode="json"),
            )
        return updated

    def get_symbol_directive(
        self,
        symbol: str,
        state_store: SQLiteStateStore | None = None,
    ) -> SovereignSymbolDirective | None:
        snap = self.load_snapshot(state_store=state_store)
        return snap.symbol_directives.get(symbol.strip().upper())

    def get_position_directive(
        self,
        symbol: str,
        state_store: SQLiteStateStore | None = None,
    ) -> SovereignPositionDirective | None:
        snap = self.load_snapshot(state_store=state_store)
        return snap.position_directives.get(symbol.strip().upper())


GLOBAL_SOVEREIGN_BLACKBOARD = SovereignCIOBlackboard()
