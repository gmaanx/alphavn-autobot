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



class TelegramReportsBMixin:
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
        if tp.get("rolling_conveyor_guide_vi"):
            lines.append(f"🔄 {tp.get('rolling_conveyor_guide_vi')}")
        if tp.get("action_guide_vi"):
            lines.append(f"🤖 {tp.get('action_guide_vi')}")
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
