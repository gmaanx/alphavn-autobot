from datetime import datetime
from pathlib import Path

import pytest

from backend.brokers.dnse.withdrawal_vault import (
    WithdrawalVaultState,
    auto_activate_prearmed_sprint_on_deposit,
    configure_withdrawal_vault,
    evaluate_withdrawal_vault_plan,
    handle_external_bank_withdrawal,
    load_withdrawal_vault,
    parse_vn_withdrawal_command_args,
)
from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.core.vn_rules import ICT_TZ
from backend.data.news_radar_v24 import GLOBAL_NEWS_RADAR_V24, _classify_headline
from backend.data.vnstock_service import generate_deterministic_test_ohlcv
from backend.quant.pillars.ms_reflex_engine import VectorizedSubMillisecondReflexEngine
from backend.quant.pillars.sprint_4d_simulator import run_1000_case_4day_sprint_simulation
from backend.quant.pillars.ten_thousand_case_learner import (
    load_ten_thousand_case_report,
    run_ten_thousand_case_postmortem,
)


def test_v24_withdrawal_vault_parse_lock_and_prearmed_sprint(tmp_path: Path) -> None:
    store = SQLiteStateStore(tmp_path / "v24_vault.sqlite3")
    now_wed = datetime(2026, 12, 2, 9, 20, 0, tzinfo=ICT_TZ)

    amt1, dl1, spr1 = parse_vn_withdrawal_command_args(["4tr", "07/12"], now_ict=now_wed)
    assert amt1 == 4_000_000.0
    assert dl1 == "2026-12-07"
    assert spr1 is True

    amt2, dl2, spr2 = parse_vn_withdrawal_command_args(["500k"], now_ict=now_wed)
    assert amt2 == 500_000.0
    assert dl2 == ""
    assert spr2 is False

    default_v = load_withdrawal_vault(store)
    assert default_v.pre_armed_auto_sprint_4m is True

    activated = auto_activate_prearmed_sprint_on_deposit(
        state_store=store,
        cash_delta_vnd=4_000_000.0,
        new_nav_vnd=4_700_000.0,
        now_ict=now_wed,
    )
    assert activated is not None
    assert activated.active is True
    assert activated.sprint_mode_enabled is True
    assert activated.target_withdraw_vnd == 4_000_000.0
    assert activated.deadline_date_iso == "2026-12-07"
    assert activated.buy_cutoff_date_iso == "2026-12-03"
    assert activated.max_campaign_loss_vnd == 200_000.0
    assert activated.pre_armed_auto_sprint_4m is False

    plan_wed = evaluate_withdrawal_vault_plan(
        vault=activated,
        available_cash_vnd=4_404_000.0,
        nav_vnd=4_700_000.0,
        holdings=[],
        now_ict=now_wed,
    )
    assert plan_wed.in_sprint_buy_window is True
    assert plan_wed.deployable_cash_after_vault_vnd == 4_404_000.0
    assert plan_wed.sprint_cw_cap_vnd == 600_000.0

    now_fri_after_cutoff = datetime(2026, 12, 4, 10, 0, 0, tzinfo=ICT_TZ)
    plan_fri = evaluate_withdrawal_vault_plan(
        vault=activated,
        available_cash_vnd=1_200_000.0,
        nav_vnd=4_850_000.0,
        holdings=[],
        now_ict=now_fri_after_cutoff,
    )
    assert plan_fri.in_sprint_buy_window is False
    assert plan_fri.locked_cash_now_vnd == 1_200_000.0
    assert plan_fri.deployable_cash_after_vault_vnd == 0.0
    assert plan_fri.should_liquidate_now is False

    holdings_mon = [
        TickerHoldingBreakdown(
            symbol="MSB",
            exchange=Exchange.HOSE,
            sellable_qty=100,
            total_qty=100,
            avg_cost_vnd=16_500.0,
            market_price_vnd=16_300.0,
            market_value_vnd=1_630_000.0,
            unrealized_pnl_vnd=-20_000.0,
            unrealized_pnl_pct=-0.012,
        ),
        TickerHoldingBreakdown(
            symbol="CTI",
            exchange=Exchange.HOSE,
            sellable_qty=200,
            total_qty=200,
            avg_cost_vnd=18_000.0,
            market_price_vnd=18_450.0,
            market_value_vnd=3_690_000.0,
            unrealized_pnl_vnd=90_000.0,
            unrealized_pnl_pct=0.025,
        ),
    ]
    now_mon_dl = datetime(2026, 12, 7, 13, 15, 0, tzinfo=ICT_TZ)
    plan_mon = evaluate_withdrawal_vault_plan(
        vault=activated,
        available_cash_vnd=1_200_000.0,
        nav_vnd=6_520_000.0,
        holdings=holdings_mon,
        now_ict=now_mon_dl,
    )
    assert plan_mon.should_liquidate_now is True
    assert len(plan_mon.liquidation_legs) >= 1
    assert plan_mon.liquidation_legs[0].symbol == "MSB"

    after_bank_wd = handle_external_bank_withdrawal(store, 4_000_000.0)
    assert after_bank_wd is not None
    assert after_bank_wd.active is False
    assert after_bank_wd.target_withdraw_vnd == 0.0


