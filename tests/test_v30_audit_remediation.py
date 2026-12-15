from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import numpy as np
import pandas as pd
import pytest

from backend.api.routers.container import TerminalContainer
from backend.config import Settings
from backend.core.database import SQLiteStateStore
from backend.core.models import (
    Exchange,
    ExecutionMode,
    OHLCVBar,
    OrderRecord,
    OrderSide,
    OrderStatus,
    OrderType,
    PortfolioSummary,
    TickerHoldingBreakdown,
)
from backend.core.vn_rules import ICT_TZ
from backend.data.news_radar_v24 import GLOBAL_NEWS_RADAR_V24, MarketNewsItemV24, NewsRadarSnapshotV24
from backend.data.vnstock_service import generate_deterministic_test_ohlcv
from backend.quant.autonomous_wealth_maximizer import (
    AutonomousExecutionCandidate,
    AutonomousWealthReport,
    build_autonomous_execution_queue,
)
from backend.quant.pillars.mistake_autopsy_learner import MistakeAutopsyLearner
from backend.quant.pillars.omni_scenario_360 import OmniScenario360Engine


@pytest.fixture
def clock() -> datetime:
    return datetime(2026, 12, 15, 10, 15, 0, tzinfo=ICT_TZ)


@pytest.fixture
def terminal(tmp_path, monkeypatch, clock):
    monkeypatch.setenv("ALPHAVN_LOW_RAM", "1")
    settings = Settings(
        duckdb_path=str(tmp_path / "market.duckdb"),
        sqlite_path=str(tmp_path / "state.sqlite3"),
        live_trading_enabled=True,
        dnse_api_key="test-key",
        dnse_api_secret="test-secret",
        dnse_account_no="0001234567",
        execution_mode="FULL_AUTO",
        daily_drawdown_kill_pct=0.05,
        max_single_position_weight_pct=0.20,
        max_total_exposure_pct=0.80,
        auto_scale_risk_by_tier=False,
        default_universe=["FPT"],
        allow_odd_lot_new_buy=False,
    )
    monkeypatch.setattr("backend.api.routers.container.hydrate_settings_from_vault", lambda s, st: SimpleNamespace())
    c = TerminalContainer(settings)
    c.dnse_adapter.set_trading_token("test-trading-token", ttl_hours=8.0)

    fpt_df = generate_deterministic_test_ohlcv("FPT", 120, 20_000.0, 7)
    vni_df = generate_deterministic_test_ohlcv("VNINDEX", 120, 1_250.0, 11)
    for sym, exch, df_s in (("FPT", Exchange.HOSE, fpt_df), ("VNINDEX", Exchange.HOSE, vni_df)):
        bars = [
            OHLCVBar(
                symbol=sym,
                exchange=exch,
                timeframe="1D",
                ts=pd.Timestamp(r["ts"]).to_pydatetime().replace(tzinfo=ICT_TZ),
                open=float(r["open"]),
                high=float(r["high"]),
                low=float(r["low"]),
                close=float(r["close"]),
                volume=float(r["volume"]),
                value=float(r["close"]) * float(r["volume"]),
            )
            for _, r in df_s.iterrows()
        ]
        c.duckdb_store.upsert_bars(bars)

    last_px = round(float(fpt_df["close"].iloc[-1]) / 100.0) * 100.0
    port = PortfolioSummary(
        as_of=clock,
        mode="DNSE_LIGHTSPEED_V2",
        execution_mode=ExecutionMode.FULL_AUTO,
        cash_vnd=20_000_000.0,
        market_value_vnd=0.0,
        nav_vnd=20_000_000.0,
        realized_pnl_vnd=0.0,
        unrealized_pnl_vnd=0.0,
        unrealized_pnl_pct=0.0,
        daily_pnl_vnd=0.0,
        daily_drawdown_pct=0.0,
        high_water_nav_vnd=20_000_000.0,
        total_exposure_pct=0.0,
        kill_switch_active=False,
        holdings=[],
    )
    c.dnse_adapter._last_portfolio = port
    c.dnse_adapter._request_dnse = AsyncMock(return_value={"id": "ORD-LIVE-1", "orderStatus": "Pending"})
    c.dnse_adapter.ensure_account_discovered = AsyncMock(return_value="0001234567")
    c.dnse_adapter.resolve_cash_loan_package_id = AsyncMock(return_value=1001)
    c.dnse_adapter.sync_live_state = AsyncMock(return_value=port)
    c.dnse_adapter.fetch_realtime_board_snapshots = AsyncMock(
        return_value={
            "FPT": {
                "price_vnd": last_px,
                "best_bid_1_vnd": last_px - 50.0,
                "best_ask_1_vnd": last_px,
                "ref_vnd": last_px,
                "vwap_vnd": last_px,
                "high_vnd": last_px * 1.01,
                "low_vnd": last_px * 0.99,
                "best_bid_1_vol": 60_000.0,
                "best_ask_1_vol": 20_000.0,
            }
        }
    )
    c.dnse_adapter.fetch_symbol_secdef_info = AsyncMock(
        return_value={"symbolAdminStatusCode": "NRM", "securityStatus": "NO_HALT", "symbolTradingMethodStatusCode": "NRM"}
    )
    c.dnse_adapter.fetch_symbol_price_limits_vnd = AsyncMock(
        return_value=(last_px, round(last_px * 0.93, -1), round(last_px * 1.07, -1))
    )
    c.dnse_adapter.fetch_stop_orders = AsyncMock(return_value=[])
    c.auto_bot.refresh_live_dnse_bars = AsyncMock(return_value=1)
    c.auto_bot.ai_analyst.evaluate_signal = AsyncMock(
        return_value=SimpleNamespace(verdict=SimpleNamespace(decision="APPROVE"))
    )
    c.auto_bot.shadow_paper.submit_cycle_nonblocking = Mock()
    c.auto_bot.ws_hub.broadcast = AsyncMock()
    c.auto_bot.alert_client.send_raw = AsyncMock()
    c.auto_bot.alert_client.notify_order_fill = AsyncMock()
    c.auto_bot.alert_client.notify_otp_unlock_needed = AsyncMock()
    c.auto_bot.deep_brain.build_beginner_autopilot_plan = Mock(
        return_value=SimpleNamespace(
            best_pick=SimpleNamespace(symbol="FPT", master_score=86.0),
            market_status_badge_vi="BULL",
            campaign_1m=None,
            barbell_plan=None,
            holding_sell_advices=[],
            model_dump=lambda mode="json": {},
        )
    )

    candidate = AutonomousExecutionCandidate(
        rank=1,
        symbol="FPT",
        underlying_symbol="FPT",
        asset_kind="EQUITY",
        exchange=Exchange.HOSE,
        source_engine="V23_SNIPER",
        sleeve_tag="ROCKET_10_25",
        affordable_now=True,
        recommended_qty=100,
        preview_qty=100,
        entry_price_vnd=last_px,
        stop_loss_vnd=round(last_px * 0.94, -1),
        take_profit_vnd=round(last_px * 1.12, -1),
        estimated_cost_vnd=round(last_px * 100.0 * 1.002, 0),
        win_prob_pct=74.0,
        conformal_p_low_pct=62.0,
        net_upside_pct=11.0,
        net_downside_pct=5.5,
        payoff_b_ratio=2.0,
        kelly_fraction_pct=15.0,
        kelly_log_growth_g_star_pct=1.9,
        t25_certainty_tier="DIAMOND_S_PLUS",
        rationale_vi="Audit test candidate",
    )
    wealth_rep = AutonomousWealthReport(
        goal_mode="AUTO_MAX_COMPOUND_NEXUS",
        goal_title_vi="TEST",
        scan_interval_seconds=15,
        house_gear_code="STANDARD",
        cw_allowed=False,
        cw_cap_vnd=0.0,
        execution_queue=[candidate],
        status_headline_vi="READY",
    )
    monkeypatch.setattr("backend.brokers.live_auto_bot.build_autonomous_execution_queue", Mock(return_value=wealth_rep))
    monkeypatch.setattr(
        "backend.brokers.dnse.bot_buy_mixin.load_user_profile",
        lambda st, settings=None: SimpleNamespace(anti_micro_profit_enabled=False, min_net_upside_pct=0.0),
    )
    return c, candidate


