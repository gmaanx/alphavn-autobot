import asyncio
from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from backend.api.routers.container import TerminalContainer
from backend.brokers.dnse.withdrawal_vault import (
    configure_withdrawal_vault,
    evaluate_withdrawal_vault_plan,
    load_withdrawal_vault,
    save_withdrawal_vault,
)
from backend.core.models import OrderSide, OrderStatus
from backend.core.vn_rules import ICT_TZ
from backend.data.news_radar_v24 import GLOBAL_NEWS_RADAR_V24
from backend.data.vnstock_service import get_symbol_metadata
from backend.quant.pillars.sprint_4d_simulator import (
    load_or_get_sprint_4d_report,
    run_1000_case_4day_sprint_simulation,
)
from backend.quant.pillars.mistake_autopsy_learner import GLOBAL_MISTAKE_AUTOPSY
from backend.quant.pillars.ms_reflex_engine import GLOBAL_MS_REFLEX_ENGINE
from backend.quant.pillars.omni_scenario_360 import GLOBAL_OMNI_SCENARIO_360
from backend.quant.pillars.ten_thousand_case_learner import (
    load_ten_thousand_case_report,
    run_ten_thousand_case_postmortem,
)


class WithdrawalVaultUpdatePayload(BaseModel):
    target_withdraw_vnd: float = 0.0
    deadline_date_iso: str = ""
    sprint_mode: bool = False
    pre_armed_auto_sprint_4m: bool | None = None


