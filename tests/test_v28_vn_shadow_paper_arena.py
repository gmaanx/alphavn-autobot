from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd

from backend.core.database import SQLiteStateStore
from backend.core.models import MarketSession
from backend.core.vn_rules import ICT_TZ
from backend.quant.vn_shadow_paper_arena import VNShadowPaperArena


def _make_vn_stock_df(n: int = 45, base_px: float = 30000.0, breakout: bool = True) -> pd.DataFrame:
    dates = pd.bdate_range("2026-10-05", periods=n)
    closes = np.linspace(base_px * 0.90, base_px, n) + np.sin(np.arange(n) * 1.1) * (base_px * 0.018)
    opens = closes * 0.992
    highs = closes * 1.008
    lows = opens * 0.994
    vols = np.full(n, 1_200_000.0)
    if breakout:
        closes[-1] = max(closes[-2], float(np.mean(closes[-5:]))) * 1.032
        opens[-1] = closes[-2] * 1.002
        highs[-1] = closes[-1] * 1.004
        lows[-1] = opens[-1] * 0.998
        vols[-1] = 2_400_000.0
    return pd.DataFrame(
        {
            "ts": [d.strftime("%Y-%m-%d") for d in dates],
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": vols,
        }
    )


def test_vn_shadow_paper_t25_lock_multicase_and_anti_bloat(tmp_path: Path) -> None:
    st = SQLiteStateStore(tmp_path / "vn_state.sqlite3")
    export_dir = tmp_path / "vn_shadow"
    arena = VNShadowPaperArena(state_store=st, export_dir=export_dir, max_workers=4)

    bars = {
        "FPT": _make_vn_stock_df(45, 47000.0, breakout=True),
        "SSI": _make_vn_stock_df(45, 28000.0, breakout=True),
        "HPG": _make_vn_stock_df(45, 27000.0, breakout=True),
        "CTCB2628": _make_vn_stock_df(45, 1500.0, breakout=True),
    }

    mon_morning = datetime(2026, 12, 7, 10, 15, tzinfo=ICT_TZ)
    res_open = arena.step_cycle_sync(
        now_ict=mon_morning,
        sess=MarketSession.MORNING_CONTINUOUS,
        bars_by_sym=bars,
        rt_snaps={
            "FPT": {"last_vnd": 47250.0, "bid_1_vnd": 47200.0, "ask_1_vnd": 47250.0},
            "SSI": {"last_vnd": 28500.0, "bid_1_vnd": 28450.0, "ask_1_vnd": 28500.0},
        },
        queue_items=[{"symbol": "SSI", "price_vnd": 28500.0, "source_engine": "V23_KELLY", "g_star_pct": 1.8}],
        alt_items=[],
        market_badge_vi="MÙA 3: PHÂN PHỐI PHÒNG THỦ",
        topup_bundle={"calibration_1000": {"holdout_gate_passed": False}},
        live_held_syms={"FPT"},
        live_exec_map={},
        trading_token_active=False,
        cash_vnd=537.0,
        force_full_scan=True,
    )
    assert res_open["opened_this_tick"] >= 3
    assert all(not k.startswith("CTCB2628::") for k in arena.open_positions)
    assert "SSI::CASE_A_V23_LIVE_TWIN" in arena.open_positions
    assert "SSI::CASE_E_FAST_T25_HARVEST" in arena.open_positions

    tue_crash = datetime(2026, 12, 8, 10, 30, tzinfo=ICT_TZ)
    res_t1 = arena.step_cycle_sync(
        now_ict=tue_crash,
        sess=MarketSession.MORNING_CONTINUOUS,
        bars_by_sym=bars,
        rt_snaps={"SSI": {"last_vnd": 26500.0, "bid_1_vnd": 26450.0, "ask_1_vnd": 26500.0, "low_vnd": 26400.0}},
        queue_items=[],
        alt_items=[],
        market_badge_vi="MÙA 3: PHÂN PHỐI PHÒNG THỦ",
        topup_bundle=None,
        live_held_syms={"FPT"},
        live_exec_map={},
        trading_token_active=True,
        cash_vnd=537.0,
        force_full_scan=False,
    )
    assert res_t1["closed_this_tick"] == 0
    assert arena.open_positions["SSI::CASE_A_V23_LIVE_TWIN"]["settlement_stage"] == "PENDING_T1"
    assert arena.open_positions["SSI::CASE_A_V23_LIVE_TWIN"]["locked_t_mae_pct"] < -0.05

    wed_morning_locked = datetime(2026, 12, 9, 10, 45, tzinfo=ICT_TZ)
    res_t2_am = arena.step_cycle_sync(
        now_ict=wed_morning_locked,
        sess=MarketSession.MORNING_CONTINUOUS,
        bars_by_sym=bars,
        rt_snaps={"SSI": {"last_vnd": 29500.0, "bid_1_vnd": 29450.0, "ask_1_vnd": 29500.0}},
        queue_items=[],
        alt_items=[],
        market_badge_vi="ACTIVE",
        topup_bundle=None,
        live_held_syms=set(),
        live_exec_map={},
        trading_token_active=True,
        cash_vnd=5000000.0,
        force_full_scan=False,
    )
    assert res_t2_am["closed_this_tick"] == 0
    assert arena.open_positions["SSI::CASE_E_FAST_T25_HARVEST"]["settlement_stage"] == "PENDING_T2"

    wed_afternoon_unlocked = datetime(2026, 12, 9, 13, 15, tzinfo=ICT_TZ)
    res_t2_pm = arena.step_cycle_sync(
        now_ict=wed_afternoon_unlocked,
        sess=MarketSession.AFTERNOON_CONTINUOUS,
        bars_by_sym=bars,
        rt_snaps={"SSI": {"last_vnd": 29500.0, "bid_1_vnd": 29450.0, "ask_1_vnd": 29500.0, "high_vnd": 29550.0}},
        queue_items=[],
        alt_items=[],
        market_badge_vi="ACTIVE",
        topup_bundle=None,
        live_held_syms=set(),
        live_exec_map={},
        trading_token_active=True,
        cash_vnd=5000000.0,
        force_full_scan=False,
    )
    assert res_t2_pm["closed_this_tick"] >= 1
    assert "SSI::CASE_E_FAST_T25_HARVEST" not in arena.open_positions
    assert "SSI::CASE_A_V23_LIVE_TWIN" in arena.open_positions

    fri_post = datetime(2026, 12, 11, 14, 0, tzinfo=ICT_TZ)
    arena.step_cycle_sync(
        now_ict=fri_post,
        sess=MarketSession.AFTERNOON_CONTINUOUS,
        bars_by_sym=bars,
        rt_snaps={"SSI": {"last_vnd": 31200.0, "bid_1_vnd": 31150.0, "ask_1_vnd": 31200.0, "high_vnd": 31300.0}},
        queue_items=[],
        alt_items=[],
        market_badge_vi="ACTIVE",
        topup_bundle=None,
        live_held_syms=set(),
        live_exec_map={},
        trading_token_active=True,
        cash_vnd=5000000.0,
        force_full_scan=False,
    )
    assert arena.exit_quality_counts.get("EARLY_EXIT_MISSED_BIG_WAVE", 0) >= 1

    base_days = pd.bdate_range("2026-12-14", periods=110)
    for idx, bd in enumerate(base_days):
        dt_open = datetime(bd.year, bd.month, bd.day, 10, 0, tzinfo=ICT_TZ)
        sym_k = f"VN{idx % 28:02d}"
        bars_k = {sym_k: _make_vn_stock_df(40, 25000.0, breakout=True)}
        arena.step_cycle_sync(
            now_ict=dt_open,
            sess=MarketSession.MORNING_CONTINUOUS,
            bars_by_sym=bars_k,
            rt_snaps={sym_k: {"last_vnd": 25000.0, "bid_1_vnd": 24950.0, "ask_1_vnd": 25000.0}},
            queue_items=[{"symbol": sym_k, "price_vnd": 25000.0, "source_engine": "V23", "g_star_pct": 1.5}],
            alt_items=[],
            market_badge_vi="ACTIVE",
            topup_bundle=None,
            live_held_syms=set(),
            live_exec_map={},
            trading_token_active=True,
            cash_vnd=5000000.0,
            force_full_scan=True,
        )
        dt_pm = datetime(bd.year, bd.month, bd.day, 13, 30, tzinfo=ICT_TZ)
        sell_snaps = {
            p["symbol"]: {"last_vnd": 26600.0 if idx % 2 == 0 else 23500.0, "bid_1_vnd": 26550.0 if idx % 2 == 0 else 23450.0, "ask_1_vnd": 26600.0}
            for p in arena.open_positions.values()
        }
        arena.step_cycle_sync(
            now_ict=dt_pm,
            sess=MarketSession.AFTERNOON_CONTINUOUS,
            bars_by_sym=bars_k,
            rt_snaps=sell_snaps,
            queue_items=[],
            alt_items=[],
            market_badge_vi="ACTIVE",
            topup_bundle=None,
            live_held_syms=set(),
            live_exec_map={},
            trading_token_active=True,
            cash_vnd=5000000.0,
            force_full_scan=False,
        )

    rep = arena.build_daily_report(days=45, recent_limit=80, save_file=True)
    assert len(arena.closed_ring) <= arena.max_closed_ring
    assert len(arena.daily_rollups) <= arena.max_daily_days
    assert rep["storage_health"]["state_size_kb"] < 120.0
    saved_f = Path(rep["saved_digest_file"])
    assert saved_f.exists()
    assert saved_f.stat().st_size < 135_000


