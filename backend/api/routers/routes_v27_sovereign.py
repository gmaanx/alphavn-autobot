import asyncio
from datetime import datetime
import time
from typing import Any

from fastapi import APIRouter, HTTPException

from backend.ai.sovereign_blackboard import (
    GLOBAL_SOVEREIGN_BLACKBOARD,
    SovereignMasterPayload,
)
from backend.api.routers.container import TerminalContainer
from backend.core.models import MarketSession
from backend.core.vn_rules import ICT_TZ, detect_hose_session
from backend.data.macro_event_tape_service import GLOBAL_MACRO_EVENT_TAPE
from backend.data.vnstock_service import get_symbol_metadata, resolve_symbol_exchange
from backend.quant.autonomous_wealth_maximizer import (
    GOAL_LABELS_VI,
    build_autonomous_execution_queue,
    load_autonomous_goal_mode,
    save_autonomous_goal_mode,
)
from backend.quant.pillars.fast_velocity_sniper import evaluate_intraday_t0_cushion_opportunity

_BRIEF_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}


def register_v27_sovereign_routes(router: APIRouter, container: TerminalContainer) -> None:
    @router.get("/api/v27/sovereign-brief")
    async def get_v27_sovereign_brief(refresh: bool = False) -> dict[str, Any]:
        now_ict = datetime.now(tz=ICT_TZ)
        now_ep = time.time()
        if not refresh and _BRIEF_CACHE["data"] is not None and (now_ep - float(_BRIEF_CACHE["ts"])) < 20.0:
            cached_out = dict(_BRIEF_CACHE["data"])
            cached_out["sovereign_blackboard"] = GLOBAL_SOVEREIGN_BLACKBOARD.load_snapshot(
                container.state_store, now_ict
            ).model_dump(mode="json")
            return cached_out
        sess = detect_hose_session(now_ict)
        port = await container.get_active_portfolio(force_sync=refresh)
        dnse_st = container.dnse_adapter.get_connection_status() if container.is_live_broker_active() else None
        bot_st = container.auto_bot.status(now_ict)
        if not refresh and bot_st.autonomous_queue_preview:
            sov_snap_fast = GLOBAL_SOVEREIGN_BLACKBOARD.load_snapshot(container.state_store, now_ict)
            compass_fast = GLOBAL_MACRO_EVENT_TAPE._macro_cache[1]
            topup_fast = (bot_st.t25_topup_bundle or {}).get("topup_plan") if bot_st.t25_topup_bundle else None
            return {
                "timestamp_iso": now_ict.isoformat(),
                "session": sess.value,
                "broker_mode": container.active_broker_mode,
                "dnse_status": dnse_st.model_dump(mode="json") if dnse_st else None,
                "portfolio": port.model_dump(mode="json"),
                "market_regime_v23": bot_st.last_market_badge_vi or "ACTIVE",
                "status_headline_vi": bot_st.last_action_vi,
                "macro_compass": compass_fast.model_dump(mode="json") if compass_fast else None,
                "holding_sell_advices": [],
                "t0_intraday_cushions": [],
                "execution_queue": bot_st.autonomous_queue_preview,
                "topup_plan": topup_fast,
                "shadow_paper_arena": container.auto_bot.shadow_paper.build_compact_status_summary(),
                "sovereign_blackboard": sov_snap_fast.model_dump(mode="json"),
            }
        bars_map = await asyncio.to_thread(
            container.duckdb_store.load_all_bars_by_symbol,
            "1D",
            260,
            35,
        )
        meta_map = {s: get_symbol_metadata(s) for s in bars_map if s != "VNINDEX"}
        vni_df = bars_map.get("VNINDEX")
        held_syms = {h.symbol.upper() for h in port.holdings if h.total_qty > 0}
        rt_snaps: dict[str, dict[str, float]] = {}
        if (
            container.is_live_broker_active()
            and held_syms
            and (refresh or sess not in (MarketSession.WEEKEND, MarketSession.POST_CLOSE))
        ):
            try:
                rt_snaps = await container.dnse_adapter.fetch_realtime_board_snapshots(sorted(held_syms))
            except Exception:
                rt_snaps = {}

        has_bars = any(k != "VNINDEX" and len(v) >= 40 for k, v in bars_map.items())
        holding_advices_out: list[dict[str, Any]] = []
        exec_queue_out: list[dict[str, Any]] = []
        topup_out: dict[str, Any] | None = None
        regime_str = "WARMING_UP"
        headline_str = "Đang khởi tạo dữ liệu OHLCV..."

        if has_bars:
            plan = await asyncio.to_thread(
                container.deep_brain.build_beginner_autopilot_plan,
                port.cash_vnd,
                bars_map,
                meta_map,
                vni_df,
                port.holdings,
                "SAN_SONG_MANH_BAO",
                False,
                container.market_intel,
                False,
            )
            goal_mode = load_autonomous_goal_mode(container.state_store)
            auto_rep = await asyncio.to_thread(
                build_autonomous_execution_queue,
                port.cash_vnd,
                port.nav_vnd,
                goal_mode,
                plan.campaign_1m,
                plan.barbell_plan,
                plan.best_pick,
                held_syms,
                bars_map,
                vni_df,
                rt_snaps,
                container.state_store,
                port.holdings,
                0.0,
                False,
            )
            holding_advices_out = [a.model_dump(mode="json") for a in plan.holding_sell_advices]
            exec_queue_out = [c.model_dump(mode="json") for c in auto_rep.execution_queue[:6]]
            topup_out = auto_rep.t25_topup_bundle.topup_plan.model_dump(mode="json") if auto_rep.t25_topup_bundle else None
            regime_str = auto_rep.market_regime_v23
            headline_str = auto_rep.status_headline_vi

        t0_cushions = [
            evaluate_intraday_t0_cushion_opportunity(
                holding=h,
                df=bars_map.get(h.symbol.upper()),
                rt_snap=rt_snaps.get(h.symbol.upper()),
                available_cash_vnd=port.cash_vnd,
            ).model_dump(mode="json")
            for h in port.holdings
            if h.total_qty > 0
        ]
        compass = (
            await asyncio.to_thread(
                GLOBAL_MACRO_EVENT_TAPE.fetch_intermarket_macro_compass_sync,
                0.0,
                0.0,
                refresh,
            )
            if container.is_live_broker_active()
            else GLOBAL_MACRO_EVENT_TAPE._macro_cache[1]
        )
        sov_snap = GLOBAL_SOVEREIGN_BLACKBOARD.load_snapshot(container.state_store, now_ict)
        out_payload = {
            "timestamp_iso": now_ict.isoformat(),
            "session": sess.value,
            "broker_mode": container.active_broker_mode,
            "dnse_status": dnse_st.model_dump(mode="json") if dnse_st else None,
            "portfolio": port.model_dump(mode="json"),
            "market_regime_v23": regime_str,
            "status_headline_vi": headline_str,
            "macro_compass": compass.model_dump(mode="json") if compass else None,
            "holding_sell_advices": holding_advices_out,
            "t0_intraday_cushions": t0_cushions,
            "execution_queue": exec_queue_out,
            "topup_plan": topup_out,
            "shadow_paper_arena": container.auto_bot.shadow_paper.build_compact_status_summary(),
            "sovereign_blackboard": sov_snap.model_dump(mode="json"),
        }
        _BRIEF_CACHE["ts"] = now_ep
        _BRIEF_CACHE["data"] = out_payload
        return out_payload

    @router.post("/api/v27/sovereign-directive")
    async def post_v27_sovereign_directive(payload: SovereignMasterPayload) -> dict[str, Any]:
        if payload.goal_mode and payload.goal_mode in GOAL_LABELS_VI:
            save_autonomous_goal_mode(container.state_store, payload.goal_mode)
            await container.auto_bot.set_goal_mode(payload.goal_mode)
        updated = GLOBAL_SOVEREIGN_BLACKBOARD.apply_master_payload(
            payload=payload,
            state_store=container.state_store,
        )
        scan_result: dict[str, Any] | None = None
        if payload.trigger_scan_now and container.is_live_broker_active():
            scan_result = await container.auto_bot.run_cycle(manual_trigger=True)
        return {
            "status": "APPLIED",
            "provider": updated.provider_id,
            "sovereign_blackboard": updated.model_dump(mode="json"),
            "scan_triggered": bool(scan_result is not None),
        }

    @router.get("/api/v27/decision1-audit/{symbol}")
    async def get_v27_decision1_audit(symbol: str) -> dict[str, Any]:
        sym = symbol.strip().upper()
        df = container.data_service.ensure_symbol_history(sym, timeframe="1D", min_bars=60)
        if len(df) < 35:
            raise HTTPException(status_code=404, detail=f"Insufficient OHLCV history for {sym}")
        exch = resolve_symbol_exchange(sym)
        sig = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
        if sig is None:
            raise HTTPException(status_code=400, detail=f"Unable to generate signal for {sym}")
        vni_df = container.duckdb_store.load_bars_df("VNINDEX", "1D")
        dossier = await container.ai_analyst.context_assembler.build_dossier(signal=sig, vnindex_df=vni_df)
        cal = await container.ai_analyst.router.query_gemini_decision_1(dossier)
        verdict, prov, mdl, lat = await container.ai_analyst.router.evaluate_dossier(dossier)
        return {
            "symbol": sym,
            "exchange": exch.value,
            "gemini_decision_1_probabilities": cal,
            "verdict": verdict.model_dump(mode="json"),
            "provider": prov,
            "model": mdl,
            "latency_ms": lat,
        }

    @router.get("/api/v27/live-holding-pulse")
    async def get_v27_live_holding_pulse(refresh: bool = False) -> dict[str, Any]:
        watcher = container.auto_bot.live_holding_watcher
        if refresh or not watcher.last_pulses:
            await watcher.run_pulse_tick(
                dnse_adapter=container.dnse_adapter if container.is_live_broker_active() else container.paper_broker,
                ws_hub=container.ws_hub,
                live_trading_enabled=False,
            )
        return {
            "updated_at": watcher.last_updated_iso,
            "items": watcher.last_pulses,
        }

    @router.get("/api/v28/paper-shadow/report")
    async def get_v28_vn_shadow_paper_report(
        days: int = 10,
        limit: int = 50,
        save_file: bool = False,
        force_scan: bool = False,
    ) -> dict[str, Any]:
        arena = container.auto_bot.shadow_paper
        if force_scan:
            now_ict = datetime.now(tz=ICT_TZ)
            sess = detect_hose_session(now_ict)
            port = await container.get_active_portfolio(force_sync=False)
            bot_st = container.auto_bot.status(now_ict)
            bars_map = await asyncio.to_thread(container.duckdb_store.load_all_bars_by_symbol, "1D", 120, 35)
            held_syms = {h.symbol.upper() for h in port.holdings if h.total_qty > 0}
            tok_ok = container.dnse_adapter.has_valid_trading_token() if container.is_live_broker_active() else True
            await asyncio.to_thread(
                arena.step_cycle_sync,
                now_ict=now_ict,
                sess=sess,
                bars_by_sym=bars_map,
                rt_snaps={},
                queue_items=bot_st.autonomous_queue_preview,
                alt_items=[],
                market_badge_vi=bot_st.last_market_badge_vi,
                topup_bundle=bot_st.t25_topup_bundle,
                live_held_syms=held_syms,
                live_exec_map={},
                trading_token_active=tok_ok,
                cash_vnd=port.cash_vnd,
                force_full_scan=True,
            )
        return await asyncio.to_thread(
            arena.build_daily_report,
            max(1, min(45, int(days))),
            max(1, min(160, int(limit))),
            bool(save_file),
        )