def register_v24_vault_and_news_routes(router: APIRouter, container: TerminalContainer) -> None:
    @router.get("/api/v24/vault-and-news")
    async def get_v24_vault_and_news(force_news: bool = False) -> dict[str, object]:
        now_ict = datetime.now(tz=ICT_TZ)
        port = await container.get_active_portfolio(force_sync=False)
        orders = await container.get_active_orders(limit=30)
        dnse_st = container.dnse_adapter.get_connection_status() if container.is_live_broker_active() else None
        unsettled_r = max(0.0, float(dnse_st.total_cash_vnd or 0.0) - float(port.cash_vnd or 0.0) - float(dnse_st.order_secured_vnd or 0.0)) if dnse_st is not None else 0.0
        pending_sell = unsettled_r + sum(
            o.quantity * (o.requested_price_vnd or 0.0) * 0.996
            for o in orders
            if o.status == OrderStatus.PENDING and o.side == OrderSide.SELL
        )
        vault = load_withdrawal_vault(container.state_store)
        bars_map = container.duckdb_store.load_all_bars_by_symbol("1D", limit_per_symbol=60, min_bars=20)
        v_plan = evaluate_withdrawal_vault_plan(
            vault=vault,
            available_cash_vnd=port.cash_vnd,
            nav_vnd=port.nav_vnd,
            holdings=port.holdings,
            bars_by_symbol=bars_map,
            pending_sell_proceeds_vnd=pending_sell,
            now_ict=now_ict,
        )
        held_s = {h.symbol.upper() for h in port.holdings if h.total_qty > 0}
        snap_news = GLOBAL_NEWS_RADAR_V24.latest_snapshot()
        if snap_news is None or force_news:
            snap_news = await asyncio.to_thread(
                GLOBAL_NEWS_RADAR_V24.scan_market_and_portfolio_news_sync,
                held_s,
                set(),
                set(bars_map.keys()) - {"VNINDEX"},
                container.state_store,
                force_news,
                True,
            )
        sprint_rep = load_or_get_sprint_4d_report(container.state_store)
        return {
            "vault_plan": v_plan.model_dump(mode="json"),
            "news_radar": snap_news.model_dump(mode="json"),
            "sprint_4d_1000case": sprint_rep.model_dump(mode="json") if sprint_rep else None,
        }

    @router.post("/api/v24/withdrawal-vault")
    async def post_v24_withdrawal_vault(payload: WithdrawalVaultUpdatePayload) -> dict[str, object]:
        now_ict = datetime.now(tz=ICT_TZ)
        port = await container.get_active_portfolio(force_sync=True)
        cur = load_withdrawal_vault(container.state_store)
        keep_arm = cur.pre_armed_auto_sprint_4m if payload.pre_armed_auto_sprint_4m is None else payload.pre_armed_auto_sprint_4m
        updated = configure_withdrawal_vault(
            state_store=container.state_store,
            target_withdraw_vnd=payload.target_withdraw_vnd,
            deadline_date_iso=payload.deadline_date_iso,
            sprint_mode=payload.sprint_mode,
            current_nav_vnd=port.nav_vnd,
            max_loss_ratio=0.05,
            keep_pre_armed=keep_arm,
            now_ict=now_ict,
        )
        if payload.pre_armed_auto_sprint_4m is not None and payload.target_withdraw_vnd <= 0:
            updated = save_withdrawal_vault(
                container.state_store,
                updated.model_copy(update={"pre_armed_auto_sprint_4m": payload.pre_armed_auto_sprint_4m}),
            )
        if updated.active and not updated.deadline_date_iso:
            await container.auto_bot.trigger_immediate_scan()
        return {"status": "ok", "vault": updated.model_dump(mode="json")}

    @router.post("/api/v24/simulate-4day-1000")
    async def post_v24_simulate_4day_1000() -> dict[str, object]:
        bars = container.duckdb_store.load_all_bars_by_symbol("1D", limit_per_symbol=520, min_bars=60)
        ex_map = {s: get_symbol_metadata(s)[0] for s in bars if s != "VNINDEX"}
        rep = await asyncio.to_thread(
            run_1000_case_4day_sprint_simulation,
            bars,
            ex_map,
            container.state_store,
        )
        return rep.model_dump(mode="json")

    @router.get("/api/v25/ten-thousand-ms")
    async def get_v25_ten_thousand_and_ms(recalibrate: bool = False) -> dict[str, object]:
        port = await container.get_active_portfolio(force_sync=False)
        if GLOBAL_MS_REFLEX_ENGINE.needs_recompile() or recalibrate:
            bars = container.duckdb_store.load_all_bars_by_symbol("1D", limit_per_symbol=320, min_bars=40)
            ex_map = {s: get_symbol_metadata(s)[0] for s in bars if s != "VNINDEX"}
            await asyncio.to_thread(GLOBAL_MS_REFLEX_ENGINE.compile_universe, bars, ex_map, bars.get("VNINDEX"))
        live_dec = GLOBAL_MS_REFLEX_ENGINE.evaluate_tick_batch_sub_ms(
            holdings=port.holdings,
            available_cash_vnd=port.cash_vnd,
        )
        rep10k = None if recalibrate else load_ten_thousand_case_report(container.state_store)
        if rep10k is None:
            bars_all = container.duckdb_store.load_all_bars_by_symbol("1D", limit_per_symbol=520, min_bars=60)
            ex_all = {s: get_symbol_metadata(s)[0] for s in bars_all if s != "VNINDEX"}
            rep10k = await asyncio.to_thread(
                run_ten_thousand_case_postmortem,
                bars_all,
                ex_all,
                container.state_store,
            )
        return {
            "reflex_sub_ms": live_dec.model_dump(mode="json"),
            "ten_thousand_postmortem": rep10k.model_dump(mode="json"),
        }

    @router.post("/api/v25/benchmark-ms")
    async def post_v25_benchmark_ms(iterations: int = 1000) -> dict[str, object]:
        port = await container.get_active_portfolio(force_sync=False)
        if GLOBAL_MS_REFLEX_ENGINE.needs_recompile():
            bars = container.duckdb_store.load_all_bars_by_symbol("1D", limit_per_symbol=320, min_bars=40)
            ex_map = {s: get_symbol_metadata(s)[0] for s in bars if s != "VNINDEX"}
            await asyncio.to_thread(GLOBAL_MS_REFLEX_ENGINE.compile_universe, bars, ex_map, bars.get("VNINDEX"))
        bench = await asyncio.to_thread(
            GLOBAL_MS_REFLEX_ENGINE.benchmark_1000_cycles_ms,
            port.holdings,
            iterations,
        )
        return bench.model_dump(mode="json")

    @router.get("/api/v26/scenario-360/{symbol}")
    async def get_v26_scenario_360(symbol: str) -> dict[str, object]:
        sym = symbol.upper().strip()
        port = await container.get_active_portfolio(force_sync=False)
        hold_m = next((h for h in port.holdings if h.symbol.upper() == sym), None)
        held_pnl = (hold_m.unrealized_pnl_pct * 100.0) if hold_m is not None else 0.0
        bars = await asyncio.to_thread(
            container.duckdb_store.load_all_bars_by_symbol,
            "1D",
            220,
            25,
        )
        rep = await asyncio.to_thread(
            GLOBAL_OMNI_SCENARIO_360.evaluate_symbol_360,
            sym,
            bars,
            bars.get("VNINDEX"),
            None,
            "NRM",
            held_pnl,
            datetime.now(tz=ICT_TZ),
        )
        autopsy = GLOBAL_MISTAKE_AUTOPSY.sync_from_order_history(container.state_store)
        out_d = rep.model_dump(mode="json")
        out_d["mistake_autopsy"] = autopsy.model_dump(mode="json")
        return out_d
