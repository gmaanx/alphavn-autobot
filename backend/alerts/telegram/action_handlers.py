import asyncio
from datetime import datetime, timedelta
import re
import subprocess
import sys
from typing import Any, Literal

import httpx
import pandas as pd

from backend.brokers.dnse_adapter import DNSELightSpeedAdapter
from backend.brokers.live_auto_bot import LiveAutoTradingBot
from backend.config import Settings
from backend.core.database import DuckDBStore, SQLiteStateStore
from backend.core.models import OrderRequest, OrderSide, OrderStatus, OrderType
from backend.core.vn_rules import ICT_TZ, format_t25_unlock_eta_vi, round_price_to_tick, to_ict
from backend.data.macro_event_tape_service import GLOBAL_MACRO_EVENT_TAPE
from backend.data.market_intel_service import MarketIntelligenceService
from backend.data.vnstock_service import (
    KNOWN_SYMBOL_METADATA,
    VNStockDataService,
    get_symbol_metadata,
    resolve_symbol_exchange,
)
from backend.quant.barbell_65_35_engine import build_barbell_dual_sleeve_plan
from backend.quant.deep_brain import DeepMarketBrain
from backend.quant.derivatives_sniper import VN30FuturesSniperEngine
from backend.quant.evolution_monte_carlo import GLOBAL_BANDIT_MEMORY
from backend.quant.million_vnd_campaign import build_million_vnd_campaign_plan
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER
from backend.quant.t25_thousand_case_advisor import GLOBAL_T25_TOPUP_ADVISOR
from backend.risk.manager import HardRiskManager

OTP_DIGITS_RE = re.compile(r"^\d{4,8}$")
TICKER_SYM_RE = re.compile(r"^[A-Za-z]{3}$")



