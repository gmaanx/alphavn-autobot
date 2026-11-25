from datetime import date, datetime
from pathlib import Path

import pytest

from backend.core.database import DuckDBStore, SQLiteStateStore
from backend.core.models import (
    Exchange,
    FrictionConfig,
    MarketSession,
    OrderRequest,
    OrderSide,
    OrderType,
    SettlementLot,
    SettlementStage,
)
from backend.core.vn_rules import (
    ICT_TZ,
    SettlementBook,
    calculate_price_limits,
    classify_lot_settlement,
    compute_execution_costs,
    detect_hose_session,
    round_lot_quantity,
    validate_lot_quantity,
    validate_order_against_vn_rules,
    validate_price_within_bands,
    validate_session_for_entry,
)
from backend.data.vnstock_service import VNStockDataService, generate_deterministic_test_ohlcv


def test_lot_rounding_and_validation() -> None:
    assert round_lot_quantity(0) == 0
    assert round_lot_quantity(99) == 0
    assert round_lot_quantity(100) == 100
    assert round_lot_quantity(275) == 200
    assert round_lot_quantity(1_999.9) == 1_900

    assert not validate_lot_quantity(50).allowed
    assert not validate_lot_quantity(150).allowed
    assert validate_lot_quantity(300).allowed


def test_exchange_price_bands_and_tick_rules() -> None:
    hose_high = calculate_price_limits(130_000.0, Exchange.HOSE)
    assert hose_high.ceiling_price == 139_100.0
    assert hose_high.floor_price == 120_900.0
    assert hose_high.band_pct == pytest.approx(0.07)

    hose_mid = calculate_price_limits(26_550.0, Exchange.HOSE)
    assert hose_mid.ceiling_price == 28_400.0
    assert hose_mid.floor_price == 24_700.0

    hnx_limits = calculate_price_limits(26_900.0, Exchange.HNX)
    assert hnx_limits.ceiling_price == 29_500.0
    assert hnx_limits.floor_price == 24_300.0
    assert hnx_limits.band_pct == pytest.approx(0.10)

    upcom_limits = calculate_price_limits(37_000.0, Exchange.UPCOM)
    assert upcom_limits.ceiling_price == 42_500.0
    assert upcom_limits.floor_price == 31_500.0
    assert upcom_limits.band_pct == pytest.approx(0.15)

    assert validate_price_within_bands(139_100.0, 130_000.0, Exchange.HOSE).allowed
    assert not validate_price_within_bands(139_200.0, 130_000.0, Exchange.HOSE).allowed
    assert not validate_price_within_bands(130_050.0, 130_000.0, Exchange.HOSE).allowed


def test_strict_t25_settlement_lifecycle_and_weekend_skip() -> None:
    monday_buy_date = date(2026, 11, 16)
    lot = SettlementLot(
        lot_id="LOT-FPT-1",
        symbol="FPT",
        exchange=Exchange.HOSE,
        buy_order_id="ORD-1",
        quantity_initial=500,
        quantity_remaining=500,
        buy_price_vnd=85_000.0,
        trade_date=monday_buy_date,
        buy_timestamp=datetime(2026, 11, 16, 10, 15, tzinfo=ICT_TZ),
    )
    book = SettlementBook([lot])

    t0_ts = datetime(2026, 11, 16, 14, 0, tzinfo=ICT_TZ)
    h_t0 = book.get_holding_breakdown("FPT", as_of=t0_ts, market_price_vnd=86_000.0)
    assert h_t0.pending_t0 == 500
    assert h_t0.sellable_qty == 0
    assert not book.validate_sell_quantity("FPT", 100, as_of=t0_ts).allowed

    t1_ts = datetime(2026, 11, 17, 10, 0, tzinfo=ICT_TZ)
    h_t1 = book.get_holding_breakdown("FPT", as_of=t1_ts)
    assert h_t1.pending_t1 == 500
    assert h_t1.sellable_qty == 0
    assert not book.validate_sell_quantity("FPT", 100, as_of=t1_ts).allowed

    t2_morning = datetime(2026, 11, 18, 11, 15, tzinfo=ICT_TZ)
    h_t2_am = book.get_holding_breakdown("FPT", as_of=t2_morning)
    assert h_t2_am.pending_t2 == 500
    assert h_t2_am.sellable_qty == 0
    rejected = book.validate_sell_quantity("FPT", 100, as_of=t2_morning)
    assert not rejected.allowed
    assert rejected.code == "T25_UNSETTLED_SHARES"

    t25_afternoon = datetime(2026, 11, 18, 13, 5, tzinfo=ICT_TZ)
    h_t25_pm = book.get_holding_breakdown("FPT", as_of=t25_afternoon)
    assert h_t25_pm.pending_t2 == 0
    assert h_t25_pm.sellable_qty == 500
    assert book.validate_sell_quantity("FPT", 300, as_of=t25_afternoon).allowed

    consumed = book.consume_sell_lots_fifo("FPT", 300, as_of=t25_afternoon)
    assert consumed == [("LOT-FPT-1", 300, 85_000.0)]
    after_sell = book.get_holding_breakdown("FPT", as_of=t25_afternoon)
    assert after_sell.sellable_qty == 200

    friday_buy = date(2026, 11, 20)
    assert classify_lot_settlement(friday_buy, datetime(2026, 11, 23, 10, 0, tzinfo=ICT_TZ)) == SettlementStage.PENDING_T1
    assert classify_lot_settlement(friday_buy, datetime(2026, 11, 24, 11, 20, tzinfo=ICT_TZ)) == SettlementStage.PENDING_T2
    assert classify_lot_settlement(friday_buy, datetime(2026, 11, 24, 13, 0, tzinfo=ICT_TZ)) == SettlementStage.SELLABLE


