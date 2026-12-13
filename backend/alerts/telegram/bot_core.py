import asyncio
from datetime import datetime
import subprocess
import sys
from typing import Any, Literal

import httpx

from backend.alerts.telegram.action_handlers import TelegramActionHandlersMixin
from backend.alerts.telegram.report_builders_a import TelegramReportsAMixin
from backend.alerts.telegram.report_builders_b import TelegramReportsBMixin
from backend.alerts.telegram.update_router_mixin import (
    OTP_DIGITS_RE,
    TICKER_SYM_RE,
    TelegramUpdateRouterMixin,
)
from backend.alerts.telegram.v24_vault_news_mixin import TelegramV24VaultNewsMixin
from backend.brokers.dnse_adapter import DNSELightSpeedAdapter
from backend.brokers.live_auto_bot import LiveAutoTradingBot
from backend.config import Settings
from backend.core.database import DuckDBStore, SQLiteStateStore
from backend.core.vn_rules import ICT_TZ
from backend.data.market_intel_service import MarketIntelligenceService
from backend.data.vnstock_service import VNStockDataService
from backend.quant.deep_brain import DeepMarketBrain
from backend.quant.derivatives_sniper import VN30FuturesSniperEngine
from backend.risk.manager import HardRiskManager

__all__ = ["OTP_DIGITS_RE", "TICKER_SYM_RE", "TelegramControllerBot"]


