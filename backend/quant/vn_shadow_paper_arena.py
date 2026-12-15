import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
import json
import os
from pathlib import Path
import time
from typing import Any

import numpy as np
import pandas as pd

from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange, MarketSession, SettlementStage
from backend.core.vn_rules import (
    ICT_TZ,
    add_vn_business_days,
    classify_lot_settlement,
    count_vn_business_days,
    detect_hose_session,
    get_tick_size,
    is_covered_warrant_symbol,
    round_price_to_tick,
    to_ict,
)
from backend.data.vnstock_service import resolve_symbol_exchange

VN_SHADOW_KV_KEY = "v28_vn_shadow_paper_arena"
STANDARD_G1_LOT_SHARES = 100
BUY_FEE_RATE = 0.0008
SELL_FEE_AND_TAX_RATE = 0.0018
HARD_STOP_PCT = 0.0420
STAGE1_TRIGGER_PCT = 0.0320
STAGE1_LOCK_FLOOR_PCT = 0.0120
STAGE2_TRIGGER_PCT = 0.0550
STAGE2_PEAK_LOCK_RATIO = 0.74
FAST_T25_TARGET_PCT = 0.0280
MAX_HOLD_BDAYS_RUNNER = 8
MAX_HOLD_BDAYS_FAST = 3
GHOST_WATCH_BDAYS = 2


def _compute_rsi_wilder_np(closes: np.ndarray, period: int = 14) -> float:
    if len(closes) < period + 2:
        return 50.0
    deltas = np.diff(closes.astype(float))
    gains = np.where(deltas > 0.0, deltas, 0.0)
    losses = np.where(deltas < 0.0, -deltas, 0.0)
    alpha = 1.0 / float(max(2, period))
    avg_g = float(pd.Series(gains).ewm(alpha=alpha, adjust=False).mean().iloc[-1])
    avg_l = float(pd.Series(losses).ewm(alpha=alpha, adjust=False).mean().iloc[-1])
    if avg_l <= 1e-12:
        return 100.0 if avg_g > 1e-12 else 50.0
    rs = avg_g / avg_l
    return float(100.0 - (100.0 / (1.0 + rs)))