def test_v281_pure_g1_no_cw_trailing_peak_harvest_and_compact_1p5m(tmp_path: Path) -> None:
    from collections import deque
    from types import SimpleNamespace
    from backend.brokers.dnse.live_holding_watcher import evaluate_holding_live_trajectory
    from backend.core.database import is_micro_capital_odd_lot_enabled, is_pure_g1_no_cw_enabled
    from backend.core.models import Exchange, TickerHoldingBreakdown
    from backend.quant.autonomous_wealth_maximizer import build_autonomous_execution_queue
    from backend.quant.pillars.fast_velocity_sniper import (
        evaluate_trailing_peak_surge_harvest,
        should_fast_recycle_stagnant_t3_holding,
    )

    st = SQLiteStateStore(tmp_path / "v281_state.sqlite3")
    assert is_pure_g1_no_cw_enabled(st) is True
    assert is_micro_capital_odd_lot_enabled(st, available_cash_vnd=775_957.0, nav_vnd=1_059_987.0) is False

    cw_pass = evaluate_trailing_peak_surge_harvest(
        symbol="CTCB2628",
        exchange=Exchange.HOSE,
        avg_cost_vnd=1_490.0,
        current_price_vnd=1_580.0,
        target_harvest_price_vnd=1_550.0,
    )
    assert cw_pass.harvest_armed is False

    step1 = evaluate_trailing_peak_surge_harvest(
        symbol="FPT",
        exchange=Exchange.HOSE,
        avg_cost_vnd=44_669.07,
        current_price_vnd=47_550.0,
        saved_peak_price_vnd=44_669.07,
        rt_snap={"high_vnd": 47_550.0, "vwap_vnd": 47_300.0, "best_bid_1_vol": 180_000.0, "best_ask_1_vol": 90_000.0},
        target_harvest_price_vnd=47_250.0,
    )
    assert step1.harvest_armed is True
    assert step1.should_hold_surge is True
    assert step1.should_sell_now is False

    step2 = evaluate_trailing_peak_surge_harvest(
        symbol="FPT",
        exchange=Exchange.HOSE,
        avg_cost_vnd=44_669.07,
        current_price_vnd=49_300.0,
        saved_peak_price_vnd=step1.updated_peak_price_vnd,
        rt_snap={"high_vnd": 49_300.0, "vwap_vnd": 48_400.0, "best_bid_1_vol": 250_000.0, "best_ask_1_vol": 80_000.0},
        target_harvest_price_vnd=47_250.0,
    )
    assert step2.harvest_armed is True
    assert step2.should_hold_surge is True
    assert step2.should_sell_now is False
    assert step2.trail_floor_price_vnd >= 48_750.0

    step3 = evaluate_trailing_peak_surge_harvest(
        symbol="FPT",
        exchange=Exchange.HOSE,
        avg_cost_vnd=44_669.07,
        current_price_vnd=48_750.0,
        saved_peak_price_vnd=step2.updated_peak_price_vnd,
        rt_snap={"high_vnd": 49_300.0, "vwap_vnd": 48_500.0, "best_bid_1_vol": 70_000.0, "best_ask_1_vol": 120_000.0},
        target_harvest_price_vnd=47_250.0,
    )
    assert step3.harvest_armed is True
    assert step3.should_sell_now is True

    fpt_hold = TickerHoldingBreakdown(
        symbol="FPT",
        exchange=Exchange.HOSE,
        sellable_qty=100,
        total_qty=100,
        avg_cost_vnd=44_669.07,
        market_price_vnd=48_750.0,
        market_value_vnd=4_875_000.0,
        unrealized_pnl_vnd=408_093.0,
        unrealized_pnl_pct=0.0913,
    )
    pulse = evaluate_holding_live_trajectory(
        holding=fpt_hold,
        snap={"price_vnd": 48_750.0, "high_vnd": 49_300.0, "vwap_vnd": 48_500.0, "best_bid_1_vol": 80_000.0, "best_ask_1_vol": 90_000.0},
        tick_history=deque([(100.0, 49_200.0), (165.0, 48_750.0)]),
        peak_price_seen=49_300.0,
    )
    assert pulse.action_recommendation == "PROTECT_PROFIT_SELL_NOW"

    rec_ok, _ = should_fast_recycle_stagnant_t3_holding(
        days_held=3,
        unrealized_pnl_pct_frac=0.015,
        df=None,
        top_candidate_g_star_pct=0.31,
        top_candidate_burst_active=True,
    )
    assert rec_ok is True

    steady_dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-09-15", periods=65)]
    wave = np.sin(np.arange(65) * 0.9) * 110.0
    vix_c = np.linspace(11_000.0, 12_500.0, 65) + wave
    shb_c = np.linspace(10_100.0, 11_300.0, 65) + wave * 0.8
    vni_c = np.linspace(1_250.0, 1_335.0, 65) + np.sin(np.arange(65) * 0.7) * 8.0
    bars_compact = {
        "FPT": _make_vn_stock_df(65, 48_000.0, breakout=True),
        "VIX": pd.DataFrame({"ts": steady_dates, "open": vix_c * 0.996, "high": vix_c * 1.012, "low": vix_c * 0.991, "close": vix_c, "volume": np.full(65, 6_000_000.0)}),
        "SHB": pd.DataFrame({"ts": steady_dates, "open": shb_c * 0.996, "high": shb_c * 1.012, "low": shb_c * 0.991, "close": shb_c, "volume": np.full(65, 8_000_000.0)}),
        "VNINDEX": pd.DataFrame({"ts": steady_dates, "open": vni_c * 0.998, "high": vni_c * 1.005, "low": vni_c * 0.995, "close": vni_c, "volume": np.full(65, 650_000_000.0)}),
    }
    bp = SimpleNamespace(
        should_place_order=True,
        symbol="FPT",
        exchange=Exchange.HOSE,
        master_score=78.0,
        recommended_entry_vnd=48_000.0,
        stop_loss_vnd=46_200.0,
        take_profit_vnd=53_000.0,
        big_wave_target_vnd=54_500.0,
        confluence_win_prob_pct=66.0,
        panel_ml=None,
        math_report=None,
        world_knowledge=None,
        alpha_500=None,
    )
    auto_rep = build_autonomous_execution_queue(
        goal_mode="AUTO_MAX_COMPOUND_NEXUS",
        deployable_cash_vnd=1_450_000.0,
        current_nav_vnd=1_450_000.0,
        campaign=None,
        barbell=None,
        best_pick=bp,
        bars_by_symbol=bars_compact,
        vnindex_df=bars_compact["VNINDEX"],
        state_store=st,
    )
    assert auto_rep.cw_allowed is False
    assert auto_rep.cw_cap_vnd == 0.0
    assert all(c.asset_kind != "COVERED_WARRANT" for c in auto_rep.execution_queue)
    afford_syms = [c.symbol for c in auto_rep.execution_queue if c.affordable_now and c.recommended_qty == 100]
    assert any(s in ("VIX", "SHB") for s in afford_syms)

    arena = VNShadowPaperArena(state_store=st, export_dir=tmp_path / "vn_shadow_281", max_workers=2)
    t0 = datetime(2026, 12, 7, 10, 0, tzinfo=ICT_TZ)
    arena.step_cycle_sync(
        now_ict=t0,
        sess=MarketSession.MORNING_CONTINUOUS,
        bars_by_sym=bars_compact,
        rt_snaps={"VIX": {"last_vnd": 12_500.0, "bid_1_vnd": 12_450.0, "ask_1_vnd": 12_500.0}},
        queue_items=[{"symbol": "VIX", "price_vnd": 12_500.0, "source_engine": "V281_COMPACT_G1_SNIPER", "g_star_pct": 1.2}],
        alt_items=[],
        market_badge_vi="BULL",
        topup_bundle=None,
        live_held_syms=set(),
        live_exec_map={},
        trading_token_active=True,
        cash_vnd=1_450_000.0,
        force_full_scan=True,
    )
    assert "VIX::CASE_F_COMPACT_1P5M_G1_TRAILING" in arena.open_positions
    t2_pm = datetime(2026, 12, 9, 13, 20, tzinfo=ICT_TZ)
    arena.step_cycle_sync(
        now_ict=t2_pm,
        sess=MarketSession.AFTERNOON_CONTINUOUS,
        bars_by_sym=bars_compact,
        rt_snaps={"VIX": {"last_vnd": 13_450.0, "bid_1_vnd": 13_400.0, "ask_1_vnd": 13_450.0, "high_vnd": 13_750.0}},
        queue_items=[],
        alt_items=[],
        market_badge_vi="BULL",
        topup_bundle=None,
        live_held_syms=set(),
        live_exec_map={},
        trading_token_active=True,
        cash_vnd=1_450_000.0,
        force_full_scan=False,
    )
    assert "VIX::CASE_F_COMPACT_1P5M_G1_TRAILING" not in arena.open_positions
    comp_closed = [r for r in arena.closed_ring if r["scenario"] == "CASE_F_COMPACT_1P5M_G1_TRAILING"]
    assert len(comp_closed) == 1
    assert comp_closed[0]["exit_code"] == "TRAILING_PEAK_SURGE_HARVEST_V281"
