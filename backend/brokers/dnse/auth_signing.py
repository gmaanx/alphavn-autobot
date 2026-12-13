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


def normalize_dnse_base_url(raw_url: str) -> str:
    cleaned = (raw_url or "").strip().rstrip("/")
    if not cleaned or "services.entrade.com.vn" in cleaned:
        return DNSE_DEFAULT_BASE_URL
    return cleaned


def compute_dnse_hmac_signature(
    method: str,
    path: str,
    timestamp_ms: str,
    nonce: str,
    body_json: str,
    api_secret: str,
) -> str:
    body_digest = hashlib.sha256(body_json.encode("utf-8")).hexdigest()
    canonical = f"{method.upper()}\n{path}\n{timestamp_ms}\n{nonce}\n{body_digest}"
    return hmac.new(
        api_secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def compute_dnse_openapi_signature(
    api_key: str,
    api_secret: str,
    method: str,
    path: str,
    date_str: str,
    nonce: str,
    date_header: str = "Date",
) -> str:
    clean_path = path.split("?", 1)[0]
    header_key = date_header.lower()
    signing = f"(request-target): {method.lower()} {clean_path}\n{header_key}: {date_str}"
    if nonce:
        signing += f"\nnonce: {nonce}"
    digest = hmac.new(
        api_secret.encode("utf-8"),
        signing.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    encoded_sig = quote(base64.b64encode(digest).decode("ascii"), safe="")
    header_val = (
        f'Signature keyId="{api_key}",algorithm="hmac-sha256",'
        f'headers="(request-target) {header_key}",signature="{encoded_sig}"'
    )
    if nonce:
        header_val += f',nonce="{nonce}"'
    return header_val


def format_dnse_error_vi(status_code: int, raw_body: Any) -> str:
    code_str = ""
    msg_str = ""
    if isinstance(raw_body, dict):
        code_str = str(raw_body.get("code") or "")
        msg_str = str(raw_body.get("message") or raw_body.get("error") or "")
    else:
        msg_str = str(raw_body or "")

    low_msg = f"{code_str} {msg_str}".lower()
    if "email otp is not registered" in low_msg or "otptype is not registered" in low_msg:
        return (
            "Phương thức OTP chưa khớp với cài đặt tài khoản Entrade X của bạn "
            "(Hãy đổi sang Smart OTP lấy 6 số trên app Entrade X điện thoại hoặc Email OTP tương ứng)."
        )
    if "invalid_otp" in low_msg or "otp is not valid" in low_msg or "wrong otp" in low_msg or "otp" in low_msg and "expired" in low_msg:
        return (
            f"Mã OTP không khớp hoặc đã hết hiệu lực ({code_str or msg_str}). "
            "Lưu ý: Nếu dùng Email OTP hãy kéo xuống TIN NHẮN MỚI NHẤT Ở CUỐI chuỗi email trong Gmail; nếu dùng Smart OTP hãy lấy 6 số mới nhất trên app Entrade X."
        )
    if "handoff_otp_expired" in low_msg:
        return "Yêu cầu xác nhận trên app DNSE đã hết hạn. Vui lòng thử lại."
    if "handoff_otp_rejected" in low_msg:
        return "Bạn đã từ chối yêu cầu xác nhận trên app DNSE."
    if "trading-token" in low_msg or "trading token" in low_msg or status_code == 401:
        return "Phiên mở khóa OTP (8 tiếng) đã hết hạn hoặc chưa kích hoạt. Vui lòng nhập mã OTP ở Bước 1."
    if "session" in low_msg or "market is closed" in low_msg or "trading hour" in low_msg:
        return (
            f"Sàn chứng khoán hiện đang ngoài giờ nhận lệnh ({msg_str or code_str}). "
            "Khung giờ khớp lệnh: Thứ 2–Thứ 6, Sáng 09:15–11:30 & Chiều 13:00–14:30."
        )
    if code_str or msg_str:
        return f"DNSE [{code_str or status_code}]: {msg_str}"
    return f"Lỗi kết nối DNSE HTTP {status_code}"


def _normalize_stock_price_vnd(raw_val: Any) -> float:
    try:
        val = float(raw_val or 0.0)
    except (TypeError, ValueError):
        return 0.0
    if 0.0 < val < 500.0:
        return round(val * 1000.0, 2)
    return round(val, 2)


def _map_dnse_order_status(raw_status: str) -> OrderStatus:
    s = (raw_status or "").strip().lower()
    if s == "filled":
        return OrderStatus.FILLED
    if s in ("rejected", "failed"):
        return OrderStatus.REJECTED
    if s in ("canceled", "cancelled", "cancelledbyrightsevent", "expired", "doneforday"):
        return OrderStatus.CANCELLED
    return OrderStatus.PENDING


def _parse_dnse_datetime(raw_ts: Any, fallback: datetime) -> datetime:
    if not raw_ts or not isinstance(raw_ts, str):
        return fallback
    cleaned = raw_ts.strip()
    try:
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        if "." in cleaned and "+" in cleaned:
            prefix, tz_part = cleaned.split("+", 1)
            sec_part, frac_part = prefix.split(".", 1)
            cleaned = f"{sec_part}.{frac_part[:6]}+{tz_part}"
        return to_ict(datetime.fromisoformat(cleaned))
    except ValueError:
        return fallback


class DNSEStopOrderRecord(BaseModel):
    order_id: str
    symbol: str
    side: OrderSide
    quantity: int
    stop_price_vnd: float
    order_price_vnd: float
    condition_operator: Literal["<=", ">="]
    status: str
    duration_date_time: str
    created_at: datetime


class DNSEConnectionStatus(BaseModel):
    configured: bool
    live_trading_enabled: bool
    connected: bool
    base_url: str
    account_no: str
    custody_code: str
    investor_name: str
    available_cash_vnd: float
    total_cash_vnd: float
    order_secured_vnd: float
    nav_vnd: float
    trading_token_active: bool
    trading_token_expires_at: datetime | None = None
    trading_token_minutes_left: int = 0
    last_sync_at: datetime | None = None
    last_error: str = ""
