import asyncio
from datetime import datetime, time
import uuid
from typing import Any

import pandas as pd
from pydantic import BaseModel

from backend.ai.analyst import AIAnalystService
from backend.alerts.ntfy_client import NtfyAlertClient
from backend.api.ws_hub import WebSocketHub
from backend.brokers.paper_broker import PaperBroker
from backend.core.database import DuckDBStore, SQLiteStateStore
from backend.core.models import (
    Exchange,
    OHLCVBar,
    OrderSide,
    TradeProposal,
)
from backend.core.vn_rules import ICT_TZ, to_ict
from backend.data.vnstock_service import VNStockDataService, resolve_symbol_exchange
from backend.quant.features import compute_causal_indicators
from backend.quant.signals import AlphaSignal, build_signal_from_row
from backend.quant.model import WalkForwardLGBMModel
from backend.quant.features import FEATURE_COLUMNS, build_forward_labels, build_shifted_feature_frame
from backend.risk.manager import HardRiskManager


class ReplayStatus(BaseModel):
    running: bool
    paused: bool
    symbol: str
    timeframe: str
    speed_multiplier: float
    cursor_index: int
    total_bars: int
    current_timestamp: str | None = None
    current_price_vnd: float = 0.0


class MarketReplayEngine:
    def __init__(
        self,
        duckdb_store: DuckDBStore,
        state_store: SQLiteStateStore,
        data_service: VNStockDataService,
        paper_broker: PaperBroker,
        risk_manager: HardRiskManager,
        ai_analyst: AIAnalystService,
        alert_client: NtfyAlertClient,
        ws_hub: WebSocketHub,
    ) -> None:
        self.duckdb_store = duckdb_store
        self.state_store = state_store
        self.data_service = data_service
        self.paper_broker = paper_broker
        self.risk_manager = risk_manager
        self.ai_analyst = ai_analyst
        self.alert_client = alert_client
        self.ws_hub = ws_hub

        self._symbol: str = "FPT"
        self._timeframe: str = "1D"
        self._speed_multiplier: float = 2.0
        self._running: bool = False
        self._paused: bool = False
        self._cursor_idx: int = 0
        self._replay_df: pd.DataFrame = pd.DataFrame()
        self._indicators_df: pd.DataFrame = pd.DataFrame()
        self._precomputed_probs: dict[int, tuple[float, bool]] = {}
        self._task: asyncio.Task[None] | None = None

    def status(self) -> ReplayStatus:
        total = len(self._replay_df)
        cur_ts: str | None = None
        cur_px = 0.0
        if total > 0 and 0 <= self._cursor_idx < total:
            row = self._replay_df.iloc[self._cursor_idx]
            cur_ts = pd.Timestamp(row["ts"]).isoformat()
            cur_px = float(row["close"])
        return ReplayStatus(
            running=self._running,
            paused=self._paused,
            symbol=self._symbol,
            timeframe=self._timeframe,
            speed_multiplier=self._speed_multiplier,
            cursor_index=self._cursor_idx,
            total_bars=total,
            current_timestamp=cur_ts,
            current_price_vnd=cur_px,
        )

    def load_series(
        self,
        symbol: str = "FPT",
        timeframe: str = "1D",
        warmup_bars: int = 90,
    ) -> ReplayStatus:
        sym = symbol.upper().strip()
        df = self.data_service.ensure_symbol_history(sym, timeframe=timeframe, min_bars=120)
        self._symbol = sym
        self._timeframe = timeframe
        if df.empty:
            self._replay_df = pd.DataFrame()
            self._indicators_df = pd.DataFrame()
            self._precomputed_probs.clear()
            self._cursor_idx = 0
            return self.status()

        self._replay_df = df.sort_values("ts").reset_index(drop=True)
        self._indicators_df = compute_causal_indicators(self._replay_df)
        self._precompute_walk_forward_probs()
        self._cursor_idx = min(max(40, warmup_bars), max(0, len(self._replay_df) - 25))
        return self.status()

    def _precompute_walk_forward_probs(self) -> None:
        self._precomputed_probs.clear()
        if len(self._replay_df) < 65:
            return
        shifted = build_shifted_feature_frame(self._replay_df, shift_bars=1)
        labels = build_forward_labels(shifted, horizon_bars=7, round_trip_friction_pct=0.0016)
        n = len(self._replay_df)
        step = 30
        start_eval = 60
        while start_eval < n:
            end_eval = min(n, start_eval + step)
            purge_end = max(0, start_eval - 7)
            model = WalkForwardLGBMModel()
            if purge_end >= 45:
                model.fit(shifted.iloc[:purge_end], labels.iloc[:purge_end])
            eval_slice = self._indicators_df.iloc[start_eval:end_eval][FEATURE_COLUMNS]
            probs = model.predict_proba_up(eval_slice)
            for offset, pr in enumerate(probs):
                self._precomputed_probs[start_eval + offset] = (float(pr), model.is_fitted)
            start_eval = end_eval

    def set_speed(self, speed_multiplier: float) -> ReplayStatus:
        self._speed_multiplier = max(0.25, min(20.0, float(speed_multiplier)))
        return self.status()

    async def jump_to_bull_wave(self, symbol: str = "HPG", timeframe: str = "1D") -> ReplayStatus:
        await self.stop()
        self.load_series(symbol=symbol, timeframe=timeframe, warmup_bars=90)
        if len(self._replay_df) >= 130 and not self._indicators_df.empty:
            best_idx = self._cursor_idx
            for idx in range(95, len(self._replay_df) - 30):
                r = self._indicators_df.iloc[idx]
                c_px = float(r["close"])
                e20 = float(r["ema_20_raw"]) if pd.notna(r["ema_20_raw"]) else c_px
                e50 = float(r["ema_50_raw"]) if pd.notna(r["ema_50_raw"]) else c_px
                rvol = float(r["rel_volume_ratio"]) if pd.notna(r["rel_volume_ratio"]) else 1.0
                rsi_v = float(r["rsi_14_raw"]) if pd.notna(r["rsi_14_raw"]) else 50.0
                brk = float(r["breakout_distance_20"]) if pd.notna(r["breakout_distance_20"]) else -1.0
                if c_px > e20 > e50 * 1.005 and rvol >= 1.25 and 54.0 <= rsi_v <= 70.0 and brk >= -0.2:
                    best_idx = idx
                    break
            self._cursor_idx = best_idx
            self._running = True
            self._paused = True
        await self.ws_hub.broadcast("replay_status", self.status().model_dump())
        return self.status()

    async def start(
        self,
        symbol: str | None = None,
        timeframe: str | None = None,
        speed_multiplier: float | None = None,
    ) -> ReplayStatus:
        await self.stop()
        target_sym = (symbol or self._symbol).upper()
        target_tf = timeframe or self._timeframe
        if speed_multiplier is not None:
            self.set_speed(speed_multiplier)
        if self._replay_df.empty or target_sym != self._symbol or target_tf != self._timeframe or self._cursor_idx >= len(self._replay_df) - 1:
            self.load_series(symbol=target_sym, timeframe=target_tf)
        if self._replay_df.empty:
            return self.status()

        self._running = True
        self._paused = False
        self._task = asyncio.create_task(self._run_loop())
        await self.ws_hub.broadcast("replay_status", self.status().model_dump())
        return self.status()

    async def pause(self) -> ReplayStatus:
        self._paused = True
        await self.ws_hub.broadcast("replay_status", self.status().model_dump())
        return self.status()

    async def resume(self) -> ReplayStatus:
        if self._running:
            self._paused = False
        await self.ws_hub.broadcast("replay_status", self.status().model_dump())
        return self.status()

    async def stop(self) -> ReplayStatus:
        self._running = False
        self._paused = False
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        await self.ws_hub.broadcast("replay_status", self.status().model_dump())
        return self.status()

    async def step_once(self) -> dict[str, Any]:
        if self._replay_df.empty:
            self.load_series(self._symbol, self._timeframe)
        if self._replay_df.empty or self._cursor_idx >= len(self._replay_df):
            self._running = False
            return {"done": True, "status": self.status().model_dump()}

        idx = self._cursor_idx
        row = self._replay_df.iloc[idx]
        ind_row = self._indicators_df.iloc[idx]
        exch: Exchange = resolve_symbol_exchange(self._symbol)

        raw_ts = pd.Timestamp(row["ts"]).to_pydatetime()
        if self._timeframe == "1D":
            bar_ts = datetime.combine(raw_ts.date(), time(13, 45), tzinfo=ICT_TZ)
        else:
            bar_ts = to_ict(raw_ts)

        bar = OHLCVBar(
            symbol=self._symbol,
            exchange=exch,
            timeframe=self._timeframe,
            ts=bar_ts,
            open=float(row["open"]),
            high=float(row["high"]),
            low=float(row["low"]),
            close=float(row["close"]),
            volume=float(row["volume"]),
            value=float(row.get("value", float(row["close"]) * float(row["volume"]))),
            source="replay",
        )

        atr_val = float(ind_row["atr_14_raw"]) if pd.notna(ind_row["atr_14_raw"]) else bar.close * 0.02
        protective_order = await self.paper_broker.evaluate_protective_exits(bar=bar, atr_vnd=atr_val)

        ml_prob, ml_fitted = self._precomputed_probs.get(idx, (0.50, False))
        signal: AlphaSignal = build_signal_from_row(
            symbol=self._symbol,
            exchange=exch,
            as_of=bar_ts,
            reference_close_vnd=bar.close,
            feature_row=ind_row,
            ml_probability=ml_prob,
            ml_fitted=ml_fitted,
        )

        ai_env = None
        if signal.conviction_score >= self.ai_analyst.settings.ai_conviction_threshold:
            vni_df = self.duckdb_store.load_bars_df("VNINDEX", timeframe="1D", end_ts=bar_ts)
            ai_env = await self.ai_analyst.evaluate_signal(signal, vnindex_df=vni_df)

        portfolio_before = self.paper_broker.get_portfolio_summary(
            market_prices={self._symbol: bar.close},
            as_of=bar_ts,
        )
        was_killed = self.risk_manager.kill_switch_active
        dd_pct, newly_killed = self.risk_manager.update_intraday_nav(portfolio_before.nav_vnd, as_of=bar_ts)
        if newly_killed and not was_killed:
            await self.alert_client.notify_kill_switch(
                reason=self.risk_manager.kill_switch_reason,
                drawdown_pct=dd_pct,
            )
            await self.ws_hub.broadcast(
                "kill_switch",
                {
                    "active": True,
                    "reason": self.risk_manager.kill_switch_reason,
                    "drawdown_pct": round(dd_pct * 100.0, 3),
                },
            )

        existing_holding = next((h for h in portfolio_before.holdings if h.symbol == self._symbol), None)
        created_proposal: TradeProposal | None = None
        auto_order = None

        if (existing_holding is None or existing_holding.total_qty == 0) and signal.action == "BUY":
            ai_decision_str = ai_env.verdict.decision if ai_env else None
            gate = self.risk_manager.evaluate_signal_entry(
                signal=signal,
                nav_vnd=portfolio_before.nav_vnd,
                cash_vnd=portfolio_before.cash_vnd,
                current_total_market_value_vnd=portfolio_before.market_value_vnd,
                current_symbol_market_value_vnd=0.0,
                settlement_book=self.paper_broker.settlement_book,
                ai_decision=ai_decision_str,
                bypass_session_filter=True,
                as_of=bar_ts,
            )
            if gate.allowed and gate.order_request is not None:
                if gate.disposition in ("QUEUE_PROPOSAL", "QUEUE_DOWNGRADED_PROPOSAL"):
                    open_pending = [
                        p
                        for p in self.state_store.list_proposals(limit=20)
                        if p.symbol == self._symbol and p.status in ("PENDING", "VETOED_DOWNGRADED")
                    ]
                    if not open_pending:
                        prop_status = (
                            "VETOED_DOWNGRADED"
                            if gate.disposition == "QUEUE_DOWNGRADED_PROPOSAL"
                            else "PENDING"
                        )
                        created_proposal = TradeProposal(
                            proposal_id=f"PROP-{uuid.uuid4().hex[:8].upper()}",
                            symbol=self._symbol,
                            exchange=exch,
                            side=OrderSide.BUY,
                            quantity=gate.order_request.quantity,
                            entry_price_vnd=signal.entry_price_vnd,
                            stop_loss_vnd=signal.stop_loss_vnd,
                            take_profit_vnd=signal.take_profit_vnd,
                            risk_reward=signal.risk_reward_ratio,
                            conviction_score=signal.conviction_score,
                            status=prop_status,
                            ai_verdict=ai_env.model_dump(mode="json") if ai_env else None,
                            signal_payload=signal.model_dump(mode="json"),
                            created_at=bar_ts,
                        )
                        self.state_store.save_proposal(created_proposal)
                        await self.alert_client.notify_signal(
                            symbol=signal.symbol,
                            action=signal.action,
                            entry_price_vnd=signal.entry_price_vnd,
                            stop_loss_vnd=signal.stop_loss_vnd,
                            conviction_score=signal.conviction_score,
                            risk_reward=signal.risk_reward_ratio,
                            ai_verdict=created_proposal.ai_verdict,
                        )
                elif gate.disposition == "AUTO_EXECUTE":
                    auto_order = await self.paper_broker.submit_order(gate.order_request)

        portfolio_after = self.paper_broker.get_portfolio_summary(
            market_prices={self._symbol: bar.close},
            as_of=bar_ts,
        )

        self._cursor_idx += 1
        if self._cursor_idx >= len(self._replay_df):
            self._running = False

        tick_payload: dict[str, Any] = {
            "bar": {
                "symbol": bar.symbol,
                "timeframe": bar.timeframe,
                "time": int(bar_ts.timestamp()),
                "ts": bar_ts.isoformat(),
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
                "ema20": float(ind_row["ema_20_raw"]) if pd.notna(ind_row["ema_20_raw"]) else bar.close,
                "ema50": float(ind_row["ema_50_raw"]) if pd.notna(ind_row["ema_50_raw"]) else bar.close,
                "atrStop": signal.stop_loss_vnd,
            },
            "signal": signal.model_dump(mode="json"),
            "ai_analysis": ai_env.model_dump(mode="json") if ai_env else None,
            "portfolio": portfolio_after.model_dump(mode="json"),
            "replay_status": self.status().model_dump(),
            "protective_order": protective_order.model_dump(mode="json") if protective_order else None,
            "auto_order": auto_order.model_dump(mode="json") if auto_order else None,
            "proposal": created_proposal.model_dump(mode="json") if created_proposal else None,
        }
        await self.ws_hub.broadcast("replay_tick", tick_payload)
        return tick_payload

    async def _run_loop(self) -> None:
        try:
            while self._running and self._cursor_idx < len(self._replay_df):
                if self._paused:
                    await asyncio.sleep(0.2)
                    continue
                await self.step_once()
                delay = max(0.08, 1.0 / self._speed_multiplier)
                await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
        finally:
            self._running = False
            await self.ws_hub.broadcast("replay_status", self.status().model_dump())