def _scan_single_vn_stock_cases(task: tuple[str, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, bool]) -> list[dict[str, Any]]:
    sym, opens, highs, lows, closes, vols, live_px, regime_defensive = task
    if len(closes) < 35:
        return []
    c_arr = closes.copy()
    h_arr = highs.copy()
    l_arr = lows.copy()
    o_arr = opens.copy()
    v_arr = vols.copy()
    if live_px > 0.0:
        c_arr[-1] = live_px
        h_arr[-1] = max(float(h_arr[-1]), live_px)
        l_arr[-1] = min(float(l_arr[-1]), live_px)

    px = float(c_arr[-1])
    if px < 4_000.0 or px > 180_000.0:
        return []
    adtv20 = float(np.mean(c_arr[-20:] * v_arr[-20:]))
    if adtv20 < 8_000_000_000.0:
        return []

    s_c = pd.Series(c_arr)
    ema10 = float(s_c.ewm(span=10, adjust=False).mean().iloc[-1])
    ema20 = float(s_c.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(s_c.ewm(span=50, adjust=False).mean().iloc[-1])
    rsi14 = _compute_rsi_wilder_np(c_arr, period=14)
    rsi2 = _compute_rsi_wilder_np(c_arr, period=2)

    rng = max(float(h_arr[-1]) - float(l_arr[-1]), 1.0)
    clv = (px - float(l_arr[-1])) / rng
    vol_ma20 = max(1.0, float(np.mean(v_arr[-21:-1])))
    vol_ratio = float(v_arr[-1]) / vol_ma20
    prev_close = float(c_arr[-2]) if len(c_arr) >= 2 else px
    ret_1d = (px - prev_close) / max(prev_close, 1.0)
    high_20_prev = float(np.max(h_arr[-21:-1]))

    out: list[dict[str, Any]] = []

    near_ema20 = (float(l_arr[-1]) <= ema20 * 1.015) and (px >= ema20 * 0.988)
    if px > ema50 and near_ema20 and (rsi2 <= 32.0 or (40.0 <= rsi14 <= 58.0)) and px >= float(o_arr[-1]) and clv >= 0.55 and ret_1d <= 0.035:
        sc = 66.0 + min(20.0, (1.0 - rsi2 / 100.0) * 14.0 + clv * 8.0)
        out.append(
            {
                "symbol": sym,
                "scenario": "CASE_C_WYCKOFF_SPRING_DIP",
                "exit_style": "T25_CHANDELIER_RUNNER",
                "blocked_by": "REGIME_DEFENSIVE_GATE" if regime_defensive else "NONE",
                "score": round(sc, 2),
                "ref_px": px,
                "priority": 2,
            }
        )

    is_pocket_pivot = (
        px > ema10 > ema20 >= ema50 * 0.995
        and px > float(o_arr[-1])
        and clv >= 0.68
        and vol_ratio >= 1.38
        and 0.012 <= ret_1d <= 0.062
        and 52.0 <= rsi14 <= 74.0
    )
    if is_pocket_pivot:
        brk_bonus = 6.0 if px >= high_20_prev * 0.995 else 0.0
        sc_p = 70.0 + min(22.0, vol_ratio * 4.5 + clv * 6.0 + brk_bonus)
        scen_code = "CASE_B_REGIME_COUNTERFACTUAL" if regime_defensive else "CASE_D_POCKET_PIVOT_BREAKOUT"
        blk_code = "REGIME_OR_DSR_WATCH_ONLY" if regime_defensive else "NONE"
        out.append(
            {
                "symbol": sym,
                "scenario": scen_code,
                "exit_style": "T25_CHANDELIER_RUNNER",
                "blocked_by": blk_code,
                "score": round(sc_p, 2),
                "ref_px": px,
                "priority": 1,
            }
        )
        if sc_p >= 78.0:
            out.append(
                {
                    "symbol": sym,
                    "scenario": "CASE_E_FAST_T25_HARVEST",
                    "exit_style": "FAST_T25_MORNING_HARVEST",
                    "blocked_by": blk_code,
                    "score": round(sc_p - 0.5, 2),
                    "ref_px": px,
                    "priority": 2,
                }
            )

    is_compact_1p5m_leader = (
        10_000.0 <= px <= 16_500.0
        and adtv20 >= 15_000_000_000.0
        and (
            is_pocket_pivot
            or (
                px > ema20 >= ema50 * 0.992
                and px > float(o_arr[-1])
                and clv >= 0.60
                and vol_ratio >= 1.15
                and 0.005 <= ret_1d <= 0.058
                and 46.0 <= rsi14 <= 72.0
            )
        )
    )
    if is_compact_1p5m_leader:
        sc_f = 76.0 + min(18.0, vol_ratio * 4.2 + clv * 6.0 + (4.0 if is_pocket_pivot else 0.0))
        blk_f = "REGIME_OR_DSR_WATCH_ONLY" if regime_defensive else "NONE"
        out.append(
            {
                "symbol": sym,
                "scenario": "CASE_F_COMPACT_1P5M_G1_TRAILING",
                "exit_style": "TRAILING_PEAK_SURGE_V281",
                "blocked_by": blk_f,
                "score": round(sc_f, 2),
                "ref_px": px,
                "priority": 0,
            }
        )
    return out


def _bump_vn_bucket(store: dict[str, dict[str, Any]], key: str, pnl_vnd: float, pnl_pct: float, max_keys: int = 32) -> None:
    k = str(key or "UNKNOWN")[:52]
    if k not in store and len(store) >= max_keys:
        weakest = min(store.keys(), key=lambda x: int(store[x].get("trades", 0)))
        if int(store[weakest].get("trades", 0)) <= 2:
            store.pop(weakest, None)
        else:
            return
    b = store.setdefault(
        k,
        {"trades": 0, "wins": 0, "losses": 0, "net_pnl_vnd": 0.0, "gross_win_vnd": 0.0, "gross_loss_vnd": 0.0, "sum_pnl_pct": 0.0},
    )
    b["trades"] = int(b["trades"]) + 1
    if pnl_vnd > 0.0:
        b["wins"] = int(b["wins"]) + 1
        b["gross_win_vnd"] = round(float(b["gross_win_vnd"]) + pnl_vnd, 1)
    else:
        b["losses"] = int(b["losses"]) + 1
        b["gross_loss_vnd"] = round(float(b["gross_loss_vnd"]) + abs(pnl_vnd), 1)
    b["net_pnl_vnd"] = round(float(b["net_pnl_vnd"]) + pnl_vnd, 1)
    b["sum_pnl_pct"] = round(float(b["sum_pnl_pct"]) + pnl_pct, 3)


class VNShadowPaperArena:
    def __init__(
        self,
        state_store: SQLiteStateStore | None,
        export_dir: Path | None = None,
        max_workers: int = 4,
    ) -> None:
        self.state_store = state_store
        base_root = Path(__file__).resolve().parents[2]
        self.export_dir = export_dir or (base_root / "storage" / "shadow_paper")
        self.max_workers = max(2, min(6, int(max_workers)))
        self._bg_lock = asyncio.Lock()
        self.max_open = 45
        self.max_closed_ring = 160
        self.max_ghosts = 48
        self.max_daily_days = 45
        self.next_seq: int = 1
        self.total_opened: int = 0
        self.total_closed: int = 0
        self.cumulative_pnl_vnd: float = 0.0
        self.last_eod_catchup_date: str = ""
        self.open_positions: dict[str, dict[str, Any]] = {}
        self.closed_ring: list[dict[str, Any]] = []
        self.cooldown_date_by_key: dict[str, str] = {}
        self.post_exit_ghosts: dict[str, dict[str, Any]] = {}
        self.staged_next_open_radar: list[dict[str, Any]] = []
        self.daily_rollups: dict[str, dict[str, Any]] = {}
        self.scenario_stats: dict[str, dict[str, Any]] = {}
        self.filter_counterfactual_stats: dict[str, dict[str, Any]] = {}
        self.session_timing_stats: dict[str, dict[str, Any]] = {}
        self.stock_stats: dict[str, dict[str, Any]] = {}
        self.exit_quality_counts: dict[str, int] = {}
        self._last_full_scan_s: float = 0.0
        self._last_flush_s: float = 0.0
        self._dirty: bool = False
        self._load_from_store()

    def _load_from_store(self) -> None:
        if self.state_store is None:
            return
        raw_str = self.state_store.get_kv(VN_SHADOW_KV_KEY)
        if not raw_str:
            return
        try:
            raw = json.loads(raw_str)
        except Exception:
            return
        if not isinstance(raw, dict):
            return
        self.next_seq = int(raw.get("next_seq", 1) or 1)
        self.total_opened = int(raw.get("total_opened", 0) or 0)
        self.total_closed = int(raw.get("total_closed", 0) or 0)
        self.cumulative_pnl_vnd = float(raw.get("cumulative_pnl_vnd", 0.0) or 0.0)
        self.last_eod_catchup_date = str(raw.get("last_eod_catchup_date", "") or "")
        self.open_positions = dict(raw.get("open_positions") or {})
        self.closed_ring = list(raw.get("closed_ring") or [])[-self.max_closed_ring :]
        self.cooldown_date_by_key = dict(raw.get("cooldown_date_by_key") or {})
        self.post_exit_ghosts = dict(raw.get("post_exit_ghosts") or {})
        self.staged_next_open_radar = list(raw.get("staged_next_open_radar") or [])[:20]
        self.daily_rollups = dict(raw.get("daily_rollups") or {})
        self.scenario_stats = dict(raw.get("scenario_stats") or {})
        self.filter_counterfactual_stats = dict(raw.get("filter_counterfactual_stats") or {})
        self.session_timing_stats = dict(raw.get("session_timing_stats") or {})
        self.stock_stats = dict(raw.get("stock_stats") or {})
        self.exit_quality_counts = {str(k): int(v) for k, v in (raw.get("exit_quality_counts") or {}).items()}
        self._prune_bounds(datetime.now(tz=ICT_TZ).date().isoformat())

    def _prune_bounds(self, today_iso: str) -> None:
        if len(self.closed_ring) > self.max_closed_ring:
            self.closed_ring = self.closed_ring[-self.max_closed_ring :]
        if len(self.daily_rollups) > self.max_daily_days:
            keep = sorted(self.daily_rollups.keys())[-self.max_daily_days :]
            self.daily_rollups = {k: self.daily_rollups[k] for k in keep}
        self.cooldown_date_by_key = {k: d for k, d in self.cooldown_date_by_key.items() if d >= today_iso}
        if len(self.post_exit_ghosts) > self.max_ghosts:
            keep_g = sorted(self.post_exit_ghosts.items(), key=lambda kv: str(kv[1].get("exit_iso", "")))[-self.max_ghosts :]
            self.post_exit_ghosts = dict(keep_g)

    def submit_cycle_nonblocking(
        self,
        *,
        now_ict: datetime,
        sess: MarketSession,
        bars_by_sym: dict[str, pd.DataFrame],
        rt_snaps: dict[str, dict[str, Any]] | None,
        execution_queue: list[Any] | None,
        best_pick: Any | None,
        market_badge_vi: str,
        topup_bundle: dict[str, Any] | None,
        live_holdings: list[Any] | None,
        executed_orders: list[Any] | None,
        trading_token_active: bool,
        cash_vnd: float,
    ) -> None:
        if self._bg_lock.locked():
            return
        q_light = []
        for item in (execution_queue or [])[:12]:
            q_light.append(
                {
                    "symbol": str(getattr(item, "symbol", "")).upper(),
                    "price_vnd": float(getattr(item, "recommended_price_vnd", 0.0) or getattr(item, "entry_price_vnd", 0.0) or 0.0),
                    "source_engine": str(getattr(item, "source_engine", "V23_KELLY")),
                    "g_star_pct": float(getattr(item, "kelly_log_growth_g_star_pct", 0.0) or 0.0),
                }
            )
        alt_light = []
        if best_pick is not None:
            bp_sym = str(getattr(best_pick, "symbol", "")).upper()
            if bp_sym:
                alt_light.append(
                    {
                        "symbol": bp_sym,
                        "price_vnd": float(getattr(best_pick, "recommended_entry_vnd", 0.0) or 0.0),
                        "should_buy": bool(getattr(best_pick, "should_place_order", False)),
                        "score": float(getattr(best_pick, "master_score", 0.0) or 0.0),
                    }
                )
            for alt in (getattr(best_pick, "top_alternatives", None) or [])[:10]:
                alt_light.append(
                    {
                        "symbol": str(getattr(alt, "symbol", "")).upper(),
                        "price_vnd": float(getattr(alt, "trigger_buy_price_vnd", 0.0) or 0.0),
                        "should_buy": False,
                        "score": float(getattr(alt, "conviction_score", 0.0) or 0.0),
                    }
                )
        live_held = {str(getattr(h, "symbol", "")).upper() for h in (live_holdings or []) if int(getattr(h, "total_qty", 0) or 0) > 0}
        live_exec = {str(getattr(o, "symbol", "")).upper(): str(getattr(o, "side", "")) for o in (executed_orders or [])}
        rt_copy = dict(rt_snaps or {})

        async def _bg_worker() -> None:
            async with self._bg_lock:
                try:
                    await asyncio.to_thread(
                        self.step_cycle_sync,
                        now_ict=now_ict,
                        sess=sess,
                        bars_by_sym=bars_by_sym,
                        rt_snaps=rt_copy,
                        queue_items=q_light,
                        alt_items=alt_light,
                        market_badge_vi=market_badge_vi,
                        topup_bundle=topup_bundle,
                        live_held_syms=live_held,
                        live_exec_map=live_exec,
                        trading_token_active=trading_token_active,
                        cash_vnd=cash_vnd,
                    )
                except Exception:
                    return

        asyncio.create_task(_bg_worker())

    def _resolve_quote_vnd(
        self,
        sym: str,
        exch: Exchange,
        bars_by_sym: dict[str, pd.DataFrame],
        rt_snaps: dict[str, dict[str, Any]],
    ) -> tuple[float, float, float, float, float, str]:
        snap = rt_snaps.get(sym) or {}
        df = bars_by_sym.get(sym)
        bar_close = float(df["close"].iloc[-1]) if (df is not None and len(df) > 0 and "close" in df.columns) else 0.0
        bar_high = float(df["high"].iloc[-1]) if (df is not None and len(df) > 0 and "high" in df.columns) else bar_close
        bar_low = float(df["low"].iloc[-1]) if (df is not None and len(df) > 0 and "low" in df.columns) else bar_close
        bar_date = ""
        if df is not None and len(df) > 0:
            col_d = "ts" if "ts" in df.columns else ("date" if "date" in df.columns else "")
            if col_d:
                bar_date = str(df[col_d].iloc[-1])[:10]

        last_px = float(snap.get("price_vnd") or snap.get("last_vnd") or snap.get("match_price_vnd") or bar_close or 0.0)
        if last_px <= 0.0:
            return 0.0, 0.0, 0.0, 0.0, 0.0, bar_date
        tick = float(get_tick_size(last_px, exch, is_cw=False))
        bid1 = float(snap.get("best_bid_1_vnd") or snap.get("bid_1_vnd") or 0.0)
        ask1 = float(snap.get("best_ask_1_vnd") or snap.get("ask_1_vnd") or 0.0)
        if bid1 <= 0.0 or ask1 <= 0.0 or ask1 < bid1:
            bid1 = round_price_to_tick(max(tick, last_px - tick), exch, direction="down")
            ask1 = round_price_to_tick(last_px + tick, exch, direction="up")
        hi_px = max(float(snap.get("high_vnd") or 0.0), bar_high, last_px)
        lo_px = min([x for x in (float(snap.get("low_vnd") or 0.0), bar_low, last_px) if x > 0.0] or [last_px])
        return bid1, ask1, last_px, hi_px, lo_px, bar_date

    def _collect_multithread_candidates(
        self,
        bars_by_sym: dict[str, pd.DataFrame],
        rt_snaps: dict[str, dict[str, Any]],
        queue_items: list[dict[str, Any]],
        alt_items: list[dict[str, Any]],
        regime_defensive: bool,
        dsr_watch_only: bool,
    ) -> list[dict[str, Any]]:
        candidates: list[dict[str, Any]] = []
        seen_pairs: set[tuple[str, str]] = set()

        for qi in queue_items:
            sym = str(qi.get("symbol", "")).upper()
            if not sym or sym == "VNINDEX" or is_covered_warrant_symbol(sym):
                continue
            pair = (sym, "CASE_A_V23_LIVE_TWIN")
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                candidates.append(
                    {
                        "symbol": sym,
                        "scenario": "CASE_A_V23_LIVE_TWIN",
                        "exit_style": "T25_CHANDELIER_RUNNER",
                        "blocked_by": "HOLDOUT_DSR_WATCH_ONLY" if dsr_watch_only else "NONE",
                        "score": round(80.0 + float(qi.get("g_star_pct", 0.0)) * 5.0, 2),
                        "priority": 0,
                    }
                )
            pair_fast = (sym, "CASE_E_FAST_T25_HARVEST")
            if pair_fast not in seen_pairs:
                seen_pairs.add(pair_fast)
                candidates.append(
                    {
                        "symbol": sym,
                        "scenario": "CASE_E_FAST_T25_HARVEST",
                        "exit_style": "FAST_T25_MORNING_HARVEST",
                        "blocked_by": "HOLDOUT_DSR_WATCH_ONLY" if dsr_watch_only else "NONE",
                        "score": round(79.0 + float(qi.get("g_star_pct", 0.0)) * 5.0, 2),
                        "priority": 1,
                    }
                )
            qi_px = float(qi.get("price_vnd", 0.0) or 0.0)
            if 10_000.0 <= qi_px <= 16_500.0:
                pair_comp = (sym, "CASE_F_COMPACT_1P5M_G1_TRAILING")
                if pair_comp not in seen_pairs:
                    seen_pairs.add(pair_comp)
                    candidates.append(
                        {
                            "symbol": sym,
                            "scenario": "CASE_F_COMPACT_1P5M_G1_TRAILING",
                            "exit_style": "TRAILING_PEAK_SURGE_V281",
                            "blocked_by": "HOLDOUT_DSR_WATCH_ONLY" if dsr_watch_only else "NONE",
                            "score": round(81.0 + float(qi.get("g_star_pct", 0.0)) * 5.0, 2),
                            "priority": 0,
                        }
                    )

        for ai in alt_items:
            sym = str(ai.get("symbol", "")).upper()
            if not sym or sym == "VNINDEX" or is_covered_warrant_symbol(sym):
                continue
            sc_val = float(ai.get("score", 0.0))
            if sc_val < 50.0:
                continue
            scen = "CASE_A_V23_LIVE_TWIN" if ai.get("should_buy") else "CASE_B_REGIME_COUNTERFACTUAL"
            blk = "NONE" if ai.get("should_buy") else ("REGIME_OR_DSR_WATCH_ONLY" if (regime_defensive or dsr_watch_only) else "SCORE_SUB_THRESHOLD")
            pair = (sym, scen)
            if pair not in seen_pairs:
                seen_pairs.add(pair)
                candidates.append(
                    {
                        "symbol": sym,
                        "scenario": scen,
                        "exit_style": "T25_CHANDELIER_RUNNER",
                        "blocked_by": blk,
                        "score": round(sc_val, 2),
                        "priority": 1,
                    }
                )

        tasks: list[tuple[str, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, float, bool]] = []
        eff_def = bool(regime_defensive or dsr_watch_only)
        for sym, df in bars_by_sym.items():
            s_up = str(sym).upper()
            if not s_up or s_up == "VNINDEX" or is_covered_warrant_symbol(s_up) or df is None or len(df) < 35:
                continue
            if not all(col in df.columns for col in ("open", "high", "low", "close", "volume")):
                continue
            tail = df.iloc[-55:]
            lp = float((rt_snaps.get(s_up) or {}).get("last_vnd") or 0.0)
            tasks.append(
                (
                    s_up,
                    tail["open"].to_numpy(dtype=float, copy=True),
                    tail["high"].to_numpy(dtype=float, copy=True),
                    tail["low"].to_numpy(dtype=float, copy=True),
                    tail["close"].to_numpy(dtype=float, copy=True),
                    tail["volume"].to_numpy(dtype=float, copy=True),
                    lp,
                    eff_def,
                )
            )

        if tasks:
            with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="vn_shadow_paper") as pool:
                for res_list in pool.map(_scan_single_vn_stock_cases, tasks, chunksize=max(1, len(tasks) // 8)):
                    for item in res_list:
                        pair = (str(item["symbol"]), str(item["scenario"]))
                        if pair not in seen_pairs:
                            seen_pairs.add(pair)
                            candidates.append(item)

        candidates.sort(key=lambda x: (int(x.get("priority", 9)), -float(x.get("score", 0.0)), str(x.get("symbol", ""))))
        return candidates[:60]

    def _update_ghosts(
        self,
        today_d: date,
        bars_by_sym: dict[str, pd.DataFrame],
        rt_snaps: dict[str, dict[str, Any]],
    ) -> None:
        if not self.post_exit_ghosts:
            return
        ring_by_id = {str(r.get("id", "")): r for r in self.closed_ring}
        done_ids: list[str] = []
        for gid, g in self.post_exit_ghosts.items():
            sym = str(g["symbol"])
            exch = resolve_symbol_exchange(sym)
            bid1, _, last_px, hi_px, lo_px, _ = self._resolve_quote_vnd(sym, exch, bars_by_sym, rt_snaps)
            exit_d = date.fromisoformat(str(g["exit_date"]))
            elapsed_bd = count_vn_business_days(exit_d, today_d)
            if last_px > 0.0:
                ep = float(g["exit_px"])
                fav = (max(bid1, hi_px) - ep) / max(ep, 1.0)
                adv = (min(bid1, lo_px) - ep) / max(ep, 1.0)
                g["best_after_pct"] = max(float(g.get("best_after_pct", 0.0)), fav)
                g["worst_after_pct"] = min(float(g.get("worst_after_pct", 0.0)), adv)
                rec = ring_by_id.get(gid)
                if rec is not None:
                    rec["after_2d_fav_pct"] = round(float(g["best_after_pct"]) * 100.0, 2)
                    rec["after_2d_adv_pct"] = round(float(g["worst_after_pct"]) * 100.0, 2)
            if elapsed_bd >= GHOST_WATCH_BDAYS:
                verdict = self._classify_vn_post_exit(
                    pnl_vnd=float(g["pnl_vnd"]),
                    exit_code=str(g["exit_code"]),
                    best_after_pct=float(g.get("best_after_pct", 0.0)),
                    worst_after_pct=float(g.get("worst_after_pct", 0.0)),
                )
                self.exit_quality_counts[verdict] = int(self.exit_quality_counts.get(verdict, 0)) + 1
                rec = ring_by_id.get(gid)
                if rec is not None:
                    rec["post_exit_verdict"] = verdict
                done_ids.append(gid)
                self._dirty = True
        for gid in done_ids:
            self.post_exit_ghosts.pop(gid, None)

    @staticmethod
    def _classify_vn_post_exit(
        pnl_vnd: float,
        exit_code: str,
        best_after_pct: float,
        worst_after_pct: float,
    ) -> str:
        if "STOP" in exit_code and pnl_vnd < 0.0:
            if best_after_pct >= 0.038:
                return "WHIPSAW_SHAKEOUT_REBOUND"
            return "CLEAN_STOP_SAVED_CAPITAL"
        if pnl_vnd > 0.0:
            if best_after_pct >= 0.040:
                return "EARLY_EXIT_MISSED_BIG_WAVE"
            return "OPTIMAL_T25_HARVEST"
        if worst_after_pct <= -0.025:
            return "SAVED_FURTHER_T_DUMP"
        return "NEUTRAL_CAPITAL_RECYCLE"

    def _close_paper_position(
        self,
        pos_key: str,
        pos: dict[str, Any],
        sell_px: float,
        exit_code: str,
        now_ict: datetime,
        fill_mode: str,
    ) -> None:
        self.open_positions.pop(pos_key, None)
        qty = int(pos.get("qty", STANDARD_G1_LOT_SHARES))
        ep = float(pos["entry_px"])
        gross_buy = ep * qty
        gross_sell = sell_px * qty
        buy_fee = gross_buy * BUY_FEE_RATE
        sell_fee_tax = gross_sell * SELL_FEE_AND_TAX_RATE
        net_pnl_vnd = round(gross_sell - gross_buy - buy_fee - sell_fee_tax, 0)
        net_roi_pct = round((net_pnl_vnd / max(gross_buy + buy_fee, 1.0)) * 100.0, 2)
        trade_d = date.fromisoformat(str(pos["trade_date"]))
        held_bdays = count_vn_business_days(trade_d, now_ict.date())
        tid = str(pos["id"])
        today_iso = now_ict.date().isoformat()

        closed_rec = {
            "id": tid,
            "symbol": pos["symbol"],
            "exchange": pos.get("exchange", "HOSE"),
            "qty": qty,
            "scenario": pos["scenario"],
            "exit_style": pos["exit_style"],
            "blocked_by": pos.get("blocked_by", "NONE"),
            "live_status": pos.get("live_status", "SHADOW_MULTI_CASE"),
            "session_timing": pos.get("session_timing", ""),
            "fill_mode": fill_mode,
            "trade_date": pos["trade_date"],
            "exit_date": today_iso,
            "held_bdays": held_bdays,
            "entry_px": round(ep, 1),
            "exit_px": round(sell_px, 1),
            "pnl_vnd": net_pnl_vnd,
            "net_roi_pct": net_roi_pct,
            "mfe_pct": round(float(pos.get("mfe_pct", 0.0)) * 100.0, 2),
            "mae_pct": round(float(pos.get("mae_pct", 0.0)) * 100.0, 2),
            "locked_t_mae_pct": round(float(pos.get("locked_t_mae_pct", 0.0)) * 100.0, 2),
            "exit_code": exit_code,
            "after_2d_fav_pct": 0.0,
            "after_2d_adv_pct": 0.0,
            "post_exit_verdict": "WATCHING_2_SESSIONS",
        }
        self.closed_ring.append(closed_rec)
        if len(self.closed_ring) > self.max_closed_ring:
            self.closed_ring = self.closed_ring[-self.max_closed_ring :]

        self.total_closed += 1
        self.cumulative_pnl_vnd = round(self.cumulative_pnl_vnd + net_pnl_vnd, 0)
        next_bday = add_vn_business_days(now_ict.date(), 1).isoformat()
        self.cooldown_date_by_key[pos_key] = next_bday

        day_b = self.daily_rollups.setdefault(
            today_iso,
            {"date": today_iso, "trades": 0, "wins": 0, "losses": 0, "net_pnl_vnd": 0.0, "gross_win_vnd": 0.0, "gross_loss_vnd": 0.0},
        )
        day_b["trades"] = int(day_b["trades"]) + 1
        if net_pnl_vnd > 0.0:
            day_b["wins"] = int(day_b["wins"]) + 1
            day_b["gross_win_vnd"] = round(float(day_b["gross_win_vnd"]) + net_pnl_vnd, 0)
        else:
            day_b["losses"] = int(day_b["losses"]) + 1
            day_b["gross_loss_vnd"] = round(float(day_b["gross_loss_vnd"]) + abs(net_pnl_vnd), 0)
        day_b["net_pnl_vnd"] = round(float(day_b["net_pnl_vnd"]) + net_pnl_vnd, 0)

        _bump_vn_bucket(self.scenario_stats, closed_rec["scenario"], net_pnl_vnd, net_roi_pct, max_keys=16)
        _bump_vn_bucket(self.session_timing_stats, closed_rec["session_timing"], net_pnl_vnd, net_roi_pct, max_keys=12)
        _bump_vn_bucket(self.stock_stats, closed_rec["symbol"], net_pnl_vnd, net_roi_pct, max_keys=40)
        blk = str(closed_rec["blocked_by"])
        if blk and blk != "NONE":
            _bump_vn_bucket(self.filter_counterfactual_stats, blk, net_pnl_vnd, net_roi_pct, max_keys=24)
        lst = str(closed_rec["live_status"])
        if lst.startswith("LIVE_SKIPPED:"):
            _bump_vn_bucket(self.filter_counterfactual_stats, lst, net_pnl_vnd, net_roi_pct, max_keys=24)

        self.post_exit_ghosts[tid] = {
            "symbol": closed_rec["symbol"],
            "exit_px": sell_px,
            "exit_date": today_iso,
            "exit_iso": now_ict.isoformat(),
            "pnl_vnd": net_pnl_vnd,
            "exit_code": exit_code,
            "best_after_pct": 0.0,
            "worst_after_pct": 0.0,
        }
        self._prune_bounds(today_iso)
        self._dirty = True

    def step_cycle_sync(
        self,
        *,
        now_ict: datetime,
        sess: MarketSession,
        bars_by_sym: dict[str, pd.DataFrame],
        rt_snaps: dict[str, dict[str, Any]],
        queue_items: list[dict[str, Any]],
        alt_items: list[dict[str, Any]],
        market_badge_vi: str,
        topup_bundle: dict[str, Any] | None,
        live_held_syms: set[str],
        live_exec_map: dict[str, str],
        trading_token_active: bool,
        cash_vnd: float,
        force_full_scan: bool = False,
    ) -> dict[str, Any]:
        ict_now = to_ict(now_ict)
        today_d = ict_now.date()
        today_iso = today_d.isoformat()
        in_continuous = sess in (MarketSession.MORNING_CONTINUOUS, MarketSession.AFTERNOON_CONTINUOUS)
        is_post_close_weekday = (sess == MarketSession.POST_CLOSE and ict_now.weekday() < 5)

        badge_u = str(market_badge_vi or "").upper()
        regime_defensive = ("PHÂN PHỐI" in badge_u) or ("PHÒNG THỦ" in badge_u) or ("DEFENSIVE" in badge_u)
        cal_1000 = ((topup_bundle or {}).get("calibration_1000") or {}) if isinstance(topup_bundle, dict) else {}
        dsr_watch_only = not bool(cal_1000.get("holdout_gate_passed", True))

        self._update_ghosts(today_d, bars_by_sym, rt_snaps)

        can_reconcile_eod = is_post_close_weekday and (self.last_eod_catchup_date != today_iso)
        closed_this_tick = 0

        for pos_key in list(self.open_positions.keys()):
            pos = self.open_positions[pos_key]
            sym = str(pos["symbol"])
            if sym in live_held_syms and pos.get("live_status") != "LIVE_MATCHED":
                pos["live_status"] = "LIVE_MATCHED"
            exch = resolve_symbol_exchange(sym)
            bid1, _, last_px, hi_px, lo_px, bar_d = self._resolve_quote_vnd(sym, exch, bars_by_sym, rt_snaps)
            if last_px <= 0.0:
                continue
            ep = float(pos["entry_px"])
            trade_d = date.fromisoformat(str(pos["trade_date"]))
            eod_eval_ts = ict_now.replace(hour=14, minute=25) if (can_reconcile_eod and bar_d == today_iso) else ict_now
            stage = classify_lot_settlement(trade_d, eod_eval_ts)
            pos["settlement_stage"] = stage.value
            pos["mark_px"] = round(bid1, 1)

            cur_move = (bid1 - ep) / max(ep, 1.0)
            peak_move = max(float(pos.get("mfe_pct", 0.0)), (hi_px - ep) / max(ep, 1.0) if (in_continuous or bar_d == today_iso) else cur_move, cur_move)
            worst_move = min(float(pos.get("mae_pct", 0.0)), (lo_px - ep) / max(ep, 1.0) if (in_continuous or bar_d == today_iso) else cur_move, cur_move)
            pos["move_pct"] = round(cur_move, 5)
            pos["mfe_pct"] = round(peak_move, 5)
            pos["mae_pct"] = round(worst_move, 5)
            if stage != SettlementStage.SELLABLE:
                pos["locked_t_mae_pct"] = round(min(float(pos.get("locked_t_mae_pct", 0.0)), worst_move), 5)
                continue

            if peak_move >= STAGE2_TRIGGER_PCT:
                pos["ratchet_floor_pct"] = round(max(float(pos.get("ratchet_floor_pct", -HARD_STOP_PCT)), STAGE2_PEAK_LOCK_RATIO * peak_move), 5)
            elif peak_move >= STAGE1_TRIGGER_PCT:
                pos["ratchet_floor_pct"] = round(max(float(pos.get("ratchet_floor_pct", -HARD_STOP_PCT)), STAGE1_LOCK_FLOOR_PCT), 5)

            allow_exec_sell = in_continuous or (can_reconcile_eod and bar_d == today_iso)
            if not allow_exec_sell:
                continue

            f_mode = "REALTIME_INTRADAY" if in_continuous else "EOD_BAR_RECONCILED"
            held_bd = count_vn_business_days(trade_d, today_d)
            floor_pct = float(pos.get("ratchet_floor_pct", -HARD_STOP_PCT))
            exit_style = str(pos.get("exit_style", "T25_CHANDELIER_RUNNER"))

            if cur_move <= -HARD_STOP_PCT:
                self._close_paper_position(pos_key, pos, bid1, "T25_HARD_STOP_4P2PCT", ict_now, f_mode)
                closed_this_tick += 1
                continue

            if exit_style == "TRAILING_PEAK_SURGE_V281":
                if peak_move >= 0.052:
                    trail_gap = 0.0100 if peak_move >= 0.085 else 0.0115
                    tight_floor = max(0.038, peak_move - trail_gap)
                    pos["ratchet_floor_pct"] = round(max(floor_pct, tight_floor), 5)
                    floor_pct = float(pos["ratchet_floor_pct"])
                    if cur_move <= floor_pct:
                        self._close_paper_position(pos_key, pos, bid1, "TRAILING_PEAK_SURGE_HARVEST_V281", ict_now, f_mode)
                        closed_this_tick += 1
                        continue
                if held_bd >= 3 and -0.018 <= cur_move <= 0.018:
                    self._close_paper_position(pos_key, pos, bid1, "FAST_T3_COMPACT_RECYCLE_V281", ict_now, f_mode)
                    closed_this_tick += 1
                    continue

            if exit_style == "FAST_T25_MORNING_HARVEST":
                if cur_move >= FAST_T25_TARGET_PCT:
                    self._close_paper_position(pos_key, pos, bid1, "FAST_T25_TARGET_HARVEST", ict_now, f_mode)
                    closed_this_tick += 1
                    continue
                if held_bd >= MAX_HOLD_BDAYS_FAST and (not in_continuous or (ict_now.hour, ict_now.minute) >= (10, 25)):
                    self._close_paper_position(pos_key, pos, bid1, "FAST_T3_MORNING_DEADLINE", ict_now, f_mode)
                    closed_this_tick += 1
                    continue

            if floor_pct > -HARD_STOP_PCT and cur_move <= floor_pct:
                code = "T25_PEAK_74PCT_RATCHET" if peak_move >= STAGE2_TRIGGER_PCT else "T25_PROFIT_FLOOR_1P2PCT"
                self._close_paper_position(pos_key, pos, bid1, code, ict_now, f_mode)
                closed_this_tick += 1
                continue

            if held_bd >= 5 and cur_move < 0.010:
                self._close_paper_position(pos_key, pos, bid1, "TIME_STOP_T5_DEAD_MONEY", ict_now, f_mode)
                closed_this_tick += 1
                continue

            if held_bd >= MAX_HOLD_BDAYS_RUNNER:
                self._close_paper_position(pos_key, pos, bid1, "MAX_CAMPAIGN_T8_HARVEST", ict_now, f_mode)
                closed_this_tick += 1

        now_s = time.time()
        opened_this_tick = 0
        need_scan = force_full_scan or ((now_s - self._last_full_scan_s) >= (45.0 if in_continuous else 180.0)) or can_reconcile_eod

        if need_scan and bars_by_sym:
            self._last_full_scan_s = now_s
            cands = self._collect_multithread_candidates(
                bars_by_sym=bars_by_sym,
                rt_snaps=rt_snaps,
                queue_items=queue_items,
                alt_items=alt_items,
                regime_defensive=regime_defensive,
                dsr_watch_only=dsr_watch_only,
            )
            self.staged_next_open_radar = cands[:18]

            has_today_entries = any(str(p.get("trade_date")) == today_iso for p in self.open_positions.values())
            allow_buy_now = in_continuous or (can_reconcile_eod and not has_today_entries)

            if allow_buy_now:
                sym_case_counts: dict[str, int] = {}
                for pk_exist in self.open_positions:
                    s_ex = pk_exist.split("::", 1)[0]
                    sym_case_counts[s_ex] = sym_case_counts.get(s_ex, 0) + 1

                if sess == MarketSession.MORNING_CONTINUOUS:
                    timing_tag = "MORNING_0915_1130"
                    f_mode_buy = "REALTIME_INTRADAY"
                elif sess == MarketSession.AFTERNOON_CONTINUOUS:
                    timing_tag = "AFTERNOON_T25_ABSORB_1300_1430"
                    f_mode_buy = "REALTIME_INTRADAY"
                else:
                    timing_tag = "EOD_CLOSE_BENCHMARK"
                    f_mode_buy = "EOD_CLOSE_BENCHMARK"

                for cand in cands:
                    if len(self.open_positions) >= self.max_open:
                        break
                    sym = str(cand["symbol"]).upper()
                    scen = str(cand["scenario"])
                    pos_key = f"{sym}::{scen}"
                    if pos_key in self.open_positions:
                        continue
                    if sym_case_counts.get(sym, 0) >= 2:
                        continue
                    cd_until = self.cooldown_date_by_key.get(pos_key, "")
                    if cd_until and today_iso < cd_until:
                        continue
                    exch = resolve_symbol_exchange(sym)
                    _, ask1, last_px, _, _, bar_d = self._resolve_quote_vnd(sym, exch, bars_by_sym, rt_snaps)
                    if last_px <= 0.0:
                        continue
                    eff_trade_date = bar_d if (not in_continuous and bar_d) else today_iso
                    lot_cost = ask1 * STANDARD_G1_LOT_SHARES
                    if sym in live_held_syms or "BUY" in str(live_exec_map.get(sym, "")).upper():
                        live_st = "LIVE_MATCHED"
                    elif not trading_token_active and in_continuous:
                        live_st = "LIVE_SKIPPED:OTP_LOCKED"
                    elif cash_vnd < lot_cost:
                        live_st = "LIVE_SKIPPED:CAPITAL_FULL"
                    elif cand.get("blocked_by", "NONE") != "NONE":
                        live_st = f"LIVE_SKIPPED:{cand['blocked_by']}"
                    else:
                        live_st = "SHADOW_MULTI_CASE"

                    tid = f"VNP{self.next_seq}"
                    self.next_seq += 1
                    self.total_opened += 1
                    sym_case_counts[sym] = sym_case_counts.get(sym, 0) + 1
                    unlock_d = add_vn_business_days(date.fromisoformat(eff_trade_date), 2).isoformat()
                    self.open_positions[pos_key] = {
                        "id": tid,
                        "symbol": sym,
                        "exchange": exch.value,
                        "qty": STANDARD_G1_LOT_SHARES,
                        "scenario": scen,
                        "exit_style": str(cand["exit_style"]),
                        "blocked_by": str(cand.get("blocked_by", "NONE")),
                        "live_status": live_st,
                        "session_timing": timing_tag,
                        "fill_mode": f_mode_buy,
                        "trade_date": eff_trade_date,
                        "unlock_t25_date": unlock_d,
                        "settlement_stage": SettlementStage.PENDING_T0.value,
                        "entry_px": round(ask1, 1),
                        "mark_px": round(ask1, 1),
                        "move_pct": 0.0,
                        "mfe_pct": 0.0,
                        "mae_pct": 0.0,
                        "locked_t_mae_pct": 0.0,
                        "ratchet_floor_pct": -HARD_STOP_PCT,
                    }
                    opened_this_tick += 1
                    self._dirty = True

            if can_reconcile_eod:
                self.last_eod_catchup_date = today_iso
                self._dirty = True

        if self._dirty and ((closed_this_tick > 0 and (now_s - self._last_flush_s) >= 8.0) or (now_s - self._last_flush_s) >= 30.0 or force_full_scan):
            self._flush_to_store(today_iso, now_s)

        return {
            "open_count": len(self.open_positions),
            "opened_this_tick": opened_this_tick,
            "closed_this_tick": closed_this_tick,
            "total_closed": self.total_closed,
            "cumulative_pnl_vnd": self.cumulative_pnl_vnd,
        }

    def _serialize_state(self, today_iso: str) -> dict[str, Any]:
        self._prune_bounds(today_iso)
        return {
            "version": 1,
            "updated_iso": datetime.now(tz=ICT_TZ).isoformat(),
            "next_seq": self.next_seq,
            "total_opened": self.total_opened,
            "total_closed": self.total_closed,
            "cumulative_pnl_vnd": round(self.cumulative_pnl_vnd, 0),
            "last_eod_catchup_date": self.last_eod_catchup_date,
            "open_positions": self.open_positions,
            "closed_ring": self.closed_ring[-self.max_closed_ring :],
            "cooldown_date_by_key": self.cooldown_date_by_key,
            "post_exit_ghosts": self.post_exit_ghosts,
            "staged_next_open_radar": self.staged_next_open_radar[:18],
            "daily_rollups": self.daily_rollups,
            "scenario_stats": self.scenario_stats,
            "filter_counterfactual_stats": self.filter_counterfactual_stats,
            "session_timing_stats": self.session_timing_stats,
            "stock_stats": self.stock_stats,
            "exit_quality_counts": self.exit_quality_counts,
        }

    def _flush_to_store(self, today_iso: str, now_s: float) -> None:
        payload = self._serialize_state(today_iso)
        if self.state_store is not None:
            try:
                self.state_store.set_kv(VN_SHADOW_KV_KEY, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
            except Exception:
                pass
        self._last_flush_s = now_s
        self._dirty = False
        self._write_compact_digest_file()

    def _write_compact_digest_file(self) -> str:
        try:
            self.export_dir.mkdir(parents=True, exist_ok=True)
            target = self.export_dir / "vn_daily_paper_digest.json"
            tmp = self.export_dir / "vn_daily_paper_digest.json.tmp"
            rep = self.build_daily_report(days=10, recent_limit=50, save_file=False)
            tmp.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(str(tmp), str(target))
            return str(target)
        except Exception:
            return ""

    @staticmethod
    def _format_vn_buckets(store: dict[str, dict[str, Any]], top_n: int = 10, sort_by_pnl: bool = True) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for k, b in store.items():
            tr = int(b.get("trades", 0))
            if tr <= 0:
                continue
            wins = int(b.get("wins", 0))
            gw = float(b.get("gross_win_vnd", 0.0))
            gl = float(b.get("gross_loss_vnd", 0.0))
            pf = round(gw / gl, 2) if gl > 1e-6 else (99.0 if gw > 0 else 0.0)
            rows.append(
                {
                    "key": k,
                    "trades": tr,
                    "wins": wins,
                    "win_rate_pct": round((wins / tr) * 100.0, 1),
                    "net_pnl_vnd": round(float(b.get("net_pnl_vnd", 0.0)), 0),
                    "profit_factor": pf,
                    "avg_roi_pct": round(float(b.get("sum_pnl_pct", 0.0)) / tr, 2),
                }
            )
        rows.sort(key=lambda r: (r["net_pnl_vnd"] if sort_by_pnl else r["trades"]), reverse=True)
        return rows[:top_n]

    def _synthesize_vn_lessons_vi(
        self,
        win_rate_pct: float,
        scenarios: list[dict[str, Any]],
        filters: list[dict[str, Any]],
        timings: list[dict[str, Any]],
    ) -> list[str]:
        lessons: list[str] = []
        if self.total_closed == 0:
            lessons.append(
                f"Đấu trường Paper Entrade X Đa Luồng đang theo dõi {len(self.open_positions)} vị thế Lô chẵn G1 (100 cp/lệnh, khóa T+2.5 thật 100%, trừ phí + thuế bán 0.26% + 1 bước giá) và {len(self.staged_next_open_radar)} mã radar phiên kế tiếp."
            )
            return lessons

        lessons.append(
            f"Tổng kết {self.total_closed} lệnh Paper Chứng khoán VN (T+2.5 chuẩn): Thắng {win_rate_pct:.1f}% · Lãi/Lỗ ròng {self.cumulative_pnl_vnd:+,.0f} đ (chuẩn 100 cp G1/lệnh)."
        )
        if scenarios:
            best_s = scenarios[0]
            worst_s = min(scenarios, key=lambda x: x["net_pnl_vnd"])
            if best_s["net_pnl_vnd"] > 0:
                lessons.append(
                    f"Trường hợp chiến thuật tối ưu nhất: {best_s['key']} ({best_s['trades']} lệnh · WR {best_s['win_rate_pct']}% · PF {best_s['profit_factor']} · {best_s['net_pnl_vnd']:+,.0f} đ)."
                )
            if worst_s["net_pnl_vnd"] < 0:
                lessons.append(
                    f"Trường hợp rủi ro kẹt T+2.5 cần tránh: {worst_s['key']} ({worst_s['trades']} lệnh · WR {worst_s['win_rate_pct']}% · {worst_s['net_pnl_vnd']:+,.0f} đ)."
                )
        for flt in filters[:3]:
            if flt["trades"] >= 2:
                if flt["net_pnl_vnd"] < 0:
                    lessons.append(
                        f"Cổng {flt['key']} ĐÃ BẢO VỆ TIỀN THẬT CHUẨN XÁC: chặn {flt['trades']} lô khỏi bẫy kẹt hàng T+2.5 ({flt['net_pnl_vnd']:+,.0f} đ)."
                    )
                elif flt["net_pnl_vnd"] > 150_000 and flt["win_rate_pct"] >= 60.0:
                    lessons.append(
                        f"Cổng {flt['key']} đang chặn hơi chặt: {flt['trades']} lô bị bỏ qua nhưng vượt T+2.5 thắng {flt['win_rate_pct']}% ({flt['net_pnl_vnd']:+,.0f} đ)."
                    )
        if len(timings) >= 2:
            best_t = timings[0]
            lessons.append(
                f"Khung giờ vào lệnh hiệu quả nhất: {best_t['key']} (WR {best_t['win_rate_pct']}% · TB {best_t['avg_roi_pct']:+.2f}%/vòng)."
            )
        return lessons

    def build_compact_status_summary(self) -> dict[str, Any]:
        scenarios = self._format_vn_buckets(self.scenario_stats, top_n=5)
        filters = self._format_vn_buckets(self.filter_counterfactual_stats, top_n=4, sort_by_pnl=False)
        timings = self._format_vn_buckets(self.session_timing_stats, top_n=3)
        all_w = sum(int(d.get("wins", 0)) for d in self.scenario_stats.values())
        all_t = max(1, sum(int(d.get("trades", 0)) for d in self.scenario_stats.values()))
        wr = round((all_w / all_t) * 100.0, 1) if self.total_closed > 0 else 0.0
        return {
            "enabled_parallel_multithread": True,
            "open_positions_count": len(self.open_positions),
            "staged_next_open_count": len(self.staged_next_open_radar),
            "total_closed_trades": self.total_closed,
            "cumulative_net_pnl_vnd": round(self.cumulative_pnl_vnd, 0),
            "win_rate_pct": wr,
            "scenarios": scenarios,
            "lessons_vi": self._synthesize_vn_lessons_vi(wr, scenarios, filters, timings),
        }

    def build_daily_report(
        self,
        days: int = 10,
        recent_limit: int = 50,
        save_file: bool = False,
    ) -> dict[str, Any]:
        now_ict = datetime.now(tz=ICT_TZ)
        today_iso = now_ict.date().isoformat()
        raw_state = self._serialize_state(today_iso)
        size_kb = round(len(json.dumps(raw_state, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) / 1024.0, 2)

        all_w = sum(int(d.get("wins", 0)) for d in self.scenario_stats.values())
        all_t = sum(int(d.get("trades", 0)) for d in self.scenario_stats.values())
        gw = sum(float(d.get("gross_win_vnd", 0.0)) for d in self.scenario_stats.values())
        gl = sum(float(d.get("gross_loss_vnd", 0.0)) for d in self.scenario_stats.values())
        wr = round((all_w / all_t) * 100.0, 1) if all_t > 0 else 0.0
        pf = round(gw / gl, 2) if gl > 1e-6 else (99.0 if gw > 0 else 0.0)

        scenarios = self._format_vn_buckets(self.scenario_stats, top_n=8)
        filters = self._format_vn_buckets(self.filter_counterfactual_stats, top_n=10, sort_by_pnl=False)
        timings = self._format_vn_buckets(self.session_timing_stats, top_n=6)
        stocks = self._format_vn_buckets(self.stock_stats, top_n=40)
        best_stocks = [s for s in stocks if s["net_pnl_vnd"] > 0][:6]
        worst_stocks = sorted([s for s in stocks if s["net_pnl_vnd"] < 0], key=lambda x: x["net_pnl_vnd"])[:6]

        day_keys = sorted(self.daily_rollups.keys(), reverse=True)[: max(1, min(45, int(days)))]
        daily_list = []
        for dk in day_keys:
            row = dict(self.daily_rollups[dk])
            tr = int(row.get("trades", 0))
            row["win_rate_pct"] = round((int(row.get("wins", 0)) / tr) * 100.0, 1) if tr > 0 else 0.0
            daily_list.append(row)

        open_list = []
        for pos in sorted(self.open_positions.values(), key=lambda p: float(p.get("move_pct", 0.0)), reverse=True):
            qty = int(pos.get("qty", STANDARD_G1_LOT_SHARES))
            ep = float(pos["entry_px"])
            mp = float(pos["mark_px"])
            est_net = round(mp * qty * (1.0 - SELL_FEE_AND_TAX_RATE) - ep * qty * (1.0 + BUY_FEE_RATE), 0)
            open_list.append(
                {
                    "symbol": pos["symbol"],
                    "exchange": pos.get("exchange", "HOSE"),
                    "qty": qty,
                    "scenario": pos["scenario"],
                    "exit_style": pos["exit_style"],
                    "live_status": pos.get("live_status", ""),
                    "session_timing": pos.get("session_timing", ""),
                    "trade_date": pos["trade_date"],
                    "unlock_t25_date": pos["unlock_t25_date"],
                    "settlement_stage": pos.get("settlement_stage", ""),
                    "entry_px": ep,
                    "mark_px": mp,
                    "move_pct": round(float(pos.get("move_pct", 0.0)) * 100.0, 2),
                    "mfe_pct": round(float(pos.get("mfe_pct", 0.0)) * 100.0, 2),
                    "mae_pct": round(float(pos.get("mae_pct", 0.0)) * 100.0, 2),
                    "est_net_pnl_vnd": est_net,
                }
            )

        rec_lim = max(1, min(self.max_closed_ring, int(recent_limit)))
        compact_stat = next(
            (s for s in scenarios if s["key"] == "CASE_F_COMPACT_1P5M_G1_TRAILING"),
            {"key": "CASE_F_COMPACT_1P5M_G1_TRAILING", "trades": 0, "win_rate_pct": 0.0, "net_pnl_vnd": 0.0, "avg_roi_pct": 0.0},
        )
        rep = {
            "generated_at_iso": now_ict.isoformat(),
            "mode_note_vi": "Đấu Trường Paper Entrade X Đa Luồng · Đa Mã · Đa Trường Hợp (0ms nghẽn luồng tiền thật · Khóa T+2.5 thật 100% · Chốt trượt đỉnh v28.1)",
            "storage_health": {
                "state_size_kb": size_kb,
                "max_cap_note": f"Ring-buffer tự cắt ngọn: tối đa {self.max_open} vị thế mở, {self.max_closed_ring} lệnh đóng gần nhất, {self.max_daily_days} phiên tổng hợp (<120 KB vĩnh viễn)",
                "open_positions_count": len(self.open_positions),
                "closed_ring_stored": len(self.closed_ring),
                "daily_rollups_stored": len(self.daily_rollups),
                "watching_post_exit_2d_count": len(self.post_exit_ghosts),
            },
            "overall_summary": {
                "virtual_lot_model": "100 cp Lô Chẵn G1/lệnh (0% CW, 0% Lô lẻ G4, trừ đủ phí 2 chiều + thuế TNCN 0.10% = 0.26% + trượt 1 bước giá, khóa bán trước 13:00 T+2)",
                "total_opened": self.total_opened,
                "total_closed": self.total_closed,
                "win_rate_pct": wr,
                "profit_factor": pf,
                "cumulative_net_pnl_vnd": round(self.cumulative_pnl_vnd, 0),
                "compact_1p5m_g1_benchmark": compact_stat,
            },
            "auto_lessons_vi": self._synthesize_vn_lessons_vi(wr, scenarios, filters, timings),
            "scenario_comparison": scenarios,
            "filter_counterfactual_audit": filters,
            "session_timing_comparison": timings,
            "exit_quality_2d_audit": dict(self.exit_quality_counts),
            "daily_rollups": daily_list,
            "best_stocks": best_stocks,
            "worst_stocks": worst_stocks,
            "open_paper_positions": open_list,
            "staged_next_open_radar": self.staged_next_open_radar[:18],
            "recent_closed_trades": list(reversed(self.closed_ring[-rec_lim:])),
        }
        if save_file:
            saved_p = self._write_compact_digest_file()
            if saved_p:
                rep["saved_digest_file"] = saved_p
        return rep
