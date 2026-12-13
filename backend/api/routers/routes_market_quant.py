import asyncio
from datetime import datetime
from typing import Any, Literal

import pandas as pd
from fastapi import APIRouter, Body, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from backend.ai.analyst import AIAnalystService
from backend.alerts.ntfy_client import NtfyAlertClient
from backend.alerts.telegram_bot import TelegramControllerBot
from backend.api.ws_hub import WebSocketHub
from backend.brokers.base import BrokerAdapter
from backend.brokers.dnse_adapter import DNSELightSpeedAdapter
from backend.brokers.live_auto_bot import LiveAutoTradingBot
from backend.brokers.paper_broker import PaperBroker
from backend.brokers.replay_engine import MarketReplayEngine
from backend.config import Settings
from backend.core.auth import (
    SESSION_COOKIE_NAME,
    build_session_token,
    extract_request_token,
    extract_ws_token,
    verify_access_password,
    verify_session_token,
)
from backend.core.database import DuckDBStore, SQLiteStateStore
from backend.core.models import (
    ExecutionMode,
    FrictionConfig,
    OrderRecord,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    PortfolioSummary,
)
from backend.core.vn_rules import ICT_TZ, to_ict
from backend.data.macro_event_tape_service import GLOBAL_MACRO_EVENT_TAPE
from backend.data.market_intel_service import MarketIntelligenceService
from backend.data.vnstock_service import (
    KNOWN_SYMBOL_METADATA,
    VNStockDataService,
    get_symbol_metadata,
    resolve_symbol_exchange,
)
from backend.quant.apex_omniscient_engine import GLOBAL_APEX_ENGINE
from backend.quant.autonomous_wealth_maximizer import (
    AutonomousGoalMode,
    GOAL_LABELS_VI,
)
from backend.quant.backtester import BacktestConfig, WalkForwardBacktester
from backend.quant.barbell_65_35_engine import build_barbell_dual_sleeve_plan
from backend.quant.deep_brain import DeepMarketBrain
from backend.quant.derivatives_sniper import VN30FuturesSniperEngine
from backend.quant.evolution_monte_carlo import GLOBAL_BANDIT_MEMORY
from backend.quant.features import compute_causal_indicators
from backend.quant.million_vnd_campaign import build_million_vnd_campaign_plan
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER
from backend.quant.signals import AlphaSignal, EnsembleSignalEngine
from backend.quant.t25_thousand_case_advisor import GLOBAL_T25_TOPUP_ADVISOR
from backend.quant.world_knowledge import evaluate_when_to_sell_position
from backend.risk.manager import HardRiskManager, RiskConfig

from backend.api.routers.container import TerminalContainer
from backend.api.routers.schemas import (
    AccountResetPayload,
    AutoBotConfigRequest,
    AutoBotGoalRequest,
    AutopilotRequest,
    BrokerModeSwitchRequest,
    BudgetAdvisorRequest,
    DNSEStopOrderRequest,
    DNSEVerifyOtpRequest,
    DerivativeOrderPayload,
    IngestRequest,
    KillSwitchAction,
    LoginPasswordRequest,
    ManualOrderPayload,
    ReplayControlRequest,
    RiskSettingsUpdate,
    SellCheckRequest,
)