def test_v24_4day_1000case_sim_and_news_radar(tmp_path: Path) -> None:
    store = SQLiteStateStore(tmp_path / "v24_sim.sqlite3")
    syms = ["HPG", "SSI", "TCB", "MBB", "FPT", "ACB", "HDB", "MWG"]
    bars = {
        s: generate_deterministic_test_ohlcv(s, bars=180, start_price_vnd=20_000.0 + i * 1_500.0, seed=700 + i)
        for i, s in enumerate(syms)
    }
    ex_map = {s: Exchange.HOSE for s in syms}
    rep = run_1000_case_4day_sprint_simulation(bars, ex_map, state_store=store)
    assert len(rep.benchmarks) == 4
    dual = rep.benchmarks[0]
    assert dual.strategy_code == "DUAL_85_G1_15_CW_V24"
    assert dual.sample_count > 0

    matched, cat, score, urg = _classify_headline(
        "Cổ phiếu CTI báo lãi kỷ lục và trúng thầu dự án hạ tầng lớn",
        tracked_symbols={"CTI", "MSB", "HPG"},
        held_symbols={"CTI"},
    )
    assert matched == ["CTI"]
    assert cat == "TICKER_CATALYST_BULLISH"
    assert score > 0
    assert urg is True

    offline_snap = GLOBAL_NEWS_RADAR_V24.scan_market_and_portfolio_news_sync(
        held_symbols={"CTI"},
        state_store=store,
        force=True,
        allow_network=False,
    )
    assert offline_snap.refresh_ttl_seconds == 180


def test_v25_ten_thousand_postmortem_and_sub_ms_reflex(tmp_path: Path) -> None:
    store = SQLiteStateStore(tmp_path / "v25_10k.sqlite3")
    syms = ["HPG", "SSI", "TCB", "MBB", "FPT", "ACB", "HDB", "MWG"]
    bars = {
        s: generate_deterministic_test_ohlcv(s, bars=180, start_price_vnd=18_000.0 + i * 1_200.0, seed=900 + i)
        for i, s in enumerate(syms)
    }
    ex_map = {s: Exchange.HOSE for s in syms}
    rep10k = run_ten_thousand_case_postmortem(bars, ex_map, state_store=store, stress_case_count=10_000)
    assert rep10k.total_cases_evaluated >= 20_000
    assert len(rep10k.direction_lessons) == 15
    prof_lessons = [x for x in rep10k.direction_lessons if x.verdict_code == "PROFITABLE_EXECUTE"]
    assert all(x.cases_evaluated >= 5 and x.avg_net_return_pct > 0.0 and x.win_rate_pct >= 50.0 for x in prof_lessons)
    loaded = load_ten_thousand_case_report(store)
    assert loaded is not None
    assert loaded.total_cases_evaluated == rep10k.total_cases_evaluated

    eng = VectorizedSubMillisecondReflexEngine()
    compiled_n = eng.compile_universe(bars, ex_map)
    assert compiled_n == len(syms)

    cti_hold = [
        TickerHoldingBreakdown(
            symbol="HPG",
            exchange=Exchange.HOSE,
            sellable_qty=100,
            total_qty=100,
            avg_cost_vnd=18_000.0,
            market_price_vnd=18_400.0,
            market_value_vnd=1_840_000.0,
            unrealized_pnl_vnd=40_000.0,
            unrealized_pnl_pct=0.022,
        )
    ]
    snap_wick = {"HPG": {"price_vnd": 18_250.0, "open_vnd": 18_500.0, "high_vnd": 18_650.0, "low_vnd": 18_200.0}}
    dec = eng.evaluate_tick_batch_sub_ms(rt_snapshots=snap_wick, holdings=cti_hold, available_cash_vnd=4_000_000.0)
    assert len(dec.instant_exit_signals) == 1
    assert dec.instant_exit_signals[0].action_type == "T25_EXHAUSTION_WICK_SELL"
    assert dec.instant_exit_signals[0].pre_signed_hmac_b64 != ""

    bench = eng.benchmark_1000_cycles_ms(holdings=cti_hold, iterations=300)
    assert bench.p50_latency_ms < 5.0
    assert bench.scans_per_second > 200.0


