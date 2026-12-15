from datetime import datetime, timedelta
import json
import threading
from typing import Literal

from pydantic import BaseModel, Field

from backend.core.database import SQLiteStateStore
from backend.core.models import OrderSide, OrderStatus
from backend.core.vn_rules import ICT_TZ, to_ict

MistakeCodeV26 = Literal[
    "M1_HEAVY_STOP_LOSS_TRAP",
    "M2_BULL_TRAP_REVERSAL",
    "M3_DEAD_MONEY_FEE_DECAY",
]


class MistakeLessonItem(BaseModel):
    sell_order_id: str
    symbol: str
    source_engine: str
    closed_at_iso: str
    net_return_pct: float
    mistake_code: MistakeCodeV26
    cooldown_until_iso: str
    lesson_vi: str


class MistakeAutopsyReport(BaseModel):
    updated_at_iso: str
    total_closed_deals: int = 0
    win_deals: int = 0
    loss_deals: int = 0
    realized_win_rate_pct: float = 0.0
    active_cooldown_symbols: dict[str, str] = Field(default_factory=dict)
    engine_bayesian_multipliers: dict[str, float] = Field(default_factory=dict)
    processed_sell_ids: list[str] = Field(default_factory=list)
    recent_lessons: list[MistakeLessonItem] = Field(default_factory=list)


def _extract_engine_tag(reason: str) -> str:
    up = (reason or "").upper()
    for tag in (
        "V25_CONFLUENCE",
        "CW_BLACK_SCHOLES",
        "PYRAMID",
        "ALL_WEATHER",
        "DEEP_BRAIN",
        "LIVERMORE",
    ):
        if tag in up:
            return tag
    return "CORE_SNIPER"


