from datetime import datetime
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pandas as pd
import pytest

from backend.ai.analyst import audit_binary_structural_veto
from backend.ai.schemas import AIDecisionVerdict, StructuralRiskAudit
from backend.brokers.dnse.odd_lot_exit import (
    ClientOddLotExitEngine,
    enforce_g1_new_buy_quantity,
    split_sellable_quantities,
)
from backend.brokers.dnse_adapter import DNSELightSpeedAdapter
from backend.cloud_runner import run_serverless_cycle
from backend.config import Settings
from backend.core.models import Exchange, OrderRequest, OrderSide, OrderStatus, OrderType
from backend.core.vn_rules import (
    ICT_TZ,
    calculate_cw_price_limits,
    calculate_upcom_reference_price,
    compute_dynamic_roundtrip_friction,
)
from backend.data.vnstock_service import generate_deterministic_test_ohlcv
from backend.quant.all_weather_4season_engine import evaluate_all_weather_4season_engine
from backend.quant.autonomous_wealth_maximizer import compute_conformal_quarter_kelly_g_low
from backend.quant.cw_black_scholes_sniper import (
    BlackScholesCWSniperEngine,
    _bs_call_warrant_fair,
    _solve_cw_implied_vol,
    discount_cash_dividends_from_spot,
    passes_cw_v23_microstructure_gate,
)
from backend.quant.pillars.intraday_t25_labeler import (
    compute_deflated_sharpe_ratio,
    compute_intraday_t25_13h00_single_trade,
    three_way_purged_embargo_split,
)
from backend.quant.pillars.orthogonal_pillars import (
    MAX_PILLAR_VOTING_WEIGHT,
    orthogonalize_five_pillars_matrix,
)
from backend.quant.pillars.regime_gate import GLOBAL_MARKET_REGIME_GATE
from backend.quant.t25_thousand_case_advisor import (
    T25HighConvictionPick,
    ThousandCaseAutoTuneAndTopUpEngine,
    validate_calibration_slice_min_samples,
)
from backend.quant.world_knowledge import evaluate_when_to_sell_position