@pytest.mark.asyncio
async def test_full_auto_with_approve_and_quote_submits_buy(terminal, clock):
    c, _ = terminal
    await c.auto_bot.run_cycle(now_override=clock)
    buys = [
        call.kwargs["body_payload"]
        for call in c.dnse_adapter._request_dnse.await_args_list
        if (call.kwargs.get("body_payload") or {}).get("side") == "NB"
    ]
    assert len(buys) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "condition",
    ["PAPER", "SEMI_AUTO", "WAIT", "TIMEOUT", "VETO", "NO_QUOTE", "KILL_SWITCH", "WATCH_ONLY"],
)
async def test_no_automatic_buy(terminal, clock, condition):
    from fastapi import APIRouter
    from backend.api.routers.routes_auth_dnse import register_auth_and_dnse_routes
    from backend.api.routers.schemas import BrokerModeSwitchRequest

    c, candidate = terminal
    bot, adapter = c.auto_bot, c.dnse_adapter
    if condition == "PAPER":
        router = APIRouter()
        register_auth_and_dnse_routes(router, c)
        switch = next(r.endpoint for r in router.routes if r.path == "/api/broker/mode")
        await switch(BrokerModeSwitchRequest(mode="PAPER"))
        assert c.active_broker_mode == "PAPER"
    elif condition == "SEMI_AUTO":
        c.settings.execution_mode = "SEMI_AUTO"
        c.risk_manager.set_execution_mode(ExecutionMode.SEMI_AUTO)
        adapter.sync_live_state.return_value.execution_mode = ExecutionMode.SEMI_AUTO
    elif condition in ("WAIT", "VETO"):
        bot.ai_analyst.evaluate_signal.return_value.verdict.decision = condition
    elif condition == "TIMEOUT":
        bot.ai_analyst.evaluate_signal.side_effect = TimeoutError("simulated")
    elif condition == "NO_QUOTE":
        adapter.fetch_realtime_board_snapshots.return_value = {}
    elif condition == "KILL_SWITCH":
        c.risk_manager.trigger_kill_switch()
    elif condition == "WATCH_ONLY":
        candidate.t25_certainty_tier = "WATCH_ONLY"
    await bot.run_cycle(now_override=clock)
    buys = [
        call.kwargs["body_payload"]
        for call in adapter._request_dnse.await_args_list
        if (call.kwargs.get("body_payload") or {}).get("side") == "NB"
    ]
    assert not buys, (condition, buys)


