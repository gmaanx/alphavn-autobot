from datetime import datetime
import uuid

from backend.alerts.ntfy_client import NtfyAlertClient
from backend.brokers.base import BrokerAdapter
from backend.core.database import SQLiteStateStore
from backend.core.models import (
    FrictionConfig,
    OHLCVBar,
    OrderRecord,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    PortfolioSummary,
    SettlementLot,
    TickerHoldingBreakdown,
)
from backend.core.vn_rules import (
    ICT_TZ,
    SettlementBook,
    compute_execution_costs,
    round_price_to_tick,
    to_ict,
)
from backend.risk.manager import HardRiskManager


class PaperBroker(BrokerAdapter):
    def __init__(
        self,
        state_store: SQLiteStateStore,
        risk_manager: HardRiskManager,
        friction: FrictionConfig | None = None,
        alert_client: NtfyAlertClient | None = None,
    ) -> None:
        self.state_store = state_store
        self.risk_manager = risk_manager
        self.friction = friction or FrictionConfig()
        self.alert_client = alert_client
        self._settlement_book = SettlementBook(lots=self.state_store.load_open_lots())
        self._latest_prices: dict[str, float] = {}

    @property
    def mode_name(self) -> str:
        return "PAPER"

    @property
    def settlement_book(self) -> SettlementBook:
        return self._settlement_book

    def update_market_price(self, symbol: str, price_vnd: float) -> None:
        if price_vnd > 0:
            self._latest_prices[symbol.upper()] = price_vnd

    def get_portfolio_summary(
        self,
        market_prices: dict[str, float] | None = None,
        as_of: datetime | None = None,
    ) -> PortfolioSummary:
        eval_ts = to_ict(as_of or datetime.now(tz=ICT_TZ))
        merged_prices = dict(self._latest_prices)
        if market_prices:
            for k, v in market_prices.items():
                if v > 0:
                    merged_prices[k.upper()] = v

        cash_vnd = self.state_store.get_cash_balance()
        holdings: list[TickerHoldingBreakdown] = []
        total_market_value = 0.0
        total_cost_basis = 0.0

        for sym in self._settlement_book.symbols():
            mkt_px = merged_prices.get(sym, 0.0)
            breakdown = self._settlement_book.get_holding_breakdown(
                sym,
                as_of=eval_ts,
                market_price_vnd=mkt_px,
            )
            if breakdown.total_qty > 0:
                holdings.append(breakdown)
                total_market_value += breakdown.market_value_vnd
                total_cost_basis += breakdown.avg_cost_vnd * breakdown.total_qty

        nav_vnd = cash_vnd + total_market_value
        dd_pct, _ = self.risk_manager.update_intraday_nav(nav_vnd, as_of=eval_ts)
        unrealized_pnl = total_market_value - total_cost_basis
        unrealized_pct = (unrealized_pnl / total_cost_basis) if total_cost_basis > 0 else 0.0
        exposure_pct = (total_market_value / nav_vnd) if nav_vnd > 0 else 0.0

        return PortfolioSummary(
            as_of=eval_ts,
            nav_vnd=round(nav_vnd, 2),
            cash_vnd=round(cash_vnd, 2),
            market_value_vnd=round(total_market_value, 2),
            unrealized_pnl_vnd=round(unrealized_pnl, 2),
            unrealized_pnl_pct=round(unrealized_pct * 100.0, 3),
            daily_drawdown_pct=round(dd_pct * 100.0, 3),
            high_water_nav_vnd=round(self.risk_manager.day_high_nav_vnd, 2),
            total_exposure_pct=round(exposure_pct * 100.0, 2),
            execution_mode=self.risk_manager.config.execution_mode,
            kill_switch_active=self.risk_manager.kill_switch_active,
            kill_switch_reason=self.risk_manager.kill_switch_reason,
            holdings=holdings,
        )

    async def submit_order(self, order: OrderRequest) -> OrderRecord:
        eval_ts = to_ict(order.timestamp or datetime.now(tz=ICT_TZ))
        sym = order.symbol.upper()
        self.update_market_price(sym, order.price_vnd)
        portfolio = self.get_portfolio_summary(as_of=eval_ts)
        sym_holding = next((h for h in portfolio.holdings if h.symbol == sym), None)
        sym_mkt_val = sym_holding.market_value_vnd if sym_holding else 0.0

        gate = self.risk_manager.validate_direct_order(
            order=order,
            nav_vnd=portfolio.nav_vnd,
            cash_vnd=portfolio.cash_vnd,
            current_total_market_value_vnd=portfolio.market_value_vnd,
            current_symbol_market_value_vnd=sym_mkt_val,
            settlement_book=self._settlement_book,
            as_of=eval_ts,
        )
        order_id = f"ORD-{uuid.uuid4().hex[:10].upper()}"
        client_id = f"AVN-{uuid.uuid4().hex[:8].upper()}"

        if not gate.allowed:
            rejected_rec = OrderRecord(
                order_id=order_id,
                client_order_id=client_id,
                symbol=sym,
                exchange=order.exchange,
                side=order.side,
                order_type=order.order_type,
                quantity=order.quantity,
                requested_price_vnd=order.price_vnd,
                status=OrderStatus.REJECTED,
                mode=self.mode_name,
                conviction_score=order.conviction_score,
                stop_loss_vnd=order.stop_loss_vnd,
                take_profit_vnd=order.take_profit_vnd,
                ai_decision=order.ai_decision,
                reason=gate.reason,
                created_at=eval_ts,
                updated_at=eval_ts,
            )
            self.state_store.save_order(rejected_rec)
            self.state_store.log_audit(
                category="ORDER_REJECTED",
                severity="WARNING",
                message=f"Rejected {order.side.value} {order.quantity} {sym}: {gate.reason}",
                payload=rejected_rec.model_dump(mode="json"),
                timestamp=eval_ts,
            )
            return rejected_rec

        costs = compute_execution_costs(
            side=order.side,
            raw_price_vnd=order.price_vnd,
            quantity=order.quantity,
            exchange=order.exchange,
            friction=self.friction,
            reference_price_vnd=order.reference_price_vnd,
        )

        if order.side == OrderSide.BUY:
            lot = SettlementLot(
                lot_id=f"LOT-{uuid.uuid4().hex[:10].upper()}",
                symbol=sym,
                exchange=order.exchange,
                buy_order_id=order_id,
                quantity_initial=order.quantity,
                quantity_remaining=order.quantity,
                buy_price_vnd=costs.effective_price_vnd,
                trade_date=eval_ts.date(),
                buy_timestamp=eval_ts,
                stop_loss_vnd=order.stop_loss_vnd,
                trailing_tp_vnd=order.take_profit_vnd,
            )
            self._settlement_book.add_buy_lot(lot)
            self.state_store.upsert_lot(lot)
            self.state_store.append_cash_entry(
                entry_type="BUY_FILL",
                amount_vnd=costs.net_cash_flow_vnd,
                reference_id=order_id,
                note=f"BUY {order.quantity} {sym} @ {costs.effective_price_vnd:,.0f}",
                timestamp=eval_ts,
            )
        else:
            self._settlement_book.consume_sell_lots_fifo(
                sym,
                order.quantity,
                as_of=eval_ts,
                allow_odd_lot=order.allow_odd_lot,
            )
            for updated_lot in self._settlement_book._lots_by_symbol.get(sym, []):
                self.state_store.upsert_lot(updated_lot)
            self.state_store.append_cash_entry(
                entry_type="SELL_FILL",
                amount_vnd=costs.net_cash_flow_vnd,
                reference_id=order_id,
                note=f"SELL {order.quantity} {sym} @ {costs.effective_price_vnd:,.0f}",
                timestamp=eval_ts,
            )

        filled_rec = OrderRecord(
            order_id=order_id,
            client_order_id=client_id,
            symbol=sym,
            exchange=order.exchange,
            side=order.side,
            order_type=order.order_type,
            quantity=order.quantity,
            requested_price_vnd=order.price_vnd,
            fill_price_vnd=costs.effective_price_vnd,
            fee_vnd=round(costs.fee_vnd, 2),
            tax_vnd=round(costs.tax_vnd, 2),
            slippage_vnd=round(costs.slippage_vnd, 2),
            status=OrderStatus.FILLED,
            mode=self.mode_name,
            conviction_score=order.conviction_score,
            stop_loss_vnd=order.stop_loss_vnd,
            take_profit_vnd=order.take_profit_vnd,
            ai_decision=order.ai_decision,
            reason=order.reason,
            created_at=eval_ts,
            updated_at=eval_ts,
        )
        self.state_store.save_order(filled_rec)
        self.state_store.log_audit(
            category="ORDER_FILLED",
            severity="INFO",
            message=f"Filled {order.side.value} {order.quantity} {sym} @ {costs.effective_price_vnd:,.0f} VND",
            payload=filled_rec.model_dump(mode="json"),
            timestamp=eval_ts,
        )

        if self.alert_client is not None:
            await self.alert_client.notify_order_fill(
                symbol=sym,
                side=order.side.value,
                quantity=order.quantity,
                fill_price_vnd=costs.effective_price_vnd,
                stop_loss_vnd=order.stop_loss_vnd,
                conviction_score=order.conviction_score,
                ai_decision=order.ai_decision,
            )

        return filled_rec

    async def evaluate_protective_exits(
        self,
        bar: OHLCVBar,
        atr_vnd: float | None = None,
    ) -> OrderRecord | None:
        sym = bar.symbol.upper()
        eval_ts = to_ict(bar.ts)
        self.update_market_price(sym, bar.close)

        holding = self._settlement_book.get_holding_breakdown(
            sym,
            as_of=eval_ts,
            market_price_vnd=bar.close,
            exchange=bar.exchange,
        )
        min_exit_qty = 1 if self.risk_manager.config.allow_odd_lot else 100
        if holding.sellable_qty < min_exit_qty:
            return None

        stop_px = holding.active_stop_loss_vnd
        tp_px = holding.active_take_profit_vnd

        trigger_px: float | None = None
        reason = ""
        if stop_px is not None and bar.low <= stop_px:
            trigger_px = min(bar.open, stop_px) if bar.open < stop_px else stop_px
            reason = "PROTECTIVE_STOP_LOSS"
        elif tp_px is not None and bar.high >= tp_px:
            trigger_px = max(bar.open, tp_px) if bar.open > tp_px else tp_px
            reason = "TRAILING_TAKE_PROFIT"

        if trigger_px is not None:
            exit_req = OrderRequest(
                symbol=sym,
                exchange=bar.exchange,
                side=OrderSide.SELL,
                order_type=OrderType.MP,
                quantity=holding.sellable_qty,
                price_vnd=round_price_to_tick(trigger_px, bar.exchange, direction="down"),
                bypass_session_filter=True,
                allow_odd_lot=holding.sellable_qty < 100 or self.risk_manager.config.allow_odd_lot,
                timestamp=eval_ts,
                reason=reason,
            )
            return await self.submit_order(exit_req)

        if atr_vnd is not None and atr_vnd > 0 and stop_px is not None:
            candidate_stop = round_price_to_tick(bar.close - 2.0 * atr_vnd, bar.exchange, direction="down")
            if candidate_stop > stop_px and candidate_stop < bar.close:
                self._settlement_book.update_stops(sym, stop_loss_vnd=candidate_stop)
                for lot in self._settlement_book._lots_by_symbol.get(sym, []):
                    if lot.quantity_remaining > 0:
                        self.state_store.upsert_lot(lot)
        return None

    def get_orders(self, limit: int = 100) -> list[OrderRecord]:
        return self.state_store.list_orders(limit=limit)

    def reset_account(self, initial_cash_vnd: float | None = None) -> PortfolioSummary:
        self.state_store.reset_paper_account(initial_cash_vnd=initial_cash_vnd)
        self._settlement_book = SettlementBook()
        self._latest_prices.clear()
        self.risk_manager.reset_kill_switch(current_nav_vnd=self.state_store.get_cash_balance())
        return self.get_portfolio_summary()