def test_v26_omni_scenario_360_eight_contingencies() -> None:
    from backend.quant.pillars.omni_scenario_360 import OmniScenario360Engine
    import numpy as np
    import pandas as pd

    idx = pd.date_range("2026-06-01", periods=130, freq="B")
    base_px = np.linspace(22_000.0, 28_800.0, 130)
    fpt_df = pd.DataFrame(
        {
            "open": base_px * 0.997,
            "high": base_px * 1.006,
            "low": base_px * 0.994,
            "close": base_px,
            "volume": np.full(130, 3_500_000.0),
        },
        index=idx,
    )
    vni_px = np.linspace(1_600.0, 1_620.0, 130)
    vni_df = pd.DataFrame(
        {
            "open": vni_px,
            "high": vni_px * 1.004,
            "low": vni_px * 0.996,
            "close": vni_px,
            "volume": np.full(130, 500_000_000.0),
        },
        index=idx,
    )
    eng360 = OmniScenario360Engine()
    bars_map = {"FPT": fpt_df, "VNINDEX": vni_df}
    now_clean = datetime(2026, 12, 3, 9, 30, tzinfo=ICT_TZ)

    clean_rep = eng360.evaluate_symbol_360(
        symbol="FPT",
        bars_by_symbol=bars_map,
        vnindex_df=vni_df,
        admin_status_code="NRM",
        now_ict=now_clean,
    )
    assert len(clean_rep.scenarios) == 8
    assert clean_rep.entry_hard_veto is False
    assert clean_rep.held_emergency_exit is False
    assert clean_rep.recommended_sleeve == "MOONSHOT_50_PLUS"
    assert clean_rep.kelly_scenario_multiplier >= 1.05

    warn_rep = eng360.evaluate_symbol_360(
        symbol="FPT",
        bars_by_symbol=bars_map,
        vnindex_df=vni_df,
        admin_status_code="WARN",
        now_ict=now_clean,
    )
    assert warn_rep.entry_hard_veto is True
    assert warn_rep.held_emergency_exit is True
    assert warn_rep.kelly_scenario_multiplier == 0.0

    climax_snap = {
        "price_vnd": 33_800.0,
        "open_vnd": 34_600.0,
        "high_vnd": 36_400.0,
        "low_vnd": 33_700.0,
        "volume_today": 11_500_000.0,
    }
    climax_rep = eng360.evaluate_symbol_360(
        symbol="FPT",
        bars_by_symbol=bars_map,
        vnindex_df=vni_df,
        rt_snapshot=climax_snap,
        held_pnl_pct=6.5,
        now_ict=now_clean,
    )
    assert climax_rep.entry_hard_veto is True
    assert climax_rep.held_emergency_exit is True
    s3 = next(b for b in climax_rep.scenarios if b.scenario_code == "S3_WYCKOFF_CLIMAX_TOP")
    assert s3.risk_level == "CRITICAL_VETO_EXIT"


def test_v26_2_stage4_shield_anti_spoof_and_mistake_autopsy(tmp_path: Path) -> None:
    from backend.quant.pillars.omni_scenario_360 import OmniScenario360Engine
    from backend.quant.pillars.mistake_autopsy_learner import MistakeAutopsyLearner
    import numpy as np
    import pandas as pd

    idx = pd.date_range("2026-03-01", periods=160, freq="B")
    down_px = np.linspace(90_000.0, 45_000.0, 160)
    down_px[-1] = 45_500.0
    down_df = pd.DataFrame(
        {
            "open": down_px * 0.998,
            "high": down_px * 1.008,
            "low": down_px * 0.992,
            "close": down_px,
            "volume": np.full(160, 4_000_000.0),
        },
        index=idx,
    )
    eng360 = OmniScenario360Engine()
    now_t = datetime(2026, 12, 3, 10, 15, tzinfo=ICT_TZ)
    rep_s4 = eng360.evaluate_symbol_360("FPT", {"FPT": down_df}, now_ict=now_t)
    assert rep_s4.entry_hard_veto is True
    assert rep_s4.held_emergency_exit is False
    assert rep_s4.kelly_scenario_multiplier == 0.0

    up_px = np.linspace(30_000.0, 36_000.0, 160)
    up_df = pd.DataFrame(
        {
            "open": up_px * 0.998,
            "high": up_px * 1.006,
            "low": up_px * 0.994,
            "close": up_px,
            "volume": np.full(160, 4_000_000.0),
        },
        index=idx,
    )
    spoof_snap = {
        "price_vnd": 36_350.0,
        "ref_vnd": 36_000.0,
        "vwap_vnd": 36_850.0,
        "high_vnd": 37_200.0,
        "low_vnd": 36_200.0,
        "volume_today": 4_200_000.0,
    }
    rep_spoof = eng360.evaluate_symbol_360("HPG", {"HPG": up_df}, rt_snapshot=spoof_snap, now_ict=now_t)
    assert rep_spoof.entry_hard_veto is True
    assert rep_spoof.kelly_scenario_multiplier == 0.0

    store = SQLiteStateStore(tmp_path / "autopsy_v26_2.sqlite3")
    learner = MistakeAutopsyLearner()
    learner.record_manual_or_simulated_loss(store, "NVL", "V25_CONFLUENCE_5PB", -3.4, now_ict=now_t)
    cd_blocked, mult_bad, note = learner.evaluate_candidate_guard("NVL", "V25_CONFLUENCE_5PB", store, now_ict=now_t)
    assert cd_blocked is True
    assert mult_bad == 0.0
    assert "NVL" in note
    cd_other, mult_pen, _ = learner.evaluate_candidate_guard("HPG", "V25_CONFLUENCE_5PB", store, now_ict=now_t)
    assert cd_other is False
    assert mult_pen < 1.0