def register_market_and_quant_routes(router: APIRouter, container: TerminalContainer) -> None:
    @router.get("/api/symbols")
    async def list_symbols() -> dict[str, Any]:
        stored = set(container.duckdb_store.list_symbols("1D"))
        universe = list(dict.fromkeys(container.settings.default_universe + sorted(stored)))
        result = []
        for sym in universe:
            if sym == "VNINDEX":
                continue
            meta = get_symbol_metadata(sym)
            result.append(
                {
                    "symbol": sym,
                    "exchange": meta[0].value,
                    "company_name": meta[1],
                    "sector": meta[2],
                }
            )
        return {"symbols": result, "count": len(result)}

    @router.post("/api/market/sync-wide")
    async def sync_market_wide_funnel(target_count: int = Query(default=220, ge=50, le=500)) -> dict[str, Any]:
        res = await container.data_service.discover_and_seed_all_market_liquid_funnel(target_count=target_count)
        container.deep_brain._eval_cache.clear()
        return res

    @router.get("/api/v13/compass")
    async def get_v13_macro_and_bandit_compass(force: bool = Query(default=False)) -> dict[str, Any]:
        macro = await asyncio.to_thread(GLOBAL_MACRO_EVENT_TAPE.fetch_intermarket_macro_compass_sync, 0.0, 0.0, force)
        bulk = container.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=80, min_bars=35)
        vni = bulk.get("VNINDEX")
        bandit = await asyncio.to_thread(GLOBAL_BANDIT_MEMORY.evaluate_weekly_bandit, bulk, vni)
        return {
            "macro_compass": macro.model_dump(mode="json"),
            "bandit_memory": bandit.model_dump(mode="json"),
        }

    @router.get("/api/ml/panel-status")
    async def get_panel_ml_status() -> dict[str, Any]:
        return {
            "ready": GLOBAL_PANEL_STACKER.is_ready,
            "summary": GLOBAL_PANEL_STACKER.get_summary().model_dump(mode="json"),
        }

    @router.post("/api/ml/retrain")
    async def retrain_panel_ml() -> dict[str, Any]:
        bulk_loaded = container.duckdb_store.load_all_bars_by_symbol(timeframe="1D", limit_per_symbol=560, min_bars=45)
        vni_df = bulk_loaded.get("VNINDEX")
        ex_map = {s: resolve_symbol_exchange(s) for s in bulk_loaded if s != "VNINDEX"}
        summary = await asyncio.to_thread(GLOBAL_PANEL_STACKER.train_on_panel, bulk_loaded, ex_map, vni_df)
        return {"summary": summary.model_dump(mode="json")}

    @router.get("/api/derivatives/signal")
    async def get_derivatives_tournament_signal(force: bool = Query(default=False)) -> dict[str, Any]:
        sig = await asyncio.to_thread(container.futures_sniper.analyze_live_futures, None, None, None, None, force)
        return {"signal": sig.model_dump(mode="json")}

    @router.post("/api/derivatives/order")
    async def submit_live_derivative_order(req: DerivativeOrderPayload) -> dict[str, Any]:
        try:
            return await container.dnse_adapter.submit_derivative_order(
                symbol=req.symbol,
                side=req.side,
                quantity=req.quantity,
                price_points=req.price_points,
                order_type=req.order_type,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/data/ingest")
    async def ingest_data(req: IngestRequest) -> dict[str, Any]:
        counts = container.data_service.ingest_universe(
            symbols=req.symbols,
            timeframe=req.timeframe,
            lookback_days=req.lookback_days,
            include_benchmark=(req.timeframe == "1D"),
        )
        return {"ingested": counts}

    @router.get("/api/chart/{symbol}")
    async def get_chart_series(
        symbol: str,
        timeframe: str = Query(default="1D"),
        limit: int = Query(default=240, ge=30, le=1000),
    ) -> dict[str, Any]:
        sym = symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=60)
        if df.empty:
            raise HTTPException(status_code=404, detail=f"No market data available for {sym}")

        replay_st = container.replay_engine.status()
        if replay_st.symbol == sym and replay_st.timeframe == timeframe and (replay_st.running or replay_st.paused):
            df = df.iloc[: max(35, replay_st.cursor_index + 1)].copy()

        ind = compute_causal_indicators(df)
        tail_ind = ind.tail(limit).reset_index(drop=True)
        exch = resolve_symbol_exchange(sym)
        sig = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)

        candles: list[dict[str, Any]] = []
        for _, row in tail_ind.iterrows():
            ts_dt = pd.Timestamp(row["ts"]).to_pydatetime()
            epoch_sec = int(to_ict(ts_dt).timestamp())
            date_str = ts_dt.strftime("%Y-%m-%d")
            time_val: str | int = date_str if timeframe == "1D" else epoch_sec
            atr_here = float(row["atr_14_raw"]) if pd.notna(row["atr_14_raw"]) else float(row["close"]) * 0.02
            ema20_val = float(row["ema_20_raw"]) if pd.notna(row["ema_20_raw"]) else None
            ema50_val = float(row["ema_50_raw"]) if pd.notna(row["ema_50_raw"]) else None
            candles.append(
                {
                    "time": time_val,
                    "open": round(float(row["open"]), 2),
                    "high": round(float(row["high"]), 2),
                    "low": round(float(row["low"]), 2),
                    "close": round(float(row["close"]), 2),
                    "volume": round(float(row["volume"]), 2),
                    "ema20": round(ema20_val, 2) if ema20_val is not None else None,
                    "ema50": round(ema50_val, 2) if ema50_val is not None else None,
                    "atrStopBand": round(float(row["close"]) - 2.0 * atr_here, 2),
                    "atrUpperBand": round(float(row["close"]) + 3.5 * atr_here, 2),
                }
            )

        active_orders = await container.get_active_orders(limit=200)
        orders = [
            o
            for o in active_orders
            if o.symbol == sym and o.status in (OrderStatus.FILLED, OrderStatus.PENDING)
        ]
        markers: list[dict[str, Any]] = []
        for ord_rec in reversed(orders):
            marker_time: str | int = (
                ord_rec.created_at.strftime("%Y-%m-%d")
                if timeframe == "1D"
                else int(to_ict(ord_rec.created_at).timestamp())
            )
            markers.append(
                {
                    "time": marker_time,
                    "position": "belowBar" if ord_rec.side == OrderSide.BUY else "aboveBar",
                    "color": "#10b981" if ord_rec.side == OrderSide.BUY else "#ef4444",
                    "shape": "arrowUp" if ord_rec.side == OrderSide.BUY else "arrowDown",
                    "text": f"{ord_rec.side.value} {ord_rec.quantity} @ {(ord_rec.fill_price_vnd or ord_rec.requested_price_vnd):,.0f}",
                }
            )

        cached_ai = container.ai_analyst.get_cached_for_signal(sig) if sig else None
        return {
            "symbol": sym,
            "exchange": exch.value,
            "timeframe": timeframe,
            "candles": candles,
            "markers": markers,
            "signal": sig.model_dump(mode="json") if sig else None,
            "ai_analysis": cached_ai.model_dump(mode="json") if cached_ai else None,
        }

    @router.get("/api/scanner")
    async def get_scanner(timeframe: str = Query(default="1D")) -> dict[str, Any]:
        opportunities = container.scan_opportunities(timeframe=timeframe)
        return {
            "as_of": datetime.now(tz=ICT_TZ).isoformat(),
            "count": len(opportunities),
            "opportunities": opportunities,
        }

    @router.get("/api/signals/{symbol}")
    async def get_signal_detail(symbol: str, timeframe: str = Query(default="1D")) -> dict[str, Any]:
        sym = symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=60)
        if len(df) < 35:
            raise HTTPException(status_code=404, detail=f"Insufficient bars for {sym}")
        exch = resolve_symbol_exchange(sym)
        sig = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
        if sig is None:
            raise HTTPException(status_code=404, detail=f"Unable to compute signal for {sym}")

        ai_env = container.ai_analyst.get_cached_for_signal(sig)
        if ai_env is None and sig.conviction_score >= container.settings.ai_conviction_threshold:
            vni_df = container.duckdb_store.load_bars_df("VNINDEX", timeframe="1D")
            ai_env = await container.ai_analyst.evaluate_signal(sig, vnindex_df=vni_df)

        return {
            "signal": sig.model_dump(mode="json"),
            "ai_analysis": ai_env.model_dump(mode="json") if ai_env else None,
        }

    @router.post("/api/ai/analyze/{symbol}")
    async def trigger_deep_ai_analysis(
        symbol: str,
        force_refresh: bool = Query(default=False),
        timeframe: str = Query(default="1D"),
    ) -> dict[str, Any]:
        sym = symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=60)
        if len(df) < 35:
            raise HTTPException(status_code=404, detail=f"Insufficient market history for {sym}")
        exch = resolve_symbol_exchange(sym)
        sig: AlphaSignal | None = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
        if sig is None:
            raise HTTPException(status_code=404, detail=f"Cannot score {sym}")

        vni_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=60)
        envelope = await container.ai_analyst.evaluate_signal(
            signal=sig,
            vnindex_df=vni_df,
            force_manual=True,
            force_refresh=force_refresh,
        )
        if envelope is None:
            raise HTTPException(status_code=500, detail="AI analysis returned empty result")

        await container.ws_hub.broadcast("ai_verdict", envelope.model_dump(mode="json"))
        return {"ai_analysis": envelope.model_dump(mode="json"), "signal": sig.model_dump(mode="json")}

    @router.post("/api/backtest/run")
    async def run_walk_forward_backtest(cfg: BacktestConfig) -> dict[str, Any]:
        bars_by_sym: dict[str, pd.DataFrame] = {}
        exch_by_sym = {}
        for raw_sym in cfg.symbols:
            sym = raw_sym.upper().strip()
            df = container.data_service.ensure_symbol_history(sym, timeframe="1D", min_bars=cfg.train_window_bars + 30)
            if not df.empty:
                bars_by_sym[sym] = df
                exch_by_sym[sym] = resolve_symbol_exchange(sym)

        bench_df = container.data_service.ensure_symbol_history("VNINDEX", timeframe="1D", min_bars=120)
        report = container.backtester.run(
            bars_by_symbol=bars_by_sym,
            exchange_by_symbol=exch_by_sym,
            benchmark_df=bench_df,
            config=cfg,
        )
        return report.model_dump(mode="json")

    @router.get("/api/portfolio")
    async def get_portfolio(force_sync: bool = Query(default=False)) -> dict[str, Any]:
        summary = await container.get_active_portfolio(force_sync=force_sync)
        return {
            "broker_mode": container.current_broker().mode_name,
            "active_broker_mode": container.active_broker_mode,
            "dnse": container.dnse_adapter.get_connection_status().model_dump(mode="json"),
            "portfolio": summary.model_dump(mode="json"),
            "risk_config": container.risk_manager.config.model_dump(mode="json"),
            "ntfy_configured": bool(container.alert_client.topic_url),
            "ntfy_topic_url": container.alert_client.topic_url,
        }

    @router.get("/api/orders")
    async def list_orders(
        limit: int = Query(default=100, ge=1, le=500),
        force_sync: bool = Query(default=False),
    ) -> dict[str, Any]:
        orders = await container.get_active_orders(limit=limit, force_sync=force_sync)
        return {
            "broker_mode": container.current_broker().mode_name,
            "orders": [o.model_dump(mode="json") for o in orders],
        }

    @router.delete("/api/orders/{order_id}")
    async def cancel_live_order(order_id: str) -> dict[str, Any]:
        try:
            res = await container.dnse_adapter.cancel_order(order_id)
            port = await container.get_active_portfolio(force_sync=False)
            orders = await container.get_active_orders(limit=100, force_sync=False)
            await container.ws_hub.broadcast("order_event", {"cancelled_order_id": order_id})
            await container.ws_hub.broadcast("portfolio_update", port.model_dump(mode="json"))
            return {
                **res,
                "portfolio": port.model_dump(mode="json"),
                "orders": [o.model_dump(mode="json") for o in orders],
            }
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
