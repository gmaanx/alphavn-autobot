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
def register_orders_risk_and_ws_routes(router: APIRouter, container: TerminalContainer) -> None:
    @router.post("/api/orders")
    async def place_manual_order(payload: ManualOrderPayload) -> dict[str, Any]:
        sym = payload.symbol.upper().strip()
        exch = resolve_symbol_exchange(sym)
        replay_st = container.replay_engine.status()
        order_ts: datetime | None = None
        if (replay_st.running or replay_st.paused) and replay_st.current_timestamp:
            raw_rep_dt = pd.Timestamp(replay_st.current_timestamp).to_pydatetime()
            order_ts = to_ict(raw_rep_dt.replace(hour=10, minute=15))
        req = OrderRequest(
            symbol=sym,
            exchange=exch,
            side=payload.side,
            order_type=OrderType.LO,
            quantity=payload.quantity,
            price_vnd=payload.price_vnd,
            reference_price_vnd=payload.price_vnd,
            stop_loss_vnd=payload.stop_loss_vnd,
            take_profit_vnd=payload.take_profit_vnd,
            bypass_session_filter=payload.bypass_session_filter,
            allow_odd_lot=payload.allow_odd_lot or payload.quantity < 100 or (payload.quantity % 100 != 0),
            timestamp=order_ts,
            reason="LENH_TAY_THEO_NGAN_SACH",
        )
        broker = container.current_broker()
        rec = await broker.submit_order(req)
        portfolio = await container.get_active_portfolio(as_of=order_ts)
        await container.ws_hub.broadcast("order_event", rec.model_dump(mode="json"))
        await container.ws_hub.broadcast("portfolio_update", portfolio.model_dump(mode="json"))
        return {
            "broker_mode": broker.mode_name,
            "order": rec.model_dump(mode="json"),
            "portfolio": portfolio.model_dump(mode="json"),
        }
    @router.post("/api/proposals/from-signal/{symbol}")
    async def create_proposal_from_signal(symbol: str) -> dict[str, Any]:
        sym = symbol.upper().strip()
        df = container.data_service.ensure_symbol_history(sym, timeframe="1D", min_bars=60)
        if len(df) < 35:
            raise HTTPException(status_code=404, detail=f"Insufficient bars for {sym}")
        exch = resolve_symbol_exchange(sym)
        sig = container.signal_engine.generate_latest_signal(df, symbol=sym, exchange=exch)
        if sig is None:
            raise HTTPException(status_code=400, detail=f"Unable to generate signal for {sym}")
        ai_env = container.ai_analyst.get_cached_for_signal(sig)
        if ai_env is None and sig.conviction_score >= container.settings.ai_conviction_threshold:
            vni_df = container.duckdb_store.load_bars_df("VNINDEX", timeframe="1D")
            ai_env = await container.ai_analyst.evaluate_signal(sig, vnindex_df=vni_df)
        broker = container.current_broker()
        portfolio = await container.get_active_portfolio()
        sym_hold = next((h for h in portfolio.holdings if h.symbol == sym), None)
        sym_val = sym_hold.market_value_vnd if sym_hold else 0.0
        sig_for_sizing = sig.model_copy(update={"action": "BUY", "conviction_score": max(sig.conviction_score, container.risk_manager.config.min_conviction_score)})
        gate = container.risk_manager.evaluate_signal_entry(
            signal=sig_for_sizing,
            nav_vnd=portfolio.nav_vnd,
            cash_vnd=portfolio.cash_vnd,
            current_total_market_value_vnd=portfolio.market_value_vnd,
            current_symbol_market_value_vnd=sym_val,
            settlement_book=broker.settlement_book,
            ai_decision=ai_env.verdict.decision if ai_env else None,
            bypass_session_filter=True,
        )
        if not gate.allowed or gate.order_request is None:
            raise HTTPException(status_code=400, detail=gate.reason)
        if gate.disposition == "AUTO_EXECUTE":
            filled = await broker.submit_order(gate.order_request)
            updated_port = await container.get_active_portfolio()
            await container.ws_hub.broadcast("order_event", filled.model_dump(mode="json"))
            await container.ws_hub.broadcast("portfolio_update", updated_port.model_dump(mode="json"))
            return {"executed_order": filled.model_dump(mode="json"), "portfolio": updated_port.model_dump(mode="json")}
        import uuid
        from backend.core.models import TradeProposal
        status_val: Literal["PENDING", "VETOED_DOWNGRADED"] = (
            "VETOED_DOWNGRADED" if gate.disposition == "QUEUE_DOWNGRADED_PROPOSAL" else "PENDING"
        )
        proposal = TradeProposal(
            proposal_id=f"PROP-{uuid.uuid4().hex[:8].upper()}",
            symbol=sym,
            exchange=exch,
            side=OrderSide.BUY,
            quantity=gate.order_request.quantity,
            entry_price_vnd=sig.entry_price_vnd,
            stop_loss_vnd=sig.stop_loss_vnd,
            take_profit_vnd=sig.take_profit_vnd,
            risk_reward=sig.risk_reward_ratio,
            conviction_score=sig.conviction_score,
            status=status_val,
            ai_verdict=ai_env.model_dump(mode="json") if ai_env else None,
            signal_payload=sig.model_dump(mode="json"),
            created_at=datetime.now(tz=ICT_TZ),
        )
        container.state_store.save_proposal(proposal)
        await container.ws_hub.broadcast("proposal_event", proposal.model_dump(mode="json"))
        return {"proposal": proposal.model_dump(mode="json")}
    @router.get("/api/proposals")
    async def list_proposals(status: str | None = Query(default=None)) -> dict[str, Any]:
        proposals = container.state_store.list_proposals(status=status, limit=50)
        return {"proposals": [p.model_dump(mode="json") for p in proposals]}
    @router.post("/api/proposals/{proposal_id}/approve")
    async def approve_proposal(proposal_id: str) -> dict[str, Any]:
        proposal = container.state_store.get_proposal(proposal_id)
        if proposal is None:
            raise HTTPException(status_code=404, detail="Proposal not found")
        if proposal.status not in ("PENDING", "VETOED_DOWNGRADED"):
            raise HTTPException(status_code=400, detail=f"Proposal already {proposal.status}")
        ai_dec = None
        if proposal.ai_verdict and isinstance(proposal.ai_verdict.get("verdict"), dict):
            ai_dec = proposal.ai_verdict["verdict"].get("decision")
        order_req = OrderRequest(
            symbol=proposal.symbol,
            exchange=proposal.exchange,
            side=proposal.side,
            order_type=OrderType.LO,
            quantity=proposal.quantity,
            price_vnd=proposal.entry_price_vnd,
            reference_price_vnd=proposal.entry_price_vnd,
            stop_loss_vnd=proposal.stop_loss_vnd,
            take_profit_vnd=proposal.take_profit_vnd,
            conviction_score=proposal.conviction_score,
            ai_decision=ai_dec,
            bypass_session_filter=True,
            reason=f"APPROVED_{proposal.proposal_id}",
        )
        broker = container.current_broker()
        order_rec = await broker.submit_order(order_req)
        new_status: Literal["EXECUTED", "REJECTED"] = (
            "EXECUTED" if order_rec.status in (OrderStatus.FILLED, OrderStatus.PENDING) else "REJECTED"
        )
        updated_prop = proposal.model_copy(
            update={"status": new_status, "decided_at": datetime.now(tz=ICT_TZ)}
        )
        container.state_store.save_proposal(updated_prop)
        portfolio = await container.get_active_portfolio()
        await container.ws_hub.broadcast("proposal_event", updated_prop.model_dump(mode="json"))
        await container.ws_hub.broadcast("order_event", order_rec.model_dump(mode="json"))
        await container.ws_hub.broadcast("portfolio_update", portfolio.model_dump(mode="json"))
        return {
            "proposal": updated_prop.model_dump(mode="json"),
            "order": order_rec.model_dump(mode="json"),
            "portfolio": portfolio.model_dump(mode="json"),
        }
    @router.post("/api/proposals/{proposal_id}/reject")
    async def reject_proposal(proposal_id: str) -> dict[str, Any]:
        proposal = container.state_store.get_proposal(proposal_id)
        if proposal is None:
            raise HTTPException(status_code=404, detail="Proposal not found")
        updated_prop = proposal.model_copy(
            update={"status": "REJECTED", "decided_at": datetime.now(tz=ICT_TZ)}
        )
        container.state_store.save_proposal(updated_prop)
        await container.ws_hub.broadcast("proposal_event", updated_prop.model_dump(mode="json"))
        return {"proposal": updated_prop.model_dump(mode="json")}
    @router.post("/api/risk/settings")
    async def update_risk_settings(req: RiskSettingsUpdate) -> dict[str, Any]:
        cfg = container.risk_manager.config
        if req.execution_mode is not None:
            cfg.execution_mode = req.execution_mode
        if req.risk_per_trade_pct is not None:
            cfg.risk_per_trade_pct = req.risk_per_trade_pct
        if req.max_single_position_weight_pct is not None:
            cfg.max_single_position_weight_pct = req.max_single_position_weight_pct
        if req.max_total_exposure_pct is not None:
            cfg.max_total_exposure_pct = req.max_total_exposure_pct
        if req.daily_drawdown_kill_pct is not None:
            cfg.daily_drawdown_kill_pct = req.daily_drawdown_kill_pct
        if req.ai_veto_blocks_auto_execution is not None:
            cfg.ai_veto_blocks_auto_execution = req.ai_veto_blocks_auto_execution
        if req.allow_ato_atc_automation is not None:
            cfg.allow_ato_atc_automation = req.allow_ato_atc_automation
        if req.allow_odd_lot is not None:
            cfg.allow_odd_lot = req.allow_odd_lot
        if req.ntfy_topic_url is not None:
            container.alert_client.topic_url = req.ntfy_topic_url.strip()
        portfolio = await container.get_active_portfolio()
        await container.ws_hub.broadcast("portfolio_update", portfolio.model_dump(mode="json"))
        return {
            "risk_config": cfg.model_dump(mode="json"),
            "ntfy_topic_url": container.alert_client.topic_url,
            "portfolio": portfolio.model_dump(mode="json"),
        }
    @router.post("/api/risk/kill-switch")
    async def toggle_kill_switch(action: KillSwitchAction) -> dict[str, Any]:
        if action.active:
            container.risk_manager.trigger_kill_switch(reason=action.reason)
            await container.replay_engine.pause()
            await container.alert_client.notify_kill_switch(
                reason=action.reason,
                drawdown_pct=container.risk_manager.daily_drawdown_pct,
            )
        else:
            current_nav = (await container.get_active_portfolio()).nav_vnd
            container.risk_manager.reset_kill_switch(current_nav_vnd=current_nav)
        portfolio = await container.get_active_portfolio()
        await container.ws_hub.broadcast(
            "kill_switch",
            {
                "active": container.risk_manager.kill_switch_active,
                "reason": container.risk_manager.kill_switch_reason,
            },
        )
        await container.ws_hub.broadcast("portfolio_update", portfolio.model_dump(mode="json"))
        return {"portfolio": portfolio.model_dump(mode="json")}
    @router.post("/api/account/reset")
    async def reset_paper_account(
        payload: AccountResetPayload | None = Body(default=None),
    ) -> dict[str, Any]:
        await container.replay_engine.stop()
        target_cash = payload.initial_cash_vnd if payload is not None else None
        if payload is not None and payload.allow_odd_lot is not None:
            container.risk_manager.config.allow_odd_lot = payload.allow_odd_lot
        elif target_cash is not None and target_cash < 10_000_000.0:
            container.risk_manager.config.allow_odd_lot = True
        summary = container.paper_broker.reset_account(initial_cash_vnd=target_cash)
        await container.ws_hub.broadcast("portfolio_update", summary.model_dump(mode="json"))
        return {
            "portfolio": summary.model_dump(mode="json"),
            "risk_config": container.risk_manager.config.model_dump(mode="json"),
        }
    @router.post("/api/replay/control")
    async def control_replay(req: ReplayControlRequest) -> dict[str, Any]:
        if req.action == "load":
            st = container.replay_engine.load_series(
                symbol=req.symbol or "FPT",
                timeframe=req.timeframe or "1D",
            )
            return {"replay": st.model_dump()}
        if req.action == "jump_wave":
            st = await container.replay_engine.jump_to_bull_wave(
                symbol=req.symbol or "HPG",
                timeframe=req.timeframe or "1D",
            )
            return {"replay": st.model_dump()}
        if req.action == "start":
            st = await container.replay_engine.start(
                symbol=req.symbol,
                timeframe=req.timeframe,
                speed_multiplier=req.speed_multiplier,
            )
            return {"replay": st.model_dump()}
        if req.action == "pause":
            st = await container.replay_engine.pause()
            return {"replay": st.model_dump()}
        if req.action == "resume":
            st = await container.replay_engine.resume()
            return {"replay": st.model_dump()}
        if req.action == "stop":
            st = await container.replay_engine.stop()
            return {"replay": st.model_dump()}
        if req.action == "speed":
            st = container.replay_engine.set_speed(req.speed_multiplier or 2.0)
            return {"replay": st.model_dump()}
        step_res = await container.replay_engine.step_once()
        return {"step": step_res, "replay": container.replay_engine.status().model_dump()}
    @router.get("/api/replay/status")
    async def get_replay_status() -> dict[str, Any]:
        return {"replay": container.replay_engine.status().model_dump()}
    @router.post("/api/alerts/test")
    async def test_ntfy_alert(topic_url: str | None = Query(default=None)) -> dict[str, Any]:
        if topic_url is not None and topic_url.strip():
            container.alert_client.topic_url = topic_url.strip()
        res = await container.alert_client.send_raw(
            title="[THỬ NGHIỆM] Robot AI AlphaVN — Mẫu Báo Lệnh Mua & Bán",
            body=(
                "• [MẪU KHI ROBOT MUA]: Đã đặt MUA 15 cổ phiếu SHB tại giá 11.200 đ/cp\n"
                "• Tổng tiền bỏ ra: ~168.050 đ (Số dư còn: 31.950 đ | Gói Tiền Mặt 100%)\n"
                "• [GIÁ BÁN CHỐT LỜI MỤC TIÊU]: Bán tại 12.900 đ/cp (Thu về ~193.250 đ | Lãi +25.200 đ)\n"
                "• [GIÁ BÁN CẮT LỖ BẢO VỆ]: Bán ngay nếu thủng 10.600 đ/cp (Rủi ro tối đa -9.000 đ)\n"
                "• Đồng thuận: 18/24 Huyền thoại Thế giới + 3 AI Định lượng"
            ),
            priority="default",
            tags=["robot", "moneybag"],
            category="TEST_ALERT",
        )
        return {"result": res.model_dump()}
    @router.get("/api/audit-logs")
    async def get_audit_logs(limit: int = Query(default=60, ge=1, le=300)) -> dict[str, Any]:
        return {"logs": container.state_store.list_audit_logs(limit=limit)}
    @router.websocket("/ws/stream")
    async def websocket_stream(websocket: WebSocket) -> None:
        pwd = container.settings.app_access_password.strip()
        if pwd and not verify_session_token(extract_ws_token(websocket), pwd):
            await websocket.close(code=4401)
            return
        await container.ws_hub.connect(websocket)
        try:
            snap_port = await container.get_active_portfolio()
            await container.ws_hub.send_personal(
                websocket,
                "snapshot",
                {
                    "broker_mode": container.current_broker().mode_name,
                    "dnse": container.dnse_adapter.get_connection_status().model_dump(mode="json"),
                    "autobot": container.auto_bot.status().model_dump(mode="json"),
                    "portfolio": snap_port.model_dump(mode="json"),
                    "replay": container.replay_engine.status().model_dump(),
                    "proposals": [p.model_dump(mode="json") for p in container.state_store.list_proposals(limit=25)],
                },
            )
            while True:
                msg = await websocket.receive_text()
                if msg.strip().lower() == "ping":
                    await container.ws_hub.send_personal(websocket, "pong", {"alive": True})
        except WebSocketDisconnect:
            await container.ws_hub.disconnect(websocket)
        except Exception:
            await container.ws_hub.disconnect(websocket)
    return router
