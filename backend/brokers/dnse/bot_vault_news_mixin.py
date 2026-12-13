import asyncio
from datetime import datetime

import pandas as pd

from backend.brokers.dnse.withdrawal_vault import (
    VaultEvaluationPlan,
    auto_activate_prearmed_sprint_on_deposit,
    evaluate_withdrawal_vault_plan,
    handle_external_bank_withdrawal,
    load_withdrawal_vault,
    save_withdrawal_vault,
)
from backend.core.models import (
    MarketSession,
    OrderRecord,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    PortfolioSummary,
)
from backend.core.vn_rules import round_price_to_tick, to_ict
from backend.data.news_radar_v24 import GLOBAL_NEWS_RADAR_V24, NewsRadarSnapshotV24
from backend.data.vnstock_service import resolve_symbol_exchange
from backend.quant.pillars.ms_reflex_engine import GLOBAL_MS_REFLEX_ENGINE
from backend.quant.pillars.omni_scenario_360 import GLOBAL_OMNI_SCENARIO_360


class AutoBotVaultNewsMixin:
    async def _process_v24_cash_events_and_vault(
        self,
        portfolio: PortfolioSummary,
        live_orders: list[OrderRecord],
        bars_by_sym: dict[str, pd.DataFrame],
        today_bought_vnd: float,
        deployable_cash_today: float,
        pacing_mode_vi: str,
        now_ict: datetime,
    ) -> tuple[VaultEvaluationPlan, float, str]:
        if self._last_observed_cash_vnd is None:
            saved_cash_raw = self.state_store.get_kv("v24_last_observed_cash_vnd")
            if saved_cash_raw:
                try:
                    self._last_observed_cash_vnd = float(saved_cash_raw)
                except ValueError:
                    self._last_observed_cash_vnd = portfolio.cash_vnd
            else:
                self._last_observed_cash_vnd = portfolio.cash_vnd
                self.state_store.set_kv("v24_last_observed_cash_vnd", f"{portfolio.cash_vnd:.2f}")
                cash_delta = 0.0
        if self._last_observed_cash_vnd is not None:
            cash_delta = portfolio.cash_vnd - self._last_observed_cash_vnd
            self._last_observed_cash_vnd = portfolio.cash_vnd
            self.state_store.set_kv("v24_last_observed_cash_vnd", f"{portfolio.cash_vnd:.2f}")
            if cash_delta >= 50_000.0 and self.settings.live_trading_enabled:
                otp_ready = self.dnse_adapter.has_valid_trading_token()
                otp_line = (
                    "Phiên OTP 8 tiếng đang MỞ — Robot tự động thực thi 100%, bạn không cần bấm gì thêm!"
                    if otp_ready
                    else "Phiên OTP 8 tiếng đang ĐÓNG — Hãy gõ 6 số OTP vào Telegram để Robot giải ngân ngay!"
                )
                auto_spr = auto_activate_prearmed_sprint_on_deposit(
                    state_store=self.state_store,
                    cash_delta_vnd=cash_delta,
                    new_nav_vnd=portfolio.nav_vnd,
                    now_ict=now_ict,
                )
                if auto_spr is not None:
                    await self.alert_client.send_raw(
                        title=f"⚡ KÍCH HOẠT TỰ ĐỘNG CHIẾN DỊCH 4 NGÀY: +{cash_delta:,.0f} đ",
                        body=(
                            f"• Đã nhận +{cash_delta:,.0f} đ (Tổng tiền mặt: {portfolio.cash_vnd:,.0f} đ · NAV: {portfolio.nav_vnd:,.0f} đ)\n"
                            f"• Đúng lịch cài sẵn: Robot tự động vào chế độ ĐÁNH NHANH KÉP 85% LÔ G1 / <=15% CW A+\n"
                            f"• Trần lỗ bảo vệ gốc khóa cứng: <= {auto_spr.max_campaign_loss_vnd:,.0f} đ\n"
                            f"• Ngưng mua mới tự động lúc: 14:30 ngày {auto_spr.buy_cutoff_date_iso}\n"
                            f"• Ngày tự động gom trả {auto_spr.target_withdraw_vnd:,.0f} đ vào Két: {auto_spr.deadline_date_iso}\n"
                            f"• {otp_line}"
                        ),
                        priority="high",
                        tags=["zap", "shield", "moneybag"],
                        category="SPRINT_4D_AUTO_ACTIVATED",
                    )
                else:
                    await self.alert_client.send_raw(
                        title=f"💰 ĐÃ NHẬN DIỆN TIỀN MỚI VÀO VÍ: +{cash_delta:,.0f} đ",
                        body=(
                            f"• Tiền mặt sẵn mua hiện tại: {portfolio.cash_vnd:,.0f} đ (NAV: {portfolio.nav_vnd:,.0f} đ)\n"
                            f"• Phân bổ tự động: {pacing_mode_vi}\n"
                            f"• Kỷ luật bảo vệ: Tiền nằm an toàn 100% (0% Margin), tự giữ tiền khi xấu và tự bắn lệnh trong 15s khi đạt chuẩn!\n"
                            f"• {otp_line}"
                        ),
                        priority="high",
                        tags=["moneybag", "robot"],
                        category="OTP_REMINDER" if not otp_ready else "DEPOSIT_AUTO_DETECTED",
                    )
            elif cash_delta <= -50_000.0 and today_bought_vnd <= 1_000.0 and self.settings.live_trading_enabled:
                st_chk = self.dnse_adapter.get_connection_status()
                has_buy_today = any(
                    o.side == OrderSide.BUY and to_ict(o.created_at).date() == now_ict.date() and o.status in (OrderStatus.PENDING, OrderStatus.FILLED)
                    for o in (live_orders + self.state_store.list_orders(limit=25))
                )
                after_wd = (
                    handle_external_bank_withdrawal(self.state_store, abs(cash_delta))
                    if (float(st_chk.order_secured_vnd or 0.0) <= 1_000.0 and not has_buy_today)
                    else None
                )
                if after_wd is not None:
                    await self.alert_client.send_raw(
                        title=f"🏦 ĐÃ GHI NHẬN RÚT TIỀN RA NGÂN HÀNG: -{abs(cash_delta):,.0f} đ",
                        body=f"• {after_wd.note_vi}\n• Tiền mặt còn lại trong ví: {portfolio.cash_vnd:,.0f} đ.",
                        priority="default",
                        tags=["bank", "white_check_mark"],
                        category="VAULT_WITHDRAWAL_COMPLETED",
                    )

        dnse_st = self.dnse_adapter.get_connection_status()
        unsettled_recv_vnd = max(
            0.0,
            float(dnse_st.total_cash_vnd or 0.0) - float(portfolio.cash_vnd or 0.0) - float(dnse_st.order_secured_vnd or 0.0),
        )
        pending_sell_vnd = unsettled_recv_vnd + sum(
            o.quantity * (o.requested_price_vnd or 0.0) * 0.996
            for o in live_orders
            if o.status == OrderStatus.PENDING and o.side == OrderSide.SELL
        )
        pending_syms_now = {o.symbol.upper() for o in live_orders if o.status == OrderStatus.PENDING}
        vault_state = load_withdrawal_vault(self.state_store)
        vault_plan = evaluate_withdrawal_vault_plan(
            vault=vault_state,
            available_cash_vnd=portfolio.cash_vnd,
            nav_vnd=portfolio.nav_vnd,
            holdings=portfolio.holdings,
            bars_by_symbol=bars_by_sym,
            pending_sell_proceeds_vnd=pending_sell_vnd,
            pending_syms=pending_syms_now,
            now_ict=now_ict,
        )

        if vault_plan.in_sprint_buy_window:
            eff_deploy = vault_plan.deployable_cash_after_vault_vnd
            eff_pacing = vault_plan.status_summary_vi
        elif vault_state.active and vault_state.target_withdraw_vnd > 0:
            eff_deploy = min(deployable_cash_today, vault_plan.deployable_cash_after_vault_vnd)
            eff_pacing = f"{vault_plan.status_summary_vi} | Sức mua tự do ngoài Két: {eff_deploy:,.0f}đ"
        else:
            eff_deploy = deployable_cash_today
            eff_pacing = pacing_mode_vi

        if (
            self.settings.live_trading_enabled
            and vault_state.active
            and not vault_plan.in_sprint_buy_window
            and vault_plan.shortfall_vnd <= 5_000.0
            and vault_plan.locked_cash_now_vnd >= vault_state.target_withdraw_vnd - 5_000.0
            and abs(vault_state.ready_notified_for_target - vault_state.target_withdraw_vnd) > 1_000.0
        ):
            updated_v = vault_state.model_copy(update={"ready_notified_for_target": vault_state.target_withdraw_vnd})
            save_withdrawal_vault(self.state_store, updated_v)
            await self.alert_client.send_raw(
                title=f"🏦 KÉT RÚT TIỀN ĐÃ GOM ĐỦ 100%: {vault_plan.locked_cash_now_vnd:,.0f} đ",
                body=(
                    f"• Mục tiêu rút: {vault_state.target_withdraw_vnd:,.0f} đ — Đã khóa cứng an toàn trong tiền mặt, Robot tuyệt đối không đụng vào!\n"
                    f"• Phần vốn/lãi dư ngoài Két ({vault_plan.deployable_cash_after_vault_vnd:,.0f} đ) vẫn tiếp tục xoay vòng sinh lời.\n"
                    "• Bạn có thể mở app Entrade X chuyển khoản về ngân hàng bất cứ lúc nào!"
                ),
                priority="high",
                tags=["bank", "lock"],
                category="VAULT_CASH_READY",
            )

        if (
            self.settings.live_trading_enabled
            and portfolio.nav_vnd >= 34_000_000.0
            and self.state_store.get_kv("v26_stage2_futures_notified") != "1"
        ):
            self.state_store.set_kv("v26_stage2_futures_notified", "1")
            await self.alert_client.send_raw(
                title=f"🚀 CHÚC MỪNG CÁN MỐC {portfolio.nav_vnd:,.0f} Đ — MỞ KHÓA TẦNG 2 PHÁI SINH T+0!",
                body=(
                    "• Tài khoản của bạn đã vượt ngưỡng 34.000.000 đ (đủ ký quỹ 1 Hợp đồng Phái sinh VN30F1M 41I1GC000)!\n"
                    "• Tấm thẻ vàng Giải Tân Binh 30 ngày (săn thưởng tuần 1.000.000 đ tiền mặt + lướt T+0 Long/Short thu tiền ngay trong 5 phút) đã sẵn sàng kích hoạt!"
                ),
                priority="high",
                tags=["rocket", "trophy"],
                category="V26_STAGE2_FUTURES_UNLOCKED",
            )

        return vault_plan, eff_deploy, eff_pacing

    async def _execute_v24_vault_liquidation_legs(
        self,
        vault_plan: VaultEvaluationPlan,
        rt_snaps: dict[str, dict[str, float]],
        bars_by_sym: dict[str, pd.DataFrame],
        pending_syms: set[str],
        executed_orders: list[OrderRecord],
        now_ict: datetime,
        portfolio: PortfolioSummary | None = None,
    ) -> None:
        recent_sells: dict[str, float] = getattr(self, "_recent_auto_sell_ts", {})
        if not hasattr(self, "_recent_auto_sell_ts"):
            self._recent_auto_sell_ts = recent_sells
        now_ep = now_ict.timestamp()
        for sy_r, ts_r in list(recent_sells.items()):
            if (now_ep - ts_r) < 90.0:
                pending_syms.add(sy_r)
            else:
                recent_sells.pop(sy_r, None)

        snap_news = GLOBAL_NEWS_RADAR_V24.latest_snapshot()
        if portfolio is not None:
            rss_bad_syms: set[str] = set()
            s360_emerg_syms: set[str] = set()
            if snap_news is not None and snap_news.held_ticker_news:
                rss_bad_syms.update(
                    sy_n.upper()
                    for hn in snap_news.held_ticker_news
                    if hn.sentiment_score <= -5.0
                    for sy_n in hn.matched_symbols
                )
            for h_chk in portfolio.holdings:
                if h_chk.sellable_qty > 0:
                    s360_h = GLOBAL_OMNI_SCENARIO_360.evaluate_symbol_360(
                        h_chk.symbol,
                        bars_by_sym,
                        bars_by_sym.get("VNINDEX"),
                        rt_snaps.get(h_chk.symbol.upper()),
                        held_pnl_pct=h_chk.unrealized_pnl_pct * 100.0,
                        now_ict=now_ict,
                    )
                    if s360_h.held_emergency_exit:
                        s360_emerg_syms.add(h_chk.symbol.upper())
            bad_news_syms = rss_bad_syms | s360_emerg_syms
            for h_item in portfolio.holdings:
                sy_h = h_item.symbol.upper()
                if sy_h not in bad_news_syms or sy_h in pending_syms or h_item.sellable_qty <= 0:
                    continue
                if sy_h not in s360_emerg_syms and h_item.unrealized_pnl_pct > 0.02:
                    continue
                g1_q = (h_item.sellable_qty // 100) * 100
                g4_q = h_item.sellable_qty % 100
                if g1_q >= 100:
                    s_px = round_price_to_tick(h_item.market_price_vnd * 0.997, h_item.exchange, direction="down")
                    r_g1 = await self.dnse_adapter.submit_order(
                        OrderRequest(
                            symbol=sy_h, exchange=h_item.exchange, side=OrderSide.SELL, order_type=OrderType.LO,
                            quantity=g1_q, price_vnd=s_px, reference_price_vnd=h_item.market_price_vnd,
                            bypass_session_filter=True, allow_odd_lot=False, timestamp=now_ict,
                            reason="AUTO_NEWS_TRAP_EXIT: Thoát tự động né tin xấu/chốt quyền pha loãng",
                        )
                    )
                    if r_g1.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                        executed_orders.append(r_g1)
                        pending_syms.add(sy_h)
                        recent_sells[sy_h] = now_ep
                        self._auto_orders_placed += 1
                        self._last_action_vi = f"TỰ ĐỘNG BÁN {g1_q} cp {sy_h} @ {s_px:,.0f}đ né bẫy tin xấu!"
                if g4_q > 0 and sy_h not in pending_syms:
                    sn_s = rt_snaps.get(sy_h) or {}
                    od_d = self.odd_lot_exit_engine.evaluate_odd_lot_exit(
                        symbol=sy_h, exchange=h_item.exchange, g4_odd_qty=g4_q, now_ts=now_ict,
                        avg_cost_vnd=h_item.avg_cost_vnd, g1_last_price_vnd=h_item.market_price_vnd,
                        floor_price_vnd=float(sn_s.get("floor_vnd") or 0.0), ceiling_price_vnd=float(sn_s.get("ceiling_vnd") or 0.0),
                        g4_bid_1_vnd=float(sn_s.get("g4_bid_1_vnd") or 0.0), g4_ask_1_vnd=float(sn_s.get("g4_ask_1_vnd") or 0.0),
                        ema20_vnd=h_item.market_price_vnd, stop_loss_vnd=h_item.avg_cost_vnd * 0.94,
                        drain_legacy_odd_lots=True, force_exit_signal=True,
                    )
                    if od_d.should_submit_sell:
                        r_g4 = await self.dnse_adapter.submit_order(self.odd_lot_exit_engine.build_odd_lot_sell_request(od_d, h_item.market_price_vnd, now_ict))
                        if r_g4.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                            executed_orders.append(r_g4)
                            pending_syms.add(sy_h)
                            recent_sells[sy_h] = now_ep
                            self._auto_orders_placed += 1
                            self._last_action_vi = f"TỰ ĐỘNG BÁN LÔ LẺ {g4_q} cp {sy_h} @ {od_d.limit_price_vnd:,.0f}đ né bẫy tin xấu!"

        if not vault_plan.should_liquidate_now or not vault_plan.liquidation_legs:
            return
        for leg in vault_plan.liquidation_legs:
            sym = leg.symbol.upper()
            if sym in pending_syms:
                continue
            if leg.g1_qty >= 100:
                sell_px = round_price_to_tick(leg.est_price_vnd * 0.997, leg.exchange, direction="down")
                req_g1 = OrderRequest(
                    symbol=sym,
                    exchange=leg.exchange,
                    side=OrderSide.SELL,
                    order_type=OrderType.LO,
                    quantity=leg.g1_qty,
                    price_vnd=sell_px,
                    reference_price_vnd=leg.est_price_vnd,
                    bypass_session_filter=True,
                    allow_odd_lot=False,
                    timestamp=now_ict,
                    reason=f"VAULT_LIQUIDATE_G1: {leg.priority_reason_vi}",
                )
                rec_g1 = await self.dnse_adapter.submit_order(req_g1)
                if rec_g1.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                    executed_orders.append(rec_g1)
                    pending_syms.add(sym)
                    self._auto_orders_placed += 1
                    self._last_action_vi = f"ĐÃ ĐẶT BÁN GOM TIỀN RÚT {leg.g1_qty} cp {sym} @ {sell_px:,.0f}đ ({leg.priority_reason_vi})!"
            if leg.g4_qty > 0 and sym not in pending_syms:
                snap_sym = rt_snaps.get(sym) or {}
                odd_dec = self.odd_lot_exit_engine.evaluate_odd_lot_exit(
                    symbol=sym,
                    exchange=leg.exchange,
                    g4_odd_qty=leg.g4_qty,
                    now_ts=now_ict,
                    avg_cost_vnd=leg.est_price_vnd,
                    g1_last_price_vnd=leg.est_price_vnd,
                    floor_price_vnd=float(snap_sym.get("floor_vnd") or 0.0),
                    ceiling_price_vnd=float(snap_sym.get("ceiling_vnd") or 0.0),
                    g4_bid_1_vnd=float(snap_sym.get("g4_bid_1_vnd") or 0.0),
                    g4_ask_1_vnd=float(snap_sym.get("g4_ask_1_vnd") or 0.0),
                    ema20_vnd=leg.est_price_vnd,
                    stop_loss_vnd=leg.est_price_vnd * 0.94,
                    drain_legacy_odd_lots=True,
                    force_exit_signal=True,
                )
                if odd_dec.should_submit_sell:
                    odd_req = self.odd_lot_exit_engine.build_odd_lot_sell_request(odd_dec, leg.est_price_vnd, now_ict)
                    rec_g4 = await self.dnse_adapter.submit_order(odd_req)
                    if rec_g4.status in (OrderStatus.PENDING, OrderStatus.FILLED):
                        executed_orders.append(rec_g4)
                        pending_syms.add(sym)
                        self._auto_orders_placed += 1
                        self._last_action_vi = f"ĐÃ ĐẶT BÁN LÔ LẺ G4 GOM TIỀN RÚT {leg.g4_qty} cp {sym} @ {odd_dec.limit_price_vnd:,.0f}đ!"

    async def _poll_v24_news_radar_and_alert(
        self,
        portfolio: PortfolioSummary,
        candidate_syms: set[str],
        known_syms: set[str],
        sess: MarketSession,
        bars_by_sym: dict[str, pd.DataFrame] | None = None,
        vni_df: pd.DataFrame | None = None,
        rt_snaps: dict[str, dict[str, float]] | None = None,
    ) -> NewsRadarSnapshotV24:
        if bars_by_sym:
            if GLOBAL_MS_REFLEX_ENGINE.needs_recompile():
                ex_m = {s: resolve_symbol_exchange(s) for s in bars_by_sym if s != "VNINDEX"}
                await asyncio.to_thread(GLOBAL_MS_REFLEX_ENGINE.compile_universe, bars_by_sym, ex_m, vni_df)
            GLOBAL_MS_REFLEX_ENGINE.evaluate_tick_batch_sub_ms(
                rt_snapshots=rt_snaps,
                holdings=portfolio.holdings,
                available_cash_vnd=portfolio.cash_vnd,
                api_secret=getattr(self.settings, "dnse_api_secret", "") or "alphavn-fast-hmac",
            )
        held_s = {h.symbol.upper() for h in portfolio.holdings if h.total_qty > 0}
        allow_net = sess not in (MarketSession.WEEKEND,)
        snap = await asyncio.to_thread(
            GLOBAL_NEWS_RADAR_V24.scan_market_and_portfolio_news_sync,
            held_s,
            candidate_syms,
            known_syms,
            self.state_store,
            False,
            allow_net,
        )
        if self.settings.live_trading_enabled and snap.newly_triggered_urgent_alerts:
            for item in snap.newly_triggered_urgent_alerts[:2]:
                sym_lbl = f" [{','.join(item.matched_symbols)}]" if item.matched_symbols else ""
                icon = "🚨" if item.sentiment_score < 0 else "🟢"
                await self.alert_client.send_raw(
                    title=f"{icon} TIN NÓNG RADAR 3 PHÚT{sym_lbl}",
                    body=(
                        f"• Nguồn: {item.source}\n"
                        f"• Nội dung: {item.title}\n"
                        f"• Đánh giá tác động: {item.category} ({item.sentiment_score:+.1f}/10)"
                    ),
                    priority="high" if item.sentiment_score <= -6.0 else "default",
                    tags=["newspaper"],
                    category="NEWS_RADAR_URGENT_V24",
                )
        return snap
