from datetime import datetime
import numpy as np
import pandas as pd
import pytest

from backend.core.models import Exchange, ExecutionMode
from backend.core.vn_rules import ICT_TZ, SettlementBook
from backend.data.vnstock_service import generate_deterministic_test_ohlcv
from backend.quant.backtester import BacktestConfig, WalkForwardBacktester
from backend.quant.features import FEATURE_COLUMNS, build_shifted_feature_frame, compute_causal_indicators
from backend.quant.signals import EnsembleSignalEngine
from backend.risk.manager import HardRiskManager, RiskConfig


def test_zero_lookahead_bias_in_shifted_features_and_walk_forward() -> None:
    base_df = generate_deterministic_test_ohlcv("FPT", bars=260, start_price_vnd=85_000.0, seed=7)
    cutoff_idx = 200

    shocked_df = base_df.copy()
    shocked_df.loc[cutoff_idx + 1 :, "open"] = shocked_df.loc[cutoff_idx + 1 :, "open"] * 8.5
    shocked_df.loc[cutoff_idx + 1 :, "high"] = shocked_df.loc[cutoff_idx + 1 :, "high"] * 9.0
    shocked_df.loc[cutoff_idx + 1 :, "low"] = shocked_df.loc[cutoff_idx + 1 :, "low"] * 0.2
    shocked_df.loc[cutoff_idx + 1 :, "close"] = shocked_df.loc[cutoff_idx + 1 :, "close"] * 0.25
    shocked_df.loc[cutoff_idx + 1 :, "volume"] = shocked_df.loc[cutoff_idx + 1 :, "volume"] * 40.0

    feat_orig = build_shifted_feature_frame(base_df, shift_bars=1)
    feat_shocked = build_shifted_feature_frame(shocked_df, shift_bars=1)

    for col in FEATURE_COLUMNS:
        orig_slice = feat_orig.loc[: cutoff_idx + 1, col].to_numpy()
        shock_slice = feat_shocked.loc[: cutoff_idx + 1, col].to_numpy()
        np.testing.assert_allclose(orig_slice, shock_slice, rtol=0.0, atol=0.0, equal_nan=True)

    causal_orig = compute_causal_indicators(base_df)
    causal_shocked = compute_causal_indicators(shocked_df)
    for col in FEATURE_COLUMNS:
        np.testing.assert_allclose(
            causal_orig.loc[:cutoff_idx, col].to_numpy(),
            causal_shocked.loc[:cutoff_idx, col].to_numpy(),
            rtol=0.0,
            atol=0.0,
            equal_nan=True,
        )

    bt = WalkForwardBacktester()
    cfg = BacktestConfig(
        symbols=["FPT"],
        train_window_bars=120,
        test_window_bars=40,
        horizon_bars=7,
    )
    oos_orig, folds_orig = bt._generate_oos_predictions_for_symbol("FPT", base_df, cfg, 0.0016)
    oos_shock, _ = bt._generate_oos_predictions_for_symbol("FPT", shocked_df, cfg, 0.0016)

    cutoff_ts = base_df.loc[cutoff_idx, "ts"]
    orig_pre = oos_orig[oos_orig["ts"] <= cutoff_ts]["oos_ml_prob"].to_numpy()
    shock_pre = oos_shock[oos_shock["ts"] <= cutoff_ts]["oos_ml_prob"].to_numpy()
    assert len(orig_pre) > 30
    np.testing.assert_allclose(orig_pre, shock_pre, rtol=0.0, atol=0.0)

    for fold in folds_orig:
        assert pd.Timestamp(fold.train_end_purged) < pd.Timestamp(fold.test_start)


def test_ensemble_signal_generation_and_factor_weights() -> None:
    df = generate_deterministic_test_ohlcv("VCB", bars=220, start_price_vnd=92_000.0, seed=11)
    engine = EnsembleSignalEngine(horizon_bars=7, buy_threshold=60.0)
    sig = engine.generate_latest_signal(df, symbol="VCB", exchange=Exchange.HOSE)

    assert sig is not None
    assert 0.0 <= sig.conviction_score <= 100.0
    assert 0.0 <= sig.ml_probability <= 1.0
    assert sig.stop_loss_vnd < sig.entry_price_vnd < sig.take_profit_vnd
    assert sig.entry_price_vnd % 100.0 == pytest.approx(0.0)
    assert sig.risk_reward_ratio > 1.0
    assert len(sig.factor_breakdown) == 6
    assert sum(f.weight for f in sig.factor_breakdown) == pytest.approx(1.0)