def test_live_drawdown_limit_respects_settings(terminal):
    c, _ = terminal
    assert c.risk_manager.config.daily_drawdown_kill_pct <= c.settings.daily_drawdown_kill_pct


def test_direct_order_respects_position_cap(terminal, clock):
    from backend.core.models import OrderRequest

    c, _ = terminal
    order = OrderRequest(
        symbol="FPT",
        side=OrderSide.BUY,
        quantity=400,
        price_vnd=20_000,
        reference_price_vnd=20_000,
        stop_loss_vnd=19_000,
        timestamp=clock,
    )
    gate = c.risk_manager.validate_direct_order(
        order, 10_000_000, 10_000_000, 0, 0, c.dnse_adapter.settlement_book, clock
    )
    assert not gate.allowed


@pytest.mark.asyncio
async def test_order_timeout_is_not_confirmed_rejection(terminal, clock):
    from backend.core.models import OrderRequest

    c, _ = terminal
    adapter = c.dnse_adapter
    adapter._request_dnse.side_effect = TimeoutError("simulated loss of acknowledgement")
    order = OrderRequest(
        symbol="FPT",
        side=OrderSide.BUY,
        quantity=100,
        price_vnd=20_000,
        reference_price_vnd=20_000,
        stop_loss_vnd=19_000,
        timestamp=clock,
    )
    record = await adapter.submit_order(order)
    adapter._request_dnse.assert_awaited_once()
    assert record.status not in (OrderStatus.REJECTED, OrderStatus.FILLED, OrderStatus.CANCELLED)
    assert record.status == OrderStatus.UNKNOWN