def test_transaction_friction_math_016_pct_round_trip() -> None:
    friction = FrictionConfig()
    assert friction.round_trip_cost_pct == pytest.approx(0.0016)

    zero_slip = FrictionConfig(buy_fee_pct=0.0003, sell_fee_pct=0.0003, sell_tax_pct=0.0010, slippage_bps=0.0)
    buy_cost = compute_execution_costs(OrderSide.BUY, 100_000.0, 1_000, Exchange.HOSE, friction=zero_slip)
    sell_cost = compute_execution_costs(OrderSide.SELL, 100_000.0, 1_000, Exchange.HOSE, friction=zero_slip)

    assert buy_cost.gross_notional_vnd == pytest.approx(100_000_000.0)
    assert buy_cost.fee_vnd == pytest.approx(30_000.0)
    assert buy_cost.tax_vnd == pytest.approx(0.0)
    assert sell_cost.fee_vnd == pytest.approx(30_000.0)
    assert sell_cost.tax_vnd == pytest.approx(100_000.0)

    round_trip_friction_vnd = buy_cost.fee_vnd + sell_cost.fee_vnd + sell_cost.tax_vnd
    assert round_trip_friction_vnd / buy_cost.gross_notional_vnd == pytest.approx(0.0016)


def test_hose_session_filter_and_ato_atc_blocking() -> None:
    ato_ts = datetime(2026, 11, 25, 9, 5, tzinfo=ICT_TZ)
    cont_am = datetime(2026, 11, 25, 10, 30, tzinfo=ICT_TZ)
    lunch_ts = datetime(2026, 11, 25, 12, 15, tzinfo=ICT_TZ)
    cont_pm = datetime(2026, 11, 25, 13, 45, tzinfo=ICT_TZ)
    atc_ts = datetime(2026, 11, 25, 14, 35, tzinfo=ICT_TZ)
    weekend_ts = datetime(2026, 11, 22, 10, 30, tzinfo=ICT_TZ)

    assert detect_hose_session(ato_ts) == MarketSession.ATO
    assert detect_hose_session(cont_am) == MarketSession.MORNING_CONTINUOUS
    assert detect_hose_session(lunch_ts) == MarketSession.LUNCH_BREAK
    assert detect_hose_session(cont_pm) == MarketSession.AFTERNOON_CONTINUOUS
    assert detect_hose_session(atc_ts) == MarketSession.ATC
    assert detect_hose_session(weekend_ts) == MarketSession.WEEKEND

    assert not validate_session_for_entry(ato_ts, allow_auction_override=False).allowed
    assert validate_session_for_entry(ato_ts, allow_auction_override=True).allowed
    assert not validate_session_for_entry(atc_ts, allow_auction_override=False).allowed
    assert validate_session_for_entry(atc_ts, allow_auction_override=True).allowed
    assert not validate_session_for_entry(lunch_ts, allow_auction_override=True).allowed
    assert validate_session_for_entry(cont_am).allowed
    assert validate_session_for_entry(cont_pm).allowed

    book = SettlementBook()
    blocked_ato_order = OrderRequest(
        symbol="FPT",
        exchange=Exchange.HOSE,
        side=OrderSide.BUY,
        order_type=OrderType.MP,
        quantity=200,
        price_vnd=85_000.0,
        reference_price_vnd=85_000.0,
        timestamp=ato_ts,
    )
    assert not validate_order_against_vn_rules(blocked_ato_order, book, as_of=ato_ts).allowed


def test_duckdb_sqlite_and_live_vnstock_service_ingestion(tmp_path: Path) -> None:
    duck_store = DuckDBStore(tmp_path / "test_ohlcv.duckdb")
    sqlite_store = SQLiteStateStore(tmp_path / "test_state.sqlite3", initial_cash_vnd=500_000_000.0)

    assert sqlite_store.get_cash_balance() == pytest.approx(500_000_000.0)
    new_bal = sqlite_store.append_cash_entry("BUY_FILL", -85_025_500.0, reference_id="ORD-1")
    assert new_bal == pytest.approx(414_974_500.0)

    fixture_df = generate_deterministic_test_ohlcv("SSI", bars=150, start_price_vnd=26_000.0)
    inserted = duck_store.upsert_dataframe(fixture_df, symbol="SSI", exchange=Exchange.HOSE, timeframe="1D")
    assert inserted == 150
    loaded = duck_store.load_bars_df("SSI", timeframe="1D")
    assert len(loaded) == 150
    assert float(loaded["close"].min()) >= 1_000.0

    service = VNStockDataService(duck_store)
    live_count = service.ingest_symbol("FPT", timeframe="1D", lookback_days=180)
    assert live_count > 50
    fpt_df = duck_store.load_bars_df("FPT", timeframe="1D")
    assert len(fpt_df) == live_count
    assert float(fpt_df["close"].iloc[-1]) > 10_000.0
