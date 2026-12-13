import re
from typing import Any, Literal

from backend.core.models import OrderSide

OTP_DIGITS_RE = re.compile(r"^\d{4,8}$")
TICKER_SYM_RE = re.compile(r"^[A-Za-z]{3}$")


class TelegramUpdateRouterMixin:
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
            if cb_data == "cb:menu":
                await self.send_message("📱 Trạm Chỉ Huy AlphaVN:", chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:otp":
                await self._handle_otp_request(chat_id)
            elif cb_data == "cb:status":
                txt = await self._build_status_text()
                await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:eod_report":
                txt = await self._build_eod_report_text()
                await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:scan":
                await self._handle_scan_now(chat_id)
            elif cb_data == "cb:ml_status":
                txt = await self._build_ml_panel_text()
                await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:vimo":
                txt = await self._build_v13_compass_text()
                await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:barbell":
                txt = await self._build_v14_barbell_text()
                await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:topup_1000":
                await self.send_message("💎 Đang quét xu hướng T+2.5 & tính hạn mức Nạp Min – Max từ mô hình 1.000 Case...", chat_id=chat_id)
                txt_tp = await self._build_v22_topup_text(force_retune=False)
                await self.send_message(txt_tp, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:apex":
                txt_ap = await self._build_v21_apex_text()
                await self.send_message(txt_ap, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:vault_v24":
                txt_v, mk_v = await self._build_withdrawal_vault_text_and_markup()
                await self.send_message(txt_v, chat_id=chat_id, reply_markup=mk_v)
            elif cb_data.startswith("cb:vault_preset:"):
                act_v = cb_data.split(":", 2)[2]
                await self._handle_vault_preset_callback(chat_id, act_v)
            elif cb_data == "cb:news_v24":
                await self._handle_news_radar_command(chat_id)
            elif cb_data == "cb:sprint4d_v24":
                await self._handle_sprint_4d_command(chat_id, force_sim=False)
            elif cb_data == "cb:postmortem10k_v25":
                await self._handle_ten_thousand_and_ms_command(chat_id, recalibrate=False)
            elif cb_data == "cb:campaign1m":
                txt_c, mk_c = await self._build_v16_campaign_text_and_markup()
                await self.send_message(txt_c, chat_id=chat_id, reply_markup=mk_c)
            elif cb_data.startswith("cb:set_goal:"):
                raw_g = cb_data.split(":", 2)[2]
                g_val: Any = raw_g if raw_g in (
                    "AUTO_MAX_COMPOUND_NEXUS",
                    "AUTO_TURBO_200PCT_MONTH1",
                    "AUTO_CAMPAIGN_1M_VND",
                    "AUTO_HOUSE_VAULT_COMPOUNDER",
                ) else "AUTO_MAX_COMPOUND_NEXUS"
                st_g = await self.auto_bot.set_goal_mode(g_val)
                await self.send_message(
                    f"✅ ĐÃ CHUYỂN CHẾ ĐỘ TỰ ĐỘNG 100% SANG:\n👉 {st_g.goal_title_vi}\n"
                    f"• Chu kỳ tự động quét & đặt lệnh thật: mỗi {st_g.interval_seconds} giây!\n"
                    "• Robot sẽ tự động xếp hạng tốc độ nhân vốn Kelly g* trên 482 CW + 3 Sàn và tự mua/bán khép kín mà bạn không cần bấm tay!",
                    chat_id=chat_id,
                    reply_markup=self._main_keyboard(),
                )
            elif cb_data == "cb:futures":
                await self._handle_futures_tournament(chat_id)
            elif cb_data.startswith("cb:ask_fut:"):
                seg = cb_data.split(":")
                if len(seg) == 5:
                    f_side: Literal["LONG", "SHORT"] = "LONG" if seg[2] == "LONG" else "SHORT"
                    await self._handle_ask_futures_order(chat_id, f_side, seg[3], int(seg[4]))
            elif cb_data.startswith("cb:exec_fut:"):
                seg = cb_data.split(":")
                if len(seg) == 5:
                    f_side_e: Literal["LONG", "SHORT"] = "LONG" if seg[2] == "LONG" else "SHORT"
                    await self._handle_exec_futures_order(chat_id, f_side_e, seg[3], int(seg[4]))
            elif cb_data == "cb:stops":
                txt = await self._build_stops_text()
                await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
            elif cb_data == "cb:toggle_autopilot_one":
                currently_active = self.auto_bot.status().enabled and (not self.risk_manager.kill_switch_active)
                if currently_active:
                    await self.auto_bot.configure(enabled=False)
                    self.risk_manager.trigger_kill_switch("Tạm dừng 1 chạm trên Telegram")
                    await self.send_message(
                        "⏸️ ĐÃ TẠM DỪNG TỰ ĐỘNG — Robot ngừng mở lệnh mua mới (các mốc bảo vệ vẫn giữ an toàn). Bấm [▶️ Bật Tự Động 100%] bất cứ lúc nào để chạy lại!",
                        chat_id=chat_id,
                        reply_markup=self._main_keyboard(),
                    )
                else:
                    self.risk_manager.reset_kill_switch()
                    await self.auto_bot.configure(enabled=True)
                    await self.auto_bot.trigger_immediate_scan()
                    await self.send_message(
                        "🟢 ĐÃ BẬT TỰ ĐỘNG HOÀN TOÀN 100% — Robot tự quét 9 Thế Đánh (81–91%), tự mua/khóa lãi/né tin xấu/chốt lời T+2.5 khép kín!",
                        chat_id=chat_id,
                        reply_markup=self._main_keyboard(),
                    )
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
            elif cb_data.startswith("cb:ask_buy:") or cb_data.startswith("cb:ask_sell:"):
                seg = cb_data.split(":")
                if len(seg) == 5:
                    sd = OrderSide.BUY if seg[1] == "ask_buy" else OrderSide.SELL
                    await self._handle_ask_remote_order(chat_id, sd, seg[2], int(seg[3]), int(seg[4]))
            elif cb_data.startswith("cb:exec_buy:") or cb_data.startswith("cb:exec_sell:"):
                seg = cb_data.split(":")
                if len(seg) == 5:
                    sd = OrderSide.BUY if seg[1] == "exec_buy" else OrderSide.SELL
                    await self._handle_exec_remote_order(chat_id, sd, seg[2], int(seg[3]), int(seg[4]))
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
                "🚀 ALPHAVN v25.2 — CHẾ ĐỘ TỰ ĐỘNG HOÀN TOÀN 100% (TỐI GIẢN 5 NÚT)!\n"
                f"🔐 Đã khóa độc quyền cho máy của bạn (Chat ID: {chat_id}).\n\n"
                "🤖 BẠN KHÔNG CẦN BẤM GÌ NHIỀU — MỌI THỨ ĐÃ TỰ ĐỘNG HẾT:\n"
                "1️⃣ Đầu ngày chỉ cần mở OTP 8 tiếng 1 lần (bấm [🔑 Mở Khóa OTP] hoặc nhắn thẳng 6 số).\n"
                "2️⃣ Nạp tiền vào là Robot tự chia nhịp đánh 9 Thế Đánh (Tỷ lệ thắng 81–91%, phản xạ 0,2ms), tự khóa hòa vốn, tự né tin xấu & tự chốt lời T+2.5.\n"
                "3️⃣ Khi cần rút tiền chỉ cần bấm [🏦 Rút Tiền / Hẹn Rút] hoặc nhắn `/rut 500k` / `/rut 4tr 07/12`.\n"
                "4️⃣ Khi hết phiên muốn tắt PC từ xa chỉ cần bấm [🔌 Tắt Máy Từ Xa] (có xác nhận 2 bước & nút hủy 15 giây)!"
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
            await self.send_message("📱 Trạm Chỉ Huy AlphaVN:", chat_id=chat_id, reply_markup=self._main_keyboard())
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
        elif cmd in ("/baocao", "/report", "/eod"):
            txt = await self._build_eod_report_text()
            await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd == "/soi" and len(parts) >= 2:
            await self._handle_symbol_inspect(chat_id, parts[1])
        elif len(parts) == 1 and TICKER_SYM_RE.match(text):
            await self._handle_symbol_inspect(chat_id, text)
        elif cmd in ("/quet", "/scan"):
            await self._handle_scan_now(chat_id)
        elif cmd in ("/ml", "/alpha500", "/ai"):
            txt = await self._build_ml_panel_text()
            await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd in ("/vimo", "/compass", "/thompson", "/monte"):
            txt = await self._build_v13_compass_text()
            await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd in ("/tadoi", "/barbell", "/duphong"):
            txt = await self._build_v14_barbell_text()
            await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd in ("/napthem", "/topup", "/1000case", "/t25"):
            txt_tp = await self._build_v22_topup_text(force_retune=False)
            await self.send_message(txt_tp, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd == "/retune1000":
            await self.send_message("🔬 Đang quét lại toàn bộ 1.000 kịch bản lịch sử thực tế để tái hiệu chuẩn mô hình T+2.5...", chat_id=chat_id)
            txt_rt = await self._build_v22_topup_text(force_retune=True)
            await self.send_message(txt_rt, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd in ("/apex", "/toicuong", "/8ngach"):
            txt_ap = await self._build_v21_apex_text()
            await self.send_message(txt_ap, chat_id=chat_id, reply_markup=self._main_keyboard())
        elif cmd in ("/rut", "/ruttien", "/ketrut", "/vault"):
            await self._handle_withdrawal_command(chat_id, parts[1:])
        elif cmd in ("/huyrut", "/moket"):
            await self._handle_withdrawal_command(chat_id, ["huy"])
        elif cmd in ("/tintuc", "/news", "/tin"):
            await self._handle_news_radar_command(chat_id)
        elif cmd in ("/4ngay", "/chiendich4tr", "/4tr", "/sprint"):
            force_s = len(parts) >= 2 and parts[1].lower() in ("retune", "run", "1000")
            await self._handle_sprint_4d_command(chat_id, force_sim=force_s)
        elif cmd in ("/10000", "/10k", "/ms", "/tocdo"):
            recal_f = len(parts) >= 2 and parts[1].lower() in ("retune", "run", "recal")
            await self._handle_ten_thousand_and_ms_command(chat_id, recalibrate=recal_f)
        elif cmd in ("/1trieu", "/cw", "/1m", "/chiendich", "/muanha", "/200"):
            txt_c, mk_c = await self._build_v16_campaign_text_and_markup()
            await self.send_message(txt_c, chat_id=chat_id, reply_markup=mk_c)
        elif cmd in ("/phaisinh", "/ps", "/futures"):
            await self._handle_futures_tournament(chat_id)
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
                "💡 Bạn có thể bấm nút bên dưới, gõ 6 số OTP để mở khóa, hoặc gõ thẳng 3 chữ cái mã cổ phiếu (VD: CTI, HPG) để soi nhanh nhé!",
                chat_id=chat_id,
                reply_markup=self._main_keyboard(),
            )