@pytest.mark.asyncio
async def test_two_ticks_do_not_resubmit_pending_sell(terminal, clock):
    from backend.brokers.dnse.live_holding_watcher import LiveHoldingPulseWatcher

    c, _ = terminal
    adapter = c.dnse_adapter
    holding = TickerHoldingBreakdown(
        symbol="FPT", total_qty=100, sellable_qty=100, avg_cost_vnd=20_000, market_price_vnd=20_800
    )
    adapter.sync_live_state.return_value.holdings = [holding]
    adapter.fetch_realtime_board_snapshots.return_value = {"FPT": dict(price_vnd=20_800, high_vnd=21_200)}
    adapter.submit_order = AsyncMock(return_value=SimpleNamespace(status=OrderStatus.PENDING))
    watcher = LiveHoldingPulseWatcher()
    for second in (0, 2):
        await watcher.run_pulse_tick(adapter, None, True, clock.replace(second=second))
    assert adapter.submit_order.await_count == 1


@pytest.mark.asyncio
async def test_primary_heartbeat_with_active_token(terminal, clock):
    c, _ = terminal
    heartbeat = AsyncMock(return_value=True)
    c.auto_bot.distributed_lock = SimpleNamespace(
        is_configured=True, acquire_or_refresh_primary_lock=heartbeat
    )
    c.risk_manager.trigger_kill_switch()
    await c.auto_bot.run_cycle(now_override=clock)
    heartbeat.assert_awaited_once()
    c.dnse_adapter._request_dnse.assert_not_awaited()


@pytest.mark.asyncio
async def test_guardian_reads_fresh_portfolio(terminal, monkeypatch):
    from backend.cloud_runner import run_serverless_cycle

    c, _ = terminal
    c.alert_client = AsyncMock()
    lock = SimpleNamespace(
        is_configured=True,
        inspect_primary_heartbeat_age=AsyncMock(return_value=(False, 240, {})),
        fetch_synced_trading_token=AsyncMock(return_value=None),
    )
    monkeypatch.setattr("backend.cloud_runner.TerminalContainer", Mock(return_value=c))
    result = await run_serverless_cycle(settings_override=c.settings, lock_override=lock)
    assert not result["new_buy_allowed"]
    assert c.dnse_adapter.sync_live_state.await_count >= 1


@pytest.mark.parametrize("seed", [7, 31, 44])
def test_future_volume_does_not_rewrite_past(seed):
    from backend.quant.backtester import BacktestConfig, WalkForwardBacktester

    base = generate_deterministic_test_ohlcv("FPT", 260, 85_000, seed)
    shock = base.copy()
    shock.loc[240:, "volume"] = shock.loc[240:, "volume"] / 100
    config = BacktestConfig(
        symbols=["FPT"],
        train_window_bars=120,
        test_window_bars=40,
        horizon_bars=7,
        conviction_threshold=55,
    )
    a, b = [WalkForwardBacktester().run({"FPT": df}, config=config) for df in (base, shock)]
    cutoff = str(base.ts[240].date())
    left = [(p.date, p.strategy_nav, p.cash_vnd) for p in a.equity_curve if p.date < cutoff]
    right = [(p.date, p.strategy_nav, p.cash_vnd) for p in b.equity_curve if p.date < cutoff]
    assert left and left == right
    assert a.folds[0].positive_rate == b.folds[0].positive_rate


def test_cold_start_does_not_certify_validation(tmp_path):
    from backend.quant.t25_thousand_case_advisor import ThousandCaseAutoTuneAndTopUpEngine

    engine = ThousandCaseAutoTuneAndTopUpEngine(tmp_path / "missing.joblib")
    report = engine.get_report()
    assert report.holdout_rows == 0
    assert not report.holdout_gate_passed and report.cases_scanned == 0