class MistakeAutopsyLearner:
    KV_KEY = "v26_2_mistake_autopsy_memory"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cached_report: MistakeAutopsyReport | None = None
        self._last_sync_ts: float = 0.0

    def _load_state(self, state_store: SQLiteStateStore | None, now_ict: datetime) -> MistakeAutopsyReport:
        if state_store is None:
            return MistakeAutopsyReport(updated_at_iso=now_ict.isoformat())
        raw = state_store.get_kv(self.KV_KEY)
        if not raw:
            return MistakeAutopsyReport(updated_at_iso=now_ict.isoformat())
        try:
            return MistakeAutopsyReport.model_validate(json.loads(raw))
        except Exception:
            return MistakeAutopsyReport(updated_at_iso=now_ict.isoformat())

    def sync_from_order_history(
        self,
        state_store: SQLiteStateStore | None,
        now_ict: datetime | None = None,
        force: bool = False,
    ) -> MistakeAutopsyReport:
        ref_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
        now_epoch = ref_now.timestamp()
        with self._lock:
            if not force and self._cached_report is not None and (now_epoch - self._last_sync_ts) < 20.0:
                return self._cached_report

        rep = self._load_state(state_store, ref_now)
        if state_store is None:
            with self._lock:
                self._cached_report = rep
                self._last_sync_ts = now_epoch
            return rep

        orders = list(reversed(state_store.list_orders(limit=150)))
        seen_sells = set(rep.processed_sell_ids)
        mults = dict(rep.engine_bayesian_multipliers)
        cooldowns = {
            sym: iso_dt
            for sym, iso_dt in rep.active_cooldown_symbols.items()
            if iso_dt > ref_now.isoformat()
        }
        lessons = list(rep.recent_lessons)

        open_lots_by_sym: dict[str, list[dict[str, float | int | str]]] = {}
        changed = bool(len(cooldowns) != len(rep.active_cooldown_symbols))

        for o in orders:
            if o.status != OrderStatus.FILLED:
                continue
            sym = o.symbol.upper().strip()
            px = float(o.fill_price_vnd or o.requested_price_vnd or 0.0)
            qty_ord = int(getattr(o, "quantity", 0) or 0)
            if px <= 0.0 or qty_ord <= 0:
                continue
            if o.side == OrderSide.BUY:
                open_lots_by_sym.setdefault(sym, []).append(
                    {"qty": qty_ord, "price": px, "engine": _extract_engine_tag(o.reason or "")}
                )
            elif o.side == OrderSide.SELL:
                lot_queue = open_lots_by_sym.get(sym) or []
                rem_sell = qty_ord
                matched_qty = 0
                matched_cost = 0.0
                eng_qty_weights: dict[str, int] = {}
                while rem_sell > 0 and lot_queue:
                    head = lot_queue[0]
                    avail = int(head["qty"])
                    take = min(rem_sell, avail)
                    matched_qty += take
                    matched_cost += take * float(head["price"])
                    e_k = str(head["engine"])
                    eng_qty_weights[e_k] = eng_qty_weights.get(e_k, 0) + take
                    head["qty"] = avail - take
                    rem_sell -= take
                    if int(head["qty"]) <= 0:
                        lot_queue.pop(0)
                if o.order_id in seen_sells:
                    continue
                seen_sells.add(o.order_id)
                changed = True
                if matched_qty <= 0:
                    continue
                buy_px = matched_cost / float(matched_qty)
                eng_tag = max(eng_qty_weights.items(), key=lambda kv: kv[1])[0]
                net_ret = (((px * 0.9984) / max(1.0, buy_px * 1.0003)) - 1.0) * 100.0
                rep.total_closed_deals += 1
                cur_m = float(mults.get(eng_tag, 1.0))
                closed_dt = to_ict(o.updated_at or o.created_at)
                if net_ret < 0.0:
                    rep.loss_deals += 1
                    if net_ret <= -0.35:
                        mults[eng_tag] = round(max(0.65, cur_m * (0.80 if net_ret <= -3.0 else 0.88)), 4)
                        cd_dt = closed_dt + timedelta(days=10)
                        if cd_dt > ref_now:
                            cooldowns[sym] = cd_dt.isoformat()
                        if net_ret <= -2.8:
                            m_code: MistakeCodeV26 = "M1_HEAVY_STOP_LOSS_TRAP"
                            l_vi = f"Cắt lỗ {sym} ({net_ret:+.2f}%) -> Cách ly 7 phiên chống mua gỡ & hạ trọng số nhánh {eng_tag}."
                        elif net_ret <= -0.9:
                            m_code = "M2_BULL_TRAP_REVERSAL"
                            l_vi = f"Dính bẫy đảo chiều {sym} ({net_ret:+.2f}%) -> Khóa mua đuổi {sym} 7 phiên & siết chuẩn {eng_tag}."
                        else:
                            m_code = "M3_DEAD_MONEY_FEE_DECAY"
                            l_vi = f"Bào mòn phí tiền chết {sym} ({net_ret:+.2f}%) -> Cách ly mã yếu & giảm ưu tiên {eng_tag}."
                        lessons.insert(
                            0,
                            MistakeLessonItem(
                                sell_order_id=o.order_id,
                                symbol=sym,
                                source_engine=eng_tag,
                                closed_at_iso=closed_dt.isoformat(),
                                net_return_pct=round(net_ret, 2),
                                mistake_code=m_code,
                                cooldown_until_iso=cd_dt.isoformat(),
                                lesson_vi=l_vi,
                            ),
                        )
                    else:
                        mults[eng_tag] = round(cur_m, 4)
                elif net_ret > 0.0:
                    rep.win_deals += 1
                    boost = 1.09 if net_ret >= 6.0 else (1.05 if net_ret >= 1.5 else 1.01)
                    mults[eng_tag] = round(min(1.28, cur_m * boost), 4)
                    cooldowns.pop(sym, None)

        tot = max(1, rep.total_closed_deals)
        rep.realized_win_rate_pct = round((rep.win_deals / float(tot)) * 100.0, 1) if rep.total_closed_deals > 0 else 0.0
        rep.active_cooldown_symbols = cooldowns
        rep.engine_bayesian_multipliers = mults
        rep.processed_sell_ids = list(seen_sells)[-120:]
        rep.recent_lessons = lessons[:15]
        rep.updated_at_iso = ref_now.isoformat()

        if changed:
            state_store.set_kv(self.KV_KEY, json.dumps(rep.model_dump(mode="json"), ensure_ascii=False))

        with self._lock:
            self._cached_report = rep
            self._last_sync_ts = now_epoch
        return rep

    def record_manual_or_simulated_loss(
        self,
        state_store: SQLiteStateStore | None,
        symbol: str,
        source_engine: str,
        net_return_pct: float,
        now_ict: datetime | None = None,
    ) -> MistakeAutopsyReport:
        ref_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
        rep = self.sync_from_order_history(state_store, ref_now, force=True)
        sym = symbol.upper().strip()
        eng_tag = _extract_engine_tag(source_engine)
        rep.total_closed_deals += 1
        if net_return_pct < 0.0:
            rep.loss_deals += 1
            if net_return_pct <= -0.35:
                cd_iso = (ref_now + timedelta(days=10)).isoformat()
                rep.active_cooldown_symbols[sym] = cd_iso
                cur_m = float(rep.engine_bayesian_multipliers.get(eng_tag, 1.0))
                rep.engine_bayesian_multipliers[eng_tag] = round(max(0.65, cur_m * 0.84), 4)
                rep.recent_lessons.insert(
                    0,
                    MistakeLessonItem(
                        sell_order_id=f"SIM-{int(ref_now.timestamp())}",
                        symbol=sym,
                        source_engine=eng_tag,
                        closed_at_iso=ref_now.isoformat(),
                        net_return_pct=round(net_return_pct, 2),
                        mistake_code="M1_HEAVY_STOP_LOSS_TRAP" if net_return_pct <= -2.8 else "M2_BULL_TRAP_REVERSAL",
                        cooldown_until_iso=cd_iso,
                        lesson_vi=f"Ghi nhớ bài học thua {sym} ({net_return_pct:+.2f}%) -> Cách ly 7 phiên & phạt trọng số {eng_tag}.",
                    ),
                )
                rep.recent_lessons = rep.recent_lessons[:15]
        elif net_return_pct > 0.0:
            rep.win_deals += 1
            cur_m = float(rep.engine_bayesian_multipliers.get(eng_tag, 1.0))
            rep.engine_bayesian_multipliers[eng_tag] = round(min(1.28, cur_m * 1.06), 4)
        rep.realized_win_rate_pct = round((rep.win_deals / float(max(1, rep.total_closed_deals))) * 100.0, 1)
        rep.updated_at_iso = ref_now.isoformat()
        if state_store is not None:
            state_store.set_kv(self.KV_KEY, json.dumps(rep.model_dump(mode="json"), ensure_ascii=False))
        with self._lock:
            self._cached_report = rep
            self._last_sync_ts = ref_now.timestamp()
        return rep

    def evaluate_candidate_guard(
        self,
        symbol: str,
        source_engine: str,
        state_store: SQLiteStateStore | None,
        now_ict: datetime | None = None,
    ) -> tuple[bool, float, str]:
        ref_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
        rep = self.sync_from_order_history(state_store, ref_now, force=False)
        sym = symbol.upper().strip()
        cd_until = rep.active_cooldown_symbols.get(sym)
        if cd_until and cd_until > ref_now.isoformat():
            return True, 0.0, f"Đang cách ly chống gỡ lỗ mã {sym} tới {cd_until[:10]} (Học từ sai lầm)"
        eng_tag = _extract_engine_tag(source_engine)
        mult = float(rep.engine_bayesian_multipliers.get(eng_tag, 1.0))
        return False, mult, ""


GLOBAL_MISTAKE_AUTOPSY = MistakeAutopsyLearner()
