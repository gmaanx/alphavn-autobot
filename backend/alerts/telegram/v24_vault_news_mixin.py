import asyncio
from datetime import datetime
from typing import Any

from backend.brokers.dnse.withdrawal_vault import (
    configure_withdrawal_vault,
    evaluate_withdrawal_vault_plan,
    load_withdrawal_vault,
    parse_vn_withdrawal_command_args,
    save_withdrawal_vault,
)
from backend.core.models import OrderSide, OrderStatus
from backend.core.vn_rules import ICT_TZ, add_vn_business_days
from backend.data.news_radar_v24 import GLOBAL_NEWS_RADAR_V24, format_news_radar_telegram_text
from backend.data.vnstock_service import get_symbol_metadata
from backend.quant.pillars.sprint_4d_simulator import (
    load_or_get_sprint_4d_report,
    run_1000_case_4day_sprint_simulation,
)
from backend.quant.pillars.ms_reflex_engine import GLOBAL_MS_REFLEX_ENGINE
from backend.quant.pillars.ten_thousand_case_learner import (
    load_ten_thousand_case_report,
    run_ten_thousand_case_postmortem,
)


class TelegramV24VaultNewsMixin:
    def _vault_inline_markup(self, pre_armed: bool) -> dict[str, Any]:
        _ = pre_armed
        return {
            "inline_keyboard": [
                [
                    {"text": "⚡ Hẹn Rút 4Tr Trước 10/12", "callback_data": "cb:vault_preset:pre_10_12"},
                    {"text": "🏦 Rút 400k Ngay", "callback_data": "cb:vault_preset:now_400k"},
                ],
                [
                    {"text": "🔓 Mở Khóa Két", "callback_data": "cb:vault_preset:clear"},
                    {"text": "🏠 Về Màn Hình Chính", "callback_data": "cb:menu"},
                ],
            ]
        }

    async def _build_withdrawal_vault_text_and_markup(self) -> tuple[str, dict[str, Any]]:
        now_ict = datetime.now(tz=ICT_TZ)
        port = await self.dnse_adapter.sync_live_state(force=True)
        live_orders = self.dnse_adapter.get_orders(limit=30)
        dnse_st = self.dnse_adapter.get_connection_status()
        unsettled_recv = max(
            0.0,
            float(dnse_st.total_cash_vnd or 0.0) - float(port.cash_vnd or 0.0) - float(dnse_st.order_secured_vnd or 0.0),
        )
        pending_sell = unsettled_recv + sum(
            o.quantity * (o.requested_price_vnd or 0.0) * 0.996
            for o in live_orders
            if o.status == OrderStatus.PENDING and o.side == OrderSide.SELL
        )
        vault = load_withdrawal_vault(self.state_store)
        bars_map = self.duckdb_store.load_all_bars_by_symbol("1D", limit_per_symbol=60, min_bars=20)
        plan = evaluate_withdrawal_vault_plan(
            vault=vault,
            available_cash_vnd=port.cash_vnd,
            nav_vnd=port.nav_vnd,
            holdings=port.holdings,
            bars_by_symbol=bars_map,
            pending_sell_proceeds_vnd=pending_sell,
            now_ict=now_ict,
        )
        lines = [
            "🏦 KÉT KHÓA TIỀN RÚT & CHIẾN DỊCH 4 NGÀY (v24.0)",
            f"• Tiền mặt thực tế trên Entrade X: {port.cash_vnd:,.0f} đ | Tổng NAV: {port.nav_vnd:,.0f} đ",
            f"• Trạng thái Két: {'ĐANG KHÓA BẢO VỆ' if vault.active else 'ĐANG MỞ TỰ DO'}",
            f"• Tiền mặt đang khóa cho bạn rút: {plan.locked_cash_now_vnd:,.0f} đ / {vault.target_withdraw_vnd:,.0f} đ",
            f"• Tiền tự do cho Robot đánh tiếp: {plan.deployable_cash_after_vault_vnd:,.0f} đ",
            f"• Cài sẵn tự vào Chiến dịch 4 Ngày khi nạp >= 3tr: {'ĐANG BẬT 🟢' if vault.pre_armed_auto_sprint_4m else 'ĐANG TẮT ⚪'}",
            f"• Tóm tắt vận hành: {plan.status_summary_vi}",
        ]
        if plan.liquidation_legs:
            lines.append("")
            lines.append("📋 KẾ HOẠCH BÁN GOM TIỀN RÚT TỰ ĐỘNG:")
            for lg in plan.liquidation_legs:
                lines.append(f"• Bán {lg.quantity} cp {lg.symbol} (~{lg.est_proceeds_vnd:,.0f}đ) — {lg.priority_reason_vi}")
        lines.extend(
            [
                "",
                "💡 Cách dùng siêu nhanh trên Telegram:",
                "• Gõ `/rut 4tr` (hoặc `/rut 500k`) → Khóa tiền mặt ngay & tự động bán cổ phiếu gom đủ tiền rút!",
                "• Gõ `/rut 4tr 07/12` (hoặc `/rut 4tr 4ngay`) → Đánh nhanh Kép 85/15 tới hạn rồi tự động gom đủ 4tr!",
                "• Gõ `/huyrut` → Mở khóa Két cho Robot đánh Lãi Kép lại bình thường.",
            ]
        )
        return "\n".join(lines), self._vault_inline_markup(vault.pre_armed_auto_sprint_4m)

    async def _handle_withdrawal_command(self, chat_id: str, args: list[str]) -> None:
        now_ict = datetime.now(tz=ICT_TZ)
        if not args:
            txt, mk = await self._build_withdrawal_vault_text_and_markup()
            await self.send_message(txt, chat_id=chat_id, reply_markup=mk)
            return
        if args[0].lower() in ("huy", "off", "0", "cancel", "clear"):
            configure_withdrawal_vault(self.state_store, 0.0, keep_pre_armed=True, now_ict=now_ict)
            txt, mk = await self._build_withdrawal_vault_text_and_markup()
            await self.send_message("✅ Đã HỦY khóa Két Rút Tiền!\n\n" + txt, chat_id=chat_id, reply_markup=mk)
            return

        amt, dl_iso, spr_flag = parse_vn_withdrawal_command_args(args, now_ict=now_ict)
        if amt <= 0.0:
            await self.send_message(
                "⚠️ Cú pháp chưa đúng. Ví dụ:\n• `/rut 500k` (khóa & gom ngay)\n• `/rut 4tr 07/12` (đánh nhanh & hẹn rút 07/12)\n• `/huyrut` (mở khóa)",
                chat_id=chat_id,
            )
            return
        port = await self.dnse_adapter.sync_live_state(force=True)
        configure_withdrawal_vault(
            state_store=self.state_store,
            target_withdraw_vnd=amt,
            deadline_date_iso=dl_iso,
            sprint_mode=spr_flag,
            current_nav_vnd=port.nav_vnd,
            max_loss_ratio=0.05,
            keep_pre_armed=True,
            now_ict=now_ict,
        )
        await self.auto_bot.trigger_immediate_scan()
        txt, mk = await self._build_withdrawal_vault_text_and_markup()
        await self.send_message(f"🔒 ĐÃ CÀI KÉT RÚT TIỀN: {amt:,.0f} Đ!\n\n" + txt, chat_id=chat_id, reply_markup=mk)

    async def _handle_vault_preset_callback(self, chat_id: str, action: str) -> None:
        now_ict = datetime.now(tz=ICT_TZ)
        port = await self.dnse_adapter.sync_live_state(force=True)
        cur = load_withdrawal_vault(self.state_store)
        if action == "now_400k":
            configure_withdrawal_vault(self.state_store, 400_000.0, "", False, port.nav_vnd, now_ict=now_ict)
            await self.auto_bot.trigger_immediate_scan()
        elif action == "now_4m":
            configure_withdrawal_vault(self.state_store, 4_000_000.0, "", False, port.nav_vnd, now_ict=now_ict)
            await self.auto_bot.trigger_immediate_scan()
        elif action == "pre_10_12":
            configure_withdrawal_vault(self.state_store, 4_000_000.0, "2026-12-07", True, port.nav_vnd, now_ict=now_ict)
        elif action == "sprint_4m":
            dl_d = add_vn_business_days(now_ict.date(), 3)
            configure_withdrawal_vault(self.state_store, 4_000_000.0, dl_d.isoformat(), True, port.nav_vnd, now_ict=now_ict)
        elif action == "toggle_prearm":
            upd = cur.model_copy(update={"pre_armed_auto_sprint_4m": not cur.pre_armed_auto_sprint_4m})
            save_withdrawal_vault(self.state_store, upd)
        elif action == "clear":
            configure_withdrawal_vault(self.state_store, 0.0, keep_pre_armed=cur.pre_armed_auto_sprint_4m, now_ict=now_ict)
        txt, mk = await self._build_withdrawal_vault_text_and_markup()
        await self.send_message(txt, chat_id=chat_id, reply_markup=mk)

    async def _handle_news_radar_command(self, chat_id: str) -> None:
        port = await self.dnse_adapter.sync_live_state(force=False)
        held_s = {h.symbol.upper() for h in port.holdings if h.total_qty > 0}
        syms_all = set(self.duckdb_store.list_symbols("1D")) - {"VNINDEX"}
        snap = await asyncio.to_thread(
            GLOBAL_NEWS_RADAR_V24.scan_market_and_portfolio_news_sync,
            held_s,
            set(),
            syms_all,
            self.state_store,
            True,
            True,
        )
        txt = format_news_radar_telegram_text(snap)
        await self.send_message(txt, chat_id=chat_id, reply_markup=self._main_keyboard())

    async def _handle_sprint_4d_command(self, chat_id: str, force_sim: bool = False) -> None:
        rep = None if force_sim else load_or_get_sprint_4d_report(self.state_store)
        if rep is None or not rep.benchmarks:
            await self.send_message("🔬 Đang chạy giả lập 1.000 kịch bản 4 phiên thực tế (Lô G1 + CW 85/15)...", chat_id=chat_id)
            bars = self.duckdb_store.load_all_bars_by_symbol("1D", limit_per_symbol=520, min_bars=60)
            ex_map = {s: get_symbol_metadata(s)[0] for s in bars if s != "VNINDEX"}
            rep = await asyncio.to_thread(run_1000_case_4day_sprint_simulation, bars, ex_map, self.state_store)

        lines = [
            "⚡ KẾT QUẢ GIẢ LẬP 1.000 CASE ĐÁNH NHANH 4 NGÀY (VỐN 4.000.000 Đ)",
            f"• Quy mô kiểm định: {rep.holdout_cases_evaluated:,} case Holdout độc lập ({rep.distinct_symbols} mã thanh khoản >= 20 tỷ)",
            f"• Bộ lọc tối ưu học được: RSI(2) <= {rep.learned_rsi2_max:.0f} · Rút chân CLV >= {rep.learned_clv_min:.2f} · Vol >= {rep.learned_rel_vol_min:.2f}x",
            "",
        ]
        for b in rep.benchmarks:
            safe_tag = "✅ ĐẠT TRẦN BẢO VỆ GỐC <=200K" if b.respects_200k_loss_cap else "⚠️ VƯỢT TRẦN LỖ 200K"
            lines.append(
                f"🔹 {b.strategy_title_vi} [{safe_tag}]:\n"
                f"   • Tỷ lệ thắng: {b.win_rate_pct:.1f}% | Kỳ vọng TB: {b.avg_net_return_pct:+.2f}% ({b.expected_profit_on_4m_vnd:+,.0f}đ)\n"
                f"   • Sóng Top 10% (P90): {b.p90_net_return_pct:+.2f}% ({b.p90_profit_on_4m_vnd:+,.0f}đ) | Sóng P95: {b.p95_net_return_pct:+.2f}%\n"
                f"   • Xác suất >=+10%: {b.prob_gain_ge_10pct:.1f}% | >=+25%: {b.prob_gain_ge_25pct:.2f}% | Rủi ro P5: {b.worst_p05_loss_pct:+.2f}% ({b.p05_loss_on_4m_vnd:+,.0f}đ)"
            )
        lines.append("")
        lines.append(f"📌 Kết luận: {rep.honest_25_50pct_verdict_vi}")
        v_cur = load_withdrawal_vault(self.state_store)
        await self.send_message("\n".join(lines), chat_id=chat_id, reply_markup=self._vault_inline_markup(v_cur.pre_armed_auto_sprint_4m))

    async def _handle_ten_thousand_and_ms_command(self, chat_id: str, recalibrate: bool = False) -> None:
        port = await self.dnse_adapter.sync_live_state(force=False)
        bars = self.duckdb_store.load_all_bars_by_symbol("1D", limit_per_symbol=520, min_bars=60)
        ex_map = {s: get_symbol_metadata(s)[0] for s in bars if s != "VNINDEX"}
        if GLOBAL_MS_REFLEX_ENGINE.needs_recompile() or recalibrate:
            await asyncio.to_thread(GLOBAL_MS_REFLEX_ENGINE.compile_universe, bars, ex_map, bars.get("VNINDEX"))
        bench = await asyncio.to_thread(GLOBAL_MS_REFLEX_ENGINE.benchmark_1000_cycles_ms, port.holdings, 500)
        rep10k = None if recalibrate else load_ten_thousand_case_report(self.state_store)
        if rep10k is None:
            await self.send_message("🧬 Đang mổ xẻ 10.000+ kịch bản thực tế & stress vi cấu trúc...", chat_id=chat_id)
            rep10k = await asyncio.to_thread(run_ten_thousand_case_postmortem, bars, ex_map, self.state_store)

        lines = [
            "🧬 BÁO CÁO MỔ XẺ 10.000+ CASE & PHẢN XẠ DƯỚI 1 MILI-GIÂY (v25.0)",
            f"• Tổng kịch bản đã học: {rep10k.total_cases_evaluated:,} case ({rep10k.real_oos_cases_evaluated:,} Holdout thật + {rep10k.stress_augmented_cases_evaluated:,} Stress)",
            f"• Tỷ lệ thắng Bắn Tỉa Cộng Hưởng v25.0: {rep10k.upgraded_sniper_wr_pct:.2f}% | Kim Cương S+: {rep10k.upgraded_diamond_wr_pct:.2f}%",
            f"• Kỳ vọng ròng: {rep10k.upgraded_avg_net_return_pct:+.2f}%/vòng | Profit Factor: {rep10k.upgraded_profit_factor:.2f} | DSR: {rep10k.upgraded_dsr:.4f}",
            f"• Tốc độ SIMD + Tiền ký HMAC ({bench.universe_size} mã): P50 = {bench.p50_latency_ms:.3f} ms | P95 = {bench.p95_latency_ms:.3f} ms ({bench.symbol_evaluations_per_second:,.0f} mã/giây)",
            "",
            "📊 ĐỐI CHIẾU TỪNG HƯỚNG ĐÁNH (LỜI HAY LỖ):",
        ]
        for ls in rep10k.direction_lessons:
            badge = "✅ ĐÁNH THẬT" if ls.verdict_code == "PROFITABLE_EXECUTE" else "⛔ CẤM TIỆT"
            lines.append(
                f"• [{badge}] {ls.direction_title_vi}: WR {ls.win_rate_pct:.1f}% · Lãi TB {ls.avg_net_return_pct:+.2f}% · PF {ls.profit_factor:.2f}"
            )
        v_cur = load_withdrawal_vault(self.state_store)
        await self.send_message("\n".join(lines), chat_id=chat_id, reply_markup=self._vault_inline_markup(v_cur.pre_armed_auto_sprint_4m))