def test_no_training_does_not_create_model_consensus():
    from backend.quant.pillars.brain_symbol_eval import evaluate_single_symbol_multi_ai

    bars = generate_deterministic_test_ohlcv("FPT", 45, 20_000, 7)
    result = evaluate_single_symbol_multi_ai("FPT", Exchange.HOSE, bars)
    if result is not None:
        assert result["ai_votes"].consensus_score_pct in (None, 0)


def test_panel_handles_single_class_rare_target(tmp_path):
    from backend.quant.pillars.panel_stacker import CrossSectionalPanelStacker

    model = CrossSectionalPanelStacker(tmp_path / "panel.joblib")
    symbols = ["FPT", "SSI", "MBB", "VPB", "VCB", "VIC", "VND", "VNM"]
    bars = {s: generate_deterministic_test_ohlcv(s, 200, 20_000, 21 + i) for i, s in enumerate(symbols)}
    result = model.train_on_panel(bars, {s: Exchange.HOSE for s in symbols})
    assert result is not None


def test_same_size_batches_do_not_share_symbols(tmp_path):
    from backend.quant.pillars.panel_stacker import CrossSectionalPanelStacker

    model = CrossSectionalPanelStacker(tmp_path / "panel.joblib")
    transform = SimpleNamespace(transform=lambda x: x)
    classifier = SimpleNamespace(predict_proba=lambda x: np.tile([[0.5, 0.5]], (len(x), 1)))
    keys = ["log_clf", "lgbm_clf", "hgb_clf", "et_clf", "exp_lgbm", "spr_lgbm"]
    model._bundle = dict.fromkeys(keys, classifier)
    model._bundle.update({"scaler": transform, "imputer": transform})
    for sym in ("FPT", "SSI"):
        hist = generate_deterministic_test_ohlcv(sym, 80, 20_000, 7)
        scores = model.predict_universe_batch({sym: hist}, {sym: Exchange.HOSE})
        assert set(scores) == {sym}


def test_paper_reads_the_live_quote_contract():
    from backend.quant.vn_shadow_paper_arena import VNShadowPaperArena

    hist = pd.DataFrame([dict(ts="2026-12-14", close=20_000, high=20_200, low=19_800)])
    snap = {"FPT": dict(price_vnd=20_000, best_bid_1_vnd=19_800, best_ask_1_vnd=20_200)}
    prices = VNShadowPaperArena(None)._resolve_quote_vnd("FPT", Exchange.HOSE, {"FPT": hist}, snap)
    assert prices[:3] == (19_800, 20_200, 20_000)


@pytest.mark.parametrize(
    "title",
    [
        "ABC hủy kế hoạch phát hành thêm cổ phiếu",
        "ABC bác bỏ tin đồn bị hủy niêm yết",
    ],
)
def test_negated_news_titles_do_not_trigger_emergency_exit(monkeypatch, title):
    snap = NewsRadarSnapshotV24(
        held_ticker_news=[
            MarketNewsItemV24(
                news_id="n1",
                source="CafeF",
                title=title,
                matched_symbols=["ABC"],
            )
        ]
    )
    monkeypatch.setattr(GLOBAL_NEWS_RADAR_V24, "latest_snapshot", lambda: snap)
    bars = generate_deterministic_test_ohlcv("ABC", 130, 25_000, 7)
    rep = OmniScenario360Engine().evaluate_symbol_360("ABC", {"ABC": bars})
    assert not rep.held_emergency_exit
    s1 = next(b for b in rep.scenarios if b.scenario_code == "S1_EX_RIGHTS_DILUTION")
    s2 = next(b for b in rep.scenarios if b.scenario_code == "S2_FUNDAMENTAL_AUDIT_HEALTH")
    assert s1.risk_level != "CRITICAL_VETO_EXIT"
    assert s2.risk_level != "CRITICAL_VETO_EXIT"


