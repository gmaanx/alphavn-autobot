from concurrent.futures import ThreadPoolExecutor
import gc
import os
import threading
import time
from typing import Any

import numpy as np
import pandas as pd

from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.core.vn_rules import is_covered_warrant_symbol
from backend.data.market_intel_service import MarketIntelligenceService
from backend.quant.all_weather_4season_engine import evaluate_all_weather_4season_engine
from backend.quant.barbell_65_35_engine import (
    build_barbell_dual_sleeve_plan,
    estimate_business_days_held,
    load_holding_sleeve_map,
)
from backend.quant.evolution_monte_carlo import GLOBAL_BANDIT_MEMORY
from backend.quant.math_formulas import QuantitativeMathReport, evaluate_108_math_formulas
from backend.quant.million_vnd_campaign import build_million_vnd_campaign_plan
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER
from backend.quant.pillars.brain_models_candles import (
    BeginnerAutopilotPlan,
    FinalOrderDecision,
    RiskProfileType,
)
from backend.quant.pillars.brain_symbol_eval import (
    evaluate_single_symbol_multi_ai,
    score_universe_with_five_orthogonal_pillars,
)
from backend.quant.pillars.brain_verdict_builder import assemble_final_order_decision
from backend.quant.pillars.regime_gate import GLOBAL_MARKET_REGIME_GATE
from backend.quant.world_knowledge import (
    PositionExitAdvice,
    WorldKnowledgeSynthesis,
    evaluate_world_masters,
)
from backend.quant.pillars.brain_autopilot_mixin import BrainAutopilotMixin


