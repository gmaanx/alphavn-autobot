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

from backend.brokers.dnse.auth_signing import _map_dnse_order_status, _normalize_stock_price_vnd, _parse_dnse_datetime, format_dnse_error_vi


class DNSEOrdersMixin:
    async def submit_order(self, order: OrderRequest) -> OrderRecord:
        eval_ts = to_ict(order.timestamp or datetime.now(tz=ICT_TZ))
        sym = order.symbol.upper().strip()

        if not self.settings.live_trading_enabled:
            return OrderRecord(
                order_id=f"DNSE-LOCKED-{uuid.uuid4().hex[:8].upper()}",
                client_order_id=f"AVN-{uuid.uuid4().hex[:8].upper()}",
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
                reason="LIVE_TRADING_ENABLED=false safety lock active",
                created_at=eval_ts,
                updated_at=eval_ts,
            )

        self.assert_live_trading_unlocked()

        if not self.has_valid_trading_token():
            locked_rec = OrderRecord(
                order_id=f"DNSE-OTP-{uuid.uuid4().hex[:8].upper()}",
                client_order_id=f"AVN-{uuid.uuid4().hex[:8].upper()}",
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
                reason="Chưa mở khóa OTP giao dịch (8 tiếng). Hãy nhập mã Smart OTP trên app Entrade X ở Bước 1 trước khi đặt lệnh thật!",
                created_at=eval_ts,
                updated_at=eval_ts,
            )
            if self.state_store is not None:
                self.state_store.log_audit(
                    category="DNSE_OTP_REQUIRED",
                    severity="WARNING",
                    message=f"Chặn gửi lệnh {order.side.value} {order.quantity} {sym}: Chưa mở khóa Trading Token 2FA.",
                    payload={"symbol": sym, "quantity": order.quantity},
                    timestamp=eval_ts,
                )
            return locked_rec

        is_manual_explicit_odd = bool(order.allow_odd_lot and order.reason == "LENH_TAY_THEO_NGAN_SACH")
        is_micro_auto_odd = bool(
            order.allow_odd_lot
            and order.reason.startswith("V23_MICRO_G4_")
            and self.state_store is not None
            and self.state_store.load_unified_state_v23().micro_capital_odd_lot_auto
        )
        if (
            order.side == OrderSide.BUY
            and not self.settings.allow_odd_lot_new_buy
            and not is_manual_explicit_odd
            and not is_micro_auto_odd
            and (order.quantity < 100 or order.quantity % 100 != 0)
        ):
            odd_blk = OrderRecord(
                order_id=f"DNSE-ODDBLK-{uuid.uuid4().hex[:8].upper()}",
                client_order_id=f"AVN-{uuid.uuid4().hex[:8].upper()}",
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
                reason="ODD_LOT_BUY_BLOCKED_V23: Khóa mua mới lô lẻ/hỗn hợp G4 — bắt buộc bội số chẵn 100 cổ phiếu bảng G1.",
                created_at=eval_ts,
                updated_at=eval_ts,
            )
            if self.state_store is not None:
                self.state_store.save_order(odd_blk)
            return odd_blk

        portfolio = await self.sync_live_state(force=True)
        limits = await self.fetch_symbol_price_limits_vnd(sym, odd_lot=(order.quantity < 100))
        validated_order = order
        if limits is not None:
            ref_px, floor_px, ceil_px = limits
            validated_order = order.model_copy(update={"reference_price_vnd": ref_px})
            if order.order_type == OrderType.LO and not (floor_px - 1e-6 <= order.price_vnd <= ceil_px + 1e-6):
                band_rec = OrderRecord(
                    order_id=f"DNSE-BAND-{uuid.uuid4().hex[:8].upper()}",
                    client_order_id=f"AVN-{uuid.uuid4().hex[:8].upper()}",
                    symbol=sym,
                    exchange=order.exchange,
                    side=order.side,
                    order_type=order.order_type,
                    quantity=order.quantity,
                    requested_price_vnd=order.price_vnd,
                    status=OrderStatus.REJECTED,
                    mode=self.mode_name,
                    reason=(
                        f"Giá đặt {order.price_vnd:,.0f}đ nằm ngoài biên độ trần–sàn hôm nay của {sym} "
                        f"({floor_px:,.0f}đ – {ceil_px:,.0f}đ)."
                    ),
                    created_at=eval_ts,
                    updated_at=eval_ts,
                )
                return band_rec

        if self.risk_manager is not None:
            sym_hold = next((h for h in portfolio.holdings if h.symbol == sym), None)
            sym_val = sym_hold.market_value_vnd if sym_hold else 0.0
            gate = self.risk_manager.validate_direct_order(
                order=validated_order,
                nav_vnd=portfolio.nav_vnd,
                cash_vnd=portfolio.cash_vnd,
                current_total_market_value_vnd=portfolio.market_value_vnd,
                current_symbol_market_value_vnd=sym_val,
                settlement_book=self._settlement_book,
                as_of=eval_ts,
            )
            if not gate.allowed:
                rej_rec = OrderRecord(
                    order_id=f"DNSE-RISK-{uuid.uuid4().hex[:8].upper()}",
                    client_order_id=f"AVN-{uuid.uuid4().hex[:8].upper()}",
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
                if self.state_store is not None:
                    self.state_store.save_order(rej_rec)
                    self.state_store.log_audit(
                        category="LIVE_ORDER_BLOCKED_RISK",
                        severity="WARNING",
                        message=f"Chặn lệnh thật {order.side.value} {order.quantity} {sym}: {gate.reason}",
                        payload=rej_rec.model_dump(mode="json"),
                        timestamp=eval_ts,
                    )
                return rej_rec

        try:
            acc_no = await self.ensure_account_discovered()
            loan_pkg_id = await self.resolve_cash_loan_package_id(sym)
            dnse_order_type = "MTL" if order.order_type == OrderType.MP else order.order_type.value
            dnse_price = int(round(order.price_vnd)) if dnse_order_type == "LO" else 0
            path = f"/accounts/{acc_no}/orders?marketType=STOCK&orderCategory=NORMAL"
            payload: dict[str, Any] = {
                "symbol": sym,
                "side": "NB" if order.side == OrderSide.BUY else "NS",
                "orderType": dnse_order_type,
                "price": dnse_price,
                "quantity": int(order.quantity),
                "loanPackageId": int(loan_pkg_id),
            }
            data = await self._request_dnse(
                method="POST",
                path_with_query=path,
                body_payload=payload,
                include_trading_token=True,
            )
        except Exception as exc:
            is_ambiguous = isinstance(
                exc,
                (TimeoutError, asyncio.TimeoutError, httpx.TimeoutException, httpx.TransportError, ConnectionError),
            )
            err_status = OrderStatus.UNKNOWN if is_ambiguous else OrderStatus.REJECTED
            err_prefix = "DNSE-UNK" if is_ambiguous else "DNSE-ERR"
            err_rec = OrderRecord(
                order_id=f"{err_prefix}-{uuid.uuid4().hex[:8].upper()}",
                client_order_id=f"AVN-{uuid.uuid4().hex[:8].upper()}",
                symbol=sym,
                exchange=order.exchange,
                side=order.side,
                order_type=order.order_type,
                quantity=order.quantity,
                requested_price_vnd=order.price_vnd,
                status=err_status,
                mode=self.mode_name,
                conviction_score=order.conviction_score,
                stop_loss_vnd=order.stop_loss_vnd,
                take_profit_vnd=order.take_profit_vnd,
                ai_decision=order.ai_decision,
                reason=(
                    f"UNKNOWN_ACK_RECONCILE_REQUIRED: {exc}"
                    if is_ambiguous
                    else str(exc)
                ),
                created_at=eval_ts,
                updated_at=eval_ts,
            )
            if is_ambiguous:
                self._last_orders = [err_rec, *self._last_orders][:100]
            if self.state_store is not None:
                self.state_store.save_order(err_rec)
                self.state_store.log_audit(
                    category="LIVE_ORDER_STATUS_UNKNOWN" if is_ambiguous else "LIVE_ORDER_REJECTED_EXCHANGE",
                    severity="WARNING" if is_ambiguous else "ERROR",
                    message=(
                        f"Mất xác nhận lệnh {order.side.value} {order.quantity} {sym} (UNKNOWN — cần đối soát): {exc}"
                        if is_ambiguous
                        else f"DNSE từ chối lệnh {order.side.value} {order.quantity} {sym}: {exc}"
                    ),
                    payload={"symbol": sym, "quantity": order.quantity, "price": order.price_vnd, "error": str(exc)},
                    timestamp=eval_ts,
                )
            return err_rec

        dnse_id = str(data.get("id") or f"DNSE-{uuid.uuid4().hex[:8].upper()}") if isinstance(data, dict) else f"DNSE-{uuid.uuid4().hex[:8].upper()}"
        raw_st = str(data.get("orderStatus") or "Pending") if isinstance(data, dict) else "Pending"
        mapped_status = _map_dnse_order_status(raw_st)

        live_rec = OrderRecord(
            order_id=dnse_id,
            client_order_id=f"AVN-{dnse_id}",
            symbol=sym,
            exchange=order.exchange,
            side=order.side,
            order_type=order.order_type,
            quantity=order.quantity,
            requested_price_vnd=order.price_vnd,
            fill_price_vnd=order.price_vnd if mapped_status == OrderStatus.FILLED else None,
            status=mapped_status,
            mode=self.mode_name,
            conviction_score=order.conviction_score,
            stop_loss_vnd=order.stop_loss_vnd,
            take_profit_vnd=order.take_profit_vnd,
            ai_decision=order.ai_decision,
            reason=f"Đã gửi lệnh thật lên Entrade X (#{dnse_id} · {raw_st} · Gói Tiền Mặt)",
            created_at=eval_ts,
            updated_at=eval_ts,
        )

        if self.state_store is not None:
            self.state_store.save_order(live_rec)
            self.state_store.log_audit(
                category="LIVE_ORDER_SUBMITTED",
                severity="INFO",
                message=(
                    f"ĐÃ ĐẶT LỆNH THẬT DNSE #{dnse_id}: {order.side.value} {order.quantity} cp {sym} "
                    f"@ {order.price_vnd:,.0f}đ ({raw_st})"
                ),
                payload=live_rec.model_dump(mode="json"),
                timestamp=eval_ts,
            )

        if self.alert_client is not None:
            await self.alert_client.notify_order_fill(
                symbol=sym,
                side=f"LIVE_{order.side.value}",
                quantity=order.quantity,
                fill_price_vnd=order.price_vnd,
                stop_loss_vnd=order.stop_loss_vnd,
                conviction_score=order.conviction_score,
                ai_decision=order.ai_decision,
                top_red_flag=order.reason,
                take_profit_vnd=order.take_profit_vnd,
                order_id=dnse_id,
            )

        await self.sync_live_state(force=True)
        return live_rec

    async def cancel_order(self, order_id: str) -> dict[str, Any]:
        self.assert_live_trading_unlocked()
        if not self.has_valid_trading_token():
            raise PermissionError("Chưa mở khóa OTP giao dịch (8 tiếng). Vui lòng nhập mã OTP trước khi hủy lệnh.")
        acc_no = await self.ensure_account_discovered()
        clean_id = order_id.strip()
        data = await self._request_dnse(
            method="DELETE",
            path_with_query=f"/accounts/{acc_no}/orders/{clean_id}?marketType=STOCK&orderCategory=NORMAL",
            include_trading_token=True,
        )
        if self.state_store is not None:
            self.state_store.log_audit(
                category="LIVE_ORDER_CANCEL_REQUESTED",
                severity="INFO",
                message=f"Đã gửi yêu cầu hủy lệnh thật DNSE #{clean_id}",
                payload={"order_id": clean_id},
                timestamp=datetime.now(tz=ICT_TZ),
            )
        await self.sync_live_state(force=True)
        return {"cancelled_order_id": clean_id, "dnse_response": data}

    async def resolve_derivative_loan_package_id(self) -> int:
        acc_no = await self.ensure_account_discovered()
        data = await self._request_dnse("GET", f"/accounts/{acc_no}/loan-packages?marketType=DERIVATIVE")
        pkgs = data.get("loanPackages", []) if isinstance(data, dict) else []
        if isinstance(pkgs, list) and pkgs and isinstance(pkgs[0], dict):
            return int(pkgs[0]["id"])
        return 1306

    async def submit_derivative_order(
        self,
        symbol: str,
        side: Literal["LONG", "SHORT"],
        quantity: int = 1,
        price_points: float = 0.0,
        order_type: Literal["LO", "MTL"] = "LO",
    ) -> dict[str, Any]:
        self.assert_live_trading_unlocked()
        if not self.has_valid_trading_token():
            raise PermissionError("Chưa mở khóa OTP 8 tiếng. Vui lòng nhập OTP trên Telegram hoặc Web trước khi đánh Phái sinh!")
        acc_no = await self.ensure_account_discovered()
        pkg_id = await self.resolve_derivative_loan_package_id()
        sym = symbol.upper().strip()
        payload: dict[str, Any] = {
            "symbol": sym,
            "side": "NB" if side == "LONG" else "NS",
            "orderType": order_type,
            "price": round(float(price_points), 1) if order_type == "LO" else 0,
            "quantity": max(1, int(quantity)),
            "loanPackageId": int(pkg_id),
        }
        res = await self._request_dnse(
            method="POST",
            path_with_query=f"/accounts/{acc_no}/orders?marketType=DERIVATIVE&orderCategory=NORMAL",
            body_payload=payload,
            include_trading_token=True,
        )
        if self.state_store is not None:
            self.state_store.log_audit(
                category="DNSE_DERIVATIVE_ORDER",
                severity="INFO",
                message=f"Đã gửi lệnh Phái sinh {side} {quantity} HĐ {sym} @ {price_points:.1f}",
                payload={"symbol": sym, "side": side, "quantity": quantity, "price": price_points, "response": res},
                timestamp=datetime.now(tz=ICT_TZ),
            )
        return {"submitted": True, "symbol": sym, "side": side, "quantity": quantity, "price": price_points, "dnse_response": res}