def test_missing_bars_and_quote_reports_insufficient_data(monkeypatch):
    monkeypatch.setattr(GLOBAL_NEWS_RADAR_V24, "latest_snapshot", lambda: None)
    rep = OmniScenario360Engine().evaluate_symbol_360("ABC", {})
    assert rep.composite_360_score == 0.0
    assert rep.kelly_scenario_multiplier == 0.0
    assert "THIẾU DỮ LIỆU" in rep.primary_verdict_vi
    assert "AN TOÀN TOÀN DIỆN" not in rep.primary_verdict_vi


def test_autopsy_learner_fifo_and_small_loss_not_win(tmp_path, clock):
    store_a = SQLiteStateStore(tmp_path / "autopsy_a.sqlite3")
    store_a.save_order(
        OrderRecord(
            order_id="B1",
            client_order_id="CB1",
            symbol="FPT",
            exchange=Exchange.HOSE,
            side=OrderSide.BUY,
            order_type=OrderType.LO,
            quantity=100,
            requested_price_vnd=10_000.0,
            fill_price_vnd=10_000.0,
            status=OrderStatus.FILLED,
            mode="PAPER",
            reason="V23_SNIPER",
            created_at=clock,
            updated_at=clock,
        )
    )
    store_a.save_order(
        OrderRecord(
            order_id="S1",
            client_order_id="CS1",
            symbol="FPT",
            exchange=Exchange.HOSE,
            side=OrderSide.SELL,
            order_type=OrderType.LO,
            quantity=100,
            requested_price_vnd=10_000.0,
            fill_price_vnd=10_000.0,
            status=OrderStatus.FILLED,
            mode="PAPER",
            reason="EXIT",
            created_at=clock.replace(minute=20),
            updated_at=clock.replace(minute=20),
        )
    )
    learner_a = MistakeAutopsyLearner()
    rep_a = learner_a.sync_from_order_history(store_a, now_ict=clock.replace(minute=25), force=True)
    assert rep_a.total_closed_deals == 1
    assert rep_a.win_deals == 0
    assert rep_a.loss_deals == 1
    assert rep_a.engine_bayesian_multipliers.get("CORE_SNIPER", 1.0) <= 1.0

    store_b = SQLiteStateStore(tmp_path / "autopsy_b.sqlite3")
    for oid, side, qty, px, minute in (
        ("B1", OrderSide.BUY, 100, 10_000.0, 10),
        ("B2", OrderSide.BUY, 100, 20_000.0, 12),
        ("S1", OrderSide.SELL, 200, 16_000.0, 20),
    ):
        ts = clock.replace(minute=minute)
        store_b.save_order(
            OrderRecord(
                order_id=oid,
                client_order_id=f"C-{oid}",
                symbol="SSI",
                exchange=Exchange.HOSE,
                side=side,
                order_type=OrderType.LO,
                quantity=qty,
                requested_price_vnd=px,
                fill_price_vnd=px,
                status=OrderStatus.FILLED,
                mode="PAPER",
                reason="V23_SNIPER",
                created_at=ts,
                updated_at=ts,
            )
        )
    learner_b = MistakeAutopsyLearner()
    rep_b = learner_b.sync_from_order_history(store_b, now_ict=clock.replace(minute=25), force=True)
    assert rep_b.total_closed_deals == 1
    assert rep_b.win_deals == 1
    assert rep_b.loss_deals == 0
    assert "SSI" not in rep_b.active_cooldown_symbols
    assert rep_b.engine_bayesian_multipliers.get("CORE_SNIPER", 1.0) > 1.0

    rep_b_again = learner_b.sync_from_order_history(store_b, now_ict=clock.replace(minute=30), force=True)
    assert rep_b_again.total_closed_deals == 1
    assert rep_b_again.win_deals == 1


