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


class DNSELightSpeedAdapter(BrokerAdapter):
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

    async def ensure_account_discovered(self) -> str:
        if not self.has_credentials():
            raise ValueError("Chưa cấu hình DNSE_API_KEY và DNSE_API_SECRET trong file .env")
        if self._resolved_account_no and self._custody_code:
            return self._resolved_account_no

        data = await self._request_dnse("GET", "/accounts")
        if isinstance(data, dict):
            self._custody_code = str(data.get("custodyCode") or "")
            self._investor_name = str(data.get("name") or "")
            accounts = data.get("accounts") or []
            if not self._resolved_account_no and isinstance(accounts, list) and accounts:
                equity_deal = [
                    acc
                    for acc in accounts
                    if isinstance(acc, dict) and acc.get("dealAccount") is True and not acc.get("derivativeAccount")
                ]
                any_deal = [acc for acc in accounts if isinstance(acc, dict) and acc.get("dealAccount") is True]
                chosen = (equity_deal or any_deal or accounts)[0]
                if isinstance(chosen, dict) and chosen.get("id"):
                    self._resolved_account_no = str(chosen["id"])
        if not self._resolved_account_no:
            raise RuntimeError("Không tìm thấy tiểu khoản giao dịch chứng khoán trên tài khoản DNSE của bạn.")
        self._connected = True
        return self._resolved_account_no

    async def resolve_cash_loan_package_id(self, symbol: str) -> int:
        sym = symbol.upper().strip()
        if sym in self._cash_loan_package_cache:
            return self._cash_loan_package_cache[sym]
        acc_no = await self.ensure_account_discovered()
        data = await self._request_dnse(
            "GET",
            f"/accounts/{acc_no}/loan-packages?marketType=STOCK&symbol={sym}",
        )
        packages = data.get("loanPackages", []) if isinstance(data, dict) else []
        if not isinstance(packages, list) or not packages:
            raise RuntimeError(f"Không lấy được gói giao dịch tiền mặt DNSE cho mã {sym}")

        cash_pkgs = [
            p
            for p in packages
            if isinstance(p, dict)
            and (
                float(p.get("initialRate") or 0.0) >= 0.99
                or "tiền mặt" in str(p.get("name") or "").lower()
            )
        ]
        if cash_pkgs:
            selected = cash_pkgs[0]
        else:
            selected = max(
                (p for p in packages if isinstance(p, dict)),
                key=lambda item: float(item.get("initialRate") or 0.0),
            )
        pkg_id = int(selected["id"])
        self._cash_loan_package_cache[sym] = pkg_id
        return pkg_id

    async def fetch_symbol_secdef_info(self, symbol: str, odd_lot: bool = False) -> dict[str, Any] | None:
        sym = symbol.upper().strip()
        board = "G4" if odd_lot else "G1"
        try:
            data = await self._request_dnse("GET", f"/price/{sym}/secdef?boardId={board}")
        except Exception:
            if board == "G4":
                try:
                    data = await self._request_dnse("GET", f"/price/{sym}/secdef?boardId=G1")
                except Exception:
                    return None
            else:
                return None

        row = data[0] if isinstance(data, list) and data else data
        if not isinstance(row, dict):
            return None
        return row

    async def fetch_symbol_price_limits_vnd(self, symbol: str, odd_lot: bool = False) -> tuple[float, float, float] | None:
        row = await self.fetch_symbol_secdef_info(symbol, odd_lot=odd_lot)
        if row is None:
            return None
        ref_px = _normalize_stock_price_vnd(row.get("basicPrice"))
        ceil_px = _normalize_stock_price_vnd(row.get("ceilingPrice"))
        floor_px = _normalize_stock_price_vnd(row.get("floorPrice"))
        if ref_px > 0 and ceil_px > 0 and floor_px > 0:
            return ref_px, floor_px, ceil_px
        return None

    async def fetch_live_ohlcv_bars(self, symbol: str, lookback_days: int = 12) -> list[OHLCVBar]:
        if not self.has_credentials():
            return []
        sym = symbol.upper().strip()
        is_index = sym in ("VNINDEX", "HNXINDEX", "UPCOMINDEX", "VN30")
        asset_type = "index" if is_index else "stock"
        dnse_sym = "HNX" if sym == "HNXINDEX" else ("UPCOM" if sym == "UPCOMINDEX" else sym)
        now_epoch = int(datetime.now(timezone.utc).timestamp())
        from_epoch = now_epoch - max(3, lookback_days) * 86400
        try:
            data = await self._request_dnse(
                "GET",
                f"/price/ohlc?symbol={dnse_sym}&type={asset_type}&resolution=1D&from={from_epoch}&to={now_epoch}",
            )
        except Exception:
            return []

        if not isinstance(data, dict):
            return []
        t_arr = data.get("t") or []
        o_arr = data.get("o") or []
        h_arr = data.get("h") or []
        l_arr = data.get("l") or []
        c_arr = data.get("c") or []
        v_arr = data.get("v") or []
        n = min(len(t_arr), len(o_arr), len(h_arr), len(l_arr), len(c_arr), len(v_arr))
        if n == 0:
            return []

        exch = Exchange.HOSE if is_index else resolve_symbol_exchange(sym)
        mult = 1.0 if is_index else 1000.0
        bars: list[OHLCVBar] = []
        for idx in range(n):
            o_v = float(o_arr[idx]) * mult
            h_v = float(h_arr[idx]) * mult
            l_v = float(l_arr[idx]) * mult
            c_v = float(c_arr[idx]) * mult
            vol_v = max(0.0, float(v_arr[idx]))
            if min(o_v, h_v, l_v, c_v) <= 0:
                continue
            dt_ict = datetime.fromtimestamp(int(t_arr[idx]), tz=ICT_TZ).replace(
                hour=0,
                minute=0,
                second=0,
                microsecond=0,
            )
            bars.append(
                OHLCVBar(
                    symbol=sym,
                    exchange=exch,
                    timeframe="1D",
                    ts=dt_ict,
                    open=round(o_v, 2),
                    high=round(max(h_v, o_v, c_v), 2),
                    low=round(min(l_v, o_v, c_v), 2),
                    close=round(c_v, 2),
                    volume=vol_v,
                    value=round(c_v * vol_v, 2),
                    source="dnse_live",
                )
            )
            if not is_index and idx == n - 1:
                self.update_market_price(sym, round(c_v, 2))
        return bars

    async def request_email_otp(self) -> dict[str, Any]:
        if not self.has_credentials():
            raise ValueError("Chưa nạp DNSE_API_KEY / DNSE_API_SECRET")
        await self._request_dnse("POST", "/registration/send-email-otp")
        return {
            "sent": True,
            "otp_type": "email_otp",
            "message_vi": "Đã gửi mã OTP về Email đăng ký Entrade X của bạn (có hiệu lực trong 2 phút).",
        }

    async def request_smart_otp_handoff(self) -> dict[str, Any]:
        if not self.has_credentials():
            raise ValueError("Chưa nạp DNSE_API_KEY / DNSE_API_SECRET")
        resp = await self._request_dnse("POST", "/registration/smart-otp/handoff")
        passcode = ""
        if isinstance(resp, dict):
            passcode = str(resp.get("passcode") or resp.get("smartOtp") or resp.get("otp") or "").strip()
        if passcode:
            status_obj = await self.verify_otp_for_trading_token(passcode=passcode, otp_type="smart_otp")
            return {
                "unlocked": True,
                "message_vi": "Đã xác nhận Smart OTP trên điện thoại và mở khóa đặt lệnh thật 8 tiếng!",
                "dnse_status": status_obj,
            }
        return {
            "unlocked": False,
            "message_vi": "Đã đẩy yêu cầu lên app Entrade X trên điện thoại — hãy bấm Xác Nhận hoặc nhập mã 6 số Smart OTP vào ô bên dưới.",
        }

    async def verify_otp_for_trading_token(
        self,
        passcode: str,
        otp_type: Literal["smart_otp", "email_otp"] = "smart_otp",
    ) -> dict[str, Any]:
        clean_code = passcode.strip()
        if not clean_code:
            raise ValueError("Vui lòng nhập mã OTP 6 chữ số.")
        payload = {
            "otpType": otp_type,
            "passcode": clean_code,
        }
        data = await self._request_dnse("POST", "/registration/trading-token", body_payload=payload)
        token_str = ""
        if isinstance(data, dict):
            token_str = str(
                data.get("trading-token")
                or data.get("tradingToken")
                or data.get("token")
                or ""
            ).strip()
        if not token_str:
            raise RuntimeError("DNSE không trả về Trading Token hợp lệ. Vui lòng thử lại với mã OTP mới.")

        self.set_trading_token(token_str, ttl_hours=8.0)
        await self.sync_live_state(force=True)
        if self.state_store is not None:
            self.state_store.log_audit(
                category="DNSE_TRADING_UNLOCKED",
                severity="INFO",
                message=f"Đã mở khóa phiên giao dịch thật DNSE ({otp_type}) có hiệu lực 8 tiếng.",
                payload={"otp_type": otp_type, "expires_in_minutes": self.trading_token_minutes_remaining()},
                timestamp=datetime.now(tz=ICT_TZ),
            )
        return self.get_connection_status().model_dump(mode="json")

    def _get_keepalive_board_client(self) -> httpx.AsyncClient:
        loop_id = id(asyncio.get_running_loop())
        cur_client: httpx.AsyncClient | None = getattr(self, "_board_http_client", None)
        cur_loop_id: int | None = getattr(self, "_board_http_loop_id", None)
        if cur_client is None or cur_client.is_closed or cur_loop_id != loop_id:
            headers = {
                "User-Agent": "Mozilla/5.0",
                "Origin": "https://trading.vietcap.com.vn",
                "Referer": "https://trading.vietcap.com.vn/",
                "Accept": "application/json",
            }
            limits = httpx.Limits(max_keepalive_connections=20, max_connections=32, keepalive_expiry=60.0)
            cur_client = httpx.AsyncClient(timeout=3.5, headers=headers, limits=limits)
            setattr(self, "_board_http_client", cur_client)
            setattr(self, "_board_http_loop_id", loop_id)
        return cur_client

    async def fetch_realtime_board_snapshots(self, symbols: list[str]) -> dict[str, dict[str, float]]:
        clean = [s.upper().strip() for s in dict.fromkeys(symbols) if s and s.strip() and s.upper().strip() != "VNINDEX"]
        if not clean:
            return {}
        out: dict[str, dict[str, float]] = {}
        chunks = [clean[i : i + 95] for i in range(0, min(len(clean), 285), 95)]
        now_ep = datetime.now(tz=ICT_TZ).timestamp()
        tick_hist: dict[str, tuple[float, float, float, float]] = getattr(self, "_apex_tick_history", {})
        t_req0 = datetime.now(tz=ICT_TZ).timestamp()
        try:
            client = self._get_keepalive_board_client()
            resps = await asyncio.gather(
                *(client.post("https://trading.vietcap.com.vn/api/price/symbols/getList", json={"symbols": ch}) for ch in chunks),
                return_exceptions=True,
            )
            req_ms = max(1.0, (datetime.now(tz=ICT_TZ).timestamp() - t_req0) * 1000.0)
            setattr(self, "_last_board_latency_ms", round(req_ms, 1))
            for resp in resps:
                if isinstance(resp, Exception) or resp.status_code != 200:
                    continue
                rows = resp.json()
                if not isinstance(rows, list):
                    continue
                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    li = item.get("listingInfo") or {}
                    mp = item.get("matchPrice") or {}
                    ba = item.get("bidAsk") or {}
                    sym_code = str(li.get("symbol") or mp.get("symbol") or "").upper().strip()
                    if not sym_code:
                        continue
                    m_px = float(mp.get("matchPrice") or 0.0)
                    ref_px = float(li.get("refPrice") or mp.get("referencePrice") or 0.0)
                    avg_vwap = float(mp.get("avgMatchPrice") or m_px or ref_px)
                    hi_px = float(mp.get("highest") or m_px or ref_px)
                    lo_px = float(mp.get("lowest") or m_px or ref_px)
                    ceil_px = float(li.get("ceiling") or mp.get("ceilingPrice") or 0.0)
                    flr_px = float(li.get("floor") or mp.get("floorPrice") or 0.0)
                    acc_vol = float(mp.get("accumulatedVolume") or 0.0)
                    acc_val = float(mp.get("accumulatedValue") or 0.0)
                    g1_vol = float(mp.get("accumulatedVolumeG1") or 0.0)
                    g1_val = float(mp.get("accumulatedValueG1") or 0.0)
                    odd_vol = max(0.0, acc_vol - g1_vol)
                    odd_val = max(0.0, acc_val - g1_val)
                    odd_vwap = (odd_val / odd_vol) if (odd_vol >= 1.0 and g1_vol > 0.0) else 0.0
                    f_net_vnd = float(mp.get("foreignBuyValue") or 0.0) - float(mp.get("foreignSellValue") or 0.0)
                    buy_ords = max(1.0, float(mp.get("totalBuyOrders") or mp.get("bidCount") or 1.0))
                    sell_ords = max(1.0, float(mp.get("totalSellOrders") or mp.get("askCount") or 1.0))
                    whale_conc = round(sell_ords / buy_ords, 2)
                    asks = ba.get("askPrices") or []
                    bids = ba.get("bidPrices") or []
                    ask1 = float(asks[0].get("price") or 0.0) if asks and isinstance(asks[0], dict) else 0.0
                    ask1_v = float(asks[0].get("volume") or 0.0) if asks and isinstance(asks[0], dict) else 0.0
                    bid1 = float(bids[0].get("price") or 0.0) if bids and isinstance(bids[0], dict) else 0.0
                    bid1_v = float(bids[0].get("volume") or 0.0) if bids and isinstance(bids[0], dict) else 0.0
                    chosen = m_px if m_px > 0 else (ask1 if ask1 > 0 else ref_px)
                    if chosen <= 0:
                        continue
                    odd_disc_pct = (
                        round(((chosen - odd_vwap) / chosen) * 100.0, 2)
                        if (odd_vwap > 0.0 and 0.85 * chosen <= odd_vwap <= 1.15 * chosen)
                        else 0.0
                    )
                    prev_t = tick_hist.get(sym_code)
                    hawkes_int = 1.0
                    if prev_t is not None:
                        dt_s = max(0.5, now_ep - prev_t[0])
                        d_vol = max(0.0, acc_vol - prev_t[2])
                        d_px_bps = ((chosen - prev_t[1]) / max(1.0, prev_t[1])) * 10_000.0
                        decay = pow(2.7182818, -dt_s / 25.0)
                        jump = (1.8 if d_px_bps >= 18.0 else 0.0) + min(4.5, (d_vol / max(1_000.0, acc_vol * 0.015)))
                        hawkes_int = round(max(0.5, prev_t[3] * decay + jump), 2)
                    tick_hist[sym_code] = (now_ep, chosen, acc_vol, hawkes_int)
                    out[sym_code] = {
                        "price_vnd": round(chosen, 2),
                        "match_vnd": round(m_px, 2),
                        "vwap_vnd": round(avg_vwap, 2),
                        "ref_vnd": round(ref_px, 2),
                        "high_vnd": round(max(hi_px, chosen), 2),
                        "low_vnd": round(min(lo_px if lo_px > 0 else chosen, chosen), 2),
                        "ceiling_vnd": round(ceil_px, 2),
                        "floor_vnd": round(flr_px, 2),
                        "volume_today": acc_vol,
                        "odd_lot_vwap_vnd": round(odd_vwap, 2),
                        "odd_lot_discount_pct": odd_disc_pct,
                        "foreign_net_vnd": round(f_net_vnd, 0),
                        "whale_order_conc": whale_conc,
                        "hawkes_intensity": hawkes_int,
                        "latency_ms": round(req_ms, 1),
                        "best_ask_1_vnd": round(ask1, 2),
                        "best_ask_1_vol": ask1_v,
                        "best_bid_1_vnd": round(bid1, 2),
                        "best_bid_1_vol": bid1_v,
                    }
                    self._latest_prices[sym_code] = round(chosen, 2)
            setattr(self, "_apex_tick_history", tick_hist)
        except Exception:
            return out
        return out

    async def _fetch_realtime_board_prices(self, symbols: list[str]) -> dict[str, float]:
        snaps = await self.fetch_realtime_board_snapshots(symbols)
        return {k: v["price_vnd"] for k, v in snaps.items() if v.get("price_vnd", 0.0) > 0}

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
                    f"/accounts/{acc_no}/orders?marketType=STOCK&orderCategory=NORMAL&pageIndex=1&pageSize=50",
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
                sell_q = int(
                    float(
                        item.get("sellableQuantity")
                        or item.get("tradableQuantity")
                        or item.get("availableQuantity")
                        or 0
                    )
                )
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
                        active_stop_loss_vnd=round(avg_c * 0.94, 0) if avg_c > 0 else None,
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
            err_rec = OrderRecord(
                order_id=f"DNSE-ERR-{uuid.uuid4().hex[:8].upper()}",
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
                reason=str(exc),
                created_at=eval_ts,
                updated_at=eval_ts,
            )
            if self.state_store is not None:
                self.state_store.save_order(err_rec)
                self.state_store.log_audit(
                    category="LIVE_ORDER_REJECTED_EXCHANGE",
                    severity="ERROR",
                    message=f"DNSE từ chối lệnh {order.side.value} {order.quantity} {sym}: {exc}",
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

    async def fetch_stop_orders(self) -> list[DNSEStopOrderRecord]:
        if not self.has_credentials():
            return []
        try:
            acc_no = await self.ensure_account_discovered()
            res = await self._request_dnse(
                "GET",
                f"/accounts/{acc_no}/orders?marketType=STOCK&orderCategory=STOP&pageIndex=1&pageSize=50",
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
            label_vi = (
                "CẮT LỖ TỰ ĐỘNG (SERVER DNSE)"
                if (side == OrderSide.SELL and condition_operator == "<=")
                else ("CHỐT LỜI TỰ ĐỘNG (SERVER DNSE)" if side == OrderSide.SELL else "MUA ĐÓN SÓNG (SERVER DNSE)")
            )
            await self.alert_client.send_raw(
                title=f"Đã cài lệnh bảo vệ trên server DNSE: {sym}",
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

    async def evaluate_protective_exits(self, bar: OHLCVBar, atr_vnd: float | None = None) -> OrderRecord | None:
        return None

    def reset_account(self, initial_cash_vnd: float | None = None) -> PortfolioSummary:
        return self.get_portfolio_summary()
