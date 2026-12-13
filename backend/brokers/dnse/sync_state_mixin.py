import asyncio
from datetime import datetime, timedelta
from typing import Any
import uuid
from backend.core.models import (
    ExecutionMode,
    OHLCVBar,
    OrderRecord,
    OrderSide,
    OrderStatus,
    OrderType,
    PortfolioSummary,
    SettlementLot,
    SettlementStage,
    TickerHoldingBreakdown,
)
from backend.core.vn_rules import ICT_TZ, SettlementBook, classify_lot_settlement, to_ict
from backend.data.vnstock_service import resolve_symbol_exchange
from backend.brokers.dnse.auth_signing import _map_dnse_order_status, _normalize_stock_price_vnd, _parse_dnse_datetime
class DNSESyncStateMixin:
    async def sync_live_state(
        self,
        force: bool = False,
        market_prices: dict[str, float] | None = None,
    ) -> PortfolioSummary:
        now_ict = datetime.now(tz=ICT_TZ)
        if market_prices:
            for k, v in market_prices.items():
                if v > 0:
                    self._latest_prices[k.upper()] = v
        if not self.has_credentials():
            return self.get_portfolio_summary(market_prices=market_prices, as_of=now_ict)
        if (
            not force
            and self._last_portfolio is not None
            and self._last_sync_at is not None
            and (now_ict - self._last_sync_at).total_seconds() < 3.0
        ):
            return self._last_portfolio
        try:
            acc_no = await self.ensure_account_discovered()
            bal_res, pos_res, ord_res = await asyncio.gather(
                self._request_dnse("GET", f"/accounts/{acc_no}/balances"),
                self._request_dnse("GET", f"/accounts/{acc_no}/positions?marketType=STOCK"),
                self._request_dnse(
                    "GET",
                    f"/accounts/{acc_no}/orders?marketType=STOCK&orderCategory=NORMAL&pageIndex=0&pageSize=50",
                ),
            )
            stock_bal = bal_res.get("stock", bal_res) if isinstance(bal_res, dict) else {}
            if not isinstance(stock_bal, dict):
                stock_bal = {}
            raw_avail_cash = float(
                stock_bal.get("availableCash")
                if stock_bal.get("availableCash") is not None
                else stock_bal.get("withdrawableCash", 0.0)
            )
            secure_amt = float(stock_bal.get("secureAmount") or 0.0)
            self._order_secured_vnd = float(stock_bal.get("orderSecured") or 0.0)
            self._total_cash_vnd = float(
                stock_bal.get("totalCash")
                if stock_bal.get("totalCash") is not None
                else max(0.0, raw_avail_cash - secure_amt)
            )
            if secure_amt > 0 or stock_bal.get("totalCash") is not None:
                net_after_secure = max(0.0, raw_avail_cash - secure_amt - self._order_secured_vnd)
                self._available_cash_vnd = min(self._total_cash_vnd, net_after_secure)
            else:
                self._available_cash_vnd = raw_avail_cash
            self._total_debt_vnd = float(stock_bal.get("totalDebt") or 0.0)
            raw_positions = (
                pos_res.get("positions", [])
                if isinstance(pos_res, dict)
                else (pos_res if isinstance(pos_res, list) else [])
            )
            agg_by_sym: dict[str, dict[str, float]] = {}
            for item in raw_positions:
                if not isinstance(item, dict):
                    continue
                sym = str(item.get("symbol") or "").upper().strip()
                if not sym:
                    continue
                tot_q = int(float(item.get("totalQuantity") or item.get("openQuantity") or item.get("quantity") or 0))
                if tot_q <= 0:
                    continue
                explicit_sell = (
                    item.get("sellableQuantity")
                    if item.get("sellableQuantity") is not None
                    else (
                        item.get("tradableQuantity")
                        if item.get("tradableQuantity") is not None
                        else item.get("availableQuantity")
                    )
                )
                if explicit_sell is not None:
                    sell_q = int(float(explicit_sell or 0))
                    t0_q = int(float(item.get("receivingT0") or item.get("t0Quantity") or item.get("pendingT0") or 0))
                    t1_q = int(float(item.get("receivingT1") or item.get("t1Quantity") or item.get("pendingT1") or 0))
                    t2_q = int(
                        float(
                            item.get("receivingT2")
                            or item.get("t2Quantity")
                            or item.get("pendingT2")
                            or max(0, tot_q - sell_q - t0_q - t1_q)
                        )
                    )
                elif item.get("createdDate"):
                    pos_dt = _parse_dnse_datetime(item.get("createdDate"), now_ict)
                    st_stage = classify_lot_settlement(pos_dt.date(), now_ict)
                    if st_stage == SettlementStage.SELLABLE:
                        trd_q = item.get("tradeQuantity")
                        sell_q = min(tot_q, int(float(trd_q if trd_q is not None else tot_q)))
                        t0_q, t1_q, t2_q = 0, 0, max(0, tot_q - sell_q)
                    elif st_stage == SettlementStage.PENDING_T0:
                        sell_q, t0_q, t1_q, t2_q = 0, tot_q, 0, 0
                    elif st_stage == SettlementStage.PENDING_T1:
                        sell_q, t0_q, t1_q, t2_q = 0, 0, tot_q, 0
                    else:
                        sell_q, t0_q, t1_q, t2_q = 0, 0, 0, tot_q
                else:
                    sell_q = min(tot_q, int(float(item.get("tradeQuantity") or 0)))
                    t0_q, t1_q, t2_q = 0, 0, max(0, tot_q - sell_q)
                raw_cost_px = _normalize_stock_price_vnd(
                    item.get("costPrice") or item.get("averagePrice") or item.get("avgPrice") or 0.0
                )
                be_px = _normalize_stock_price_vnd(item.get("breakEvenPrice") or 0.0)
                cost_px = be_px if be_px > 0 else raw_cost_px
                mkt_px = _normalize_stock_price_vnd(
                    item.get("marketPrice") or item.get("currentPrice") or self._latest_prices.get(sym, cost_px)
                )
                bucket = agg_by_sym.setdefault(
                    sym,
                    {
                        "total_qty": 0.0,
                        "sellable_qty": 0.0,
                        "t0": 0.0,
                        "t1": 0.0,
                        "t2": 0.0,
                        "cost_notional": 0.0,
                        "raw_cost_notional": 0.0,
                        "mkt_px": mkt_px,
                    },
                )
                bucket["total_qty"] += tot_q
                bucket["sellable_qty"] += sell_q
                bucket["t0"] += t0_q
                bucket["t1"] += t1_q
                bucket["t2"] += t2_q
                bucket["cost_notional"] += tot_q * cost_px
                bucket["raw_cost_notional"] += tot_q * (raw_cost_px if raw_cost_px > 0 else cost_px)
                if mkt_px > 0:
                    bucket["mkt_px"] = mkt_px
            rt_board = await self._fetch_realtime_board_prices(list(agg_by_sym.keys())) if agg_by_sym else {}
            srv_stop_map: dict[str, float] = {}
            for st_ord in getattr(self, "_last_stop_orders", []) or []:
                if (
                    st_ord.side == OrderSide.SELL
                    and st_ord.condition_operator == "<="
                    and str(st_ord.status).lower() in ("new", "pending", "pendingnew")
                ):
                    s_k = st_ord.symbol.upper()
                    srv_stop_map[s_k] = max(srv_stop_map.get(s_k, 0.0), float(st_ord.stop_price_vnd))
            holdings: list[TickerHoldingBreakdown] = []
            rebuilt_lots: list[SettlementLot] = []
            total_mkt_val = 0.0
            total_cost_val = 0.0
            for sym, b in sorted(agg_by_sym.items()):
                tot_i = int(b["total_qty"])
                sell_i = min(tot_i, int(b["sellable_qty"]))
                t0_i = int(b["t0"])
                t1_i = int(b["t1"])
                t2_i = max(0, tot_i - sell_i - t0_i - t1_i) if int(b["t2"]) == 0 else int(b["t2"])
                avg_c = (b["cost_notional"] / tot_i) if tot_i > 0 else 0.0
                live_override = rt_board.get(sym, 0.0)
                if live_override <= 0 and market_prices and market_prices.get(sym, 0.0) > 0:
                    live_override = float(market_prices[sym])
                mkt_p = live_override if live_override > 0 else (b["mkt_px"] if b["mkt_px"] > 0 else self._latest_prices.get(sym, avg_c))
                m_val = tot_i * mkt_p
                u_pnl = m_val - (tot_i * avg_c)
                u_pct = (u_pnl / (tot_i * avg_c)) if (tot_i * avg_c) > 0 else 0.0
                exch = resolve_symbol_exchange(sym)
                holdings.append(
                    TickerHoldingBreakdown(
                        symbol=sym,
                        exchange=exch,
                        pending_t0=t0_i,
                        pending_t1=t1_i,
                        pending_t2=t2_i,
                        sellable_qty=sell_i,
                        total_qty=tot_i,
                        avg_cost_vnd=round(avg_c, 2),
                        market_price_vnd=round(mkt_p, 2),
                        market_value_vnd=round(m_val, 2),
                        unrealized_pnl_vnd=round(u_pnl, 2),
                        unrealized_pnl_pct=round(u_pct, 4),
                        active_stop_loss_vnd=srv_stop_map.get(sym, round(avg_c * 0.94, 0) if avg_c > 0 else None),
                        active_take_profit_vnd=round(avg_c * 1.15, 0) if avg_c > 0 else None,
                    )
                )
                total_mkt_val += m_val
                total_cost_val += tot_i * avg_c
                if sell_i > 0:
                    settled_dt = now_ict - timedelta(days=7)
                    rebuilt_lots.append(
                        SettlementLot(
                            lot_id=f"DNSE-SELLABLE-{sym}",
                            symbol=sym,
                            exchange=exch,
                            buy_order_id=f"DNSE-{sym}",
                            quantity_initial=sell_i,
                            quantity_remaining=sell_i,
                            buy_price_vnd=max(1.0, avg_c or mkt_p or 10_000.0),
                            trade_date=settled_dt.date(),
                            buy_timestamp=settled_dt,
                        )
                    )
                unsettled_i = max(0, tot_i - sell_i)
                if unsettled_i > 0:
                    rebuilt_lots.append(
                        SettlementLot(
                            lot_id=f"DNSE-PENDING-{sym}",
                            symbol=sym,
                            exchange=exch,
                            buy_order_id=f"DNSE-P-{sym}",
                            quantity_initial=unsettled_i,
                            quantity_remaining=unsettled_i,
                            buy_price_vnd=max(1.0, avg_c or mkt_p or 10_000.0),
                            trade_date=now_ict.date(),
                            buy_timestamp=now_ict,
                        )
                    )
            self._settlement_book = SettlementBook(lots=rebuilt_lots)
            raw_orders = (
                ord_res.get("orders", [])
                if isinstance(ord_res, dict)
                else (ord_res if isinstance(ord_res, list) else [])
            )
            mapped_orders: list[OrderRecord] = []
            for ord_item in raw_orders:
                if not isinstance(ord_item, dict):
                    continue
                o_sym = str(ord_item.get("symbol") or "").upper().strip()
                if not o_sym:
                    continue
                o_id = str(ord_item.get("id") or f"DNSE-{uuid.uuid4().hex[:8]}")
                raw_side = str(ord_item.get("side") or "NB").upper()
                o_side = OrderSide.BUY if raw_side == "NB" else OrderSide.SELL
                raw_type = str(ord_item.get("orderType") or "LO").upper()
                o_type = OrderType(raw_type) if raw_type in ("LO", "MP", "ATO", "ATC") else OrderType.LO
                o_qty = max(1, int(float(ord_item.get("quantity") or 1)))
                req_px = max(1.0, _normalize_stock_price_vnd(ord_item.get("price") or 10_000.0))
                fill_px_raw = _normalize_stock_price_vnd(
                    ord_item.get("averagePrice") or ord_item.get("matchedPrice") or 0.0
                )
                raw_st = str(ord_item.get("orderStatus") or "Pending")
                mapped_st = _map_dnse_order_status(raw_st)
                c_dt = _parse_dnse_datetime(ord_item.get("createdDate"), now_ict)
                m_dt = _parse_dnse_datetime(ord_item.get("modifiedDate"), c_dt)
                err_note = str(ord_item.get("error") or ord_item.get("rejectReason") or "").strip()
                reason_txt = f"DNSE #{o_id} ({raw_st})" + (f" · {err_note}" if err_note else "")
                mapped_orders.append(
                    OrderRecord(
                        order_id=o_id,
                        client_order_id=f"DNSE-{o_id}",
                        symbol=o_sym,
                        exchange=resolve_symbol_exchange(o_sym),
                        side=o_side,
                        order_type=o_type,
                        quantity=o_qty,
                        requested_price_vnd=req_px,
                        fill_price_vnd=fill_px_raw if fill_px_raw > 0 else (req_px if mapped_st == OrderStatus.FILLED else None),
                        fee_vnd=float(ord_item.get("fee") or 0.0),
                        tax_vnd=float(ord_item.get("tax") or 0.0),
                        slippage_vnd=0.0,
                        status=mapped_st,
                        mode=self.mode_name,
                        reason=reason_txt,
                        created_at=c_dt,
                        updated_at=m_dt,
                    )
                )
            self._last_orders = mapped_orders
            if self.state_store is not None and self._order_secured_vnd <= 0:
                mapped_ids = {m.order_id for m in mapped_orders}
                for loc_o in self.state_store.list_orders(limit=25):
                    if loc_o.mode == self.mode_name and loc_o.status == OrderStatus.PENDING and loc_o.order_id not in mapped_ids:
                        h_match = next((h for h in holdings if h.symbol == loc_o.symbol and h.total_qty >= loc_o.quantity), None)
                        if h_match is not None and loc_o.side == OrderSide.BUY:
                            filled_loc = loc_o.model_copy(
                                update={
                                    "status": OrderStatus.FILLED,
                                    "fill_price_vnd": h_match.avg_cost_vnd,
                                    "reason": f"ĐÃ KHỚP THẬT TRÊN ENTRADE X (#{loc_o.order_id} @ {h_match.avg_cost_vnd:,.0f}đ)",
                                    "updated_at": now_ict,
                                }
                            )
                            self.state_store.save_order(filled_loc)
            explicit_nav = float(stock_bal.get("netAssetValue") or 0.0)
            computed_nav = max(0.0, self._total_cash_vnd + total_mkt_val - self._total_debt_vnd)
            nav_vnd = explicit_nav if explicit_nav > 0 else computed_nav
            dd_pct = 0.0
            exec_mode = ExecutionMode(self.settings.execution_mode)
            kill_active = False
            kill_reason = ""
            high_water = nav_vnd
            if self.risk_manager is not None:
                dd_pct, _ = self.risk_manager.update_intraday_nav(nav_vnd, as_of=now_ict)
                exec_mode = self.risk_manager.config.execution_mode
                kill_active = self.risk_manager.kill_switch_active
                kill_reason = self.risk_manager.kill_switch_reason
                high_water = self.risk_manager.day_high_nav_vnd
            unreal_pnl = total_mkt_val - total_cost_val
            unreal_pct = (unreal_pnl / total_cost_val * 100.0) if total_cost_val > 0 else 0.0
            exposure_pct = (total_mkt_val / nav_vnd * 100.0) if nav_vnd > 0 else 0.0
            summary = PortfolioSummary(
                as_of=now_ict,
                nav_vnd=round(nav_vnd, 2),
                cash_vnd=round(self._available_cash_vnd, 2),
                market_value_vnd=round(total_mkt_val, 2),
                unrealized_pnl_vnd=round(unreal_pnl, 2),
                unrealized_pnl_pct=round(unreal_pct, 3),
                daily_drawdown_pct=round(dd_pct * 100.0, 3),
                high_water_nav_vnd=round(high_water, 2),
                total_exposure_pct=round(exposure_pct, 2),
                execution_mode=exec_mode,
                kill_switch_active=kill_active,
                kill_switch_reason=kill_reason,
                holdings=holdings,
            )
            self._last_portfolio = summary
            self._last_sync_at = now_ict
            self._connected = True
            self._last_error = ""
            return summary
        except Exception as exc:
            self._last_error = str(exc)
            return self.get_portfolio_summary(market_prices=market_prices, as_of=now_ict)
    def get_portfolio_summary(
        self,
        market_prices: dict[str, float] | None = None,
        as_of: datetime | None = None,
    ) -> PortfolioSummary:
        if market_prices:
            for k, v in market_prices.items():
                if v > 0:
                    self._latest_prices[k.upper()] = v
        if self._last_portfolio is not None:
            exec_mode = (
                self.risk_manager.config.execution_mode
                if self.risk_manager is not None
                else ExecutionMode(self.settings.execution_mode)
            )
            kill_active = self.risk_manager.kill_switch_active if self.risk_manager is not None else False
            kill_reason = self.risk_manager.kill_switch_reason if self.risk_manager is not None else ""
            return self._last_portfolio.model_copy(
                update={
                    "execution_mode": exec_mode,
                    "kill_switch_active": kill_active,
                    "kill_switch_reason": kill_reason,
                }
            )
        eval_ts = to_ict(as_of or datetime.now(tz=ICT_TZ))
        return PortfolioSummary(
            as_of=eval_ts,
            nav_vnd=self._total_cash_vnd,
            cash_vnd=self._available_cash_vnd,
            market_value_vnd=0.0,
            unrealized_pnl_vnd=0.0,
            unrealized_pnl_pct=0.0,
            daily_drawdown_pct=0.0,
            high_water_nav_vnd=self._total_cash_vnd,
            total_exposure_pct=0.0,
            execution_mode=(
                self.risk_manager.config.execution_mode
                if self.risk_manager is not None
                else ExecutionMode(self.settings.execution_mode)
            ),
            kill_switch_active=(
                self.risk_manager.kill_switch_active
                if self.risk_manager is not None
                else not self.settings.live_trading_enabled
            ),
            kill_switch_reason=(
                self.risk_manager.kill_switch_reason
                if self.risk_manager is not None
                else ("LIVE_TRADING_ENABLED=false" if not self.settings.live_trading_enabled else "")
            ),
            holdings=[],
        )
    def get_orders(self, limit: int = 100) -> list[OrderRecord]:
        return self._last_orders[:limit]
    async def evaluate_protective_exits(self, bar: OHLCVBar, atr_vnd: float | None = None) -> OrderRecord | None:
        return None
    def reset_account(self, initial_cash_vnd: float | None = None) -> PortfolioSummary:
        return self.get_portfolio_summary()