class TelegramActionHandlersMixin:
    async def _handle_ask_remote_order(
        self,
        chat_id: str,
        side: OrderSide,
        symbol: str,
        qty: int,
        price_vnd: int,
    ) -> None:
        dnse_st = self.dnse_adapter.get_connection_status()
        otp_warn = (
            "✅ Phiên OTP 8H đang mở — lệnh sẽ vào thẳng sàn ngay khi bấm xác nhận!"
            if dnse_st.trading_token_active
            else "⚠️ Chưa mở khóa OTP 8H — hãy mở OTP trước khi gửi lệnh thật!"
        )
        side_vi = "MUA" if side == OrderSide.BUY else "BÁN"
        total_vnd = qty * price_vnd
        cb_exec = f"cb:exec_{'buy' if side == OrderSide.BUY else 'sell'}:{symbol}:{qty}:{price_vnd}"
        msg = (
            f"⚠️ XÁC NHẬN ĐẶT LỆNH {side_vi} THẬT TRÊN ENTRADE X?\n\n"
            f"• Mã cổ phiếu: {symbol} ({resolve_symbol_exchange(symbol).value})\n"
            f"• Loại lệnh: {side_vi} LO (Gói Tiền mặt 100%)\n"
            f"• Khối lượng: {qty:,} cp {'(Lô lẻ)' if qty < 100 else '(Lô chẵn)'}\n"
            f"• Giá đặt LO: {price_vnd:,.0f} đ/cp\n"
            f"• Tổng giá trị ước tính: ~{total_vnd:,.0f} đ\n"
            f"• {otp_warn}"
        )
        markup = {
            "inline_keyboard": [
                [{"text": f"✅ XÁC NHẬN {side_vi} {qty} CP {symbol}", "callback_data": cb_exec}],
                [{"text": "❌ Hủy Lệnh Này", "callback_data": "cb:menu"}],
            ]
        }
        await self.send_message(msg, chat_id=chat_id, reply_markup=markup)

    async def _handle_exec_remote_order(
        self,
        chat_id: str,
        side: OrderSide,
        symbol: str,
        qty: int,
        price_vnd: int,
    ) -> None:
        exch = resolve_symbol_exchange(symbol)
        limits = await self.dnse_adapter.fetch_symbol_price_limits_vnd(symbol, odd_lot=(qty < 100))
        ref_px = float(price_vnd)
        clamped_px = float(price_vnd)
        if limits is not None:
            ref_px, fl_px, ce_px = limits
            clamped_px = min(max(float(price_vnd), fl_px), ce_px)
        final_px = round_price_to_tick(clamped_px, exch, direction="down" if side == OrderSide.BUY else "up")
        sl_px = round_price_to_tick(final_px * 0.94, exch, direction="down") if side == OrderSide.BUY else None
        tp_px = round_price_to_tick(final_px * 1.12, exch, direction="up") if side == OrderSide.BUY else None

        req = OrderRequest(
            symbol=symbol,
            exchange=exch,
            side=side,
            order_type=OrderType.LO,
            quantity=qty,
            price_vnd=final_px,
            reference_price_vnd=ref_px,
            stop_loss_vnd=sl_px,
            take_profit_vnd=tp_px,
            bypass_session_filter=True,
            allow_odd_lot=(qty < 100),
            timestamp=datetime.now(tz=ICT_TZ),
            reason="TELEGRAM_LENH_TAY_2_BUOC",
        )
        rec = await self.dnse_adapter.submit_order(req)
        if rec.status in (OrderStatus.PENDING, OrderStatus.FILLED):
            txt = (
                f"✅ ĐÃ GỬI LỆNH THẬT LÊN ENTRADE X (#{rec.order_id})!\n"
                f"• Lệnh: {side.value} {qty:,} cp {symbol} @ {final_px:,.0f} đ/cp\n"
                f"• Trạng thái sàn: {rec.status.value} ({rec.reason})"
            )
        else:
            txt = f"❌ Sàn từ chối / Chưa gửi được lệnh {symbol}: {rec.reason}"
        await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())

    async def _handle_futures_tournament(self, chat_id: str) -> None:
        await self.send_message("🏆 Đang phân tích đa khung 1m/5m/15m Hợp đồng Phái sinh VN30F1M để đua Giải Tân Binh...", chat_id=chat_id)
        try:
            sig = await asyncio.to_thread(self.futures_sniper.analyze_live_futures, None, None, None, None, True)
            bt = sig.backtest_5d
            lines = [
                f"🏆 BẮN TỈA GIẢI TÂN BINH PHÁI SINH ({sig.krx_order_symbol} / VN30F1M)",
                f"• Giá Hợp đồng: {sig.futures_price:,.1f} | VN30 cơ sở: {sig.vn30_spot_price:,.2f} (Độ lệch Basis: {sig.basis_points:+.2f} điểm)",
                f"• Đồng thuận 3 khung: 1m={sig.trend_1m} · 5m={sig.trend_5m} · 15m={sig.trend_15m} | VWAP-5m={sig.vwap_5m:,.1f}",
                f"• Dòng lệnh Orderflow: {sig.cvd_pressure_vi}",
                f"• PHÁN QUYẾT T+0: {sig.action_title_vi} (Xác suất thắng kỳ vọng: {sig.confidence_win_prob_pct:.1f}%)",
                f"• Kịch bản điểm: Vào {sig.entry_price:.1f} | Khóa thắng TP1 {sig.tp1_lock_win_price:.1f} | Gồng TP2 {sig.tp2_runner_price:.1f} | Cắt lỗ SL {sig.stop_loss_price:.1f}",
                "\n📈 Kiểm chứng thực nghiệm trên VN30F1M thật:",
                f"  • Tỷ lệ thắng: {bt.win_rate_pct:.2f}% ({bt.winning_trades}/{bt.total_trades} lệnh thắng · PF {bt.profit_factor:.2f})",
                f"  • Tổng điểm lãi ròng: {bt.total_net_points:+.2f} điểm (~{bt.estimated_net_profit_vnd_1_contract:+,.0f} đ / 1 HĐ)",
                f"\n💰 Ký quỹ tối thiểu bắt buộc của HNX/DNSE (Gói {sig.dnse_initial_margin_rate_pct:.2f}%): ~{sig.min_margin_1_contract_vnd:,.0f} đ / 1 Hợp đồng (Đánh T+0 Long/Short 2 chiều đóng mở ngay trong phút, không chờ T+2.5!).",
            ]
            px_int10 = int(round(sig.entry_price * 10.0))
            kb: list[list[dict[str, str]]] = [
                [
                    {"text": f"🟢 Đánh LONG 1 HĐ {sig.krx_order_symbol} @ {sig.entry_price:.1f}", "callback_data": f"cb:ask_fut:LONG:{sig.krx_order_symbol}:{px_int10}"},
                ],
                [
                    {"text": f"🔴 Đánh SHORT 1 HĐ {sig.krx_order_symbol} @ {sig.entry_price:.1f}", "callback_data": f"cb:ask_fut:SHORT:{sig.krx_order_symbol}:{px_int10}"},
                ],
                [{"text": "🔙 Bảng Điều Khiển Chính", "callback_data": "cb:menu"}],
            ]
            await self.send_message("\n".join(lines), chat_id=chat_id, reply_markup={"inline_keyboard": kb})
        except Exception as exc:
            await self.send_message(f"⚠️ Lỗi phân tích Phái sinh: {exc}", chat_id=chat_id, reply_markup=self._main_keyboard())

    async def _handle_ask_futures_order(self, chat_id: str, side: Literal["LONG", "SHORT"], symbol: str, px_int10: int) -> None:
        px_pts = px_int10 / 10.0
        req_margin = px_pts * 100_000.0 * 0.1848
        msg = (
            f"⚠️ XÁC NHẬN ĐẶT LỆNH PHÁI SINH {side} 1 HỢP ĐỒNG ({symbol})?\n\n"
            f"• Vị thế: {side} 1 HĐ @ {px_pts:.1f} điểm\n"
            f"• Tiền ký quỹ yêu cầu trong Tiểu khoản Phái sinh: ~{req_margin:,.0f} đ\n"
            "• Lưu ý: Giao dịch T+0 khớp thật trực tiếp trên Sở HNX."
        )
        markup = {
            "inline_keyboard": [
                [{"text": f"✅ XÁC NHẬN {side} 1 HĐ {symbol}", "callback_data": f"cb:exec_fut:{side}:{symbol}:{px_int10}"}],
                [{"text": "❌ Hủy Lệnh", "callback_data": "cb:menu"}],
            ]
        }
        await self.send_message(msg, chat_id=chat_id, reply_markup=markup)

    async def _handle_exec_futures_order(self, chat_id: str, side: Literal["LONG", "SHORT"], symbol: str, px_int10: int) -> None:
        px_pts = px_int10 / 10.0
        try:
            res = await self.dnse_adapter.submit_derivative_order(symbol=symbol, side=side, quantity=1, price_points=px_pts, order_type="LO")
            await self.send_message(
                f"✅ ĐÃ GỬI LỆNH PHÁI SINH {side} 1 HĐ {symbol} @ {px_pts:.1f} LÊN DNSE!\nPhản hồi: {res.get('dnse_response')}",
                chat_id=chat_id,
                reply_markup=self._main_keyboard(),
            )
        except Exception as exc:
            await self.send_message(
                f"❌ Chưa đặt được lệnh Phái sinh {symbol}: {exc}\n(Lưu ý: Để mở 1 Hợp đồng Phái sinh cần nộp ~33–35 triệu VNĐ tiền ký quỹ vào Tiểu khoản Phái sinh trên app Entrade X).",
                chat_id=chat_id,
                reply_markup=self._main_keyboard(),
            )

    async def _handle_otp_request(self, chat_id: str) -> None:
        self._preferred_otp_type = "email_otp"
        try:
            res = await self.dnse_adapter.request_email_otp()
            msg = (
                f"📧 {res.get('message_vi', 'Đã gửi mã OTP về Email!')}\n\n"
                "👉 Bước tiếp theo: Mở Gmail cuộn xuống bức thư MỚI NHẤT lấy 6 chữ số rồi nhắn thẳng 6 số đó vào khung chat này "
                "(ví dụ: 482915) là mở khóa tự động 8 tiếng ngay lập tức!\n"
                "(Nếu bạn dùng Smart OTP trên app Entrade X thì cũng chỉ cần gõ thẳng 6 số vào đây!)"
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
        await self.send_message("🔎 Đang quét xung kích toàn sàn 3 sàn (136 Huyền thoại + 128 Toán + Nến 15m + Sóng Ngành)...", chat_id=chat_id)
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
            pacing = str(plan.get("capital_pacing_mode_vi", "")) if isinstance(plan, dict) else ""
            lat = float(plan.get("compute_latency_ms", 0.0)) if isinstance(plan, dict) else 0.0

            msg = (
                f"⚡ KẾT QUẢ QUÉT XUNG KÍCH {u_size} MÃ TOÀN SÀN ({lat:.0f} ms):\n"
                f"• Thị trường: {badge}\n"
                f"• Nhịp đi vốn: {pacing}\n"
                f"• Ứng viên kế tiếp số #1: {sym} ({exch}) — {score:.1f}/100đ (Hội tụ: {conf:.1f}%)\n"
                f"• Phán quyết: {verdict}\n"
                f"• Phương án dự kiến: {qty} cp @ {entry_px:,.0f}đ | Chốt lời: {tp_px:,.0f}đ | Cắt lỗ: {sl_px:,.0f}đ\n"
                f"• Số lệnh thật vừa đặt trong vòng này: {len(executed) if isinstance(executed, list) else 0}"
            )
            await self.send_message(msg, chat_id=chat_id, reply_markup=self._main_keyboard())
        except Exception as exc:
            await self.send_message(f"⚠️ Lỗi khi quét sàn: {exc}", chat_id=chat_id)
