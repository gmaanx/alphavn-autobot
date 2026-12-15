from datetime import datetime, time
import uuid

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from backend.core.models import (
    Exchange,
    ExecutionMode,
    FrictionConfig,
    OrderSide,
    SettlementLot,
)
from backend.core.vn_rules import (
    ICT_TZ,
    SettlementBook,
    calculate_price_limits,
    calculate_upcom_reference_price,
    compute_dynamic_roundtrip_friction,
    compute_execution_costs,
    round_price_to_tick,
)
from backend.quant.features import build_forward_labels, build_shifted_feature_frame
from backend.quant.model import WalkForwardLGBMModel
from backend.quant.signals import build_signal_from_row
from backend.risk.manager import HardRiskManager, RiskConfig


class BacktestConfig(BaseModel):
    symbols: list[str] = Field(default_factory=lambda: ["FPT", "VCB", "SSI", "HPG", "MWG"])
    initial_capital_vnd: float = Field(default=1_000_000_000.0, gt=0)
    train_window_bars: int = Field(default=120, ge=50)
    test_window_bars: int = Field(default=40, ge=15)
    horizon_bars: int = Field(default=7, ge=5, le=10)
    conviction_threshold: float = Field(default=62.0, ge=40.0, le=95.0)
    risk_per_trade_pct: float = Field(default=0.015, gt=0.0, le=0.10)
    max_single_position_weight_pct: float = Field(default=0.25, gt=0.0, le=1.0)
    max_total_exposure_pct: float = Field(default=0.85, gt=0.0, le=1.0)
    stop_atr_mult: float = Field(default=2.0, gt=0.5, le=5.0)
    tp_atr_mult: float = Field(default=3.5, gt=1.0, le=8.0)
    slippage_bps: float = Field(default=5.0, ge=0.0, le=100.0)
    buy_fee_pct: float = Field(default=0.0003, ge=0.0)
    sell_fee_pct: float = Field(default=0.0003, ge=0.0)
    sell_tax_pct: float = Field(default=0.0010, ge=0.0)


class BacktestTradeRecord(BaseModel):
    trade_id: str
    symbol: str
    exchange: Exchange
    entry_date: str
    exit_date: str
    quantity: int
    entry_price_vnd: float
    exit_price_vnd: float
    gross_pnl_vnd: float
    fees_and_tax_vnd: float
    net_pnl_vnd: float
    net_return_pct: float
    holding_bars: int
    conviction_score: float
    exit_reason: str


class EquityCurvePoint(BaseModel):
    date: str
    strategy_nav: float
    benchmark_nav: float
    drawdown_pct: float
    cash_vnd: float


class WalkForwardFoldInfo(BaseModel):
    symbol: str
    fold_index: int
    train_start: str
    train_end_purged: str
    test_start: str
    test_end: str
    train_samples: int
    positive_rate: float


class BacktestKPIs(BaseModel):
    initial_capital_vnd: float
    final_nav_vnd: float
    total_return_pct: float
    cagr_pct: float
    sharpe_ratio: float
    sortino_ratio: float
    profit_factor: float
    max_drawdown_pct: float
    win_rate_pct: float
    expectancy_vnd: float
    expectancy_pct: float
    total_trades: int
    benchmark_return_pct: float
    benchmark_alpha_pct: float
    total_fees_and_tax_vnd: float


class BacktestReport(BaseModel):
    config: BacktestConfig
    kpis: BacktestKPIs
    equity_curve: list[EquityCurvePoint]
    trades: list[BacktestTradeRecord]
    folds: list[WalkForwardFoldInfo]


