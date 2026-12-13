from concurrent.futures import ThreadPoolExecutor
import gc
import os
import threading
import time
from typing import Any

import numpy as np
import pandas as pd

from backend.core.database import is_micro_capital_odd_lot_enabled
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
    evaluate_when_to_sell_position,
)


class BrainAutopilotMixin:
    def build_beginner_autopilot_plan(
        self,
        budget_vnd: float,
        bars_by_symbol: dict[str, pd.DataFrame],
        meta_by_symbol: dict[str, tuple[Exchange, str, str]],
        vnindex_df: pd.DataFrame | None,
        current_holdings: list[TickerHoldingBreakdown],
        risk_profile: RiskProfileType = "CAN_BANG",
        allow_odd_lot: bool = True,
        market_intel: MarketIntelligenceService | None = None,
        enable_live_intel: bool = False,
        capital_pacing_mode_vi: str = "Lô Chẵn G1 v23.0",
    ) -> BeginnerAutopilotPlan:
        t0 = time.perf_counter()
        seed_sym = next((s for s in bars_by_symbol.keys() if s != "VNINDEX"), "HPG")
        probe = self.analyze_symbol_and_budget(
            target_symbol=seed_sym,
            budget_vnd=budget_vnd,
            bars_by_symbol=bars_by_symbol,
            meta_by_symbol=meta_by_symbol,
            vnindex_df=vnindex_df,
            risk_profile=risk_profile,
            allow_odd_lot=allow_odd_lot,
            market_intel=market_intel,
            enable_live_intel=False,
        )
        held_syms = {h.symbol.upper() for h in current_holdings if h.total_qty > 0}
        aw_dispatch = evaluate_all_weather_4season_engine(
            bars_by_symbol=bars_by_symbol,
            meta_by_symbol=meta_by_symbol,
            vnindex_df=vnindex_df,
            budget_vnd=budget_vnd,
            excluded_symbols=held_syms,
        )
        aw_syms = [p.symbol for p in aw_dispatch.top_picks if p.entry_price_vnd * 1.015 <= budget_vnd * 0.99]
        candidate_pool = [p for p in probe.top_alternatives if p.symbol.upper() not in held_syms] or list(probe.top_alternatives)
        affordable_syms = [p.symbol for p in candidate_pool if p.price_vnd * 1.015 <= budget_vnd * 0.985]
        ordered_syms = list(dict.fromkeys(aw_syms[:4] + affordable_syms + aw_syms[4:])) or [seed_sym]

        best_decision: FinalOrderDecision | None = None
        fallback_decision: FinalOrderDecision | None = None
        for idx_c, cand_sym in enumerate(ordered_syms[:12]):
            use_live_i = enable_live_intel and idx_c < 4
            cand_dec = (
                probe
                if (cand_sym == seed_sym and not use_live_i)
                else self.analyze_symbol_and_budget(
                    target_symbol=cand_sym,
                    budget_vnd=budget_vnd,
                    bars_by_symbol=bars_by_symbol,
                    meta_by_symbol=meta_by_symbol,
                    vnindex_df=vnindex_df,
                    risk_profile=risk_profile,
                    allow_odd_lot=allow_odd_lot,
                    market_intel=market_intel,
                    enable_live_intel=use_live_i,
                )
            )
            if fallback_decision is None or cand_dec.master_score > fallback_decision.master_score:
                fallback_decision = cand_dec
            if cand_dec.should_place_order:
                best_decision = cand_dec
                break
        if best_decision is None:
            best_decision = fallback_decision or probe

        badge = f"CỔNG TẦNG 1: {aw_dispatch.weather_title_vi}"
        advice = (
            f"5 Trụ cột trực giao Gram-Schmidt đã quét {best_decision.universe_size} mã: "
            f"Ứng viên #1 {best_decision.symbol} ({best_decision.master_score:.1f}/100 · Hội tụ {best_decision.confluence_win_prob_pct:.1f}%)."
        )

        state_ref = market_intel.state_store if market_intel is not None else None
        sleeve_map = load_holding_sleeve_map(state_ref)
        held_mkt_val = sum(h.market_value_vnd for h in current_holdings if h.total_qty > 0)
        barbell_obj = build_barbell_dual_sleeve_plan(
            total_budget_vnd=budget_vnd + held_mkt_val,
            available_cash_vnd=budget_vnd,
            bars_by_symbol=bars_by_symbol,
            meta_by_symbol=meta_by_symbol,
            vnindex_df=vnindex_df,
            current_holdings=current_holdings,
            state_store=state_ref,
            market_intel=market_intel if enable_live_intel else None,
            allow_odd_lot_new_buy=is_micro_capital_odd_lot_enabled(state_ref, budget_vnd, budget_vnd + held_mkt_val),
        )
        campaign_obj = build_million_vnd_campaign_plan(
            current_nav_vnd=budget_vnd + held_mkt_val,
            available_cash_vnd=budget_vnd,
            bars_by_symbol=bars_by_symbol,
            meta_by_symbol=meta_by_symbol,
            vnindex_df=vnindex_df,
            current_holdings=current_holdings,
            state_store=state_ref,
            allow_network_cw=enable_live_intel,
        )

        sell_advices: list[PositionExitAdvice] = []
        for h in current_holdings:
            if h.total_qty <= 0:
                continue
            settled_flag = h.sellable_qty > 0
            approx_days = estimate_business_days_held(state_ref, h.symbol, settled_flag, h.pending_t2, h.pending_t1)
            if is_covered_warrant_symbol(h.symbol):
                cw_cur = h.market_price_vnd if h.market_price_vnd > 0 else h.avg_cost_vnd
                cw_gross = ((cw_cur - h.avg_cost_vnd) / max(1.0, h.avg_cost_vnd)) * 100.0
                cw_net = (cw_cur * 0.9985 - h.avg_cost_vnd) * h.total_qty
                cw_hard = max(10.0, round((h.avg_cost_vnd * 0.885) / 10.0) * 10.0)
                cw_trail = max(cw_hard, round((cw_cur * 0.90) / 10.0) * 10.0) if cw_gross >= 16.0 else cw_hard
                cw_tp = round((max(h.avg_cost_vnd * 1.65, cw_cur * 1.18)) / 10.0) * 10.0
                cw_act = "CHO_HANG_VE_T25" if not settled_flag else ("CAT_LO_NGAY" if cw_cur <= cw_hard else ("CHOT_LOI_TOAN_BO" if cw_gross >= 95.0 or (cw_gross >= 16.0 and cw_cur <= cw_trail) else "GONG_LAI_THEO_SONG"))
                sell_advices.append(
                    PositionExitAdvice(
                        symbol=h.symbol.upper(),
                        buy_price_vnd=h.avg_cost_vnd,
                        current_price_vnd=cw_cur,
                        quantity=h.total_qty,
                        days_held=approx_days,
                        settled_t25=settled_flag,
                        gross_pnl_pct=round(cw_gross, 2),
                        net_pnl_vnd=round(cw_net, 0),
                        action_code=cw_act,
                        headline_vi=f"QUẢN TRỊ CHỨNG QUYỀN {h.symbol} ({cw_gross:+.2f}%)",
                        instruction_vi=f"Mốc dừng bảo vệ {cw_trail:,.0f}đ · Mục tiêu {cw_tp:,.0f}đ.",
                        trailing_stop_vnd=cw_trail,
                        hard_stop_vnd=cw_hard,
                        next_profit_target_vnd=cw_tp,
                        reasons_vi=[f"CW {h.symbol} {cw_gross:+.2f}%"],
                    )
                )
                continue
            if h.symbol not in bars_by_symbol:
                continue
            peer_match = next((p for p in best_decision.top_alternatives if p.symbol == h.symbol), None)
            rs_val = peer_match.rs_rating if peer_match else 55
            h_sleeve = sleeve_map.get(h.symbol.upper(), "ROCKET_10_25")
            df_hold = bars_by_symbol[h.symbol]
            if h.market_price_vnd > 0 and len(df_hold) > 0:
                df_hold = df_hold.copy()
                last_idx = df_hold.index[-1]
                df_hold.at[last_idx, "close"] = float(h.market_price_vnd)
                df_hold.at[last_idx, "high"] = max(float(df_hold.at[last_idx, "high"]), float(h.market_price_vnd))
                df_hold.at[last_idx, "low"] = min(float(df_hold.at[last_idx, "low"]), float(h.market_price_vnd))
            sell_advices.append(
                evaluate_when_to_sell_position(
                    symbol=h.symbol,
                    df=df_hold,
                    buy_price_vnd=h.avg_cost_vnd,
                    quantity=h.total_qty,
                    days_held=approx_days,
                    rs_rating=rs_val,
                    sleeve_mode=h_sleeve,
                    market_breadth_pct=best_decision.market_regime.breadth_above_ema20_pct,
                )
            )

        return BeginnerAutopilotPlan(
            budget_vnd=budget_vnd,
            capital_pacing_mode_vi=capital_pacing_mode_vi,
            market_status_badge_vi=badge,
            market_advice_plain_vi=advice,
            has_actionable_buy=best_decision.should_place_order,
            best_pick=best_decision,
            watchlist_candidates=best_decision.top_alternatives[:4],
            holding_sell_advices=sell_advices,
            barbell_plan=barbell_obj,
            campaign_1m=campaign_obj,
            compute_latency_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )
