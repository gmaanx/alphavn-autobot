import asyncio
from datetime import datetime
from typing import Any

import pandas as pd

from backend.ai.sovereign_blackboard import GLOBAL_SOVEREIGN_BLACKBOARD
from backend.brokers.dnse.odd_lot_exit import enforce_g1_new_buy_quantity
from backend.core.database import is_micro_capital_odd_lot_enabled, is_pure_g1_no_cw_enabled
from backend.core.local_profile import load_user_profile
from backend.core.models import (
    Exchange,
    ExecutionMode,
    OrderRecord,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    PortfolioSummary,
)
from backend.core.vn_rules import is_covered_warrant_symbol, round_price_to_tick
from backend.quant.autonomous_wealth_maximizer import AutonomousWealthReport
from backend.quant.barbell_65_35_engine import save_holding_sleeve
from backend.quant.capital_tiers import evaluate_anti_micro_profit_gate


class AutoBotBuyExecutionMixin:
    def _can_submit_automatic_buy(self, portfolio: PortfolioSummary) -> bool:
        if not self.settings.live_trading_enabled:
            return False
        live_fn = getattr(self, "_is_live_active_fn", None)
        if callable(live_fn) and not live_fn():
            return False
        if self.risk_manager.kill_switch_active:
            return False
        if self.risk_manager.config.execution_mode != ExecutionMode.FULL_AUTO:
            return False
        if portfolio.execution_mode != ExecutionMode.FULL_AUTO:
            return False
        if str(getattr(self.settings, "execution_mode", "FULL_AUTO")).upper() != ExecutionMode.FULL_AUTO.value:
            return False
        return True

    async def _execute_autonomous_buy_queue(
        self,
        auto_rep: AutonomousWealthReport,
        portfolio: PortfolioSummary,
        live_orders: list[OrderRecord],
        deployable_cash_today: float,
        pending_syms: set[str],
        held_now_set: set[str],
        bars_by_sym: dict[str, pd.DataFrame],
        vni_df: pd.DataFrame | None,
        now_ict: datetime,
        executed_orders: list[OrderRecord],
    ) -> float:
        if not self._can_submit_automatic_buy(portfolio):
            return deployable_cash_today

        has_pending_buy = any(
            o.status in (OrderStatus.PENDING, OrderStatus.UNKNOWN) and o.side == OrderSide.BUY for o in live_orders
        )
        held_cw_count = sum(
            1 for h in portfolio.holdings if is_covered_warrant_symbol(h.symbol) and h.total_qty > 0
        )
        max_cw_positions = 2 if auto_rep.cw_cap_vnd >= 140_000.0 else 1

        pure_g1_mode = is_pure_g1_no_cw_enabled(self.state_store)
        bought_equity_cycle = False
        if not has_pending_buy and deployable_cash_today >= 6_000.0:
            for cand in auto_rep.execution_queue:
                if not self._can_submit_automatic_buy(portfolio):
                    break
                if str(getattr(cand, "t25_certainty_tier", "") or "").upper() == "WATCH_ONLY":
                    continue
                if pure_g1_mode and (cand.asset_kind == "COVERED_WARRANT" or is_covered_warrant_symbol(cand.symbol)):
                    continue
                if bought_equity_cycle and cand.asset_kind == "EQUITY":
                    continue
                if not cand.affordable_now or cand.symbol in pending_syms or (cand.symbol in held_now_set and not cand.is_pyramid_addon):
                    continue
                sov_chk = GLOBAL_SOVEREIGN_BLACKBOARD.get_symbol_directive(cand.symbol, self.state_store) or GLOBAL_SOVEREIGN_BLACKBOARD.get_symbol_directive(cand.underlying_symbol or cand.symbol, self.state_store)
                if sov_chk is not None and (sov_chk.hard_veto or sov_chk.verdict == "VETO"):
                    continue

                fresh_map = await self.dnse_adapter.fetch_realtime_board_snapshots([cand.symbol])
                fresh_q = fresh_map.get(cand.symbol) or {}
                rt_ask = float(fresh_q.get("best_ask_1_vnd") or 0.0)
                rt_bid = float(fresh_q.get("best_bid_1_vnd") or 0.0)
                rt_match = float(fresh_q.get("price_vnd") or 0.0)
                rt_vwap = float(fresh_q.get("vwap_vnd") or 0.0)
                rt_ref = float(fresh_q.get("ref_vnd") or 0.0)
                rt_hi = float(fresh_q.get("high_vnd") or 0.0)
                rt_lo = float(fresh_q.get("low_vnd") or 0.0)
                ask1_vol = float(fresh_q.get("best_ask_1_vol") or 0.0)
                bid1_vol = float(fresh_q.get("best_bid_1_vol") or 0.0)
                f_net_rt = float(fresh_q.get("foreign_net_vnd") or 0.0)
                check_px = rt_ask if rt_ask > 0 else rt_match
                if not fresh_q or check_px <= 0.0:
                    continue
                if check_px > 0:
                    if check_px > cand.entry_price_vnd * 1.032:
                        continue
                    if check_px <= cand.stop_loss_vnd * 1.008:
                        continue
                    max_day_chase = 1.045 if cand.exchange == Exchange.HNX else 1.035
                    if cand.asset_kind == "EQUITY" and not cand.is_pyramid_addon and rt_ref > 0 and check_px > rt_ref * max_day_chase:
                        continue
                    if cand.asset_kind == "EQUITY" and not cand.is_pyramid_addon and rt_vwap > 0 and check_px < rt_vwap * 0.995:
                        continue
                    if rt_ref > 0 and rt_vwap > 0 and check_px > rt_ref * 1.006 and check_px < rt_vwap * 0.992:
                        continue
                    if rt_hi > rt_lo and ((rt_hi - check_px) / max(1.0, rt_hi - rt_lo)) >= 0.58 and rt_vwap > 0 and check_px < rt_vwap:
                        continue
                    if ask1_vol >= 30_000.0 and bid1_vol > 0 and ask1_vol >= 4.2 * bid1_vol and rt_vwap > 0 and check_px < rt_vwap * 0.997:
                        continue
                    if f_net_rt <= -12_000_000_000.0 and rt_vwap > 0 and check_px < rt_vwap:
                        continue
                if rt_ask > 0 and rt_bid > 0 and ((rt_ask - rt_bid) / rt_ask) > 0.048:
                    continue

                if cand.asset_kind == "COVERED_WARRANT":
                    if not auto_rep.cw_allowed or held_cw_count >= max_cw_positions:
                        continue
                    cw_pool = min(deployable_cash_today, auto_rep.cw_cap_vnd)
                    base_cw_px = rt_ask if rt_ask > 0 else (rt_match if rt_match > 0 else cand.entry_price_vnd)
                    if cw_pool < base_cw_px * 100.0 * 1.002:
                        continue
                    cw_sec = await self.dnse_adapter.fetch_symbol_secdef_info(cand.symbol, odd_lot=False)
                    cw_admin = str((cw_sec or {}).get("symbolAdminStatusCode") or "NRM").upper()
                    cw_halt = str((cw_sec or {}).get("securityStatus") or "NO_HALT").upper()
                    if cw_admin in ("SUS", "DEL", "RES", "HALT") or cw_halt not in ("NO_HALT", "N", ""):
                        continue
                    cw_lim = await self.dnse_adapter.fetch_symbol_price_limits_vnd(cand.symbol, odd_lot=False)
                    cw_ref = base_cw_px
                    raw_cw_px = base_cw_px
                    if cw_lim is not None:
                        cw_ref, cw_flr, cw_ceil = cw_lim
                        raw_cw_px = min(max(raw_cw_px, cw_flr), cw_ceil)
                    cw_entry_px = max(10.0, round(raw_cw_px / 10.0) * 10.0)
                    cw_lots = min(max(1, cand.recommended_qty // 100), int(cw_pool // (cw_entry_px * 100.0 * 1.002)))
                    cw_qty = cw_lots * 100
                    if cw_qty < 100:
                        continue
                    cw_req = OrderRequest(
                        symbol=cand.symbol,
                        exchange=Exchange.HOSE,
                        side=OrderSide.BUY,
                        order_type=OrderType.LO,
                        quantity=cw_qty,
                        price_vnd=cw_entry_px,
                        reference_price_vnd=cw_ref,
                        stop_loss_vnd=cand.stop_loss_vnd,
                        take_profit_vnd=cand.take_profit_vnd,
                        conviction_score=min(98.0, 60.0 + cand.kelly_log_growth_g_star_pct * 4.0),
                        ai_decision="APPROVE",
                        bypass_session_filter=True,
                        allow_odd_lot=False,
                        timestamp=now_ict,
                        reason=f"V21_APEX_{cand.source_engine} ({cand.bullish_legends_count}/{cand.total_legends}L · g* +{cand.kelly_log_growth_g_star_pct:.2f}%)",
                    )
                    if not self._can_submit_automatic_buy(portfolio):
                        break
                    cw_rec = await self.dnse_adapter.submit_order(cw_req)
                    if cw_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                        executed_orders.append(cw_rec)
                        pending_syms.add(cand.symbol)
                        held_cw_count += 1
                        deployable_cash_today = max(0.0, deployable_cash_today - cw_qty * cw_entry_px * 1.002)
                        self._auto_orders_placed += 1
                        self._last_action_vi = (
                            f"ĐÃ TỰ ĐỘNG BẮN TỈA 8 NGÁCH [{cand.source_engine}] {cw_qty} CW {cand.symbol} @ {cw_entry_px:,.0f}đ | "
                            f"{cand.bullish_legends_count}/{cand.total_legends} Huyền thoại · Kelly g* = +{cand.kelly_log_growth_g_star_pct:.2f}%/vòng!"
                        )
                        if deployable_cash_today < 12_000.0:
                            break
                else:
                    sym_df = bars_by_sym.get(cand.symbol)
                    sig = (
                        self.signal_engine.generate_latest_signal(sym_df, symbol=cand.symbol, exchange=cand.exchange)
                        if sym_df is not None
                        else None
                    )
                    if sig is None:
                        continue
                    ai_dec = "WAIT"
                    try:
                        ai_env = await asyncio.wait_for(
                            self.ai_analyst.evaluate_signal(sig, vnindex_df=vni_df),
                            timeout=8.0,
                        )
                        if ai_env is not None and getattr(ai_env, "verdict", None) is not None:
                            ai_dec = str(ai_env.verdict.decision).upper().strip()
                    except Exception:
                        ai_dec = "UNAVAILABLE"
                    if ai_dec != "APPROVE":
                        continue

                    micro_odd_buy = (
                        False
                        if pure_g1_mode
                        else is_micro_capital_odd_lot_enabled(
                            self.state_store,
                            deployable_cash_today,
                            portfolio.nav_vnd,
                        )
                    )
                    allow_odd_buy = False if pure_g1_mode else bool(self.settings.allow_odd_lot_new_buy or micro_odd_buy)
                    is_odd = bool(allow_odd_buy and cand.recommended_qty < 100)
                    sec_row = await self.dnse_adapter.fetch_symbol_secdef_info(cand.symbol, odd_lot=is_odd)
                    admin_st = str((sec_row or {}).get("symbolAdminStatusCode") or "NRM").upper()
                    sec_st = str((sec_row or {}).get("securityStatus") or "NO_HALT").upper()
                    method_st = str((sec_row or {}).get("symbolTradingMethodStatusCode") or "NRM").upper()
                    if (
                        admin_st in ("SUS", "DEL", "RES", "HALT")
                        or sec_st not in ("NO_HALT", "N", "")
                        or method_st not in ("NRM", "")
                    ):
                        continue

                    odd_vwap_rt = float(fresh_q.get("odd_lot_vwap_vnd") or 0.0)
                    g4_ask_rt = float(fresh_q.get("g4_ask_1_vnd") or 0.0)
                    if is_odd and g4_ask_rt > 0 and rt_match > 0 and g4_ask_rt <= rt_match * 1.015:
                        raw_fast_px = g4_ask_rt
                    elif is_odd and cand.odd_lot_discount_pct >= 1.5 and odd_vwap_rt > 0:
                        raw_fast_px = odd_vwap_rt * 1.005
                    elif rt_ask > 0:
                        raw_fast_px = rt_ask * (1.005 if is_odd else 1.0)
                    else:
                        cushion_mult = 1.008 if is_odd else 1.005
                        raw_fast_px = (rt_match if rt_match > 0 else cand.entry_price_vnd) * cushion_mult
                    limits = await self.dnse_adapter.fetch_symbol_price_limits_vnd(cand.symbol, odd_lot=is_odd)
                    ref_px = rt_match if rt_match > 0 else cand.entry_price_vnd
                    if limits is not None:
                        ref_px, floor_px, ceil_px = limits
                        raw_fast_px = min(max(raw_fast_px, floor_px), ceil_px)
                    fast_entry_px = round_price_to_tick(raw_fast_px, cand.exchange, direction="down")
                    if limits is not None and fast_entry_px < limits[1]:
                        fast_entry_px = round_price_to_tick(limits[1], cand.exchange, direction="up")

                    unit_cost_est = fast_entry_px * (
                        1.0
                        + self.dnse_adapter.friction.buy_fee_pct
                        + self.dnse_adapter.friction.slippage_bps / 10_000.0
                        + 0.001
                    )
                    max_afford_qty = int(deployable_cash_today // max(1.0, unit_cost_est))
                    raw_final_qty = min(cand.recommended_qty, max_afford_qty)
                    final_qty = enforce_g1_new_buy_quantity(raw_final_qty, allow_odd_lot_new_buy=allow_odd_buy)
                    if final_qty < (1 if allow_odd_buy else 100):
                        continue

                    user_prof = load_user_profile(self.state_store, settings=self.settings)
                    if user_prof.anti_micro_profit_enabled and not cand.is_pyramid_addon:
                        est_adr = 0.0
                        if sym_df is not None and len(sym_df) >= 15:
                            hi_s = sym_df["high"].tail(14).to_numpy(dtype=float)
                            lo_s = sym_df["low"].tail(14).to_numpy(dtype=float)
                            cl_s = sym_df["close"].tail(14).to_numpy(dtype=float)
                            est_adr = float(((hi_s - lo_s) / cl_s.clip(min=1.0)).mean() * 100.0)
                        amp_verdict = evaluate_anti_micro_profit_gate(
                            order_value_vnd=float(final_qty) * float(fast_entry_px),
                            nav_vnd=max(portfolio.nav_vnd, deployable_cash_today),
                            expected_net_upside_pct=float(cand.net_upside_pct),
                            reward_risk_ratio=float(cand.payoff_b_ratio),
                            adr_pct=est_adr,
                            override_min_upside_pct=(
                                user_prof.min_net_upside_pct if user_prof.min_net_upside_pct > 0 else None
                            ),
                        )
                        if not amp_verdict.passed:
                            continue

                    reason_tag = "V23_MICRO_G4" if (final_qty < 100 and micro_odd_buy) else "V23_APEX"
                    buy_req = OrderRequest(
                        symbol=cand.symbol,
                        exchange=cand.exchange,
                        side=OrderSide.BUY,
                        order_type=OrderType.LO,
                        quantity=final_qty,
                        price_vnd=fast_entry_px,
                        reference_price_vnd=ref_px,
                        stop_loss_vnd=cand.stop_loss_vnd,
                        take_profit_vnd=cand.take_profit_vnd,
                        conviction_score=min(98.0, 58.0 + cand.kelly_log_growth_g_star_pct * 4.0),
                        ai_decision=ai_dec,
                        bypass_session_filter=True,
                        allow_odd_lot=allow_odd_buy and final_qty < 100,
                        timestamp=now_ict,
                        reason=f"{reason_tag}_{cand.source_engine} ({cand.bullish_legends_count}/{cand.total_legends}L · g* +{cand.kelly_log_growth_g_star_pct:.2f}%)",
                    )
                    if not self._can_submit_automatic_buy(portfolio):
                        break
                    buy_rec = await self.dnse_adapter.submit_order(buy_req)
                    if buy_rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                        save_holding_sleeve(self.state_store, cand.symbol, cand.sleeve_tag)
                        executed_orders.append(buy_rec)
                        pending_syms.add(cand.symbol)
                        deployable_cash_today = max(0.0, deployable_cash_today - final_qty * unit_cost_est)
                        self._auto_orders_placed += 1
                        self._last_action_vi = (
                            f"ĐÃ TỰ ĐỘNG MUA [{cand.source_engine}] {final_qty} cp {cand.symbol} ({cand.exchange.value}) @ {fast_entry_px:,.0f}đ | "
                            f"Kelly g* = +{cand.kelly_log_growth_g_star_pct:.2f}%/vòng | Đích {cand.take_profit_vnd:,.0f}đ | SL {cand.stop_loss_vnd:,.0f}đ"
                        )
                        bought_equity_cycle = True
                        if not auto_rep.cw_allowed or held_cw_count >= max_cw_positions or deployable_cash_today < 140_000.0:
                            break

        return deployable_cash_today