class WalkForwardBacktester:
    def _generate_oos_predictions_for_symbol(
        self,
        symbol: str,
        df: pd.DataFrame,
        cfg: BacktestConfig,
        round_trip_cost: float,
        exchange: Exchange = Exchange.HOSE,
    ) -> tuple[pd.DataFrame, list[WalkForwardFoldInfo]]:
        shifted = build_shifted_feature_frame(df, shift_bars=1)
        n = len(shifted)
        oos_probs = np.full(n, np.nan, dtype=float)
        oos_fitted = np.zeros(n, dtype=bool)
        folds: list[WalkForwardFoldInfo] = []

        test_start = cfg.train_window_bars
        fold_idx = 1
        while test_start < n:
            test_end = min(n, test_start + cfg.test_window_bars)
            train_start = max(0, test_start - cfg.train_window_bars)
            purged_train_end = max(train_start, test_start - cfg.horizon_bars)

            causal_tail = shifted.iloc[max(train_start, purged_train_end - 20) : purged_train_end]
            if len(causal_tail) > 0:
                med_px = float(causal_tail["close"].median())
                adtv20 = float((causal_tail["close"] * causal_tail["volume"]).mean())
                dyn_rt = compute_dynamic_roundtrip_friction(
                    price_vnd=med_px,
                    exchange=exchange,
                    is_cw=False,
                    order_value_vnd=min(cfg.initial_capital_vnd * cfg.max_single_position_weight_pct, 50_000_000.0),
                    adtv20_vnd=max(adtv20, 1.0),
                )
            else:
                dyn_rt = 0.0
            fold_rt_cost = max(round_trip_cost, dyn_rt)

            fold_slice = shifted.iloc[train_start:test_start]
            fold_labels = build_forward_labels(
                fold_slice,
                horizon_bars=cfg.horizon_bars,
                round_trip_friction_pct=fold_rt_cost,
            )
            train_len = max(0, purged_train_end - train_start)
            x_train = fold_slice.iloc[:train_len]
            y_train = fold_labels.iloc[:train_len]

            model = WalkForwardLGBMModel()
            model.fit(x_train, y_train)

            x_test = shifted.iloc[test_start:test_end]
            preds = model.predict_proba_up(x_test)
            oos_probs[test_start:test_end] = preds
            oos_fitted[test_start:test_end] = model.is_fitted

            valid_y = y_train.dropna()
            folds.append(
                WalkForwardFoldInfo(
                    symbol=symbol,
                    fold_index=fold_idx,
                    train_start=pd.Timestamp(shifted["ts"].iloc[train_start]).strftime("%Y-%m-%d"),
                    train_end_purged=pd.Timestamp(shifted["ts"].iloc[max(train_start, purged_train_end - 1)]).strftime("%Y-%m-%d"),
                    test_start=pd.Timestamp(shifted["ts"].iloc[test_start]).strftime("%Y-%m-%d"),
                    test_end=pd.Timestamp(shifted["ts"].iloc[test_end - 1]).strftime("%Y-%m-%d"),
                    train_samples=int(len(valid_y)),
                    positive_rate=round(float(valid_y.mean()) if len(valid_y) > 0 else 0.0, 4),
                )
            )
            test_start = test_end
            fold_idx += 1

        out = shifted.copy()
        out["oos_ml_prob"] = oos_probs
        out["oos_ml_fitted"] = oos_fitted
        out["prev_close"] = out["close"].shift(1)
        out["prev_high"] = out["high"].shift(1)
        out["prev_low"] = out["low"].shift(1)
        out["prev_volume"] = out["volume"].shift(1)
        out["prev_value"] = (out["value"].shift(1) if "value" in out.columns else (out["close"] * out["volume"]).shift(1))
        return out.dropna(subset=["oos_ml_prob"]).reset_index(drop=True), folds

    @staticmethod
    def _resolve_bar_reference_price(row: pd.Series, exch: Exchange) -> float:
        p_close = float(row["prev_close"]) if pd.notna(row.get("prev_close")) and float(row["prev_close"]) > 0 else float(row["open"])
        if exch == Exchange.UPCOM:
            p_val = float(row["prev_value"]) if pd.notna(row.get("prev_value")) else 0.0
            p_vol = float(row["prev_volume"]) if pd.notna(row.get("prev_volume")) else 0.0
            p_hi = float(row["prev_high"]) if pd.notna(row.get("prev_high")) else p_close
            p_lo = float(row["prev_low"]) if pd.notna(row.get("prev_low")) else p_close
            return calculate_upcom_reference_price(p_val, p_vol, p_hi, p_lo, p_close)
        return p_close

    def run(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        exchange_by_symbol: dict[str, Exchange] | None = None,
        benchmark_df: pd.DataFrame | None = None,
        config: BacktestConfig | None = None,
    ) -> BacktestReport:
        cfg = config or BacktestConfig()
        exchanges = exchange_by_symbol or {}
        friction = FrictionConfig(
            buy_fee_pct=cfg.buy_fee_pct,
            sell_fee_pct=cfg.sell_fee_pct,
            sell_tax_pct=cfg.sell_tax_pct,
            slippage_bps=cfg.slippage_bps,
        )

        prepared_by_sym: dict[str, pd.DataFrame] = {}
        all_folds: list[WalkForwardFoldInfo] = []
        all_dates_set: set[pd.Timestamp] = set()

        for raw_sym in cfg.symbols:
            sym = raw_sym.upper()
            df = bars_by_symbol.get(sym)
            if df is None or len(df) < cfg.train_window_bars + 15:
                continue
            sym_exch = exchanges.get(sym, Exchange.HOSE)
            oos_df, sym_folds = self._generate_oos_predictions_for_symbol(
                symbol=sym,
                df=df,
                cfg=cfg,
                round_trip_cost=friction.round_trip_cost_pct,
                exchange=sym_exch,
            )
            if oos_df.empty:
                continue
            oos_df["date_key"] = pd.to_datetime(oos_df["ts"]).dt.normalize()
            prepared_by_sym[sym] = oos_df.set_index("date_key", drop=False)
            all_folds.extend(sym_folds)
            all_dates_set.update(oos_df["date_key"].tolist())

        timeline = sorted(all_dates_set)
        if not timeline:
            empty_kpis = BacktestKPIs(
                initial_capital_vnd=cfg.initial_capital_vnd,
                final_nav_vnd=cfg.initial_capital_vnd,
                total_return_pct=0.0,
                cagr_pct=0.0,
                sharpe_ratio=0.0,
                sortino_ratio=0.0,
                profit_factor=0.0,
                max_drawdown_pct=0.0,
                win_rate_pct=0.0,
                expectancy_vnd=0.0,
                expectancy_pct=0.0,
                total_trades=0,
                benchmark_return_pct=0.0,
                benchmark_alpha_pct=0.0,
                total_fees_and_tax_vnd=0.0,
            )
            return BacktestReport(config=cfg, kpis=empty_kpis, equity_curve=[], trades=[], folds=all_folds)

        risk_mgr = HardRiskManager(
            config=RiskConfig(
                risk_per_trade_pct=cfg.risk_per_trade_pct,
                max_single_position_weight_pct=cfg.max_single_position_weight_pct,
                max_total_exposure_pct=cfg.max_total_exposure_pct,
                daily_drawdown_kill_pct=0.20,
                min_conviction_score=cfg.conviction_threshold,
                execution_mode=ExecutionMode.FULL_AUTO,
            ),
            friction=friction,
        )
        settlement_book = SettlementBook()
        cash_vnd = cfg.initial_capital_vnd
        total_fees_tax = 0.0
        trades: list[BacktestTradeRecord] = []
        equity_curve: list[EquityCurvePoint] = []

        lot_meta: dict[str, dict[str, float | str | int]] = {}
        last_close_by_sym: dict[str, float] = {}

        bench_series: pd.Series | None = None
        if benchmark_df is not None and not benchmark_df.empty:
            b_copy = benchmark_df.copy()
            b_copy["date_key"] = pd.to_datetime(b_copy["ts"]).dt.normalize()
            b_copy = b_copy.drop_duplicates(subset=["date_key"], keep="last").set_index("date_key")
            bench_series = b_copy["close"].astype(float).reindex(timeline).ffill().bfill()

        bench_base = float(bench_series.iloc[0]) if bench_series is not None and len(bench_series) > 0 else 1.0
        peak_nav = cfg.initial_capital_vnd

        for bar_idx, current_date in enumerate(timeline):
            morning_ts = datetime.combine(current_date.date(), time(9, 30), tzinfo=ICT_TZ)
            afternoon_ts = datetime.combine(current_date.date(), time(13, 30), tzinfo=ICT_TZ)

            for sym in list(settlement_book.symbols()):
                sym_frame = prepared_by_sym.get(sym)
                if sym_frame is None or current_date not in sym_frame.index:
                    continue
                row = sym_frame.loc[current_date]
                if isinstance(row, pd.DataFrame):
                    row = row.iloc[-1]
                exch = exchanges.get(sym, Exchange.HOSE)
                ref_px = self._resolve_bar_reference_price(row, exch)
                day_open = float(row["open"])
                day_high = float(row["high"])
                day_low = float(row["low"])
                day_close = float(row["close"])
                atr_here = float(row["atr_14_raw"]) if pd.notna(row["atr_14_raw"]) and float(row["atr_14_raw"]) > 0 else day_open * 0.02

                holding_pm = settlement_book.get_holding_breakdown(sym, as_of=afternoon_ts, market_price_vnd=day_open, exchange=exch)
                if holding_pm.sellable_qty >= 100:
                    stop_px = holding_pm.active_stop_loss_vnd or (holding_pm.avg_cost_vnd * 0.93)
                    tp_px = holding_pm.active_take_profit_vnd or (holding_pm.avg_cost_vnd * 1.12)
                    exit_trigger_px: float | None = None
                    exit_reason = ""

                    if day_low <= stop_px:
                        exit_trigger_px = min(day_open, stop_px)
                        exit_reason = "ATR_STOP_LOSS"
                    elif day_high >= tp_px:
                        exit_trigger_px = max(day_open, tp_px)
                        exit_reason = "TRAILING_TAKE_PROFIT"

                    if exit_trigger_px is not None:
                        sell_qty = holding_pm.sellable_qty
                        sell_costs = compute_execution_costs(
                            side=OrderSide.SELL,
                            raw_price_vnd=exit_trigger_px,
                            quantity=sell_qty,
                            exchange=exch,
                            friction=friction,
                            reference_price_vnd=ref_px,
                        )
                        consumed = settlement_book.consume_sell_lots_fifo(sym, sell_qty, as_of=afternoon_ts)
                        cash_vnd += sell_costs.net_cash_flow_vnd
                        total_fees_tax += sell_costs.fee_vnd + sell_costs.tax_vnd

                        for lot_id, c_qty, buy_px in consumed:
                            meta = lot_meta.get(lot_id, {})
                            buy_fee_alloc = float(meta.get("buy_fee_per_share", buy_px * friction.buy_fee_pct)) * c_qty
                            sell_fee_alloc = (sell_costs.fee_vnd + sell_costs.tax_vnd) * (c_qty / sell_qty)
                            gross_pnl = (sell_costs.effective_price_vnd - buy_px) * c_qty
                            net_pnl = gross_pnl - buy_fee_alloc - sell_fee_alloc
                            entry_bar_i = int(meta.get("entry_bar_idx", bar_idx))
                            trades.append(
                                BacktestTradeRecord(
                                    trade_id=f"BT-{len(trades) + 1:04d}",
                                    symbol=sym,
                                    exchange=exch,
                                    entry_date=str(meta.get("entry_date", current_date.strftime("%Y-%m-%d"))),
                                    exit_date=current_date.strftime("%Y-%m-%d"),
                                    quantity=c_qty,
                                    entry_price_vnd=round(buy_px, 2),
                                    exit_price_vnd=round(sell_costs.effective_price_vnd, 2),
                                    gross_pnl_vnd=round(gross_pnl, 2),
                                    fees_and_tax_vnd=round(buy_fee_alloc + sell_fee_alloc, 2),
                                    net_pnl_vnd=round(net_pnl, 2),
                                    net_return_pct=round(net_pnl / (buy_px * c_qty), 5),
                                    holding_bars=max(1, bar_idx - entry_bar_i),
                                    conviction_score=float(meta.get("conviction_score", 0.0)),
                                    exit_reason=exit_reason,
                                )
                            )
                    else:
                        trailed_stop = round_price_to_tick(
                            max(stop_px, day_close - cfg.stop_atr_mult * atr_here),
                            exch,
                            direction="down",
                        )
                        if trailed_stop > stop_px and trailed_stop < day_close:
                            settlement_book.update_stops(sym, stop_loss_vnd=trailed_stop)

            candidates: list[tuple[float, str, pd.Series, Exchange]] = []
            for sym, sym_frame in prepared_by_sym.items():
                if current_date not in sym_frame.index:
                    continue
                row = sym_frame.loc[current_date]
                if isinstance(row, pd.DataFrame):
                    row = row.iloc[-1]
                exch = exchanges.get(sym, Exchange.HOSE)
                last_close_by_sym[sym] = float(row["close"])
                if settlement_book.get_holding_breakdown(sym, as_of=morning_ts).total_qty > 0:
                    continue
                ref_px = self._resolve_bar_reference_price(row, exch)
                limits = calculate_price_limits(ref_px, exch)
                if float(row["open"]) >= limits.ceiling_price:
                    continue
                sig = build_signal_from_row(
                    symbol=sym,
                    exchange=exch,
                    as_of=morning_ts,
                    reference_close_vnd=float(row["open"]),
                    feature_row=row,
                    ml_probability=float(row["oos_ml_prob"]),
                    ml_fitted=bool(row["oos_ml_fitted"]),
                    stop_atr_mult=cfg.stop_atr_mult,
                    tp_atr_mult=cfg.tp_atr_mult,
                    buy_threshold=cfg.conviction_threshold,
                )
                if sig.action == "BUY" and sig.conviction_score >= cfg.conviction_threshold:
                    candidates.append((sig.conviction_score, sym, row, exch))

            candidates.sort(key=lambda item: item[0], reverse=True)

            for _, sym, row, exch in candidates:
                mkt_val_total = sum(
                    settlement_book.get_holding_breakdown(
                        s,
                        as_of=morning_ts,
                        market_price_vnd=last_close_by_sym.get(s, 0.0),
                        exchange=exchanges.get(s, Exchange.HOSE),
                    ).market_value_vnd
                    for s in settlement_book.symbols()
                )
                nav_now = cash_vnd + mkt_val_total
                ref_px = self._resolve_bar_reference_price(row, exch)
                sig = build_signal_from_row(
                    symbol=sym,
                    exchange=exch,
                    as_of=morning_ts,
                    reference_close_vnd=float(row["open"]),
                    feature_row=row,
                    ml_probability=float(row["oos_ml_prob"]),
                    ml_fitted=bool(row["oos_ml_fitted"]),
                    stop_atr_mult=cfg.stop_atr_mult,
                    tp_atr_mult=cfg.tp_atr_mult,
                    buy_threshold=cfg.conviction_threshold,
                )
                sizing = risk_mgr.size_position(
                    nav_vnd=nav_now,
                    cash_vnd=cash_vnd,
                    current_total_market_value_vnd=mkt_val_total,
                    current_symbol_market_value_vnd=0.0,
                    entry_price_vnd=sig.entry_price_vnd,
                    stop_loss_vnd=sig.stop_loss_vnd,
                )
                if sizing.approved_quantity < 100:
                    continue

                buy_costs = compute_execution_costs(
                    side=OrderSide.BUY,
                    raw_price_vnd=sig.entry_price_vnd,
                    quantity=sizing.approved_quantity,
                    exchange=exch,
                    friction=friction,
                    reference_price_vnd=ref_px,
                )
                if -buy_costs.net_cash_flow_vnd > cash_vnd:
                    continue

                cash_vnd += buy_costs.net_cash_flow_vnd
                total_fees_tax += buy_costs.fee_vnd
                lot_id = f"BT-LOT-{uuid.uuid4().hex[:10]}"
                settlement_book.add_buy_lot(
                    SettlementLot(
                        lot_id=lot_id,
                        symbol=sym,
                        exchange=exch,
                        buy_order_id=lot_id,
                        quantity_initial=sizing.approved_quantity,
                        quantity_remaining=sizing.approved_quantity,
                        buy_price_vnd=buy_costs.effective_price_vnd,
                        trade_date=current_date.date(),
                        buy_timestamp=morning_ts,
                        stop_loss_vnd=sig.stop_loss_vnd,
                        trailing_tp_vnd=sig.take_profit_vnd,
                    )
                )
                lot_meta[lot_id] = {
                    "entry_date": current_date.strftime("%Y-%m-%d"),
                    "entry_bar_idx": bar_idx,
                    "conviction_score": sig.conviction_score,
                    "buy_fee_per_share": buy_costs.fee_vnd / sizing.approved_quantity,
                }

            eod_mkt_value = 0.0
            for sym in settlement_book.symbols():
                sym_frame = prepared_by_sym.get(sym)
                if sym_frame is not None and current_date in sym_frame.index:
                    r_eod = sym_frame.loc[current_date]
                    if isinstance(r_eod, pd.DataFrame):
                        r_eod = r_eod.iloc[-1]
                    last_close_by_sym[sym] = float(r_eod["close"])
                px_mark = last_close_by_sym.get(sym, 0.0)
                eod_mkt_value += settlement_book.get_holding_breakdown(
                    sym,
                    as_of=afternoon_ts,
                    market_price_vnd=px_mark,
                    exchange=exchanges.get(sym, Exchange.HOSE),
                ).market_value_vnd

            eod_nav = cash_vnd + eod_mkt_value
            peak_nav = max(peak_nav, eod_nav)
            dd_pct = (peak_nav - eod_nav) / peak_nav if peak_nav > 0 else 0.0

            if bench_series is not None and current_date in bench_series.index and bench_base > 0:
                bench_nav = cfg.initial_capital_vnd * (float(bench_series.loc[current_date]) / bench_base)
            else:
                bench_nav = cfg.initial_capital_vnd

            equity_curve.append(
                EquityCurvePoint(
                    date=current_date.strftime("%Y-%m-%d"),
                    strategy_nav=round(eod_nav, 2),
                    benchmark_nav=round(bench_nav, 2),
                    drawdown_pct=round(-dd_pct * 100.0, 4),
                    cash_vnd=round(cash_vnd, 2),
                )
            )

        kpis = self._compute_kpis(
            initial_capital=cfg.initial_capital_vnd,
            equity_curve=equity_curve,
            trades=trades,
            total_fees_tax=total_fees_tax,
        )
        return BacktestReport(
            config=cfg,
            kpis=kpis,
            equity_curve=equity_curve,
            trades=trades,
            folds=all_folds,
        )

    def _compute_kpis(
        self,
        initial_capital: float,
        equity_curve: list[EquityCurvePoint],
        trades: list[BacktestTradeRecord],
        total_fees_tax: float,
    ) -> BacktestKPIs:
        if not equity_curve:
            return BacktestKPIs(
                initial_capital_vnd=initial_capital,
                final_nav_vnd=initial_capital,
                total_return_pct=0.0,
                cagr_pct=0.0,
                sharpe_ratio=0.0,
                sortino_ratio=0.0,
                profit_factor=0.0,
                max_drawdown_pct=0.0,
                win_rate_pct=0.0,
                expectancy_vnd=0.0,
                expectancy_pct=0.0,
                total_trades=0,
                benchmark_return_pct=0.0,
                benchmark_alpha_pct=0.0,
                total_fees_and_tax_vnd=0.0,
            )

        navs = np.array([initial_capital] + [pt.strategy_nav for pt in equity_curve], dtype=float)
        rets = np.diff(navs) / navs[:-1]
        final_nav = float(navs[-1])
        total_ret = (final_nav - initial_capital) / initial_capital

        n_days = max(1, len(equity_curve))
        years = n_days / 252.0
        cagr = (final_nav / initial_capital) ** (1.0 / max(years, 1.0 / 252.0)) - 1.0 if final_nav > 0 else -1.0

        ret_std = float(np.std(rets, ddof=1)) if len(rets) > 1 else 0.0
        mean_ret = float(np.mean(rets)) if len(rets) > 0 else 0.0
        sharpe = (mean_ret / ret_std) * np.sqrt(252.0) if ret_std > 1e-12 else 0.0

        downside_rets = rets[rets < 0.0]
        downside_std = float(np.sqrt(np.mean(downside_rets**2))) if len(downside_rets) > 0 else 0.0
        sortino = (mean_ret / downside_std) * np.sqrt(252.0) if downside_std > 1e-12 else (sharpe if sharpe > 0 else 0.0)

        max_dd_pct = abs(min((pt.drawdown_pct for pt in equity_curve), default=0.0))

        wins = [t.net_pnl_vnd for t in trades if t.net_pnl_vnd > 0]
        losses = [t.net_pnl_vnd for t in trades if t.net_pnl_vnd <= 0]
        gross_win = float(sum(wins))
        gross_loss = abs(float(sum(losses)))
        if gross_loss > 0:
            profit_factor = gross_win / gross_loss
        elif gross_win > 0:
            profit_factor = 9.99
        else:
            profit_factor = 0.0

        total_trades = len(trades)
        win_rate = (len(wins) / total_trades) * 100.0 if total_trades > 0 else 0.0
        expectancy_vnd = float(np.mean([t.net_pnl_vnd for t in trades])) if total_trades > 0 else 0.0
        expectancy_pct = float(np.mean([t.net_return_pct for t in trades])) * 100.0 if total_trades > 0 else 0.0

        bench_final = equity_curve[-1].benchmark_nav
        bench_ret = (bench_final - initial_capital) / initial_capital
        alpha_pct = (total_ret - bench_ret) * 100.0

        return BacktestKPIs(
            initial_capital_vnd=round(initial_capital, 2),
            final_nav_vnd=round(final_nav, 2),
            total_return_pct=round(total_ret * 100.0, 2),
            cagr_pct=round(cagr * 100.0, 2),
            sharpe_ratio=round(float(sharpe), 3),
            sortino_ratio=round(float(sortino), 3),
            profit_factor=round(float(profit_factor), 3),
            max_drawdown_pct=round(float(max_dd_pct), 2),
            win_rate_pct=round(win_rate, 2),
            expectancy_vnd=round(expectancy_vnd, 2),
            expectancy_pct=round(expectancy_pct, 3),
            total_trades=total_trades,
            benchmark_return_pct=round(bench_ret * 100.0, 2),
            benchmark_alpha_pct=round(alpha_pct, 2),
            total_fees_and_tax_vnd=round(total_fees_tax, 2),
        )