class TelegramControllerBot(
    TelegramReportsAMixin,
    TelegramReportsBMixin,
    TelegramActionHandlersMixin,
    TelegramV24VaultNewsMixin,
    TelegramUpdateRouterMixin,
):
    def __init__(
        self,
        settings: Settings,
        state_store: SQLiteStateStore,
        dnse_adapter: DNSELightSpeedAdapter,
        auto_bot: LiveAutoTradingBot,
        risk_manager: HardRiskManager,
        duckdb_store: DuckDBStore | None = None,
        data_service: VNStockDataService | None = None,
        deep_brain: DeepMarketBrain | None = None,
        market_intel: MarketIntelligenceService | None = None,
    ) -> None:
        self.settings = settings
        self.state_store = state_store
        self.dnse_adapter = dnse_adapter
        self.auto_bot = auto_bot
        self.risk_manager = risk_manager
        self.duckdb_store = duckdb_store or auto_bot.duckdb_store
        self.data_service = data_service or auto_bot.data_service
        self.deep_brain = deep_brain or auto_bot.deep_brain
        self.market_intel = market_intel or auto_bot.market_intel
        self.futures_sniper = VN30FuturesSniperEngine()
        self._task: asyncio.Task[None] | None = None
        self._sched_task: asyncio.Task[None] | None = None
        self._offset: int = 0
        self._preferred_otp_type: Literal["email_otp", "smart_otp"] = "email_otp"
        self._running: bool = False

    @property
    def token(self) -> str:
        return self.settings.telegram_bot_token.strip()

    def is_configured(self) -> bool:
        return bool(self.token)

    def _api_url(self, method: str) -> str:
        return f"https://api.telegram.org/bot{self.token}/{method}"

    def resolved_owner_chat_id(self) -> str:
        env_id = self.settings.telegram_allowed_chat_id.strip()
        if env_id:
            return env_id
        saved = self.state_store.get_kv("telegram_owner_chat_id")
        return saved.strip() if saved else ""

    def _bind_owner_if_unset(self, chat_id: str) -> bool:
        current = self.resolved_owner_chat_id()
        if current:
            return current == chat_id
        self.state_store.set_kv("telegram_owner_chat_id", chat_id)
        self.state_store.log_audit(
            category="TELEGRAM_AUTH",
            severity="INFO",
            message=f"Đã khóa quyền chủ sở hữu Telegram Bot cho chat_id={chat_id}",
            payload={"chat_id": chat_id},
        )
        return True

    def is_authorized_chat(self, chat_id: str) -> bool:
        owner = self.resolved_owner_chat_id()
        if not owner:
            return False
        return owner == chat_id

    def _execute_windows_shutdown(self, abort: bool = False) -> bool:
        if sys.platform != "win32":
            return False
        args = ["shutdown.exe", "/a"] if abort else ["shutdown.exe", "/s", "/t", "15"]
        res = subprocess.run(args, capture_output=True, text=True, check=False)
        return res.returncode == 0

    async def _handle_ask_shutdown(self, chat_id: str) -> None:
        msg = (
            "⚠️ XÁC NHẬN TẮT HẲN NGUỒN LAPTOP TỪ XA?\n\n"
            "• Lưu ý: Khi tắt hẳn nguồn Laptop, Robot trên máy sẽ ngừng quét mua mới (nhưng các lệnh STOP bảo vệ cổ phiếu đã cài trên máy chủ DNSE vẫn hoạt động 24/7).\n"
            "• Bạn có chắc chắn muốn tắt hẳn nguồn Laptop sau 15 giây không?"
        )
        markup = {
            "inline_keyboard": [
                [{"text": "🔴 XÁC NHẬN TẮT HẲN MÁY (15s)", "callback_data": "cb:confirm_shutdown"}],
                [{"text": "❌ Hủy — Giữ Máy Chạy Tiếp", "callback_data": "cb:cancel_shutdown"}],
            ]
        }
        await self.send_message(msg, chat_id=chat_id, reply_markup=markup)

    async def send_message(
        self,
        text: str,
        chat_id: str | None = None,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        if not self.is_configured():
            return False
        target = (chat_id or self.resolved_owner_chat_id()).strip()
        if not target:
            return False
        payload: dict[str, Any] = {
            "chat_id": target,
            "text": text[:4000],
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(self._api_url("sendMessage"), json=payload)
                return 200 <= resp.status_code < 300
        except Exception:
            return False

    async def _answer_callback(self, callback_id: str, text: str = "") -> None:
        if not self.is_configured() or not callback_id:
            return
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                await client.post(
                    self._api_url("answerCallbackQuery"),
                    json={"callback_query_id": callback_id, "text": text[:180]},
                )
        except Exception:
            return

    async def mirror_alert(self, title: str, body: str, category: str = "ALERT") -> None:
        if not self.is_configured():
            return
        owner = self.resolved_owner_chat_id()
        if not owner:
            return
        msg = f"🔔 {title}\n\n{body}"
        markup: dict[str, Any] | None = None
        if category == "OTP_REMINDER":
            markup = {
                "inline_keyboard": [
                    [{"text": "📧 Bấm Gửi Mã Email OTP Ngay", "callback_data": "cb:otp"}],
                    [{"text": "📊 Xem Số Dư Hiện Tại", "callback_data": "cb:status"}],
                ]
            }
        await self.send_message(msg, chat_id=owner, reply_markup=markup)

    def start_background_loop(self) -> None:
        if not self.is_configured():
            return
        self._running = True
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._poll_loop())
        if self._sched_task is None or self._sched_task.done():
            self._sched_task = asyncio.create_task(self._scheduler_loop())

    async def stop_background_loop(self) -> None:
        self._running = False
        for t_ref in (self._task, self._sched_task):
            if t_ref is not None and not t_ref.done():
                t_ref.cancel()
                try:
                    await t_ref
                except asyncio.CancelledError:
                    pass
        self._task = None
        self._sched_task = None

    async def _sync_bot_commands(self) -> None:
        if not self.is_configured():
            return
        cmds = [
            {"command": "menu", "description": "Mở bảng điều khiển 5 nút tối giản"},
            {"command": "status", "description": "Xem tổng quan tài khoản, danh mục & T+2.5"},
            {"command": "rut", "description": "Khóa tiền rút / hẹn ngày rút tiền"},
            {"command": "otp", "description": "Mở khóa OTP 8 tiếng"},
            {"command": "tatmay", "description": "Tắt nguồn máy tính từ xa (2 bước an toàn)"},
        ]
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                await client.post(self._api_url("setMyCommands"), json={"commands": cmds})
        except Exception:
            return

    async def _poll_loop(self) -> None:
        await asyncio.sleep(1.5)
        await self._sync_bot_commands()
        while self._running:
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    resp = await client.get(
                        self._api_url("getUpdates"),
                        params={
                            "offset": self._offset,
                            "timeout": 25,
                            "allowed_updates": '["message","callback_query"]',
                        },
                    )
                    if resp.status_code != 200:
                        await asyncio.sleep(5.0)
                        continue
                    data = resp.json()
                    updates = data.get("result") or []
                    for upd in updates:
                        upd_id = int(upd.get("update_id", 0))
                        if upd_id >= self._offset:
                            self._offset = upd_id + 1
                        await self.handle_update(upd)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(5.0)

    async def _scheduler_loop(self) -> None:
        await asyncio.sleep(8.0)
        while self._running:
            try:
                owner = self.resolved_owner_chat_id()
                now_ict = datetime.now(tz=ICT_TZ)
                if owner and now_ict.weekday() < 5:
                    today_str = now_ict.strftime("%Y-%m-%d")
                    hm = (now_ict.hour, now_ict.minute)
                    if (8, 50) <= hm <= (9, 4):
                        last_m = self.state_store.get_kv("tg_morning_brief_date")
                        if last_m != today_str:
                            self.state_store.set_kv("tg_morning_brief_date", today_str)
                            brief = await self._build_morning_brief_text(now_ict)
                            await self.send_message(brief, chat_id=owner, reply_markup=self._main_keyboard())
                    elif (12, 50) <= hm <= (12, 59):
                        last_n = self.state_store.get_kv("tg_noon_otp_date")
                        if last_n != today_str and not self.dnse_adapter.has_valid_trading_token():
                            port_n = await self.dnse_adapter.sync_live_state(force=False)
                            if port_n.cash_vnd >= 1_000_000.0 or any(h.total_qty > 0 for h in port_n.holdings):
                                self.state_store.set_kv("tg_noon_otp_date", today_str)
                                await self.mirror_alert(
                                    "NHẮC MỞ OTP TRƯỚC 13:00 ĐÓN HÀNG T+2.5 & PHIÊN CHIỀU",
                                    "Chỉ cần bấm Gửi Email OTP bên dưới hoặc gõ thẳng 6 số SmartOTP trên app Entrade X vào đây — mọi lệnh Mua/Bán/STOP chiều nay Robot tự lo 100%!",
                                    category="OTP_REMINDER",
                                )
                    elif (15, 5) <= hm <= (15, 45):
                        last_c = self.state_store.get_kv("tg_close_brief_date")
                        if last_c != today_str:
                            self.state_store.set_kv("tg_close_brief_date", today_str)
                            rep = await self._build_eod_report_text(now_ict)
                            await self.send_message(rep, chat_id=owner, reply_markup=self._main_keyboard())
                await asyncio.sleep(40.0)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(40.0)
