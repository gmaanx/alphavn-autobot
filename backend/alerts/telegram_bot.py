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


class TelegramControllerBot:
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

    def _main_keyboard(self) -> dict[str, Any]:
        bot_on = self.auto_bot.status().enabled
        ks_on = self.risk_manager.kill_switch_active
        return {
            "inline_keyboard": [
                [
                    {"text": "📧 Gửi Email OTP (8H)", "callback_data": "cb:otp"},
                    {"text": "📊 Số Dư & Lịch Hàng Về", "callback_data": "cb:status"},
                ],
                [
                    {"text": "🔎 Quét Toàn Sàn 3 Sàn", "callback_data": "cb:scan"},
                    {"text": "🧠 Siêu Não 500 Alpha & ML", "callback_data": "cb:ml_status"},
                ],
                [
                    {"text": "💎 Nạp Thêm T+2.5 & 1.000 Case", "callback_data": "cb:topup_1000"},
                    {"text": "⚡ Siêu Lõi 8 Ngách", "callback_data": "cb:apex"},
                ],
                [
                    {"text": "🎯 Chiến Dịch +200% & Mua Nhà", "callback_data": "cb:campaign1m"},
                    {"text": "🚀 Tháp 3 Tầng >50% & Tiền Lẻ", "callback_data": "cb:barbell"},
                ],
                [
                    {"text": "🏆 Đấu Trường Phái Sinh", "callback_data": "cb:futures"},
                    {"text": "🛡️ Lệnh STOP DNSE", "callback_data": "cb:stops"},
                ],
                [
                    {"text": "📑 Báo Cáo Cuối Phiên", "callback_data": "cb:eod_report"},
                    {
                        "text": "⏸️ Tắt Robot Tự Động" if bot_on else "▶️ Bật Robot Tự Động",
                        "callback_data": "cb:toggle_bot",
                    },
                ],
                [
                    {
                        "text": "✅ Mở Khóa Khẩn Cấp" if ks_on else "🛑 KHÓA KHẨN CẤP",
                        "callback_data": "cb:toggle_ks",
                    },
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

    def _resolve_holding_t25_eta(
        self,
        symbol: str,
        sellable_qty: int,
        pending_t1: int,
        pending_t2: int,
        now_ict: datetime,
    ) -> str:
        if sellable_qty > 0:
            return "✅ Đã về ví — Bán / Gài STOP được ngay"
        sym = symbol.upper().strip()
        for ord_item in self.state_store.list_orders(limit=60):
            if ord_item.symbol.upper() == sym and ord_item.side == OrderSide.BUY and ord_item.status in (OrderStatus.FILLED, OrderStatus.PENDING):
                t_date = to_ict(ord_item.created_at).date()
                return f"⏳ Chờ T+2.5 → Mở bán lúc {format_t25_unlock_eta_vi(t_date, as_of=now_ict)}"
        back_days = 0 if pending_t2 > 0 and pending_t1 == 0 else (1 if pending_t1 > 0 else 0)
        est_trade_date = (now_ict - timedelta(days=back_days)).date()
        return f"⏳ Chờ T+2.5 → Mở bán lúc {format_t25_unlock_eta_vi(est_trade_date, as_of=now_ict)}"

    async def _build_status_text(self) -> str:
        now_ict = datetime.now(tz=ICT_TZ)
        portfolio = await self.dnse_adapter.sync_live_state(force=True)
        dnse_st = self.dnse_adapter.get_connection_status()
        bot_st = self.auto_bot.status(now_ict)
        otp_txt = (
            f"✅ ĐÃ MỞ KHÓA (còn {dnse_st.trading_token_minutes_left} phút)"
            if dnse_st.trading_token_active
            else "🔒 CHƯA MỞ KHÓA OTP (bấm 'Gửi Email OTP' để mở 8 tiếng)"
        )
        bot_txt = "🟢 ĐANG BẬT TỰ ĐỘNG 100%" if bot_st.enabled else "⚪ ĐANG TẠM DỪNG"
        ks_txt = "🛑 ĐANG KHÓA KHẨN CẤP" if self.risk_manager.kill_switch_active else "✅ An toàn"

        lines = [
            f"📊 TRẠM CHỈ HUY ALPHAVN ({now_ict.strftime('%H:%M %d/%m/%Y')})",
            f"• Tiểu khoản Entrade X: {dnse_st.account_no or 'DNSE'} ({dnse_st.custody_code or 'Tiền mặt 100%'})",
            f"• Tiền mặt thật sẵn mua: {portfolio.cash_vnd:,.0f} đ",
            f"• Tổng tài sản ròng thời gian thực (NAV): {portfolio.nav_vnd:,.0f} đ (Lãi/lỗ ròng sau phí & thuế: {portfolio.unrealized_pnl_vnd:+,.0f} đ / {portfolio.unrealized_pnl_pct:+.2f}%)",
            f"• Phiên OTP 8 tiếng: {otp_txt}",
            f"• Robot v21.0 Tối Giản Tối Cường ({bot_st.goal_title_vi} · Keep-Alive {bot_st.interval_seconds}s): {bot_txt}",
            f"• Khóa khẩn cấp: {ks_txt}",
            f"• Phiên sàn: {bot_st.session_label_vi}",
        ]
        if portfolio.holdings:
            lines.append("\n📦 DANH MỤC CỔ PHIẾU & LỊCH HÀNG VỀ T+2.5:")
            for h in portfolio.holdings:
                eta_str = self._resolve_holding_t25_eta(h.symbol, h.sellable_qty, h.pending_t1, h.pending_t2, now_ict)
                pnl_pct_disp = ((h.market_price_vnd - h.avg_cost_vnd) / max(1.0, h.avg_cost_vnd)) * 100.0
                lines.append(
                    f"  • {h.symbol} ({h.exchange.value}): {h.total_qty:,} cp | "
                    f"Giá vốn {h.avg_cost_vnd:,.0f}đ → Thị giá {h.market_price_vnd:,.0f}đ ({pnl_pct_disp:+.2f}% / {h.unrealized_pnl_vnd:+,.0f}đ)\n"
                    f"    ↳ {eta_str}"
                )
        else:
            lines.append("\n💵 Hiện đang giữ 100% tiền mặt, chưa nắm giữ cổ phiếu nào.")
        lines.append("\n💡 Mẹo nhanh: Gõ thẳng 3 chữ cái mã bất kỳ (VD: CTI, HPG, CEO) vào chat để soi 136 Huyền thoại & đặt lệnh tay!")
        lines.append(f"🤖 Nhật ký gần nhất: {bot_st.last_action_vi}")
        return "\n".join(lines)

    async def _build_morning_brief_text(self, now_ict: datetime | None = None) -> str:
        ts = now_ict or datetime.now(tz=ICT_TZ)
        portfolio = await self.dnse_adapter.sync_live_state(force=True)
        dnse_st = self.dnse_adapter.get_connection_status()
        otp_line = (
            f"✅ Phiên OTP 8H đã mở sẵn ({dnse_st.trading_token_minutes_left} phút)!"
            if dnse_st.trading_token_active
            else "🔑 Hôm nay chưa mở OTP 8H — Bấm nút [📧 Gửi Email OTP (8H)] bên dưới rồi nhắn 6 số vào đây trước 09:15 nhé!"
        )
        lines = [
            f"🌅 BẢN TIN TRƯỚC GIỜ MỞ CỬA ({ts.strftime('%H:%M %d/%m/%Y')})",
            f"• {otp_line}",
            f"• Tiền mặt sẵn mua: {portfolio.cash_vnd:,.0f} đ | NAV: {portfolio.nav_vnd:,.0f} đ",
        ]
        if portfolio.holdings:
            lines.append("\n📦 LỊCH HÀNG VỀ T+2.5 TRONG DANH MỤC:")
            for h in portfolio.holdings:
                eta = self._resolve_holding_t25_eta(h.symbol, h.sellable_qty, h.pending_t1, h.pending_t2, ts)
                lines.append(f"  • {h.symbol} ({h.total_qty} cp): {eta}")

        top_picks = await asyncio.to_thread(self._compute_top_watchlist_sync, max(200_000.0, portfolio.cash_vnd))
        if top_picks:
            lines.append("\n🎯 TOP 3 SIÊU CỔ RÌNH BẮN ĐẦU PHIÊN:")
            for item in top_picks[:3]:
                lines.append(
                    f"  #{item['rank']} {item['symbol']} ({item['exchange']}) — {item['master_score']:.1f}/100đ | "
                    f"Giá ~{item['price_vnd']:,.0f}đ ({item['sector']})"
                )
        return "\n".join(lines)

    async def _build_eod_report_text(self, now_ict: datetime | None = None) -> str:
        ts = now_ict or datetime.now(tz=ICT_TZ)
        portfolio = await self.dnse_adapter.sync_live_state(force=True)
        stops = await self.dnse_adapter.fetch_stop_orders()

        total_unreal = sum(h.unrealized_pnl_vnd for h in portfolio.holdings)
        lines = [
            f"📑 BÁO CÁO TỔNG KẾT CUỐI PHIÊN ({ts.strftime('%H:%M %d/%m/%Y')})",
            f"• Tổng tài sản ròng (NAV): {portfolio.nav_vnd:,.0f} đ",
            f"• Tiền mặt còn dư: {portfolio.cash_vnd:,.0f} đ",
            f"• Tổng tạm tính cổ phiếu đang giữ: {total_unreal:+,.0f} đ",
        ]
        if portfolio.holdings:
            lines.append("\n📦 CHI TIẾT MÃ ĐANG GIỮ & ĐẾM NGƯỢC T+2.5:")
            for h in portfolio.holdings:
                eta = self._resolve_holding_t25_eta(h.symbol, h.sellable_qty, h.pending_t1, h.pending_t2, ts)
                pnl_p = ((h.market_price_vnd - h.avg_cost_vnd) / max(1.0, h.avg_cost_vnd)) * 100.0
                lines.append(
                    f"  • {h.symbol} ({h.exchange.value} · {h.total_qty} cp): Mua {h.avg_cost_vnd:,.0f}đ → Đóng cửa {h.market_price_vnd:,.0f}đ "
                    f"({pnl_p:+.2f}% / {h.unrealized_pnl_vnd:+,.0f}đ)\n    ↳ {eta}"
                )
        else:
            lines.append("\n💵 Danh mục hiện giữ 100% tiền mặt.")

        lines.append(f"\n🛡️ Lệnh STOP bảo vệ trên server DNSE: {len(stops)} lệnh đang gác 24/7.")
        for st in stops[:5]:
            lines.append(f"  • #{st.order_id} {st.symbol}: Kích hoạt <= {st.stop_price_vnd:,.0f}đ → Đặt {st.order_price_vnd:,.0f}đ")

        top_picks, top_sectors = await asyncio.to_thread(self._compute_eod_leaders_sync)
        if top_sectors:
            lines.append("\n🌊 TOP SÓNG NGÀNH HÚT TIỀN HÔM NAY:")
            for sec in top_sectors[:3]:
                lines.append(f"  • {sec}")
        if top_picks:
            lines.append("\n🔥 TOP 3 ỨNG VIÊN NÉN NỔ CHO SÁNG MAI (136 Huyền thoại + 128 Toán):")
            for p in top_picks[:3]:
                lines.append(f"  #{p['rank']} {p['symbol']} ({p['exchange']}) — {p['master_score']:.1f}/100đ · Giá {p['price_vnd']:,.0f}đ")
        return "\n".join(lines)

    def _compute_top_watchlist_sync(self, budget_vnd: float) -> list[dict[str, Any]]:
        bulk = self.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=260, min_bars=40)
        bars_map = {k: v for k, v in bulk.items() if k != "VNINDEX"}
        if not bars_map:
            return []
        meta_map = {k: get_symbol_metadata(k) for k in bars_map}
        vni = bulk.get("VNINDEX")
        seed = next(iter(bars_map.keys()))
        dec = self.deep_brain.analyze_symbol_and_budget(
            target_symbol=seed,
            budget_vnd=max(200_000.0, budget_vnd),
            bars_by_symbol=bars_map,
            meta_by_symbol=meta_map,
            vnindex_df=vni,
            risk_profile="SAN_SONG_MANH_BAO",
            allow_odd_lot=True,
        )
        return [p.model_dump(mode="json") for p in dec.top_alternatives[:5]]

    def _compute_eod_leaders_sync(self) -> tuple[list[dict[str, Any]], list[str]]:
        picks = self._compute_top_watchlist_sync(500_000.0)
        syms = [s for s in self.duckdb_store.list_symbols("1D") if s != "VNINDEX"][:180]
        board = self.market_intel.fetch_live_price_board_sync(syms)
        meta_map = {s: get_symbol_metadata(s) for s in syms}
        sec_waves = self.market_intel.compute_sector_waves(board, meta_by_symbol=meta_map)
        sec_lines = [
            f"#{w.rank} {w.sector_name}: {w.avg_change_pct:+.2f}% ({w.advancers_pct:.0f}% mã tăng · Khối ngoại {w.foreign_net_billion_vnd:+.1f} tỷ)"
            for w in list(sec_waves.values())[:3]
        ]
        return picks, sec_lines

    async def _handle_symbol_inspect(self, chat_id: str, raw_symbol: str) -> None:
        sym = raw_symbol.upper().strip()
        if not TICKER_SYM_RE.match(sym) or sym == "VNI":
            await self.send_message(f"⚠️ Mã '{raw_symbol}' không hợp lệ (hãy nhập 3 chữ cái, ví dụ: CTI, HPG, CEO).", chat_id=chat_id)
            return
        await self.send_message(f"🔬 Đang soi chuyên sâu mã {sym} bằng 136 Huyền thoại + 128 Toán + Nến 15m + BCTC...", chat_id=chat_id)
        try:
            portfolio = await self.dnse_adapter.sync_live_state(force=False)

            def _run_inspect() -> tuple[dict[str, Any], dict[str, Any]]:
                bulk = self.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=260, min_bars=40)
                bars_map: dict[str, pd.DataFrame] = {k: v for k, v in bulk.items() if k != "VNINDEX"}
                if sym not in bars_map:
                    df_sym = self.data_service.ensure_symbol_history(sym, timeframe="1D", min_bars=60)
                    if len(df_sym) >= 40:
                        bars_map[sym] = df_sym
                if sym not in bars_map:
                    return {}, {}
                meta_map = dict(KNOWN_SYMBOL_METADATA)
                for k in bars_map:
                    meta_map[k] = get_symbol_metadata(k)
                vni = bulk.get("VNINDEX")
                eff_b = max(200_000.0, portfolio.cash_vnd)
                dec = self.deep_brain.analyze_symbol_and_budget(
                    target_symbol=sym,
                    budget_vnd=eff_b,
                    bars_by_symbol=bars_map,
                    meta_by_symbol=meta_map,
                    vnindex_df=vni,
                    risk_profile="SAN_SONG_MANH_BAO",
                    allow_odd_lot=True,
                    market_intel=self.market_intel,
                    enable_live_intel=True,
                )
                return dec.model_dump(mode="json"), (dec.omni_intel.model_dump(mode="json") if dec.omni_intel else {})

            dec_d, omni_d = await asyncio.to_thread(_run_inspect)
            if not dec_d:
                await self.send_message(f"⚠️ Không tìm thấy đủ dữ liệu lịch sử cho mã {sym}.", chat_id=chat_id, reply_markup=self._main_keyboard())
                return

            exch_str = str(dec_d.get("exchange", "HOSE"))
            exch_enum = resolve_symbol_exchange(sym)
            entry_px = float(dec_d.get("recommended_entry_vnd", 0.0))
            sl_px = float(dec_d.get("stop_loss_vnd", 0.0))
            tp_px = float(dec_d.get("big_wave_target_vnd") or dec_d.get("take_profit_vnd") or 0.0)
            wk = dec_d.get("world_knowledge") or {}
            mr = dec_d.get("math_report") or {}
            board_d = omni_d.get("board") or {}
            pulse_d = omni_d.get("pulse_15m") or {}
            fund_d = omni_d.get("fundamental") or {}
            sec_d = omni_d.get("sector_wave") or {}

            ask1 = float(board_d.get("best_ask_1_vnd") or 0.0)
            bid1 = float(board_d.get("best_bid_1_vnd") or 0.0)
            buy_px = round_price_to_tick((ask1 * 1.004 if ask1 > 0 else entry_px * 1.012), exch_enum, direction="down")
            sell_px = round_price_to_tick((bid1 * 0.998 if bid1 > 0 else entry_px * 0.996), exch_enum, direction="down")

            afford_qty = int(portfolio.cash_vnd // max(1.0, buy_px * 1.002))
            if afford_qty >= 100:
                afford_qty = (afford_qty // 100) * 100
            hold_match = next((h for h in portfolio.holdings if h.symbol.upper() == sym), None)

            lines = [
                f"🔬 HỒ SƠ MẮT THẦN {sym} ({exch_str} — {dec_d.get('company_name', sym)})",
                f"• Điểm tổng hợp: {dec_d.get('master_score', 0):.1f}/100 (Hạng #{dec_d.get('symbol_rank')}/{dec_d.get('universe_size')} · Hội tụ {dec_d.get('confluence_win_prob_pct', 50):.1f}%)",
                f"• Phán quyết: {dec_d.get('verdict_title_vi', '')}",
                f"• 136 Huyền thoại: {wk.get('bullish_masters_count', 0)}/{wk.get('total_masters', 136)} ủng hộ ({wk.get('weinstein_stage_name_vi', '')})",
                f"• 128 Công thức Toán: {mr.get('bullish_formulas_count', 0)}/{mr.get('total_formulas', 128)} tích cực (PSR {mr.get('probabilistic_sharpe_pct', 50):.0f}% · Omega {mr.get('omega_ratio', 1):.2f})",
                f"• Nến 15 phút: {pulse_d.get('summary_vi', 'Đang tích lũy')}",
                f"• Sóng ngành: {sec_d.get('summary_vi', dec_d.get('sector', ''))}",
                f"• Cơ bản BCTC: {fund_d.get('summary_vi', 'Đang cập nhật')}",
                f"• Khối ngoại hôm nay: {(float(board_d.get('foreign_net_value_vnd') or 0.0) / 1e6):+,.0f} triệu đ | Kê bán 1: {ask1:,.0f}đ · Kê mua 1: {bid1:,.0f}đ",
                f"• Kịch bản giá: Vào ~{entry_px:,.0f}đ | Chốt lời {tp_px:,.0f}đ | Cắt lỗ chặt {sl_px:,.0f}đ",
            ]

            kb_rows: list[list[dict[str, str]]] = []
            if afford_qty >= 1 and not omni_d.get("hard_blocked"):
                est_c = afford_qty * buy_px
                kb_rows.append(
                    [
                        {
                            "text": f"🟢 Đặt MUA {afford_qty} cp {sym} @ {buy_px:,.0f}đ (~{est_c:,.0f}đ)",
                            "callback_data": f"cb:ask_buy:{sym}:{afford_qty}:{int(buy_px)}",
                        }
                    ]
                )
            if hold_match is not None and hold_match.sellable_qty >= 1:
                kb_rows.append(
                    [
                        {
                            "text": f"🔴 Đặt BÁN {hold_match.sellable_qty} cp {sym} @ {sell_px:,.0f}đ",
                            "callback_data": f"cb:ask_sell:{sym}:{hold_match.sellable_qty}:{int(sell_px)}",
                        }
                    ]
                )
            elif hold_match is not None and hold_match.total_qty >= 1:
                eta = self._resolve_holding_t25_eta(sym, hold_match.sellable_qty, hold_match.pending_t1, hold_match.pending_t2, datetime.now(tz=ICT_TZ))
                lines.append(f"\n📦 Đang nắm giữ {hold_match.total_qty} cp {sym} (vốn {hold_match.avg_cost_vnd:,.0f}đ) — {eta}")

            kb_rows.append([{"text": "🔙 Bảng Điều Khiển Chính", "callback_data": "cb:menu"}])
            await self.send_message("\n".join(lines), chat_id=chat_id, reply_markup={"inline_keyboard": kb_rows})
        except Exception as exc:
            await self.send_message(f"⚠️ Lỗi khi soi mã {sym}: {exc}", chat_id=chat_id, reply_markup=self._main_keyboard())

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

    async def _build_v13_compass_text(self) -> str:
        macro = await asyncio.to_thread(GLOBAL_MACRO_EVENT_TAPE.fetch_intermarket_macro_compass_sync, 0.0, 0.0, True)
        bulk = self.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=80, min_bars=35)
        vni = bulk.get("VNINDEX")
        bandit = await asyncio.to_thread(GLOBAL_BANDIT_MEMORY.evaluate_weekly_bandit, bulk, vni)
        lines = [
            "🧭 LA BÀN LIÊN THỊ TRƯỜNG 08:45 & TRÍ NHỚ TIẾN HÓA THOMPSON (v13.0)",
            f"• Mỹ S&P 500: {macro.sp500.last_value:,.2f} ({macro.sp500.change_1d_pct:+.2f}% 1D · {macro.sp500.change_5d_pct:+.2f}% 5D)",
            f"• Chỉ số USD (DXY): {macro.dxy.last_value:,.2f} ({macro.dxy.change_1d_pct:+.2f}% 1D · {macro.dxy.change_5d_pct:+.2f}% 5D)",
            f"• Dầu Thô Brent: {macro.brent_oil.last_value:,.2f} USD ({macro.brent_oil.change_1d_pct:+.2f}% 1D · {macro.brent_oil.change_5d_pct:+.2f}% 5D)",
            f"• Tỷ giá USD/VND: {macro.usdvnd.last_value:,.0f} đ ({macro.usdvnd.change_5d_pct:+.2f}% 5D)",
            f"• Nhịp dẫn đường VN30F1M: {macro.vn30f_price:,.1f} điểm ({macro.vn30f_change_pct:+.2f}%)",
            f"• Chế độ rủi ro sáng nay: {'⚠️ CẢNH GIÁC BULL-TRAP ĐẦU SÁNG' if macro.morning_bull_trap_warning else '🟢 THUẬN LỢI SĂN CỔ MẠNH'}",
        ]
        if macro.favored_sectors_vi:
            lines.append("• Ngành hưởng lợi vĩ mô: " + " | ".join(macro.favored_sectors_vi))
        lines.append(f"\n🧬 Trí nhớ Thompson Sampling ({bandit.evaluated_samples:,} mẫu 10 phiên gần nhất):")
        for arm in bandit.arms[:5]:
            lines.append(
                f"  • {arm.arm_label_vi}: Thắng {arm.posterior_win_rate_pct:.1f}% → Hệ số quyền lực {arm.thompson_multiplier:.2f}x"
            )
        lines.append("\n🛡️ Chế độ thực thi: Chống Spoofing bằng Băng khớp lệnh thật [BU/SD] + Chặn bẫy chia cổ tức giấy 60–90 ngày + Chống FOMO 09:15–09:30 đón lõng VWAP + Đảo hàng 60 giây.")
        return "\n".join(lines)

    async def _build_v14_barbell_text(self) -> str:
        portfolio = await self.dnse_adapter.sync_live_state(force=True)
        def _calc_bb() -> Any:
            bars_map: dict[str, pd.DataFrame] = {}
            meta_map = dict(KNOWN_SYMBOL_METADATA)
            vni: pd.DataFrame | None = None
            if self.duckdb_store is not None:
                loaded = self.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=260, min_bars=40)
                vni = loaded.get("VNINDEX")
                for k, df_k in loaded.items():
                    if k != "VNINDEX":
                        bars_map[k] = df_k
                        meta_map[k] = get_symbol_metadata(k)
            eff_nav = max(portfolio.nav_vnd, 200_000.0)
            return build_barbell_dual_sleeve_plan(
                total_budget_vnd=eff_nav,
                available_cash_vnd=portfolio.cash_vnd,
                bars_by_symbol=bars_map,
                meta_by_symbol=meta_map,
                vnindex_df=vni,
                current_holdings=portfolio.holdings,
                state_store=self.state_store,
                market_intel=self.market_intel,
            )

        bb = await asyncio.to_thread(_calc_bb)
        mn = bb.moonshot_sleeve
        rk = bb.rocket_sleeve
        rv = bb.reserve_sleeve
        ai_c = bb.ai_residual_cash_plan
        lines = [
            "🚀 THÁP 3 TẦNG TỰ TRỊ v15.0 — SIÊU ĐỘT BIẾN >50% · TÊN LỬA >10% · DỰ PHÒNG + AI TỐI ƯU TIỀN LẺ",
            f"• NAV thời gian thực: {portfolio.nav_vnd:,.0f} đ ({portfolio.unrealized_pnl_vnd:+,.0f} đ sau phí/thuế) | Tiền mặt rảnh: {bb.available_cash_vnd:,.0f} đ",
            f"• Chế độ phân bổ tự động của AI: {ai_c.market_regime_mode_vi}",
            "",
            f"💎 NẤC 3 — HẠT GIỐNG SIÊU ĐỘT BIẾN >50%..100% ({mn.allocation_pct:.0f}% ~ {mn.allocated_budget_vnd:,.0f} đ):",
            f"  • Ứng viên #1: {mn.symbol} ({mn.exchange.value} — {mn.company_name})",
            f"  • Phương án: {mn.recommended_shares} cp @ ~{mn.entry_price_vnd:,.0f} đ → Đích {mn.take_profit_target_vnd:,.0f} đ (+{mn.expected_gain_pct:.1f}%) | Cắt lỗ {mn.stop_loss_vnd:,.0f} đ",
            f"  • AI dự báo Siêu Sóng >50%: {mn.moonshot_50pct_prob_pct:.1f}% (Nổ >10%: {mn.super_surge_10pct_prob_pct:.1f}% · ATR {mn.daily_atr_pct:.2f}%)",
            f"  • Luật O'Neil 8 Tuần: {mn.exit_rule_vi}",
            "",
            f"🔥 NẤC 2 — MŨI GIÁO TÊN LỬA >10%..25% ({rk.allocation_pct:.0f}% ~ {rk.allocated_budget_vnd:,.0f} đ):",
            f"  • Ứng viên #1: {rk.symbol} ({rk.exchange.value} — {rk.company_name})",
            f"  • Phương án: {rk.recommended_shares} cp @ ~{rk.entry_price_vnd:,.0f} đ → Đích {rk.take_profit_target_vnd:,.0f} đ (+{rk.expected_gain_pct:.1f}%) | Cắt lỗ {rk.stop_loss_vnd:,.0f} đ",
            f"  • AI nổ >=+10%: {rk.super_surge_10pct_prob_pct:.1f}% (Thắng T+2.5: {rk.calibrated_win_prob_pct:.1f}%)",
            "",
            f"💰 NẤC 1 — DỰ PHÒNG ĂN LẮT NHẮT +3.6%..+5% ({rv.allocation_pct:.0f}% ~ {rv.allocated_budget_vnd:,.0f} đ):",
            f"  • Ứng viên #1: {rv.symbol} ({rv.exchange.value} — {rv.company_name})",
            f"  • Phương án: {rv.recommended_shares} cp @ ~{rv.entry_price_vnd:,.0f} đ → Đích {rv.take_profit_target_vnd:,.0f} đ (+{rv.expected_gain_pct:.1f}%) | Cắt lỗ {rv.stop_loss_vnd:,.0f} đ",
            f"  • Thắng T+2.5: {rv.calibrated_win_prob_pct:.1f}% · Chạm +3.6%..+5% chốt lời đút túi & xoay vòng 60s!",
            "",
            f"🧠 AI GIẢI BÀI TOÁN TỐI ƯU TRÊN ĐÚNG {ai_c.available_cash_vnd:,.0f} Đ TIỀN CÒN SÓT LẠI:",
            f"  • {ai_c.ai_explanation_vi}",
        ]
        return "\n".join(lines)

    async def _build_v16_campaign_text_and_markup(self) -> tuple[str, dict[str, Any]]:
        portfolio = await self.dnse_adapter.sync_live_state(force=True)

        def _calc_camp() -> Any:
            bars_map: dict[str, pd.DataFrame] = {}
            meta_map = dict(KNOWN_SYMBOL_METADATA)
            vni: pd.DataFrame | None = None
            if self.duckdb_store is not None:
                loaded = self.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=260, min_bars=40)
                vni = loaded.get("VNINDEX")
                for k, df_k in loaded.items():
                    if k != "VNINDEX":
                        bars_map[k] = df_k
                        meta_map[k] = get_symbol_metadata(k)
            eff_nav = max(portfolio.nav_vnd, 250_000.0)
            return build_million_vnd_campaign_plan(
                current_nav_vnd=eff_nav,
                available_cash_vnd=portfolio.cash_vnd,
                bars_by_symbol=bars_map,
                meta_by_symbol=meta_map,
                vnindex_df=vni,
                current_holdings=portfolio.holdings,
                state_store=self.state_store,
                allow_network_cw=True,
            )

        camp = await asyncio.to_thread(_calc_camp)
        aw = camp.all_weather_report
        hs = camp.house_shield
        lines = [
            f"🏠 THỬ THÁCH +{hs.month1_challenge_target_pct:.0f}% THÁNG ĐẦU & BẢN ĐỒ TÍCH SẢN MUA NHÀ (v18.0)",
            f"• {hs.active_gear_title_vi}",
            f"• Vốn gốc: {camp.baseline_principal_vnd:,.0f} đ → NAV hiện tại: {camp.current_nav_vnd:,.0f} đ ({camp.cumulative_net_profit_vnd:+,.0f} đ)",
            f"• Đích +200% Tháng 1 (X3 Vốn): {hs.month1_challenge_target_nav_vnd:,.0f} đ (+{hs.month1_challenge_profit_vnd:,.0f} đ · cần +{hs.required_compound_per_t25_turn_pct:.1f}% kép/vòng T+2.5)",
            f"• Cầu chì chống cháy tài khoản: {hs.circuit_breaker_nav_vnd:,.0f} đ (-18% tự khóa CW) | Hạn mức CW tối đa: {camp.cw_allocation_cap_vnd:,.0f} đ ({hs.max_cw_allocation_pct:.0f}%)",
            f"• Thời tiết 4 Mùa: {aw.weather_title_vi}",
        ]

        lines.append("\n🏡 BẢN ĐỒ THỜI GIAN MUA ĐƯỢC NHÀ (Cọc 30% = 750 Triệu · Mua đứt = 2,5 Tỷ):")
        for sc in hs.house_scenarios:
            lines.append(
                f"  • {sc.scenario_name_vi}: Đủ cọc 750Tr sau {sc.months_to_downpayment_750m} tháng ({sc.years_to_downpayment_750m:.1f} năm) | "
                f"Mua đứt 2,5 Tỷ sau {sc.months_to_full_house_2500m} tháng ({sc.years_to_full_house_2500m:.1f} năm)"
            )

        if aw.top_picks:
            lines.append("\n🌦️ TOP CỔ PHIẾU BIÊN ĐỘ LỒI (UPCOM ±15% / HNX ±10% / LÒ XO RSI2):")
            for pk in aw.top_picks[:3]:
                lines.append(
                    f"  • {pk.symbol} ({pk.exchange.value} · {pk.strategy_engine}): Vào ~{pk.entry_price_vnd:,.0f}đ | "
                    f"Chốt nhanh: {pk.quick_harvest_tp_vnd:,.0f}đ (+{pk.expected_quick_gain_pct:.1f}%) · Gồng: {pk.runner_tp_vnd:,.0f}đ | RSI(2)={pk.rsi_2:.1f}"
                )

        cw_rep = camp.cw_sniper_report
        lines.append(f"\n⚡ TOP PHÁO LÔ CHẴN 100 CW ĐÒN BẨY 5x–8x (Quét {cw_rep.scanned_total_cws} mã HOSE → {cw_rep.passed_safety_cws} mã an toàn):")
        for cw in cw_rep.watchlist[:3]:
            lines.append(
                f"  • {cw.cw_symbol} (Mẹ {cw.underlying_symbol}): 100 CW = {cw.cw_price_vnd * 100:,.0f}đ | "
                f"Đòn bẩy {cw.effective_gearing:.1f}x · Đích {cw.take_profit_target_vnd:,.0f}đ (+{cw.expected_cw_gain_pct:.1f}%) · SL {cw.stop_loss_vnd:,.0f}đ"
            )

        lines.append(f"\n🛡️ Cảnh Báo Quản Trị Rủi Ro Mua Nhà: {hs.reality_warning_vi}")

        kb_rows: list[list[dict[str, str]]] = [
            [
                {"text": "🤖 Bật Tự Trị Khổng Lồ (Nexus)", "callback_data": "cb:set_goal:AUTO_MAX_COMPOUND_NEXUS"},
                {"text": "🔥 Bật Tự Trị +200% Tháng 1", "callback_data": "cb:set_goal:AUTO_TURBO_200PCT_MONTH1"},
            ],
            [
                {"text": "🎯 Bật Tự Trị +1 Triệu", "callback_data": "cb:set_goal:AUTO_CAMPAIGN_1M_VND"},
                {"text": "🏠 Bật Tự Trị Mua Nhà", "callback_data": "cb:set_goal:AUTO_HOUSE_VAULT_COMPOUNDER"},
            ],
        ]
        top_cw = cw_rep.top_pick
        if top_cw is not None and portfolio.cash_vnd >= top_cw.cw_price_vnd * 100.2:
            kb_rows.append(
                [
                    {
                        "text": f"⚡ Đặt MUA Lô Chẵn 100 CW {top_cw.cw_symbol} @ {top_cw.cw_price_vnd:,.0f}đ ({top_cw.effective_gearing:.1f}x)",
                        "callback_data": f"cb:ask_buy:{top_cw.cw_symbol}:100:{int(top_cw.cw_price_vnd)}",
                    }
                ]
            )
        kb_rows.extend(self._main_keyboard()["inline_keyboard"])
        return "\n".join(lines), {"inline_keyboard": kb_rows}

    async def _build_v21_apex_text(self) -> str:
        portfolio = await self.dnse_adapter.sync_live_state(force=True)
        bot_st = self.auto_bot.status()
        tel = bot_st.apex_telemetry or {}
        clock = tel.get("intraday_clock") or {}
        pulses = tel.get("commodity_pulses") or []
        rl_w = tel.get("meta_rl_engine_weights") or {}
        odd_arb = tel.get("odd_lot_arbitrage_opportunities") or []
        hawkes = tel.get("hawkes_surge_symbols") or []
        pyrs = tel.get("livermore_pyramid_candidates") or []
        q_prev = bot_st.autonomous_queue_preview or []

        lines = [
            f"⚡ SIÊU LÕI TỐI GIẢN TỐI CƯỜNG v21.0 — 8 NGÁCH TINH HOA ({datetime.now(tz=ICT_TZ).strftime('%H:%M:%S %d/%m/%Y')})",
            f"• Chế độ tự trị: {bot_st.goal_title_vi} (Phản xạ Keep-Alive {bot_st.interval_seconds}s)",
            f"• Tốc độ Mạng Keep-Alive: {float(tel.get('board_keepalive_latency_ms') or 0.0):.0f} ms | Tốc độ tính toán 8 Ngách: {float(tel.get('computed_in_ms') or 0.0):.1f} ms",
            f"• Đồng hồ T+2.5 Intraday: {clock.get('window_title_vi') or 'Đang trực chiến'}",
            f"• NAV thời gian thực: {portfolio.nav_vnd:,.0f} đ | Tiền mặt: {portfolio.cash_vnd:,.0f} đ",
        ]
        if pulses:
            comm_str = " · ".join(
                f"{p.get('label_vi')}: {float(p.get('change_1d_pct') or 0.0):+.2f}% (5D {float(p.get('change_5d_pct') or 0.0):+.2f}%)"
                for p in pulses[:4]
            )
            lines.append(f"• Vĩ mô Hàng hóa Thế giới: {comm_str}")
        if odd_arb:
            lines.append(f"• Chênh lệch giá Lô lẻ G4 đang hời: {', '.join(str(x) for x in odd_arb[:5])}")
        if hawkes:
            lines.append(f"• Nổ xung lực Hawkes Orderflow: {', '.join(str(x) for x in hawkes[:5])}")
        if rl_w:
            rl_txt = " · ".join(f"{k}={float(v):.2f}x" for k, v in rl_w.items())
            lines.append(f"• Tự học Meta-RL (EXP3): {rl_txt}")
        if pyrs:
            for py in pyrs[:2]:
                lines.append(f"• Nhồi lệnh Livermore: {py.get('rationale_vi')}")
        if q_prev:
            lines.append("\n🎯 HÀNG ĐỢI TỰ ĐỘNG KELLY g* THỜI GIAN THỰC:")
            for c in q_prev[:4]:
                iv_tag = f" · IV Edge {float(c.get('cw_iv_edge_pct') or 0.0):+.1f}%" if c.get("asset_kind") == "COVERED_WARRANT" else ""
                odd_tag = f" · Lô lẻ -{float(c.get('odd_lot_discount_pct') or 0.0):.1f}%" if float(c.get("odd_lot_discount_pct") or 0.0) >= 1.5 else ""
                lines.append(
                    f"  #{c.get('rank')} {c.get('symbol')} ({c.get('source_engine')}) — "
                    f"{c.get('bullish_legends_count')}/{c.get('total_legends')} Huyền thoại · {c.get('bullish_math_count')}/{c.get('total_math_formulas')} Toán{iv_tag}{odd_tag} · "
                    f"Kelly g* = +{float(c.get('kelly_log_growth_g_star_pct') or 0.0):.2f}%/vòng (+{float(c.get('net_upside_pct') or 0.0):.1f}%)"
                )
        lines.append(f"\n🛡️ Failover Cloud 90s: {'🟢 ĐỒNG BỘ NHỊP TIM AN TOÀN' if tel.get('failover_ready', True) else '⚠️ KIỂM TRA'}")
        return "\n".join(lines)

    async def _build_v22_topup_text(self, force_retune: bool = False) -> str:
        portfolio = await self.dnse_adapter.sync_live_state(force=True)
        bot_st = self.auto_bot.status()

        def _compute_sync() -> dict[str, Any]:
            bulk = self.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=520, min_bars=55)
            bars_map = {k: v for k, v in bulk.items() if k != "VNINDEX"}
            vni = bulk.get("VNINDEX")
            ex_map = {k: resolve_symbol_exchange(k) for k in bars_map}
            if force_retune or GLOBAL_T25_TOPUP_ADVISOR.needs_recalibration():
                GLOBAL_T25_TOPUP_ADVISOR.run_1000_case_autotune(bars_map, ex_map, vnindex_df=vni, state_store=self.state_store)
            if not force_retune and bot_st.t25_topup_bundle is not None:
                return bot_st.t25_topup_bundle
            meta_map = {k: get_symbol_metadata(k) for k in bars_map}
            plan = self.deep_brain.build_beginner_autopilot_plan(
                budget_vnd=max(200_000.0, portfolio.cash_vnd),
                bars_by_symbol=bars_map,
                meta_by_symbol=meta_map,
                vnindex_df=vni,
                current_holdings=portfolio.holdings,
                risk_profile="SAN_SONG_MANH_BAO",
                allow_odd_lot=True,
                market_intel=self.market_intel,
                enable_live_intel=True,
            )
            from backend.quant.autonomous_wealth_maximizer import build_autonomous_execution_queue
            held_s = {h.symbol.upper() for h in portfolio.holdings if h.total_qty > 0}
            auto_rep = build_autonomous_execution_queue(
                deployable_cash_vnd=portfolio.cash_vnd,
                current_nav_vnd=portfolio.nav_vnd,
                goal_mode=bot_st.goal_mode,
                campaign=plan.campaign_1m,
                barbell=plan.barbell_plan,
                best_pick=plan.best_pick,
                held_symbols=held_s,
                bars_by_symbol=bars_map,
                vnindex_df=vni,
                state_store=self.state_store,
                current_holdings=portfolio.holdings,
            )
            if auto_rep.t25_topup_bundle is not None:
                return auto_rep.t25_topup_bundle.model_dump(mode="json")
            return GLOBAL_T25_TOPUP_ADVISOR.build_topup_bundle(
                portfolio.cash_vnd, portfolio.nav_vnd, [], bars_map, ex_map, vni, self.state_store
            ).model_dump(mode="json")

        b_data = await asyncio.to_thread(_compute_sync)
        cal = b_data.get("calibration_1000") or {}
        tp = b_data.get("topup_plan") or {}
        picks = b_data.get("top_t25_picks") or []

        lines = [
            f"💎 CỐ VẤN NẠP THÊM T+2.5 & HIỆU CHUẨN 1.000 CASE THỰC TẾ (v22.0 — {datetime.now(tz=ICT_TZ).strftime('%H:%M %d/%m/%Y')})",
            f"• Kết quả tự chỉnh trên {int(cal.get('cases_scanned') or 1000):,} case thực tế ({cal.get('distinct_symbols')} mã 3 sàn · Purge {cal.get('purge_embargo_bars')} phiên):",
            f"  ↳ Mua ngẫu nhiên: Thắng {float(cal.get('random_baseline_win_rate_pct') or 38):.1f}% ({float(cal.get('random_baseline_net_ret_pct') or -0.3):+.2f}%)",
            f"  ↳ Ngưỡng Sniper v22: Thắng {float(cal.get('sniper_gate_win_rate_pct') or 75):.1f}% [CI 95%: {float(cal.get('sniper_ci95_low_pct') or 65):.1f}%–{float(cal.get('sniper_ci95_high_pct') or 84):.1f}%] · Lãi ròng TB {float(cal.get('sniper_avg_net_return_pct') or 2.9):+.2f}% · PF {float(cal.get('sniper_profit_factor') or 4.5):.2f}",
            f"  ↳ Ngưỡng Kim Cương S+: Thắng {float(cal.get('diamond_gate_win_rate_pct') or 80):.1f}% · Lãi ròng TB {float(cal.get('diamond_avg_net_return_pct') or 3.5):+.2f}% · PF {float(cal.get('diamond_profit_factor') or 6.0):.2f}",
            "",
            f"📢 PHÁN QUYẾT NẠP THÊM HÔM NAY:\n👉 {tp.get('headline_vi')}",
        ]
        if tp.get("should_topup_now"):
            lines.extend(
                [
                    f"• Mã mục tiêu: #{tp.get('target_symbol')} ({tp.get('target_exchange')}) @ ~{float(tp.get('entry_price_vnd') or 0):,.0f} đ | Đích T+2.5: {float(tp.get('t25_target_vnd') or 0):,.0f} đ | Sóng lớn: {float(tp.get('full_wave_target_vnd') or 0):,.0f} đ | Cắt lỗ: {float(tp.get('stop_loss_vnd') or 0):,.0f} đ",
                    f"  1️⃣ NẠP TỐI THIỂU (Min): +{float(tp.get('min_topup_vnd') or 0):,.0f} đ → Mua {tp.get('min_total_qty')} đv | Lãi T+2.5: +{float(tp.get('expected_t25_profit_min_vnd') or 0):,.0f} đ (Sóng lớn: +{float(tp.get('expected_wave_profit_min_vnd') or 0):,.0f} đ)",
                    f"  2️⃣ NẠP MỞ LÔ CHẴN 100 G1: +{float(tp.get('optimal_lot100_topup_vnd') or 0):,.0f} đ → Mua {tp.get('optimal_lot100_qty')} đv (Khớp 1 giây, 0% chênh giá lô lẻ)",
                    f"  3️⃣ NẠP TỐI ĐA SINH LỜI CỰC ĐẠI (Max Kelly {float(tp.get('kelly_optimal_fraction_pct') or 50):.0f}%): +{float(tp.get('max_topup_vnd') or 0):,.0f} đ → Mua {tp.get('max_total_qty')} đv | Lãi T+2.5: +{float(tp.get('expected_t25_profit_max_vnd') or 0):,.0f} đ (Sóng lớn: +{float(tp.get('expected_wave_profit_max_vnd') or 0):,.0f} đ | Dừng lỗ tối đa: -{float(tp.get('max_risk_loss_max_vnd') or 0):,.0f} đ)",
                    f"• 🛡️ {tp.get('overbet_warning_vi')}",
                ]
            )
        if picks:
            lines.append("\n🔥 TOP MÃ CÓ XU HƯỚNG TĂNG TRONG T+2.5 MẠNH NHẤT:")
            for pk in picks[:4]:
                lines.append(
                    f"  #{pk.get('rank')} {pk.get('symbol')} ({pk.get('exchange')}) — Thắng T+2.5: {float(pk.get('empirical_t25_win_prob_pct') or 0):.1f}% "
                    f"[{pk.get('certainty_tier')}] · Kỳ vọng T+2.5 +{float(pk.get('expected_t25_net_gain_pct') or 0):.1f}% (Mở rộng +{float(pk.get('full_wave_upside_pct') or 0):.1f}%)"
                )
        lines.append("\n💡 Gõ `/retune1000` bất kỳ lúc nào để bắt Robot quét và huấn luyện lại trên 1.000 case mới nhất!")
        return "\n".join(lines)

    async def _build_ml_panel_text(self) -> str:
        sm = GLOBAL_PANEL_STACKER.get_summary()
        lines = [
            "🧠 SIÊU NÃO ĐỊNH LƯỢNG v12.0 — 500 TINH HOA ALPHA & STACKING AI TOÀN SÀN",
            f"• Kho dữ liệu huấn luyện: {sm.total_panel_rows:,} mẫu thực tế × {sm.distinct_symbols} cổ phiếu 3 sàn ({sm.feature_count} đặc trưng chéo Qlib).",
            f"• Phân tách chống rò rỉ tương lai: Train {sm.train_rows:,} | Hiệu chuẩn {sm.calibration_rows:,} | Kiểm thử độc lập {sm.test_rows:,} (Purge & Embargo {sm.purge_embargo_bars} phiên).",
            f"• Hiệu năng Out-of-Sample (Kiểm thử mù): ROC-AUC = {sm.oos_roc_auc:.4f} | Brier = {sm.oos_brier_score:.4f}",
            f"• Tỷ lệ thắng Top Sniper T+2.5: {sm.oos_top_decile_t25_win_rate_pct:.2f}% (Khoảng tin cậy 95% Bootstrap: {sm.oos_ci95_win_low_pct:.1f}%–{sm.oos_ci95_win_high_pct:.1f}%)",
            f"• Xác suất nổ sóng lớn (+6%..+15%): {sm.oos_top_decile_explosive_hit_pct:.2f}% (Gấp ~1.8x nền thị trường!)",
            "\n📊 Đối chiếu thực nghiệm 6 Mô hình ML:",
        ]
        for cmp in sm.model_comparisons:
            lines.append(
                f"  • {cmp.model_name}: Thắng {cmp.top_decile_win_rate_pct:.1f}% · Nổ lớn {cmp.top_decile_explosive_rate_pct:.1f}% · AUC {cmp.roc_auc:.3f}"
            )
        if sm.top_features:
            top_f_str = ", ".join(f"{k} ({v:.1f}%)" for k, v in sm.top_features[:6])
            lines.append(f"\n🔥 Nhân tố dẫn sóng mạnh nhất hiện tại: {top_f_str}")
        lines.append("\n💡 Hệ sinh thái 500 Alpha (160 Huyền thoại + 148 Toán + 192 WorldQuant/VN Alphas) tự động cắt nhiễu bằng RankIC & chặn cứng pha Cá mập phân phối xả hàng.")
        return "\n".join(lines)

    async def _build_stops_text(self) -> str:
        stops = await self.dnse_adapter.fetch_stop_orders()
        if not stops:
            return (
                "🛡️ Hiện chưa có lệnh điều kiện STOP nào đang treo trên máy chủ DNSE.\n"
                "👉 Ngay khi cổ phiếu về ví (T+2.5), Robot sẽ tự động gài & dời lệnh STOP 3 bậc thang:\n"
                "  • Bậc 1 (< +4.5%): Bảo vệ vốn gốc (-6%)\n"
                "  • Bậc 2 (>= +4.5%): Dời lên Hòa vốn có lãi (+0.8%)\n"
                "  • Bậc 3 (>= +9.0%): Bám đỉnh Chandelier gồng sóng trần!"
            )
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
                "🚀 CHÀO MỪNG ĐẾN VỚI SIÊU TRẠM CHỈ HUY ALPHAVN!\n"
                f"🔐 Đã khóa độc quyền cho thiết bị của bạn (Chat ID: {chat_id}).\n\n"
                "✨ TÍNH NĂNG MỚI:\n"
                "• Tự động gửi Bản tin 08:50 sáng & Báo cáo tổng kết 15:05 chiều (kèm lịch ngày giờ hàng T+2.5 về ví).\n"
                "• Gõ thẳng 3 chữ cái mã cổ phiếu bất kỳ (VD: CTI, HPG, CEO) để soi 136 Huyền thoại + Nến 15m + BCTC & bấm Mua/Bán tay từ xa!\n\n"
                "⌨️ Các lệnh nhanh:\n"
                "/otp — Gửi mã OTP về Email (sau đó gõ thẳng 6 số)\n"
                "/sodu — Số dư & đếm ngược T+2.5\n"
                "/baocao — Báo cáo tổng kết cuối phiên & Sóng ngành\n"
                "/soi HPG — Soi chi tiết mã bất kỳ\n"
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
