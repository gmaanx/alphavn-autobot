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
    DNSEConnectionStatus,
    compute_dnse_openapi_signature,
    format_dnse_error_vi,
    normalize_dnse_base_url,
)
from backend.brokers.dnse.board_quotes_mixin import DNSEBoardQuotesMixin
from backend.brokers.dnse.market_otp_mixin import DNSEMarketOtpMixin
from backend.brokers.dnse.orders_mixin import DNSEOrdersMixin
from backend.brokers.dnse.stops_mixin import DNSEStopsMixin
from backend.brokers.dnse.sync_state_mixin import DNSESyncStateMixin


class DNSELightSpeedAdapter(
    DNSEMarketOtpMixin,
    DNSEBoardQuotesMixin,
    DNSESyncStateMixin,
    DNSEOrdersMixin,
    DNSEStopsMixin,
):
    def __init__(
        self,
        settings: Settings,
        state_store: SQLiteStateStore | None = None,
        risk_manager: HardRiskManager | None = None,
        friction: FrictionConfig | None = None,
        alert_client: NtfyAlertClient | None = None,
    ) -> None:
        self.settings = settings
        self.state_store = state_store
        self.risk_manager = risk_manager
        self.friction = friction or FrictionConfig()
        self.alert_client = alert_client
        self._settlement_book = SettlementBook()
        self._resolved_account_no: str = settings.dnse_account_no.strip()
        self._custody_code: str = ""
        self._investor_name: str = ""
        self._connected: bool = False
        self._available_cash_vnd: float = 0.0
        self._total_cash_vnd: float = 0.0
        self._order_secured_vnd: float = 0.0
        self._total_debt_vnd: float = 0.0
        self._trading_token: str = ""
        self._trading_token_expires_at: datetime | None = None
        self._cash_loan_package_cache: dict[str, int] = {}
        self._latest_prices: dict[str, float] = {}
        self._last_portfolio: PortfolioSummary | None = None
        self._last_orders: list[OrderRecord] = []
        self._last_stop_orders: list[DNSEStopOrderRecord] = []
        self._last_sync_at: datetime | None = None
        self._last_error: str = ""
        self.krx_stream = DNSEKRXMarketStream(wss_url=settings.dnse_krx_wss_url)
        self.odd_lot_exit_engine = ClientOddLotExitEngine()
        self._restore_persisted_trading_token()

    def _restore_persisted_trading_token(self) -> None:
        if self.state_store is None:
            return
        raw_saved = self.state_store.get_kv("dnse_trading_token_session")
        if not raw_saved:
            return
        try:
            parsed = json.loads(raw_saved)
            tok = str(parsed.get("token") or "").strip()
            exp_iso = str(parsed.get("expires_at") or "").strip()
            if tok and exp_iso:
                exp_dt = to_ict(datetime.fromisoformat(exp_iso))
                if datetime.now(tz=ICT_TZ) < exp_dt:
                    self._trading_token = tok
                    self._trading_token_expires_at = exp_dt
        except Exception:
            return

    @property
    def mode_name(self) -> str:
        return "DNSE_LIGHTSPEED_V2"

    @property
    def base_url(self) -> str:
        return normalize_dnse_base_url(self.settings.dnse_api_base_url)

    @property
    def settlement_book(self) -> SettlementBook:
        return self._settlement_book

    def has_credentials(self) -> bool:
        return bool(self.settings.dnse_api_key.strip() and self.settings.dnse_api_secret.strip())

    def has_valid_trading_token(self) -> bool:
        if not self._trading_token or self._trading_token_expires_at is None:
            return False
        return datetime.now(tz=ICT_TZ) < self._trading_token_expires_at

    def trading_token_minutes_remaining(self) -> int:
        if not self.has_valid_trading_token() or self._trading_token_expires_at is None:
            return 0
        delta_sec = (self._trading_token_expires_at - datetime.now(tz=ICT_TZ)).total_seconds()
        return max(0, int(delta_sec // 60))

    def set_trading_token(self, token: str, ttl_hours: float = 8.0) -> None:
        self._trading_token = token.strip()
        self._trading_token_expires_at = datetime.now(tz=ICT_TZ) + timedelta(hours=ttl_hours)
        if self.state_store is not None and self._trading_token_expires_at is not None:
            self.state_store.set_kv(
                "dnse_trading_token_session",
                json.dumps(
                    {
                        "token": self._trading_token,
                        "expires_at": self._trading_token_expires_at.isoformat(),
                    }
                ),
            )

    def clear_trading_token(self) -> None:
        self._trading_token = ""
        self._trading_token_expires_at = None
        if self.state_store is not None:
            self.state_store.set_kv("dnse_trading_token_session", "")

    def update_market_price(self, symbol: str, price_vnd: float) -> None:
        if price_vnd > 0:
            self._latest_prices[symbol.upper()] = price_vnd

    def get_connection_status(self) -> DNSEConnectionStatus:
        nav_val = self._last_portfolio.nav_vnd if self._last_portfolio else self._total_cash_vnd
        return DNSEConnectionStatus(
            configured=self.has_credentials(),
            live_trading_enabled=self.settings.live_trading_enabled,
            connected=self._connected,
            base_url=self.base_url,
            account_no=self._resolved_account_no,
            custody_code=self._custody_code,
            investor_name=self._investor_name,
            available_cash_vnd=round(self._available_cash_vnd, 0),
            total_cash_vnd=round(self._total_cash_vnd, 0),
            order_secured_vnd=round(self._order_secured_vnd, 0),
            nav_vnd=round(nav_val, 0),
            trading_token_active=self.has_valid_trading_token(),
            trading_token_expires_at=self._trading_token_expires_at if self.has_valid_trading_token() else None,
            trading_token_minutes_left=self.trading_token_minutes_remaining(),
            last_sync_at=self._last_sync_at,
            last_error=self._last_error,
        )

    def build_signed_headers(
        self,
        method: str,
        path: str,
        body_payload: dict[str, Any] | None = None,
        date_str: str | None = None,
        nonce: str | None = None,
        include_trading_token: bool = False,
    ) -> tuple[dict[str, str], str]:
        rfc_date = date_str or formatdate(usegmt=True)
        nonce_val = nonce or uuid.uuid4().hex
        serialized_body = json.dumps(body_payload, separators=(",", ":"), ensure_ascii=False) if body_payload is not None else ""
        x_sig = compute_dnse_openapi_signature(
            api_key=self.settings.dnse_api_key.strip(),
            api_secret=self.settings.dnse_api_secret.strip(),
            method=method,
            path=path,
            date_str=rfc_date,
            nonce=nonce_val,
            date_header="Date",
        )
        headers: dict[str, str] = {
            "x-api-key": self.settings.dnse_api_key.strip(),
            "Date": rfc_date,
            "X-Signature": x_sig,
            "version": DNSE_DEFAULT_API_VERSION,
        }
        if body_payload is not None:
            headers["Content-Type"] = "application/json"
        if include_trading_token and self.has_valid_trading_token():
            headers["trading-token"] = self._trading_token
        return headers, serialized_body

    def assert_live_trading_unlocked(self) -> None:
        if not self.settings.live_trading_enabled:
            raise PermissionError(
                "Hard safety lock engaged: LIVE_TRADING_ENABLED=false. "
                "DNSE LightSpeed V2 live order transmission is blocked."
            )
        if not self.has_credentials():
            raise ValueError("Thiếu DNSE_API_KEY hoặc DNSE_API_SECRET trong cấu hình .env")

    async def _request_dnse(
        self,
        method: str,
        path_with_query: str,
        body_payload: dict[str, Any] | None = None,
        include_trading_token: bool = False,
    ) -> Any:
        headers, serialized = self.build_signed_headers(
            method=method,
            path=path_with_query,
            body_payload=body_payload,
            include_trading_token=include_trading_token,
        )
        url = f"{self.base_url}{path_with_query}"
        content_bytes = serialized.encode("utf-8") if body_payload is not None else None
        async with httpx.AsyncClient(timeout=12.0) as client:
            try:
                resp = await client.request(
                    method=method.upper(),
                    url=url,
                    content=content_bytes,
                    headers=headers,
                )
            except httpx.TimeoutException as exc:
                raise RuntimeError(
                    f"Hết thời gian kết nối tới cổng DNSE ({self.base_url}) — tường lửa DNSE đang chặn kết nối từ IP máy chủ nước ngoài (chỉ cho phép IP Việt Nam)."
                ) from exc
            except httpx.RequestError as exc:
                detail_txt = str(exc) or type(exc).__name__
                raise RuntimeError(f"Lỗi mạng khi gọi DNSE ({self.base_url}): {detail_txt}") from exc
        if resp.status_code >= 400:
            try:
                err_json = resp.json()
            except ValueError:
                err_json = resp.text
            err_msg = format_dnse_error_vi(resp.status_code, err_json)
            if resp.status_code == 401:
                self.clear_trading_token()
            raise RuntimeError(err_msg)
        if not resp.content:
            return {}
        return resp.json()
