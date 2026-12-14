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
from backend.core.local_profile import hydrate_settings_from_vault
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



class TerminalContainer:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.duckdb_store = DuckDBStore(settings.resolved_duckdb_path())
        self.state_store = SQLiteStateStore(
            settings.resolved_sqlite_path(),
            initial_cash_vnd=settings.initial_cash_vnd,
        )
        self.user_profile = hydrate_settings_from_vault(settings, self.state_store)
        self.data_service = VNStockDataService(self.duckdb_store)
        self.friction = FrictionConfig(
            buy_fee_pct=settings.buy_fee_pct,
            sell_fee_pct=settings.sell_fee_pct,
            sell_tax_pct=settings.sell_tax_pct,
            slippage_bps=settings.default_slippage_bps,
        )
        live_default_ready = bool(
            settings.live_trading_enabled
            and settings.dnse_api_key.strip()
            and settings.dnse_api_secret.strip()
        )
        self.risk_manager = HardRiskManager(
            config=RiskConfig(
                risk_per_trade_pct=settings.default_risk_per_trade_pct,
                max_single_position_weight_pct=settings.max_single_position_weight_pct,
                max_total_exposure_pct=settings.max_total_exposure_pct,
                daily_drawdown_kill_pct=(
                    max(settings.daily_drawdown_kill_pct, 0.10)
                    if live_default_ready
                    else settings.daily_drawdown_kill_pct
                ),
                min_conviction_score=52.0 if live_default_ready else 62.0,
                execution_mode=ExecutionMode(settings.execution_mode),
                ai_veto_blocks_auto_execution=settings.ai_veto_blocks_auto_execution,
                allow_ato_atc_automation=settings.allow_ato_atc_automation,
                allow_odd_lot=live_default_ready,
            ),
            friction=self.friction,
        )
        self.alert_client = NtfyAlertClient(
            topic_url=settings.ntfy_topic_url,
            state_store=self.state_store,
        )
        self.paper_broker = PaperBroker(
            state_store=self.state_store,
            risk_manager=self.risk_manager,
            friction=self.friction,
            alert_client=self.alert_client,
        )
        self.dnse_adapter = DNSELightSpeedAdapter(
            settings=settings,
            state_store=self.state_store,
            risk_manager=self.risk_manager,
            friction=self.friction,
            alert_client=self.alert_client,
        )
        self.active_broker_mode: Literal["DNSE_LIGHTSPEED_V2", "PAPER"] = (
            "DNSE_LIGHTSPEED_V2" if live_default_ready else "PAPER"
        )
        self.signal_engine = EnsembleSignalEngine(
            horizon_bars=7,
            round_trip_friction_pct=self.friction.round_trip_cost_pct,
            buy_threshold=62.0,
        )
        self.ai_analyst = AIAnalystService(
            settings=settings,
            state_store=self.state_store,
            data_service=self.data_service,
        )
        self.deep_brain = DeepMarketBrain(horizon_bars=7)
        self.market_intel = MarketIntelligenceService(state_store=self.state_store)
        self.futures_sniper = VN30FuturesSniperEngine()
        self.backtester = WalkForwardBacktester()
        self.ws_hub = WebSocketHub()
        self.replay_engine = MarketReplayEngine(
            duckdb_store=self.duckdb_store,
            state_store=self.state_store,
            data_service=self.data_service,
            paper_broker=self.paper_broker,
            risk_manager=self.risk_manager,
            ai_analyst=self.ai_analyst,
            alert_client=self.alert_client,
            ws_hub=self.ws_hub,
        )
        self.auto_bot = LiveAutoTradingBot(
            settings=settings,
            duckdb_store=self.duckdb_store,
            state_store=self.state_store,
            data_service=self.data_service,
            dnse_adapter=self.dnse_adapter,
            risk_manager=self.risk_manager,
            signal_engine=self.signal_engine,
            deep_brain=self.deep_brain,
            ai_analyst=self.ai_analyst,
            alert_client=self.alert_client,
            ws_hub=self.ws_hub,
            market_intel=self.market_intel,
        )
        self.telegram_bot = TelegramControllerBot(
            settings=settings,
            state_store=self.state_store,
            dnse_adapter=self.dnse_adapter,
            auto_bot=self.auto_bot,
            risk_manager=self.risk_manager,
            duckdb_store=self.duckdb_store,
            data_service=self.data_service,
            deep_brain=self.deep_brain,
            market_intel=self.market_intel,
        )
        self.alert_client.set_telegram_mirror(self.telegram_bot.mirror_alert)

    def is_live_broker_active(self) -> bool:
        return (
            self.active_broker_mode == "DNSE_LIGHTSPEED_V2"
            and self.settings.live_trading_enabled
            and self.dnse_adapter.has_credentials()
        )

    def current_broker(self) -> BrokerAdapter:
        rep = self.replay_engine.status()
        if rep.running or rep.paused:
            return self.paper_broker
        return self.dnse_adapter if self.is_live_broker_active() else self.paper_broker

    async def get_active_portfolio(
        self,
        force_sync: bool = False,
        market_prices: dict[str, float] | None = None,
        as_of: datetime | None = None,
    ) -> PortfolioSummary:
        rep = self.replay_engine.status()
        if not (rep.running or rep.paused) and self.is_live_broker_active():
            return await self.dnse_adapter.sync_live_state(force=force_sync, market_prices=market_prices)
        return self.paper_broker.get_portfolio_summary(market_prices=market_prices, as_of=as_of)

    async def get_active_orders(self, limit: int = 100, force_sync: bool = False) -> list[OrderRecord]:
        rep = self.replay_engine.status()
        if not (rep.running or rep.paused) and self.is_live_broker_active():
            if force_sync or self.dnse_adapter._last_sync_at is None:
                await self.dnse_adapter.sync_live_state(force=force_sync)
            dnse_orders = self.dnse_adapter.get_orders(limit=limit)
            seen_ids = {o.order_id for o in dnse_orders}
            local_live = [
                o
                for o in self.state_store.list_orders(limit=40)
                if o.mode == "DNSE_LIGHTSPEED_V2" and o.order_id not in seen_ids
            ]
            merged = sorted(dnse_orders + local_live, key=lambda x: x.created_at, reverse=True)
            return merged[:limit]
        return self.paper_broker.get_orders(limit=limit)

    def scan_opportunities(self, symbols: list[str] | None = None, timeframe: str = "1D") -> list[dict[str, Any]]:
        bulk_map: dict[str, pd.DataFrame] = {}
        if symbols is None:
            loaded = self.duckdb_store.load_all_bars_by_symbol(timeframe=timeframe, limit_per_symbol=260, min_bars=35)
            ranked_syms: list[tuple[float, str]] = []
            for s_k, df_k in loaded.items():
                if s_k == "VNINDEX":
                    continue
                ret_abs = (
                    abs(float(df_k["close"].iloc[-1]) / max(1.0, float(df_k["close"].iloc[-2])) - 1.0)
                    if len(df_k) >= 2
                    else 0.0
                )
                val_last = float(df_k["value"].iloc[-1])
                ranked_syms.append((ret_abs * 100.0 + (1.0 if val_last > 5_000_000_000 else 0.0), s_k))
            ranked_syms.sort(key=lambda x: x[0], reverse=True)
            top_movers = [s for _, s in ranked_syms[:48]]
            universe = list(dict.fromkeys(self.settings.default_universe + top_movers))
            bulk_map = loaded
        else:
            universe = symbols

        items: list[dict[str, Any]] = []
        for raw_sym in universe:
            sym = raw_sym.upper().strip()
            if sym == "VNINDEX":
                continue
            df = bulk_map.get(sym)
            if df is None or len(df) < 35:
                df = self.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=60)
            if len(df) < 35:
                continue
            exch = resolve_symbol_exchange(sym)
            sig = self.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
            if sig is None:
                continue
            self.paper_broker.update_market_price(sym, sig.entry_price_vnd)
            self.dnse_adapter.update_market_price(sym, sig.entry_price_vnd)
            prev_close = float(df["close"].iloc[-2]) if len(df) >= 2 else sig.entry_price_vnd
            change_pct = ((sig.entry_price_vnd - prev_close) / prev_close) * 100.0 if prev_close > 0 else 0.0
            cached_ai = self.ai_analyst.get_cached_for_signal(sig)
            meta = get_symbol_metadata(sym)
            items.append(
                {
                    **sig.model_dump(mode="json"),
                    "company_name": meta[1],
                    "sector": meta[2],
                    "change_pct": round(change_pct, 2),
                    "ai_analysis": cached_ai.model_dump(mode="json") if cached_ai else None,
                }
            )
        items.sort(key=lambda x: float(x["conviction_score"]), reverse=True)
        return items