def test_t0_cushion_branch_uses_adtv20_vnd(monkeypatch, tmp_path):
    bars = {"FPT": generate_deterministic_test_ohlcv("FPT", 80, 50_000.0, 7)}
    vni = generate_deterministic_test_ohlcv("VNINDEX", 80, 1_250.0, 11)
    holding = TickerHoldingBreakdown(
        symbol="FPT", total_qty=100, sellable_qty=100, avg_cost_vnd=50_000.0, market_price_vnd=49_000.0
    )
    fake_t0 = SimpleNamespace(
        should_buy_dip_t0=True,
        cushion_qty=100,
        exchange=Exchange.HOSE,
        dip_entry_price_vnd=48_500.0,
        intraday_harvest_price_vnd=50_000.0,
        reason_vi="T0 test dip",
    )
    monkeypatch.setattr(
        "backend.quant.autonomous_wealth_maximizer.evaluate_intraday_t0_cushion_opportunity",
        lambda **kwargs: fake_t0,
    )
    store = SQLiteStateStore(tmp_path / "t0_test.sqlite3")
    fake_pick = SimpleNamespace(
        symbol="FPT",
        exchange=Exchange.HOSE,
        entry_price_vnd=48_500.0,
        stop_loss_vnd=46_000.0,
        take_profit_vnd=53_000.0,
        master_score=70.0,
        recommended_qty=100,
        action="BUY",
        should_place_order=False,
        ai_votes=None,
        math_report=None,
        world_knowledge=None,
        alpha_500=None,
        panel_ml=None,
        orthogonal_pillars=None,
        winrate_calibration=None,
        regime_gate=None,
    )
    rep = build_autonomous_execution_queue(
        deployable_cash_vnd=6_000_000.0,
        current_nav_vnd=11_000_000.0,
        goal_mode="AUTO_MAX_COMPOUND_NEXUS",
        campaign=None,
        barbell=None,
        best_pick=fake_pick,
        held_symbols={"FPT"},
        bars_by_symbol=bars,
        vnindex_df=vni,
        board_snapshots={"FPT": {"price_vnd": 48_500.0}},
        state_store=store,
        current_holdings=[holding],
    )
    t0_cands = [c for c in rep.execution_queue if c.source_engine == "V27_T0_INTRADAY_CUSHION"]
    assert len(t0_cands) == 1


def test_auto_scale_risk_by_tier_explicit_opt_in(clock):
    from backend.core.models import OrderRequest
    from backend.core.vn_rules import SettlementBook
    from backend.risk.manager import HardRiskManager, RiskConfig

    rm_strict = HardRiskManager(config=RiskConfig(auto_scale_risk_by_tier=False))
    order_micro = OrderRequest(
        symbol="MSB",
        side=OrderSide.BUY,
        quantity=100,
        price_vnd=15_500.0,
        reference_price_vnd=15_500.0,
        stop_loss_vnd=14_500.0,
        timestamp=clock,
    )
    strict_gate = rm_strict.validate_direct_order(order_micro, 1_570_000.0, 1_570_000.0, 0.0, 0.0, SettlementBook(), clock)
    assert not strict_gate.allowed

    rm_auto = HardRiskManager(config=RiskConfig(auto_scale_risk_by_tier=True))
    auto_micro = rm_auto.validate_direct_order(order_micro, 1_570_000.0, 1_570_000.0, 0.0, 0.0, SettlementBook(), clock)
    assert auto_micro.allowed

    order_retail_ok = OrderRequest(
        symbol="FPT",
        side=OrderSide.BUY,
        quantity=500,
        price_vnd=20_000.0,
        reference_price_vnd=20_000.0,
        stop_loss_vnd=19_000.0,
        timestamp=clock,
    )
    assert rm_auto.validate_direct_order(order_retail_ok, 20_000_000.0, 20_000_000.0, 0.0, 0.0, SettlementBook(), clock).allowed

    order_retail_over = OrderRequest(
        symbol="FPT",
        side=OrderSide.BUY,
        quantity=700,
        price_vnd=20_000.0,
        reference_price_vnd=20_000.0,
        stop_loss_vnd=19_000.0,
        timestamp=clock,
    )
    assert not rm_auto.validate_direct_order(order_retail_over, 20_000_000.0, 20_000_000.0, 0.0, 0.0, SettlementBook(), clock).allowed