def test_walk_forward_backtester_enforces_vn_constraints_and_metrics() -> None:
    fpt_df = generate_deterministic_test_ohlcv("FPT", bars=300, start_price_vnd=85_000.0, seed=21)
    ssi_df = generate_deterministic_test_ohlcv("SSI", bars=300, start_price_vnd=28_000.0, seed=33)
    vni_df = generate_deterministic_test_ohlcv("VNINDEX", bars=300, start_price_vnd=1_250.0, seed=99)

    bt = WalkForwardBacktester()
    cfg = BacktestConfig(
        symbols=["FPT", "SSI"],
        initial_capital_vnd=1_000_000_000.0,
        train_window_bars=110,
        test_window_bars=40,
        horizon_bars=6,
        conviction_threshold=52.0,
        risk_per_trade_pct=0.015,
    )
    report = bt.run(
        bars_by_symbol={"FPT": fpt_df, "SSI": ssi_df},
        exchange_by_symbol={"FPT": Exchange.HOSE, "SSI": Exchange.HOSE},
        benchmark_df=vni_df,
        config=cfg,
    )

    assert len(report.equity_curve) > 100
    assert len(report.folds) >= 6
    assert np.isfinite(report.kpis.cagr_pct)
    assert np.isfinite(report.kpis.sharpe_ratio)
    assert np.isfinite(report.kpis.sortino_ratio)
    assert np.isfinite(report.kpis.max_drawdown_pct)
    assert np.isfinite(report.kpis.benchmark_alpha_pct)

    for tr in report.trades:
        assert tr.quantity >= 100
        assert tr.quantity % 100 == 0
        assert tr.holding_bars >= 2
        assert tr.fees_and_tax_vnd > 0.0


def test_hard_risk_manager_sizing_kill_switch_and_ai_veto() -> None:
    risk_mgr = HardRiskManager(
        config=RiskConfig(
            risk_per_trade_pct=0.015,
            max_single_position_weight_pct=0.20,
            max_total_exposure_pct=0.80,
            daily_drawdown_kill_pct=0.03,
            min_conviction_score=60.0,
            execution_mode=ExecutionMode.SEMI_AUTO,
            ai_veto_blocks_auto_execution=True,
        )
    )
    nav = 1_000_000_000.0
    sizing = risk_mgr.size_position(
        nav_vnd=nav,
        cash_vnd=nav,
        current_total_market_value_vnd=0.0,
        current_symbol_market_value_vnd=0.0,
        entry_price_vnd=80_000.0,
        stop_loss_vnd=75_000.0,
    )
    assert sizing.approved_quantity % 100 == 0
    assert sizing.approved_quantity > 0
    assert sizing.approved_quantity * sizing.per_share_risk_vnd <= nav * 0.015 + 1e-6
    assert sizing.post_trade_symbol_weight_pct <= 0.20 + 1e-6

    df = generate_deterministic_test_ohlcv("FPT", bars=200, start_price_vnd=85_000.0, seed=5)
    sig = EnsembleSignalEngine(buy_threshold=40.0).generate_latest_signal(df, "FPT", Exchange.HOSE)
    assert sig is not None
    sig = sig.model_copy(
        update={
            "action": "BUY",
            "conviction_score": 78.0,
            "as_of": datetime(2026, 11, 25, 10, 15, tzinfo=ICT_TZ),
        }
    )

    book = SettlementBook()
    semi_eval = risk_mgr.evaluate_signal_entry(sig, nav, nav, 0.0, 0.0, book, ai_decision="APPROVE")
    assert semi_eval.allowed
    assert semi_eval.disposition == "QUEUE_PROPOSAL"

    veto_semi = risk_mgr.evaluate_signal_entry(sig, nav, nav, 0.0, 0.0, book, ai_decision="VETO")
    assert veto_semi.allowed
    assert veto_semi.disposition == "QUEUE_DOWNGRADED_PROPOSAL"

    risk_mgr.set_execution_mode(ExecutionMode.FULL_AUTO)
    veto_auto = risk_mgr.evaluate_signal_entry(sig, nav, nav, 0.0, 0.0, book, ai_decision="VETO")
    assert not veto_auto.allowed
    assert veto_auto.disposition == "BLOCKED_BY_AI_VETO"

    auto_ok = risk_mgr.evaluate_signal_entry(sig, nav, nav, 0.0, 0.0, book, ai_decision="APPROVE")
    assert auto_ok.allowed
    assert auto_ok.disposition == "AUTO_EXECUTE"

    dd_pct, tripped = risk_mgr.update_intraday_nav(965_000_000.0, as_of=datetime(2026, 11, 25, 11, 0, tzinfo=ICT_TZ))
    assert tripped
    assert dd_pct >= 0.03
    assert risk_mgr.kill_switch_active

    blocked_after_kill = risk_mgr.evaluate_signal_entry(sig, 965_000_000.0, 965_000_000.0, 0.0, 0.0, book)
    assert not blocked_after_kill.allowed
    assert blocked_after_kill.disposition == "BLOCKED_BY_KILL_SWITCH"
