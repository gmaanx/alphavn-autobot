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

from backend.brokers.dnse.auth_signing import _normalize_stock_price_vnd, format_dnse_error_vi


class DNSEMarketOtpMixin:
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
            cur_client = httpx.AsyncClient(timeout=8.5, headers=headers, limits=limits)
            setattr(self, "_board_http_client", cur_client)
            setattr(self, "_board_http_loop_id", loop_id)
        return cur_client

    async def _fetch_realtime_board_prices(self, symbols: list[str]) -> dict[str, float]:
        snaps = await self.fetch_realtime_board_snapshots(symbols)
        return {k: v["price_vnd"] for k, v in snaps.items() if v.get("price_vnd", 0.0) > 0}