class DeepMarketBrain(BrainAutopilotMixin):
    def __init__(self, horizon_bars: int = 7) -> None:
        self.horizon_bars = horizon_bars
        env_workers = int(os.getenv("ALPHAVN_MAX_WORKERS", "0") or "0")
        default_workers = min(8, max(2, os.cpu_count() or 4))
        self._max_workers = max(1, min(8, env_workers)) if env_workers > 0 else default_workers
        self._executor = ThreadPoolExecutor(max_workers=self._max_workers, thread_name_prefix="alphavn_brain")
        self._cache_lock = threading.Lock()
        self._symbol_cache: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
        self._synthesis_cache: dict[tuple[Any, ...], tuple[float, tuple[WorldKnowledgeSynthesis, QuantitativeMathReport]]] = {}
        self._cache_ttl_sec: float = 90.0

    def invalidate_symbol(self, symbol: str) -> None:
        sym_up = symbol.upper().strip()
        with self._cache_lock:
            for k in [k for k in self._symbol_cache if k and k[0] == sym_up]:
                self._symbol_cache.pop(k, None)
            for k in [k for k in self._synthesis_cache if k and k[0] == sym_up]:
                self._synthesis_cache.pop(k, None)

    def _evaluate_multi_ai_for_symbol(
        self,
        symbol: str,
        exchange: Exchange,
        df: pd.DataFrame,
    ) -> dict[str, Any] | None:
        if len(df) < 40:
            return None
        cache_key = (symbol.upper(), exchange.value, str(df["ts"].iloc[-1]), round(float(df["close"].iloc[-1]), 2), len(df))
        now = time.monotonic()
        with self._cache_lock:
            cached = self._symbol_cache.get(cache_key)
            if cached is not None and (now - cached[0]) < self._cache_ttl_sec:
                return cached[1]
        result = evaluate_single_symbol_multi_ai(symbol, exchange, df, horizon_bars=self.horizon_bars)
        if result is None:
            return None
        max_items = 28 if self._max_workers <= 1 else 120
        with self._cache_lock:
            if len(self._symbol_cache) >= max_items:
                oldest_k = min(self._symbol_cache.keys(), key=lambda key_i: self._symbol_cache[key_i][0])
                self._symbol_cache.pop(oldest_k, None)
            self._symbol_cache[cache_key] = (now, result)
        return result

    def _evaluate_masters_and_math(
        self,
        symbol: str,
        df: pd.DataFrame,
        rs_rating: int,
        vnindex_df: pd.DataFrame | None,
    ) -> tuple[WorldKnowledgeSynthesis, QuantitativeMathReport]:
        vni_key = str(vnindex_df["ts"].iloc[-1]) if vnindex_df is not None and len(vnindex_df) > 0 else "NO_VNI"
        syn_key = (symbol.upper(), str(df["ts"].iloc[-1]), round(float(df["close"].iloc[-1]), 2), len(df), rs_rating, vni_key)
        now = time.monotonic()
        with self._cache_lock:
            cached = self._synthesis_cache.get(syn_key)
            if cached is not None and (now - cached[0]) < self._cache_ttl_sec:
                return cached[1]
        pair = (evaluate_world_masters(df, rs_rating=rs_rating), evaluate_108_math_formulas(df, vnindex_df=vnindex_df))
        max_items = 28 if self._max_workers <= 1 else 120
        with self._cache_lock:
            if len(self._synthesis_cache) >= max_items:
                oldest_s = min(self._synthesis_cache.keys(), key=lambda key_i: self._synthesis_cache[key_i][0])
                self._synthesis_cache.pop(oldest_s, None)
            self._synthesis_cache[syn_key] = (now, pair)
        return pair

    def analyze_symbol_and_budget(
        self,
        target_symbol: str,
        budget_vnd: float,
        bars_by_symbol: dict[str, pd.DataFrame],
        meta_by_symbol: dict[str, tuple[Exchange, str, str]],
        vnindex_df: pd.DataFrame | None = None,
        risk_profile: RiskProfileType = "CAN_BANG",
        allow_odd_lot: bool = True,
        ai_committee_decision: str | None = None,
        market_intel: MarketIntelligenceService | None = None,
        enable_live_intel: bool = False,
    ) -> FinalOrderDecision:
        t0 = time.perf_counter()
        sym = target_symbol.upper().strip()

        all_valid_items: list[tuple[str, Exchange, pd.DataFrame]] = [
            (u_sym, meta_by_symbol.get(u_sym, (Exchange.HOSE, u_sym, ""))[0], u_df)
            for u_sym, u_df in bars_by_symbol.items()
            if u_sym != "VNINDEX" and len(u_df) >= 40
        ]
        total_market_pool = max(1, len(all_valid_items))
        fast_rs_all: dict[str, float] = {}
        fast_ema20_all: dict[str, bool] = {}
        fast_ema50_all: dict[str, bool] = {}
        stage1_priority: list[tuple[float, str, Exchange, pd.DataFrame]] = []

        for u_sym, exch, u_df in all_valid_items:
            c_np = u_df["close"].to_numpy(dtype=float)
            v_np = u_df["volume"].to_numpy(dtype=float)
            last_c = float(c_np[-1])
            r5 = (last_c / float(c_np[-6]) - 1.0) if len(c_np) >= 6 else 0.0
            r20 = (last_c / float(c_np[-21]) - 1.0) if len(c_np) >= 21 else r5
            r60 = (last_c / float(c_np[-61]) - 1.0) if len(c_np) >= 61 else r20
            rs_val = 0.45 * r5 + 0.35 * r20 + 0.20 * r60
            fast_rs_all[u_sym] = rs_val
            fast_ema20_all[u_sym] = last_c > float(np.mean(c_np[-min(20, len(c_np)) :]))
            fast_ema50_all[u_sym] = last_c > float(np.mean(c_np[-min(50, len(c_np)) :]))
            vol_spike = float(v_np[-1]) / (float(np.mean(v_np[-20:])) + 1.0)
            prio = rs_val + 0.03 * min(3.5, vol_spike) + (0.04 if last_c * 2.02 <= budget_vnd * 0.96 else 0.0)
            stage1_priority.append((prio, u_sym, exch, u_df))

        if len(stage1_priority) > 48:
            stage1_priority.sort(key=lambda x: x[0], reverse=True)
            top_slice = stage1_priority[:48]
            if sym not in {item[1] for item in top_slice}:
                sym_entry = next((it for it in stage1_priority if it[1] == sym), None)
                if sym_entry is not None:
                    top_slice[-1] = sym_entry
            candidate_items = [(it[1], it[2], it[3]) for it in top_slice]
        else:
            candidate_items = [(it[1], it[2], it[3]) for it in stage1_priority]

        workers_used = min(self._max_workers, max(1, len(candidate_items)))
        evaluated_universe: dict[str, dict[str, Any]] = {}
        df_by_sym: dict[str, pd.DataFrame] = {u_sym: u_df for u_sym, _, u_df in candidate_items}
        if len(candidate_items) > 1 and self._max_workers > 1:
            futs = {u_sym: self._executor.submit(self._evaluate_multi_ai_for_symbol, u_sym, exch, u_df) for u_sym, exch, u_df in candidate_items}
            for u_sym, fut in futs.items():
                ev = fut.result()
                if ev is not None:
                    evaluated_universe[u_sym] = ev
        else:
            for u_sym, exch, u_df in candidate_items:
                ev = self._evaluate_multi_ai_for_symbol(u_sym, exch, u_df)
                if ev is not None:
                    evaluated_universe[u_sym] = ev

        if sym not in evaluated_universe:
            raise ValueError(f"Không đủ dữ liệu lịch sử để phân tích chuyên sâu mã {sym}")

        breadth_ema20 = (sum(1 for flag in fast_ema20_all.values() if flag) / total_market_pool) * 100.0
        breadth_ema50 = (sum(1 for flag in fast_ema50_all.values() if flag) / total_market_pool) * 100.0

        vni_last = 1_250.0
        vni_chg_5d = 0.0
        vni_rets: pd.Series | None = None
        if vnindex_df is not None and len(vnindex_df) >= 25:
            vni_closes = vnindex_df["close"].astype(float)
            vni_last = float(vni_closes.iloc[-1])
            vni_chg_5d = (vni_last / float(vni_closes.iloc[-6]) - 1.0) * 100.0 if len(vni_closes) >= 6 else 0.0
            vni_rets = vni_closes.pct_change().dropna()

        exch_all = {u_sym: exch for u_sym, exch, _ in all_valid_items}
        regime_gate = GLOBAL_MARKET_REGIME_GATE.evaluate(
            bars_by_symbol=bars_by_symbol,
            vnindex_df=vnindex_df,
            exchange_by_symbol=exch_all,
        )

        sorted_rs_syms = sorted(fast_rs_all.keys(), key=lambda k: fast_rs_all[k])
        rs_rating_all = {
            k: max(1, min(99, int(round(1 + (idx / max(1, len(sorted_rs_syms) - 1)) * 98))))
            for idx, k in enumerate(sorted_rs_syms)
        }
        rs_rating_by_sym = {k: rs_rating_all.get(k, 50) for k in evaluated_universe}

        if len(evaluated_universe) > 1 and self._max_workers > 1:
            syn_futs = {k: self._executor.submit(self._evaluate_masters_and_math, k, df_by_sym[k], rs_rating_by_sym[k], vnindex_df) for k in evaluated_universe}
            syn_results = {k: fut.result() for k, fut in syn_futs.items()}
        else:
            syn_results = {k: self._evaluate_masters_and_math(k, df_by_sym[k], rs_rating_by_sym[k], vnindex_df) for k in evaluated_universe}

        exch_eval = {k: evaluated_universe[k]["signal"].exchange for k in evaluated_universe}
        panel_preds_by_sym = GLOBAL_PANEL_STACKER.predict_universe_batch(df_by_sym, exch_eval, vnindex_df=vnindex_df)
        state_ref = market_intel.state_store if market_intel is not None else None
        bandit_snap = GLOBAL_BANDIT_MEMORY.evaluate_weekly_bandit(df_by_sym, vnindex_df=vnindex_df, state_store=state_ref)

        (
            world_by_sym,
            math_by_sym,
            winrate_by_sym,
            alpha500_by_sym,
            ortho_by_sym,
            master_score_by_sym,
            confluence_by_sym,
        ) = score_universe_with_five_orthogonal_pillars(
            target_sym=sym,
            evaluated_universe=evaluated_universe,
            df_by_sym=df_by_sym,
            syn_results=syn_results,
            rs_rating_by_sym=rs_rating_by_sym,
            panel_preds_by_sym=panel_preds_by_sym,
            bandit_snap=bandit_snap,
            vnindex_df=vnindex_df,
            regime_gate=regime_gate,
            risk_profile=risk_profile,
            ai_committee_decision=ai_committee_decision,
        )

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if self._max_workers <= 1:
            gc.collect()

        return assemble_final_order_decision(
            sym=sym,
            budget_vnd=budget_vnd,
            risk_profile=risk_profile,
            allow_odd_lot=allow_odd_lot,
            ai_committee_decision=ai_committee_decision,
            market_intel=market_intel,
            enable_live_intel=enable_live_intel,
            workers_used=workers_used,
            total_u=total_market_pool,
            breadth_ema20=breadth_ema20,
            breadth_ema50=breadth_ema50,
            vni_last=vni_last,
            vni_chg_5d=vni_chg_5d,
            vni_rets=vni_rets,
            vnindex_df=vnindex_df,
            meta_by_symbol=meta_by_symbol,
            evaluated_universe=evaluated_universe,
            df_by_sym=df_by_sym,
            rs_rating_by_sym=rs_rating_by_sym,
            world_by_sym=world_by_sym,
            math_by_sym=math_by_sym,
            winrate_by_sym=winrate_by_sym,
            alpha500_by_sym=alpha500_by_sym,
            ortho_by_sym=ortho_by_sym,
            panel_preds_by_sym=panel_preds_by_sym,
            master_score_by_sym=master_score_by_sym,
            confluence_by_sym=confluence_by_sym,
            bandit_snap=bandit_snap,
            regime_gate=regime_gate,
            latency_ms=latency_ms,
        )