@pytest.mark.asyncio
async def test_odd_lot_buy_blocked_and_stop_split(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    default_cfg = Settings(
        duckdb_path=str(tmp_path / "v23_odd.duckdb"),
        sqlite_path=str(tmp_path / "v23_odd.sqlite3"),
        live_trading_enabled=True,
        dnse_api_key="pub_v23",
        dnse_api_secret="sec_v23",
        dnse_account_no="0004103720",
    )
    assert default_cfg.allow_odd_lot_new_buy is False
    assert enforce_g1_new_buy_quantity(45, allow_odd_lot_new_buy=False) == 0
    assert enforce_g1_new_buy_quantity(150, allow_odd_lot_new_buy=False) == 100

    adapter = DNSELightSpeedAdapter(default_cfg)
    adapter.set_trading_token("tok_v23_8h", ttl_hours=8.0)

    stop_calls: list[dict[str, object]] = []

    async def fake_req(
        method: str,
        path_with_query: str,
        body_payload: dict[str, object] | None = None,
        include_trading_token: bool = False,
    ) -> object:
        if method == "GET" and "/loan-packages" in path_with_query:
            return {"loanPackages": [{"id": 1775, "initialRate": 1.0, "loanRate": 0.0}]}
        if method == "POST" and "orderCategory=STOP" in path_with_query:
            assert body_payload is not None
            stop_calls.append(body_payload)
            return {"id": "STOP-G1-100", "orderStatus": "new", "symbol": body_payload.get("symbol")}
        return {"id": "ORD-1", "orderStatus": "New"}

    monkeypatch.setattr(adapter, "_request_dnse", fake_req)

    blocked_45 = await adapter.submit_order(
        OrderRequest(
            symbol="HPG",
            exchange=Exchange.HOSE,
            side=OrderSide.BUY,
            order_type=OrderType.LO,
            quantity=45,
            price_vnd=26_000.0,
            allow_odd_lot=True,
            bypass_session_filter=True,
            reason="V23_AUTOBOT_BUY",
        )
    )
    assert blocked_45.status == OrderStatus.REJECTED

    g1_qty, g4_qty = split_sellable_quantities(135)
    assert g1_qty == 100
    assert g4_qty == 35

    split_res = await adapter.arm_protective_stop_with_g1_g4_split(
        symbol="HPG",
        sellable_qty=135,
        stop_price_vnd=24_800.0,
        limit_price_vnd=24_500.0,
        valid_days=15,
    )
    assert len(stop_calls) == 1
    assert stop_calls[0]["quantity"] == 100
    assert split_res["g1_lot_qty"] == 100
    assert split_res["g4_odd_qty"] == 35
    assert split_res["client_odd_lot_managed"] is True

    odd_engine = ClientOddLotExitEngine()
    ato_ts = datetime(2026, 11, 30, 9, 5, 0, tzinfo=ICT_TZ)
    blocked_ato = odd_engine.evaluate_odd_lot_exit(
        symbol="HPG",
        exchange=Exchange.HOSE,
        g4_odd_qty=35,
        now_ts=ato_ts,
        avg_cost_vnd=26_500.0,
        g1_last_price_vnd=26_000.0,
        floor_price_vnd=24_200.0,
        ceiling_price_vnd=27_800.0,
        g4_bid_1_vnd=25_600.0,
        g4_ask_1_vnd=25_900.0,
        ema20_vnd=26_400.0,
        stop_loss_vnd=25_200.0,
        drain_legacy_odd_lots=True,
    )
    assert blocked_ato.should_submit_sell is False

    cont_ts = datetime(2026, 11, 30, 10, 15, 0, tzinfo=ICT_TZ)
    allowed_cont = odd_engine.evaluate_odd_lot_exit(
        symbol="HPG",
        exchange=Exchange.HOSE,
        g4_odd_qty=35,
        now_ts=cont_ts,
        avg_cost_vnd=26_500.0,
        g1_last_price_vnd=26_000.0,
        floor_price_vnd=24_200.0,
        ceiling_price_vnd=27_800.0,
        g4_bid_1_vnd=25_500.0,
        g4_ask_1_vnd=25_900.0,
        ema20_vnd=26_400.0,
        stop_loss_vnd=25_200.0,
        drain_legacy_odd_lots=True,
    )
    assert allowed_cont.should_submit_sell is True
    assert allowed_cont.quantity == 35
    assert allowed_cont.limit_price_vnd == 25_500.0

    dead_dates = pd.bdate_range("2026-09-01", periods=50)
    dead_closes = np.linspace(21_200.0, 20_050.0, 50)
    dead_vols = np.concatenate([np.full(47, 2_000_000.0), np.full(3, 900_000.0)])
    dead_df = pd.DataFrame(
        {
            "ts": dead_dates,
            "open": dead_closes,
            "high": dead_closes * 1.005,
            "low": dead_closes * 0.995,
            "close": dead_closes,
            "volume": dead_vols,
        }
    )
    exit_adv = evaluate_when_to_sell_position(
        symbol="HPG",
        df=dead_df,
        buy_price_vnd=20_050.0,
        quantity=100,
        days_held=6,
    )
    assert exit_adv.action_code == "SELL_NOW"
    assert exit_adv.exit_rule_code == "TIME_STOP_DEAD_MONEY"

    advisor = ThousandCaseAutoTuneAndTopUpEngine(artifact_path=tmp_path / "topup_v23.joblib")
    pick = T25HighConvictionPick(
        rank=1,
        symbol="SSI",
        underlying_symbol="SSI",
        asset_kind="EQUITY",
        exchange="HOSE",
        certainty_tier="DIAMOND_S_PLUS",
        certainty_badge_vi="DIAMOND",
        empirical_t25_win_prob_pct=76.0,
        conformal_lower_90_pct=66.0,
        expected_t25_net_gain_pct=5.2,
        full_wave_upside_pct=11.0,
        stop_loss_risk_pct=4.5,
        entry_price_vnd=25_000.0,
        t25_target_price_vnd=26_300.0,
        full_wave_target_vnd=27_750.0,
        stop_loss_vnd=23_900.0,
        bullish_legends_count=110,
        total_legends=160,
        bullish_math_count=96,
        total_math_formulas=148,
        kelly_log_growth_g_star_pct=0.45,
        chase_3d_pct=0.8,
        adtv_20d_billion_vnd=85.0,
        rationale_vi="Test G1 topup",
    )
    topup = advisor._compute_smart_topup_plan(cash_vnd=0.0, nav_vnd=15_000_000.0, best_pick=pick, holdout_gate_passed=True)
    assert topup.min_total_qty == 100
    assert topup.min_topup_vnd >= 2_500_000.0


def test_dynamic_tick_friction_and_upcom_vwap_ref() -> None:
    order_val = 20_000_000.0
    adtv20 = 60_000_000_000.0
    f_10500 = compute_dynamic_roundtrip_friction(
        price_vnd=10_500.0,
        exchange=Exchange.HOSE,
        is_cw=False,
        order_value_vnd=order_val,
        adtv20_vnd=adtv20,
    )
    f_9900 = compute_dynamic_roundtrip_friction(
        price_vnd=9_900.0,
        exchange=Exchange.HOSE,
        is_cw=False,
        order_value_vnd=order_val,
        adtv20_vnd=adtv20,
    )
    expected_tick_jump = 2.0 * (50.0 / 10_500.0 - 10.0 / 9_900.0)
    assert f_10500 > f_9900
    assert abs((f_10500 - f_9900) - expected_tick_jump) < 1e-9

    ref_vwap = calculate_upcom_reference_price(
        prev_value_vnd=15_680_000_000.0,
        prev_volume=1_000_000.0,
        prev_high_vnd=16_500.0,
        prev_low_vnd=15_100.0,
        prev_close_vnd=16_300.0,
    )
    assert ref_vwap == 15_700.0

    ref_fallback = calculate_upcom_reference_price(
        prev_value_vnd=0.0,
        prev_volume=100_000.0,
        prev_high_vnd=15_600.0,
        prev_low_vnd=15_000.0,
        prev_close_vnd=15_300.0,
    )
    assert ref_fallback == 15_300.0

    cw_limits = calculate_cw_price_limits(
        cw_ref_price_vnd=1_800.0,
        underlying_ref_price_vnd=30_000.0,
        conversion_ratio=2.0,
        underlying_exchange=Exchange.HOSE,
    )
    assert cw_limits.ceiling_price == 2_850.0
    assert cw_limits.floor_price == 750.0


def test_cw_microstructure_and_dividend_bs_filter() -> None:
    ok_penny, _ = passes_cw_v23_microstructure_gate(
        cw_price_vnd=850.0,
        bid1_vnd=840.0,
        ask1_vnd=850.0,
        bid1_vol=50_000.0,
        avg_5d_turnover_vnd=900_000_000.0,
        days_to_last_trading=80,
    )
    assert ok_penny is False

    ok_wide_spread, _ = passes_cw_v23_microstructure_gate(
        cw_price_vnd=1_600.0,
        bid1_vnd=1_560.0,
        ask1_vnd=1_600.0,
        bid1_vol=50_000.0,
        avg_5d_turnover_vnd=900_000_000.0,
        days_to_last_trading=80,
    )
    assert ok_wide_spread is False

    ok_clean, _ = passes_cw_v23_microstructure_gate(
        cw_price_vnd=1_600.0,
        bid1_vnd=1_590.0,
        ask1_vnd=1_600.0,
        bid1_vol=20_000.0,
        avg_5d_turnover_vnd=900_000_000.0,
        days_to_last_trading=80,
    )
    assert ok_clean is True

    spot = 30_000.0
    divs = [(1_500.0, 30.0 / 365.0)]
    spot_adj = discount_cash_dividends_from_spot(spot, divs, rate_r=0.045)
    assert spot_adj < spot - 1_490.0

    fair_no_div, _ = _bs_call_warrant_fair(spot, 28_000.0, 90.0 / 365.0, 0.045, 0.34, 2.0)
    fair_with_div, _ = _bs_call_warrant_fair(spot_adj, 28_000.0, 90.0 / 365.0, 0.045, 0.34, 2.0)
    assert fair_with_div < fair_no_div

    iv_no_div, _ = _solve_cw_implied_vol(1_850.0, spot, 28_000.0, 90.0 / 365.0, 0.045, 2.0, 0.32)
    iv_with_div, _ = _solve_cw_implied_vol(1_850.0, spot_adj, 28_000.0, 90.0 / 365.0, 0.045, 2.0, 0.32)
    assert iv_with_div > iv_no_div

    cw_eng = BlackScholesCWSniperEngine()
    fpt_df = generate_deterministic_test_ohlcv("FPT", bars=120, start_price_vnd=90_000.0, seed=11)
    mock_rows = [
        {
            "listingInfo": {"symbol": "CFPT2601", "underlyingSymbol": "FPT", "exercisePrice": 85000, "exerciseRatio": "4:1", "lastTradingDate": "20270515"},
            "matchPrice": {"matchPrice": 750, "accumulatedValue": 900_000_000, "accumulatedVolume": 1_200_000},
            "bidAsk": {"bidPrices": [{"price": 740, "volume": 50000}], "askPrices": [{"price": 750, "volume": 50000}]},
        },
        {
            "listingInfo": {"symbol": "CFPT2602", "underlyingSymbol": "FPT", "exercisePrice": 85000, "exerciseRatio": "4:1", "lastTradingDate": "20270515"},
            "matchPrice": {"matchPrice": 2100, "accumulatedValue": 900_000_000, "accumulatedVolume": 450_000},
            "bidAsk": {"bidPrices": [{"price": 2000, "volume": 50000}], "askPrices": [{"price": 2100, "volume": 50000}]},
        },
    ]
    rep = cw_eng.scan_optimal_cws(
        cw_budget_vnd=5_000_000.0,
        bars_by_symbol={"FPT": fpt_df},
        allow_network=False,
        expected_dividends_by_symbol={"FPT": [(2_000.0, 0.10)]},
        override_cw_rows=mock_rows,
    )
    assert rep.passed_safety_cws == 0


def test_intraday_t25_13h00_label_and_gap_down_sl() -> None:
    bars_morning_spike = pd.DataFrame(
        [
            {"ts": "2026-11-17 10:00:00", "open": 20_500.0, "high": 22_000.0, "low": 20_400.0, "close": 21_800.0, "volume": 100_000.0},
            {"ts": "2026-11-18 09:30:00", "open": 21_700.0, "high": 22_400.0, "low": 20_200.0, "close": 20_300.0, "volume": 120_000.0},
            {"ts": "2026-11-18 11:15:00", "open": 20_300.0, "high": 20_350.0, "low": 19_900.0, "close": 19_950.0, "volume": 90_000.0},
            {"ts": "2026-11-18 13:00:00", "open": 19_950.0, "high": 20_050.0, "low": 19_850.0, "close": 19_900.0, "volume": 80_000.0},
            {"ts": "2026-11-19 14:15:00", "open": 19_900.0, "high": 20_000.0, "low": 19_800.0, "close": 19_850.0, "volume": 70_000.0},
        ]
    )
    out_no_phantom = compute_intraday_t25_13h00_single_trade(
        entry_price_vnd=20_000.0,
        tp_net_target_pct=0.05,
        sl_loss_pct=0.05,
        exchange=Exchange.HOSE,
        post_entry_15m_df=bars_morning_spike,
        t2_session_date="2026-11-18",
        t7_session_date="2026-11-25",
        symbol="SSI",
    )
    assert out_no_phantom.won == 0
    assert out_no_phantom.exit_reason == "HOLD_EXPIRY_T7"

    bars_gap_sl = pd.DataFrame(
        [
            {"ts": "2026-11-18 10:00:00", "open": 19_800.0, "high": 19_900.0, "low": 19_200.0, "close": 19_300.0, "volume": 150_000.0},
            {"ts": "2026-11-18 13:00:00", "open": 18_100.0, "high": 18_400.0, "low": 18_000.0, "close": 18_200.0, "volume": 300_000.0},
        ]
    )
    out_gap = compute_intraday_t25_13h00_single_trade(
        entry_price_vnd=20_000.0,
        tp_net_target_pct=0.05,
        sl_loss_pct=0.05,
        exchange=Exchange.HOSE,
        post_entry_15m_df=bars_gap_sl,
        t2_session_date="2026-11-18",
        t7_session_date="2026-11-25",
        order_value_vnd=2_000_000.0,
        adtv20_vnd=50_000_000_000.0,
        symbol="SSI",
    )
    expected_fric = compute_dynamic_roundtrip_friction(20_000.0, Exchange.HOSE, False, 2_000_000.0, 50_000_000_000.0)
    expected_gap_pct = (((18_100.0 - 20_000.0) / 20_000.0) - expected_fric) * 100.0
    assert out_gap.won == 0
    assert out_gap.exit_reason == "GAP_DOWN_OPEN_13H00_SL"
    assert abs(out_gap.realized_net_return_pct - expected_gap_pct) < 0.01
    assert out_gap.realized_net_return_pct < -9.0


def test_three_way_purged_split_min_200_samples_and_dsr(tmp_path: Path) -> None:
    assert validate_calibration_slice_min_samples(199) is False
    assert validate_calibration_slice_min_samples(200) is True

    rng = np.random.default_rng(2026)
    pos_rets = rng.normal(loc=0.45, scale=1.2, size=240)
    sr_1, dsr_1 = compute_deflated_sharpe_ratio(pos_rets, num_trials=1)
    sr_50, dsr_50 = compute_deflated_sharpe_ratio(pos_rets, num_trials=50, trial_sr_std=0.18)
    assert sr_1 == sr_50
    assert dsr_50 < dsr_1
    _, dsr_neg = compute_deflated_sharpe_ratio(rng.normal(loc=-0.35, scale=1.5, size=220), num_trials=20)
    assert dsr_neg < 0.10

    syms = [f"S{i:02d}" for i in range(20)]
    bars_map = {
        sym: generate_deterministic_test_ohlcv(sym, bars=220, start_price_vnd=22_000.0 + idx * 500.0, seed=300 + idx)
        for idx, sym in enumerate(syms)
    }
    exch_map = {sym: Exchange.HOSE for sym in syms}
    vni_df = generate_deterministic_test_ohlcv("VNINDEX", bars=220, start_price_vnd=1_280.0, seed=999)

    sample_panel = pd.concat(
        [
            pd.DataFrame({"symbol": sym, "ts": bars_map[sym]["ts"], "val": np.arange(len(bars_map[sym]))})
            for sym in syms
        ],
        ignore_index=True,
    )
    tr, val, hold, gap = three_way_purged_embargo_split(sample_panel, 0.60, 0.20, purge_bars=10, embargo_bars=5)
    assert gap == 15
    all_dts = list(np.sort(pd.to_datetime(sample_panel["ts"]).dt.normalize().unique()))
    tr_max_i = all_dts.index(pd.to_datetime(tr["ts"]).dt.normalize().max())
    val_min_i = all_dts.index(pd.to_datetime(val["ts"]).dt.normalize().min())
    val_max_i = all_dts.index(pd.to_datetime(val["ts"]).dt.normalize().max())
    hold_min_i = all_dts.index(pd.to_datetime(hold["ts"]).dt.normalize().min())
    assert (val_min_i - tr_max_i) >= 15
    assert (hold_min_i - val_max_i) >= 15

    eng1 = ThousandCaseAutoTuneAndTopUpEngine(artifact_path=tmp_path / "cal_a.joblib")
    rep1 = eng1.run_1000_case_autotune(bars_map, exch_map, vnindex_df=vni_df)
    assert rep1.purge_embargo_bars == 15
    assert rep1.validation_rows >= 200
    assert rep1.validation_sniper_sample_count >= 200
    assert all(sl.sample_count >= 200 for sl in rep1.slice_metrics)

    bars_mutated_holdout = {}
    for sym, df_orig in bars_map.items():
        dfc = df_orig.copy()
        dfc.loc[dfc.index[-20:], "close"] = dfc.loc[dfc.index[-20:], "close"] * 0.72
        dfc.loc[dfc.index[-20:], "low"] = dfc.loc[dfc.index[-20:], "close"] * 0.98
        bars_mutated_holdout[sym] = dfc

    eng2 = ThousandCaseAutoTuneAndTopUpEngine(artifact_path=tmp_path / "cal_b.joblib")
    rep2 = eng2.run_1000_case_autotune(bars_mutated_holdout, exch_map, vnindex_df=vni_df)
    assert rep1.learned_sniper_raw_threshold == rep2.learned_sniper_raw_threshold
    assert rep1.learned_ensemble_weights == rep2.learned_ensemble_weights
    if rep2.holdout_deflated_sharpe_dsr < 0.65 or not rep2.holdout_expectancy_positive:
        assert rep2.holdout_gate_passed is False


def test_five_orthogonal_pillars_and_regime_gate() -> None:
    rng = np.random.default_rng(77)
    base_latent = rng.standard_normal(60)
    raw_correlated = np.column_stack(
        [
            base_latent + 0.15 * rng.standard_normal(60),
            0.92 * base_latent + 0.20 * rng.standard_normal(60),
            0.88 * base_latent ** 3 + 0.25 * rng.standard_normal(60),
            -0.85 * base_latent + 0.30 * rng.standard_normal(60),
            0.90 * base_latent + 0.18 * rng.standard_normal(60),
        ]
    )
    ortho_mat, weights, max_spearman = orthogonalize_five_pillars_matrix(
        raw_correlated,
        weights=(0.45, 0.35, 0.25, 0.20, 0.20),
    )
    assert ortho_mat.shape == (60, 5)
    assert max_spearman <= 0.35
    assert bool(np.all(weights <= MAX_PILLAR_VOTING_WEIGHT + 1e-9))

    syms = ["HPG", "SSI", "FPT", "MWG", "ACB", "VCB"]
    bars_map = {
        s: generate_deterministic_test_ohlcv(s, bars=120, start_price_vnd=25_000.0, seed=40 + i)
        for i, s in enumerate(syms)
    }
    meta_map = {s: (Exchange.HOSE, s, f"Sector_{i % 3}") for i, s in enumerate(syms)}
    vni_df = generate_deterministic_test_ohlcv("VNINDEX", bars=120, start_price_vnd=1_280.0, seed=50)

    low_liq_gate = GLOBAL_MARKET_REGIME_GATE.evaluate(
        bars_by_symbol=bars_map,
        vnindex_df=vni_df,
        hose_turnover_vs_ma20_override=0.62,
    )
    assert low_liq_gate.regime_code == "SIDEWAYS_SELECTIVE"
    assert low_liq_gate.allow_breakout_entries is False
    assert low_liq_gate.allow_cw_entries is False
    ok_brk, _ = GLOBAL_MARKET_REGIME_GATE.validate_candidate_entry(low_liq_gate, strategy_type="BREAKOUT")
    assert ok_brk is False

    aw_low_liq = evaluate_all_weather_4season_engine(
        bars_by_symbol=bars_map,
        meta_by_symbol=meta_map,
        vnindex_df=vni_df,
        budget_vnd=50_000_000.0,
        hose_turnover_vs_ma20_override=0.62,
    )
    assert all(p.strategy_engine != "MOMENTUM_IGNITION" for p in aw_low_liq.top_picks)

    p_low, b_net, f_pct, g_low_pct = compute_conformal_quarter_kelly_g_low(
        p_hat=0.68,
        q_90=0.08,
        r_tp_gross=0.10,
        r_sl_gross=0.045,
        friction_rt=0.004,
        cvar_95_abs=0.055,
        f_max=0.35,
    )
    assert abs(p_low - 0.60) < 1e-6
    assert b_net > 1.5
    assert 0.0 < f_pct <= 35.0
    assert g_low_pct > 0.0


@pytest.mark.asyncio
async def test_cloud_failover_split_brain_guard_and_binary_llm_veto(tmp_path: Path) -> None:
    no_redis_settings = Settings(
        duckdb_path=str(tmp_path / "cloud_v23.duckdb"),
        sqlite_path=str(tmp_path / "cloud_v23.sqlite3"),
        live_trading_enabled=True,
        upstash_redis_rest_url="",
        upstash_redis_rest_token="",
    )
    res_cloud = await run_serverless_cycle(settings_override=no_redis_settings)
    assert res_cloud["status"] == "SPLIT_BRAIN_GUARD_STANDBY"
    assert res_cloud["orders_blocked"] is True
    assert res_cloud["new_buy_allowed"] is False

    macro_veto_attempt = AIDecisionVerdict(
        decision="VETO",
        ai_confidence=82,
        catalyst_summary="Tỷ giá tăng nhẹ và tâm lý đám đông bi quan ngắn hạn",
        bull_thesis=["RSI(2) quá bán sâu"],
        risk_red_flags=["Tin tức vĩ mô thế giới bi quan"],
        execution_note="Muốn phủ quyết vì sợ thị trường chung",
        structural_flags=[],
        score_boost=15.0,
        structural_audit=StructuralRiskAudit(structural_flags=[], max_score_boost=12.0, score_boost=12.0),
    )
    assert macro_veto_attempt.decision == "APPROVE"
    assert macro_veto_attempt.score_boost == 0.0
    assert macro_veto_attempt.structural_audit.max_score_boost == 0.0

    fraud_veto = audit_binary_structural_veto(
        raw_decision="VETO",
        structural_flags=["EXECUTIVE_ARREST_OR_FRAUD"],
        evidence_text="Cơ quan cảnh sát điều tra khởi tố và bắt tạm giam lãnh đạo doanh nghiệp",
    )
    assert fraud_veto.decision == "VETO"
    assert "EXECUTIVE_ARREST_OR_FRAUD" in fraud_veto.structural_flags
    assert fraud_veto.score_boost == 0.0


def test_no_comments_and_production_build() -> None:
    from tests.test_no_comments import (
        test_zero_inline_comments_in_python_sources,
        test_zero_inline_comments_in_typescript_sources,
    )

    test_zero_inline_comments_in_python_sources()
    test_zero_inline_comments_in_typescript_sources()

    repo_root = Path(__file__).resolve().parent.parent
    frontend_dir = repo_root / "frontend"
    npm_bin = shutil.which("npm.cmd") or shutil.which("npm")
    assert npm_bin is not None
    proc = subprocess.run(
        [npm_bin, "run", "build"],
        cwd=str(frontend_dir),
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, f"Frontend build failed:\n{proc.stdout}\n{proc.stderr}"
