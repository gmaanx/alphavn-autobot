import asyncio
from datetime import datetime
import re
import subprocess
import sys
from typing import Any, Literal

import httpx

from backend.brokers.dnse_adapter import DNSELightSpeedAdapter
from backend.brokers.live_auto_bot import LiveAutoTradingBot
from backend.config import Settings
from backend.core.database import SQLiteStateStore
from backend.core.vn_rules import ICT_TZ
from backend.risk.manager import HardRiskManager

OTP_DIGITS_RE = re.compile(r"^\d{4,8}$")


class TelegramControllerBot:
    def __init__(
        self,
        settings: Settings,
        state_store: SQLiteStateStore,
        dnse_adapter: DNSELightSpeedAdapter,
        auto_bot: LiveAutoTradingBot,
        risk_manager: HardRiskManager,
    ) -> None:
        self.settings = settings
        self.state_store = state_store
        self.dnse_adapter = dnse_adapter
        self.auto_bot = auto_bot
        self.risk_manager = risk_manager
        self._task: asyncio.Task[None] | None = None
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

    def _main_keyboard(self) -> dict[str, Any]:
        bot_on = self.auto_bot.status().enabled
        ks_on = self.risk_manager.kill_switch_active
        return {
            "inline_keyboard": [
                [
                    {"text": "📧 Gửi Email OTP (8H)", "callback_data": "cb:otp"},
                    {"text": "📊 Số Dư & Cổ Phiếu", "callback_data": "cb:status"},
                ],
                [
                    {"text": "🔎 Quét Toàn Sàn 3 Sàn", "callback_data": "cb:scan"},
                    {"text": "🛡️ Lệnh STOP DNSE", "callback_data": "cb:stops"},
                ],
                [
                    {
                        "text": "⏸️ Tắt Robot Tự Động" if bot_on else "▶️ Bật Robot Tự Động",
                        "callback_data": "cb:toggle_bot",
                    },
                    {
                        "text": "✅ Mở Khóa Khẩn Cấp" if ks_on else "🛑 KHÓA KHẨN CẤP",
                        "callback_data": "cb:toggle_ks",
                    },
                ],
                [
                    {"text": "🔌 Tắt Nguồn Laptop", "callback_data": "cb:ask_shutdown"},
                ],
            ]
        }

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
        if self._task is not None and not self._task.done():
            return
        self._running = True
        self._task = asyncio.create_task(self._poll_loop())

    async def stop_background_loop(self) -> None:
        self._running = False
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _poll_loop(self) -> None:
        await asyncio.sleep(1.5)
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

    async def _build_status_text(self) -> str:
        portfolio = await self.dnse_adapter.sync_live_state(force=True)
        dnse_st = self.dnse_adapter.get_connection_status()
        bot_st = self.auto_bot.status()
        otp_txt = (
            f"✅ ĐÃ MỞ KHÓA (còn {dnse_st.trading_token_minutes_left} phút)"
            if dnse_st.trading_token_active
            else "🔒 CHƯA MỞ KHÓA OTP (bấm 'Gửi Email OTP' để mở 8 tiếng)"
        )
        bot_txt = "🟢 ĐANG BẬT TỰ ĐỘNG 100%" if bot_st.enabled else "⚪ ĐANG TẠM DỪNG"
        ks_txt = "🛑 ĐANG KHÓA KHẨN CẤP" if self.risk_manager.kill_switch_active else "✅ An toàn"

        lines = [
            f"📊 BẢNG ĐIỀU KHIỂN ALPHAVN ({datetime.now(tz=ICT_TZ).strftime('%H:%M %d/%m/%Y')})",
            f"• Tài khoản Entrade X: {dnse_st.account_no or 'DNSE'} ({dnse_st.custody_code or 'Tiền mặt 100%'})",
            f"• Tiền mặt sẵn mua: {portfolio.cash_vnd:,.0f} đ",
            f"• Tổng tài sản (NAV): {portfolio.nav_vnd:,.0f} đ",
            f"• Phiên OTP 8 tiếng: {otp_txt}",
            f"• Robot Tự Động (104 Huyền thoại + 108 Toán): {bot_txt}",
            f"• Khóa khẩn cấp: {ks_txt}",
            f"• Phiên sàn: {bot_st.session_label_vi}",
        ]
        if portfolio.holdings:
            lines.append("\n📦 CỔ PHIẾU ĐANG NẮM GIỮ:")
            for h in portfolio.holdings:
                lines.append(
                    f"  - {h.symbol}: {h.total_qty:,} cp (Bán được ngay: {h.sellable_qty:,}) | "
                    f"Vốn {h.avg_cost_vnd:,.0f}đ → Nay {h.market_price_vnd:,.0f}đ ({h.unrealized_pnl_pct:+.2f}%)"
                )
        else:
            lines.append("\n💵 Hiện đang giữ 100% tiền mặt, chưa nắm giữ cổ phiếu nào.")
        lines.append(f"\n🤖 Nhật ký gần nhất: {bot_st.last_action_vi}")
        return "\n".join(lines)

    async def _build_stops_text(self) -> str:
        stops = await self.dnse_adapter.fetch_stop_orders()
        if not stops:
            return "🛡️ Hiện chưa có lệnh điều kiện STOP nào đang treo trên máy chủ DNSE.\n(Khi cổ phiếu T+2.5 về tài khoản, Robot sẽ tự động gài lệnh STOP bảo vệ vốn cho bạn!)"
        lines = [f"🛡️ DANH SÁCH LỆNH BẢO VỆ STOP TRÊN MÁY CHỦ DNSE ({len(stops)} lệnh):"]
        for st in stops:
            lines.append(
                f"• #{st.order_id} | {st.side.value} {st.quantity:,} cp {st.symbol} | "
                f"Kích hoạt {st.condition_operator} {st.stop_price_vnd:,.0f}đ → Giá đặt {st.order_price_vnd:,.0f}đ | Trạng thái: {st.status}"
            )
        return "\n".join(lines)

    async def _handle_otp_request(self, chat_id: str) -> None:
        self._preferred_otp_type = "email_otp"
        try:
            res = await self.dnse_adapter.request_email_otp()
            msg = (
                f"📧 {res.get('message_vi', 'Đã gửi mã OTP về Email!')}\n\n"
                "👉 Bước tiếp theo: Mở Gmail lấy 6 chữ số rồi nhắn thẳng 6 số đó vào khung chat này "
                "(ví dụ: 482915) là mở khóa tự động 8 tiếng ngay lập tức!\n"
                "(Nếu bạn dùng Smart OTP trên app Entrade X thì nhắn: /smart 482915)"
            )
            await self.send_message(msg, chat_id=chat_id)
        except Exception as exc:
            await self.send_message(f"⚠️ Không gửi được Email OTP: {exc}", chat_id=chat_id)

    async def _handle_otp_verify(
        self,
        chat_id: str,
        code: str,
        otp_type: Literal["email_otp", "smart_otp"],
        auto_fallback: bool = False,
    ) -> None:
        used_type: Literal["email_otp", "smart_otp"] = otp_type
        st: dict[str, Any] | None = None
        last_err: Exception | None = None

        candidates: list[Literal["email_otp", "smart_otp"]] = [otp_type]
        if auto_fallback:
            other: Literal["email_otp", "smart_otp"] = "smart_otp" if otp_type == "email_otp" else "email_otp"
            candidates.append(other)

        for cand in candidates:
            try:
                st = await self.dnse_adapter.verify_otp_for_trading_token(passcode=code, otp_type=cand)
                used_type = cand
                self._preferred_otp_type = cand
                break
            except Exception as exc:
                last_err = exc
                continue

        if st is not None:
            mins = int(st.get("trading_token_minutes_left", 480))
            cash = float(st.get("available_cash_vnd", 0.0))
            bot_on = self.auto_bot.status().enabled
            method_label = "Email OTP" if used_type == "email_otp" else "Smart OTP"
            msg = (
                f"🔓 MỞ KHÓA THÀNH CÔNG PHIÊN GIAO DỊCH THẬT 8 TIẾNG ({mins} phút · {method_label})!\n"
                f"• Số dư tiền thật sẵn sàng: {cash:,.0f} đ\n"
                f"• Trạng thái Robot Tự Động: {'🟢 ĐANG BẬT — tự canh mua & bán suốt cả ngày!' if bot_on else '⚪ Đang tắt (nhắn /bot on để bật)'}\n"
                "• Bạn có thể cất điện thoại đi làm việc khác, khi có lệnh mua/bán Robot sẽ tự báo chi tiết về Telegram!"
            )
            await self.send_message(msg, chat_id=chat_id, reply_markup=self._main_keyboard())
            return

        await self.send_message(
            f"❌ Mở khóa OTP thất bại: {last_err}\n\n"
            "💡 Mẹo kiểm tra nhanh:\n"
            "1. Trong Gmail, các thư OTP của DNSE hay bị gom chung 1 chuỗi — bạn nhớ cuộn xuống BỨC THƯ MỚI NHẤT ở dưới cùng!\n"
            "2. Chỉ bấm nút [📧 Gửi Email OTP] ĐÚNG 1 LẦN (bấm lần 2 sẽ hủy mã của thư cũ).\n"
            "3. Nếu lấy mã trên app Entrade X thì gõ thẳng 6 số mới nhất (Bot đã tự động thử cả Email OTP lẫn Smart OTP).",
            chat_id=chat_id,
            reply_markup=self._main_keyboard(),
        )

    async def _handle_scan_now(self, chat_id: str) -> None:
        await self.send_message("🔎 Đang quét xung kích toàn sàn 3 sàn (HOSE + HNX + UPCOM) với 104 Huyền thoại + 108 Toán...", chat_id=chat_id)
        try:
            res = await self.auto_bot.run_cycle(manual_trigger=True)
            plan = res.get("plan", {})
            bp = plan.get("best_pick", {}) if isinstance(plan, dict) else {}
            executed = res.get("executed_orders", [])
            sym = str(bp.get("symbol", "VN"))
            exch = str(bp.get("exchange", "HOSE"))
            u_size = int(bp.get("universe_size", 0))
            score = float(bp.get("master_score", 0.0))
            conf = float(bp.get("confluence_win_prob_pct", 50.0))
            entry_px = float(bp.get("recommended_entry_vnd", 0.0))
            sl_px = float(bp.get("stop_loss_vnd", 0.0))
            tp_px = float(bp.get("big_wave_target_vnd") or bp.get("take_profit_vnd") or 0.0)
            qty = int(bp.get("recommended_shares") or bp.get("preview_shares_if_triggered") or 0)
            verdict = str(bp.get("verdict_title_vi", ""))
            badge = str(plan.get("market_status_badge_vi", "")) if isinstance(plan, dict) else ""
            lat = float(plan.get("compute_latency_ms", 0.0)) if isinstance(plan, dict) else 0.0

            msg = (
                f"⚡ KẾT QUẢ QUÉT XUNG KÍCH {u_size} MÃ TOÀN SÀN ({lat:.0f} ms):\n"
                f"• Thị trường: {badge}\n"
                f"• Mã nổ xung lực số #1: {sym} ({exch}) — {score:.1f}/100đ (Hội tụ: {conf:.1f}%)\n"
                f"• Phán quyết Săn Sóng: {verdict}\n"
                f"• Phương án dự kiến: {qty} cp @ {entry_px:,.0f}đ | Chốt lời: {tp_px:,.0f}đ | Cắt lỗ: {sl_px:,.0f}đ\n"
                f"• Số lệnh thật vừa đặt trong vòng này: {len(executed) if isinstance(executed, list) else 0}"
            )
            await self.send_message(msg, chat_id=chat_id, reply_markup=self._main_keyboard())
        except Exception as exc:
            await self.send_message(f"⚠️ Lỗi khi quét sàn: {exc}", chat_id=chat_id)

    async def handle_update(self, update: dict[str, Any]) -> None:
        callback = update.get("callback_query")
        if isinstance(callback, dict):
            cb_id = str(callback.get("id") or "")
            cb_data = str(callback.get("data") or "")
            msg_obj = callback.get("message") or {}
            chat_obj = msg_obj.get("chat") or {}
            chat_id = str(chat_obj.get("id") or "").strip()
            if not chat_id or not self.is_authorized_chat(chat_id):
                await self._answer_callback(cb_id, "Không có quyền truy cập.")
                return
            await self._answer_callback(cb_id, "Đang xử lý...")
            if cb_data == "cb:otp":
                await self._handle_otp_request(chat_id)
            elif cb_data == "cb:status":
                txt = await self._build_status_text()
                await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:scan":
                await self._handle_scan_now(chat_id)
            elif cb_data == "cb:stops":
                txt = await self._build_stops_text()
                await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:toggle_bot":
                next_on = not self.auto_bot.status().enabled
                await self.auto_bot.configure(enabled=next_on)
                await self.send_message(
                    f"🤖 Đã {'BẬT Robot Tự Động Mua & Bán 100%' if next_on else 'TẠM DỪNG Robot Tự Động'}!",
                    chat_id=chat_id,
                    reply_markup=self._main_keyboard(),
                )
            elif cb_data == "cb:toggle_ks":
                if self.risk_manager.kill_switch_active:
                    self.risk_manager.reset_kill_switch()
                    await self.send_message("✅ Đã GỠ Khóa Khẩn Cấp — Robot hoạt động lại bình thường.", chat_id=chat_id, reply_markup=self._main_keyboard())
                else:
                    self.risk_manager.trigger_kill_switch("Kích hoạt từ Telegram điện thoại")
                    await self.send_message("🛑 ĐÃ KÍCH HOẠT KHÓA KHẨN CẤP — Tạm ngừng mọi lệnh MUA mới!", chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:ask_shutdown":
                await self._handle_ask_shutdown(chat_id)
            elif cb_data == "cb:cancel_shutdown":
                await self.send_message(
                    "✅ Đã hủy thao tác — Laptop và Robot vẫn tiếp tục chạy bình thường!",
                    chat_id=chat_id,
                    reply_markup=self._main_keyboard(),
                )
            elif cb_data == "cb:confirm_shutdown":
                self.state_store.log_audit(
                    category="TELEGRAM_SHUTDOWN",
                    severity="WARNING",
                    message=f"Chủ tài khoản xác nhận tắt nguồn Laptop từ xa qua Telegram (chat_id={chat_id})",
                    payload={"chat_id": chat_id},
                )
                abort_markup = {
                    "inline_keyboard": [
                        [{"text": "🛟 HỦY TẮT MÁY KHẨN CẤP (TRONG 15s)", "callback_data": "cb:abort_shutdown"}],
                    ]
                }
                await self.send_message(
                    "🔌 ĐÃ NHẬN LỆNH TẮT HẲN NGUỒN!\n"
                    "Laptop Windows của bạn sẽ tắt nguồn sau 15 giây.\n"
                    "👉 Nếu bấm nhầm, bấm ngay nút [🛟 HỦY TẮT MÁY KHẨN CẤP] bên dưới trong 15 giây!",
                    chat_id=chat_id,
                    reply_markup=abort_markup,
                )
                self._execute_windows_shutdown(abort=False)
            elif cb_data == "cb:abort_shutdown":
                self._execute_windows_shutdown(abort=True)
                await self.send_message(
                    "🛟 ĐÃ HỦY TẮT NGUỒN KHẨN CẤP! Laptop và Robot tiếp tục hoạt động bình thường.",
                    chat_id=chat_id,
                    reply_markup=self._main_keyboard(),
                )
            return

        message = update.get("message")
        if not isinstance(message, dict):
            return
        chat_obj = message.get("chat") or {}
        chat_id = str(chat_obj.get("id") or "").strip()
        text = str(message.get("text") or "").strip()
        if not chat_id or not text:
            return

        parts = text.split()
        cmd = parts[0].lower().split("@")[0]

        if cmd == "/start":
            allowed = self._bind_owner_if_unset(chat_id)
            if not allowed:
                self.state_store.log_audit(
                    category="TELEGRAM_BLOCKED",
                    severity="WARNING",
                    message=f"Chặn tài khoản Telegram lạ chat_id={chat_id}",
                    payload={"chat_id": chat_id},
                )
                return
            welcome = (
                "🚀 CHÀO MỪNG ĐẾN VỚI ALPHAVN TELEGRAM AUTOBOT!\n"
                f"🔐 Đã khóa độc quyền cho thiết bị của bạn (Chat ID: {chat_id}). Người lạ nhắn vào Bot sẽ bị chặn 100%.\n\n"
                "📌 Cách dùng siêu nhàn khi đi ra ngoài:\n"
                "• 09:00 sáng: Bấm nút [📧 Gửi Email OTP] → lấy 6 số trong Gmail rồi gõ thẳng 6 số đó gửi vào đây là mở khóa tự động suốt 8 tiếng!\n"
                "• Suốt phiên sáng/chiều: Robot tự quét 104 Huyền thoại + 108 Công thức Toán, tự mua, tự bán, tự gài lệnh STOP trên máy chủ DNSE và báo lãi lỗ ngay tại đây!\n\n"
                "⌨️ Các lệnh nhanh:\n"
                "/otp — Gửi mã OTP về Email\n"
                "/unlock 123456 — Mở khóa bằng Email OTP (hoặc gõ thẳng 6 số)\n"
                "/smart 123456 — Mở khóa bằng Smart OTP app Entrade X\n"
                "/sodu — Xem tiền mặt & cổ phiếu thật\n"
                "/quet — Quét sàn 3 sàn ngay\n"
                "/tatmay — Tắt nguồn Laptop từ xa (xác nhận 2 lớp)\n"
                "/stop — Khóa khẩn cấp ngừng mua | /resume — Mở lại"
            )
            await self.send_message(welcome, chat_id=chat_id, reply_markup=self._main_keyboard())
            return

        if not self.is_authorized_chat(chat_id):
            self.state_store.log_audit(
                category="TELEGRAM_BLOCKED",
                severity="WARNING",
                message=f"Từ chối lệnh từ Telegram lạ chat_id={chat_id}",
                payload={"chat_id": chat_id},
            )
            return

        if cmd in ("/menu", "/help"):
            await self.send_message("📱 Bảng điều khiển nhanh AlphaVN:", chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd == "/otp":
            await self._handle_otp_request(chat_id)
        elif cmd == "/unlock" and len(parts) >= 2:
            await self._handle_otp_verify(chat_id, parts[1], "email_otp")
        elif cmd == "/smart" and len(parts) >= 2:
            await self._handle_otp_verify(chat_id, parts[1], "smart_otp")
        elif OTP_DIGITS_RE.match(text):
            await self._handle_otp_verify(chat_id, text, self._preferred_otp_type, auto_fallback=True)
        elif cmd in ("/status", "/sodu"):
            txt = await self._build_status_text()
            await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd in ("/quet", "/scan"):
            await self._handle_scan_now(chat_id)
        elif cmd == "/stops":
            txt = await self._build_stops_text()
            await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd == "/bot":
            arg = parts[1].lower() if len(parts) >= 2 else ""
            if arg in ("on", "bat", "1"):
                await self.auto_bot.configure(enabled=True)
                await self.send_message("🟢 Đã BẬT Robot Tự Động Mua & Bán 100%!", chat_id=chat_id, reply_markup=self._main_keyboard())
            elif arg in ("off", "tat", "0"):
                await self.auto_bot.configure(enabled=False)
                await self.send_message("⚪ Đã TẠM DỪNG Robot Tự Động.", chat_id=chat_id, reply_markup=self._main_keyboard())
            else:
                st = self.auto_bot.status()
                await self.send_message(
                    f"Trạng thái Robot: {'ĐANG BẬT' if st.enabled else 'ĐANG TẮT'}. Nhắn '/bot on' hoặc '/bot off'.",
                    chat_id=chat_id,
                    reply_markup=self._main_keyboard(),
                )
        elif cmd == "/stop":
            self.risk_manager.trigger_kill_switch("Kích hoạt lệnh /stop từ Telegram")
            await self.send_message("🛑 ĐÃ KHÓA KHẨN CẤP (Kill Switch) — Tạm ngừng mọi lệnh MUA mới!", chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd == "/resume":
            self.risk_manager.reset_kill_switch()
            await self.send_message("✅ Đã GỠ Khóa Khẩn Cấp — Robot hoạt động lại bình thường!", chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd == "/tatmay":
            await self._handle_ask_shutdown(chat_id)
        elif cmd == "/huytatmay":
            self._execute_windows_shutdown(abort=True)
            await self.send_message(
                "🛟 Đã gửi lệnh hủy tắt nguồn Laptop (`shutdown /a`).",
                chat_id=chat_id,
                reply_markup=self._main_keyboard(),
            )
        else:
            await self.send_message(
                "Mình chưa rõ lệnh này — bạn bấm nút bên dưới hoặc gõ thẳng 6 số OTP để mở khóa nhé!",
                chat_id=chat_id,
                reply_markup=self._main_keyboard(),
            )
