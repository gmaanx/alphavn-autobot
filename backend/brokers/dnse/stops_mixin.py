import asyncio
import base64
from datetime import datetime, timedelta, timezone
from email.utils import formatdate
import hashlib
import hmac
import json
from typing import Any, Literal
from urllib.parse import quote
import uuid

import httpx
from pydantic import BaseModel

from backend.alerts.ntfy_client import NtfyAlertClient
from backend.brokers.base import BrokerAdapter
from backend.brokers.dnse.krx_stream import DNSEKRXMarketStream
from backend.brokers.dnse.odd_lot_exit import (
    ClientOddLotExitDecision,
    ClientOddLotExitEngine,
    enforce_g1_new_buy_quantity,
    split_sellable_quantities,
)
from backend.config import Settings
from backend.core.database import SQLiteStateStore
from backend.core.models import (
    Exchange,
    ExecutionMode,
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
from backend.core.vn_rules import ICT_TZ, SettlementBook, to_ict
from backend.data.vnstock_service import resolve_symbol_exchange
from backend.risk.manager import HardRiskManager

DNSE_DEFAULT_BASE_URL = "https://openapi.dnse.com.vn"
DNSE_DEFAULT_API_VERSION = "2026-07-23"

from backend.brokers.dnse.auth_signing import (
    DNSEStopOrderRecord,
    _normalize_stock_price_vnd,
    _parse_dnse_datetime,
    format_dnse_error_vi,
)


class DNSEStopsMixin:
    async def fetch_stop_orders(self) -> list[DNSEStopOrderRecord]:
        if not self.has_credentials():
            return []
        try:
            acc_no = await self.ensure_account_discovered()
            res = await self._request_dnse(
                "GET",
                f"/accounts/{acc_no}/orders?marketType=STOCK&orderCategory=STOP&pageIndex=0&pageSize=50",
            )
            raw_list = (
                res.get("orders", [])
                if isinstance(res, dict)
                else (res if isinstance(res, list) else [])
            )
            now_ict = datetime.now(tz=ICT_TZ)
            parsed: list[DNSEStopOrderRecord] = []
            for item in raw_list:
                if not isinstance(item, dict):
                    continue
                sym = str(item.get("symbol") or "").upper().strip()
                if not sym:
                    continue
                raw_op = str(item.get("conditionOperator") or "<=").strip()
                op_val: Literal["<=", ">="] = ">=" if raw_op == ">=" else "<="
                raw_side = str(item.get("side") or "NS").upper()
                parsed.append(
                    DNSEStopOrderRecord(
                        order_id=str(item.get("id") or ""),
                        symbol=sym,
                        side=OrderSide.BUY if raw_side == "NB" else OrderSide.SELL,
                        quantity=max(1, int(float(item.get("quantity") or 1))),
                        stop_price_vnd=_normalize_stock_price_vnd(item.get("stopPrice") or 0.0),
                        order_price_vnd=_normalize_stock_price_vnd(item.get("price") or 0.0),
                        condition_operator=op_val,
                        status=str(item.get("orderStatus") or "new"),
                        duration_date_time=str(item.get("durationDateTime") or ""),
                        created_at=_parse_dnse_datetime(item.get("createdDate"), now_ict),
                    )
                )
            self._last_stop_orders = parsed
            return parsed
        except Exception:
            return self._last_stop_orders

    async def submit_stop_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: int,
        stop_price_vnd: float,
        order_price_vnd: float,
        condition_operator: Literal["<=", ">="],
        valid_days: int = 20,
        reason: str = "BAO_VE_SERVER_DNSE",
        avg_cost_vnd: float = 0.0,
    ) -> DNSEStopOrderRecord:
        self.assert_live_trading_unlocked()
        if not self.has_valid_trading_token():
            raise PermissionError(
                "Chưa mở khóa OTP giao dịch (8 tiếng). Vui lòng nhập mã OTP trước khi cài lệnh điều kiện STOP."
            )
        sym = symbol.upper().strip()
        acc_no = await self.ensure_account_discovered()
        loan_pkg_id = await self.resolve_cash_loan_package_id(sym)
        now_ict = datetime.now(tz=ICT_TZ)
        expiry_dt = (now_ict + timedelta(days=max(1, min(30, valid_days)))).replace(
            hour=14,
            minute=30,
            second=0,
            microsecond=0,
        )
        expiry_iso = expiry_dt.strftime("%Y-%m-%dT14:30:00.000+07:00")
        payload: dict[str, Any] = {
            "symbol": sym,
            "side": "NB" if side == OrderSide.BUY else "NS",
            "orderType": "LO",
            "price": int(round(order_price_vnd)),
            "quantity": int(quantity),
            "loanPackageId": int(loan_pkg_id),
            "stopPrice": int(round(stop_price_vnd)),
            "conditionOperator": condition_operator,
            "durationType": "GTD",
            "durationDateTime": expiry_iso,
        }
        data = await self._request_dnse(
            method="POST",
            path_with_query=f"/accounts/{acc_no}/orders?marketType=STOCK&orderCategory=STOP",
            body_payload=payload,
            include_trading_token=True,
        )
        stop_id = str(data.get("id") or f"STOP-{uuid.uuid4().hex[:8].upper()}") if isinstance(data, dict) else f"STOP-{uuid.uuid4().hex[:8].upper()}"
        st_str = str(data.get("orderStatus") or "new") if isinstance(data, dict) else "new"
        rec = DNSEStopOrderRecord(
            order_id=stop_id,
            symbol=sym,
            side=side,
            quantity=int(quantity),
            stop_price_vnd=round(stop_price_vnd, 0),
            order_price_vnd=round(order_price_vnd, 0),
            condition_operator=condition_operator,
            status=st_str,
            duration_date_time=expiry_iso,
            created_at=now_ict,
        )
        if self.state_store is not None:
            self.state_store.log_audit(
                category="DNSE_SERVER_STOP_ARMED",
                severity="INFO",
                message=(
                    f"ĐÃ CÀI LỆNH BẢO VỆ TRÊN SERVER DNSE #{stop_id}: {side.value} {quantity} cp {sym} "
                    f"khi giá {condition_operator} {stop_price_vnd:,.0f}đ (Giá đặt LO {order_price_vnd:,.0f}đ · {reason})"
                ),
                payload=rec.model_dump(mode="json"),
                timestamp=now_ict,
            )
        if self.alert_client is not None:
            eff_cost = float(avg_cost_vnd or 0.0)
            if eff_cost <= 0.0:
                last_port = getattr(self, "_last_portfolio", None)
                if last_port is not None:
                    for h_it in getattr(last_port, "holdings", []) or []:
                        if str(h_it.symbol).upper() == sym:
                            eff_cost = float(h_it.avg_cost_vnd or 0.0)
                            break
            is_profit_lock = bool(
                side == OrderSide.SELL
                and condition_operator == "<="
                and eff_cost > 0.0
                and stop_price_vnd > eff_cost * 1.003
            )
            if is_profit_lock:
                est_net_vnd = int(quantity) * ((order_price_vnd * 0.9984) - (eff_cost * 1.0003))
                est_net_pct = (((order_price_vnd * 0.9984) - (eff_cost * 1.0003)) / eff_cost) * 100.0
                title_vi = f"🔒 Đã nâng chốt chặn KHÓA LÃI trên server DNSE: {sym}"
                label_vi = f"KHÓA LÃI TỰ ĐỘNG (Bảo toàn tối thiểu +{max(0.0, est_net_vnd):,.0f} đ / {est_net_pct:+.2f}%)"
            else:
                title_vi = f"Đã cài lệnh bảo vệ trên server DNSE: {sym}"
                label_vi = (
                    "BẢO VỆ VỐN TỰ ĐỘNG (SERVER DNSE)"
                    if (side == OrderSide.SELL and condition_operator == "<=")
                    else ("CHỐT LỜI TỰ ĐỘNG (SERVER DNSE)" if side == OrderSide.SELL else "MUA ĐÓN SÓNG (SERVER DNSE)")
                )
            alert_kv = f"v272_stop_alert_px:{sym}:{side.value}:{condition_operator}"
            px_tag = str(int(round(stop_price_vnd)))
            already_sent = (self.state_store.get_kv(alert_kv) == px_tag) if self.state_store is not None else False
            if not already_sent:
                if self.state_store is not None:
                    self.state_store.set_kv(alert_kv, px_tag)
                await self.alert_client.send_raw(
                    title=title_vi,
                    body=(
                        f"• Loại lệnh: {label_vi} (#{stop_id})\n"
                        f"• Khi giá {sym} {condition_operator} {stop_price_vnd:,.0f} đ/cp -> DNSE tự đặt {side.value} {quantity} cp @ {order_price_vnd:,.0f} đ\n"
                        f"• Hiệu lực tới: {expiry_iso[:10]} (Chạy trực tiếp trên máy chủ DNSE kể cả khi bạn tắt máy tính!)"
                    ),
                    priority="default",
                    tags=["shield", sym.lower()],
                    category="SERVER_STOP_ALERT",
                )
        await self.fetch_stop_orders()
        return rec

    async def cancel_stop_order(self, order_id: str) -> dict[str, Any]:
        self.assert_live_trading_unlocked()
        if not self.has_valid_trading_token():
            raise PermissionError("Chưa mở khóa OTP giao dịch (8 tiếng). Vui lòng nhập mã OTP trước khi hủy lệnh STOP.")
        acc_no = await self.ensure_account_discovered()
        clean_id = order_id.strip()
        data = await self._request_dnse(
            method="DELETE",
            path_with_query=f"/accounts/{acc_no}/orders/{clean_id}?marketType=STOCK&orderCategory=STOP",
            include_trading_token=True,
        )
        await self.fetch_stop_orders()
        return {"cancelled_stop_order_id": clean_id, "dnse_response": data}

    async def arm_protective_stop_with_g1_g4_split(
        self,
        symbol: str,
        sellable_qty: int,
        stop_price_vnd: float,
        exchange: Exchange = Exchange.HOSE,
        order_price_vnd: float | None = None,
        limit_price_vnd: float | None = None,
        valid_days: int = 20,
        avg_cost_vnd: float = 0.0,
        g1_last_price_vnd: float = 0.0,
        floor_price_vnd: float = 0.0,
        ceiling_price_vnd: float = 0.0,
        g4_bid_1_vnd: float = 0.0,
        g4_ask_1_vnd: float = 0.0,
        ema20_vnd: float = 0.0,
        now_ts: datetime | None = None,
        reason: str = "BAO_VE_SERVER_DNSE",
        force_odd_lot_exit: bool = False,
    ) -> dict[str, Any]:
        eval_ts = to_ict(now_ts or datetime.now(tz=ICT_TZ))
        g1_lot_qty, g4_odd_qty = split_sellable_quantities(sellable_qty)
        eff_order_px = float(order_price_vnd if order_price_vnd is not None else (limit_price_vnd if limit_price_vnd is not None else stop_price_vnd))
        stop_rec: DNSEStopOrderRecord | None = None
        odd_rec: OrderRecord | None = None
        odd_dec: ClientOddLotExitDecision | None = None

        if g1_lot_qty >= 100:
            stop_rec = await self.submit_stop_order(
                symbol=symbol,
                side=OrderSide.SELL,
                quantity=g1_lot_qty,
                stop_price_vnd=stop_price_vnd,
                order_price_vnd=eff_order_px,
                condition_operator="<=",
                valid_days=valid_days,
                reason=reason,
            )

        if g4_odd_qty > 0 and g1_last_price_vnd > 0.0:
            odd_dec = self.odd_lot_exit_engine.evaluate_odd_lot_exit(
                symbol=symbol,
                exchange=exchange,
                g4_odd_qty=g4_odd_qty,
                now_ts=eval_ts,
                avg_cost_vnd=avg_cost_vnd or g1_last_price_vnd,
                g1_last_price_vnd=g1_last_price_vnd,
                floor_price_vnd=floor_price_vnd,
                ceiling_price_vnd=ceiling_price_vnd,
                g4_bid_1_vnd=g4_bid_1_vnd,
                g4_ask_1_vnd=g4_ask_1_vnd,
                ema20_vnd=ema20_vnd or g1_last_price_vnd,
                stop_loss_vnd=stop_price_vnd,
                drain_legacy_odd_lots=self.settings.drain_legacy_odd_lots,
                force_exit_signal=force_odd_lot_exit,
            )
            if odd_dec.should_submit_sell:
                req = self.odd_lot_exit_engine.build_odd_lot_sell_request(
                    decision=odd_dec,
                    reference_price_vnd=g1_last_price_vnd,
                    now_ts=eval_ts,
                )
                odd_rec = await self.submit_order(req)

        return {
            "symbol": symbol.upper().strip(),
            "g1_lot_qty": g1_lot_qty,
            "g4_odd_qty": g4_odd_qty,
            "server_stop_order": stop_rec,
            "odd_lot_order": odd_rec,
            "odd_lot_decision": odd_dec,
            "client_odd_lot_managed": bool(g4_odd_qty > 0),
        }

    async def list_stop_orders(self) -> list[DNSEStopOrderRecord]:
        return await self.fetch_stop_orders()
