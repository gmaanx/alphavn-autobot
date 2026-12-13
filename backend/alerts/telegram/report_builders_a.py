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



class TelegramReportsAMixin:
    def _main_keyboard(self) -> dict[str, Any]:
        bot_on = self.auto_bot.status().enabled and (not self.risk_manager.kill_switch_active)
        otp_on = self.dnse_adapter.has_valid_trading_token()
        return {
            "inline_keyboard": [
                [
                    {"text": "📊 Tổng Quan Tất Cả", "callback_data": "cb:status"},
                    {"text": "🏦 Rút Tiền / Hẹn Rút", "callback_data": "cb:vault_v24"},
                ],
                [
                    {
                        "text": "🟢 OTP Đang Mở (8H)" if otp_on else "🔑 Mở Khóa OTP (8H)",
                        "callback_data": "cb:otp",
                    },
                    {
                        "text": "⏸️ Tạm Dừng Tự Động" if bot_on else "▶️ Bật Tự Động 100%",
                        "callback_data": "cb:toggle_autopilot_one",
                    },
                ],
                [
                    {"text": "🔌 Tắt Máy Từ Xa", "callback_data": "cb:ask_shutdown"},
                ],
            ]
        }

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
        from backend.brokers.dnse.withdrawal_vault import load_withdrawal_vault
        from backend.data.news_radar_v24 import GLOBAL_NEWS_RADAR_V24
        from backend.quant.pillars.ms_reflex_engine import GLOBAL_MS_REFLEX_ENGINE
        v_st = load_withdrawal_vault(self.state_store)
        v_txt = f"Đang khóa {v_st.target_withdraw_vnd:,.0f}đ chờ rút" if v_st.active else ("Tự động kích 4 ngày khi nạp >=3tr" if v_st.pre_armed_auto_sprint_4m else "Mở 100% đánh lãi kép")
        lines.append(f"\n🏦 Két Rút Tiền: {v_txt}")
        ns = GLOBAL_NEWS_RADAR_V24.latest_snapshot()
        if ns is not None:
            lines.append(f"📰 Radar Tin Tức 3P: {ns.market_mood_vi}")
            for hn in ns.held_ticker_news[:2]:
                lines.append(f"  ⚠️ [{','.join(hn.matched_symbols)}] {hn.title[:85]} ({hn.sentiment_score:+.1f})")
        last_dec = GLOBAL_MS_REFLEX_ENGINE._last_decision
        if last_dec is not None:
            lines.append(f"⚡ Phản Xạ 9 Thế Đánh (WR 81–91%): {last_dec.total_reflex_ms:.3f} ms · Cộng hưởng {last_dec.resonance_sync_count} mã")
        lines.append(f"\n🤖 Hoạt động tự động: {bot_st.last_action_vi}")
        lines.append("✨ Đã bật TỰ ĐỘNG 100% khép kín: Bạn chỉ việc nạp/rút tiền & mở OTP 1 lần đầu ngày, mọi khâu Mua – Khóa Lãi – Né Tin Xấu – Chốt Lời Robot tự lo!")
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
            from backend.quant.pillars.omni_scenario_360 import GLOBAL_OMNI_SCENARIO_360
            bulk_s360 = self.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=180, min_bars=25)
            rep_360 = GLOBAL_OMNI_SCENARIO_360.evaluate_symbol_360(
                sym,
                bulk_s360,
                bulk_s360.get("VNINDEX"),
                rt_snapshot={
                    "best_ask_1_vnd": ask1,
                    "best_bid_1_vnd": bid1,
                    "foreign_net_vnd": float(board_d.get("foreign_net_value_vnd") or 0.0),
                },
                held_pnl_pct=(hold_match.unrealized_pnl_pct * 100.0 if hold_match is not None else 0.0),
            )
            lines.append(f"\n🛡️ MA TRẬN 8 KỊCH BẢN DÀI HẠN 360°: {rep_360.primary_verdict_vi}")
            for br in rep_360.scenarios:
                ico = "🔴" if br.risk_level == "CRITICAL_VETO_EXIT" else ("🟡" if br.risk_level == "CAUTION_YELLOW" else ("💎" if br.risk_level == "SUPER_BULLISH" else "🟢"))
                lines.append(f"  {ico} {br.scenario_title_vi}: {br.detail_vi}")

            kb_rows: list[list[dict[str, str]]] = []
            if afford_qty >= 1 and not omni_d.get("hard_blocked") and not rep_360.entry_hard_veto:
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
