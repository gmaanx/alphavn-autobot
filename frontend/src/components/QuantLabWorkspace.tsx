import { useEffect, useMemo, useRef, useState } from "react";
import { ColorType, createChart, type IChartApi, type ISeriesApi, type Time } from "lightweight-charts";
import { Play, Search } from "lucide-react";
import type { BacktestConfigPayload, BacktestReport, EquityCurvePoint } from "../types/terminal";
import { formatCompactVnd, formatInt, formatPct, formatVnd } from "../utils/format";
import { useThemeMode } from "../utils/theme";
import { WaterButton } from "./ui/WaterButton";

interface QuantLabWorkspaceProps {
  report: BacktestReport | null;
  loading: boolean;
  onRunBacktest: (cfg: BacktestConfigPayload) => void;
}

const PRESET_BASKETS: Array<{ label: string; tickers: string[] }> = [
  { label: "VN30 Leaders", tickers: ["FPT", "VCB", "SSI", "HPG", "MWG", "TCB"] },
  { label: "Banking", tickers: ["VCB", "TCB", "ACB", "MBB", "STB", "SHB"] },
  { label: "Mid-Cap", tickers: ["SHB", "POW", "VIX", "VND", "HPG", "SSI"] },
];

function backtestPalette(dark: boolean) {
  return dark
    ? {
        bg: "#151918",
        text: "#98a49e",
        gridVert: "#1d2321",
        gridHorz: "#232a27",
        border: "#28302c",
        stratLine: "#b8d463",
        stratTop: "rgba(184, 212, 99, 0.34)",
        stratBottom: "rgba(184, 212, 99, 0.02)",
        benchLine: "#727e78",
        ddLine: "#e87872",
        ddTop: "rgba(232, 120, 114, 0.04)",
        ddBottom: "rgba(232, 120, 114, 0.24)",
      }
    : {
        bg: "#ffffff",
        text: "#666e6a",
        gridVert: "#f2f4f2",
        gridHorz: "#ecefec",
        border: "#e3e7e3",
        stratLine: "#151817",
        stratTop: "rgba(200, 222, 118, 0.42)",
        stratBottom: "rgba(200, 222, 118, 0.03)",
        benchLine: "#8e9691",
        ddLine: "#c64640",
        ddTop: "rgba(198, 70, 64, 0.04)",
        ddBottom: "rgba(198, 70, 64, 0.20)",
      };
}

function EquityAndDrawdownCharts({ curve }: { curve: EquityCurvePoint[] }) {
  const { theme } = useThemeMode();
  const eqRef = useRef<HTMLDivElement | null>(null);
  const ddRef = useRef<HTMLDivElement | null>(null);
  const eqChartRef = useRef<IChartApi | null>(null);
  const ddChartRef = useRef<IChartApi | null>(null);
  const stratSeriesRef = useRef<ISeriesApi<"Area"> | null>(null);
  const benchSeriesRef = useRef<ISeriesApi<"Line"> | null>(null);
  const ddSeriesRef = useRef<ISeriesApi<"Area"> | null>(null);

  useEffect(() => {
    const eqEl = eqRef.current;
    const ddEl = ddRef.current;
    if (!eqEl || !ddEl || curve.length === 0) {
      return;
    }

    const pal = backtestPalette(document.documentElement.dataset.theme === "dark");

    const eqChart: IChartApi = createChart(eqEl, {
      width: eqEl.clientWidth,
      height: 260,
      layout: {
        background: { type: ColorType.Solid, color: pal.bg },
        textColor: pal.text,
        fontFamily: "Geist, -apple-system, BlinkMacSystemFont, sans-serif",
        fontSize: 11,
      },
      grid: { vertLines: { color: pal.gridVert }, horzLines: { color: pal.gridHorz } },
      rightPriceScale: { borderColor: pal.border },
      timeScale: { borderColor: pal.border },
    });

    const stratSeries = eqChart.addAreaSeries({
      lineColor: pal.stratLine,
      topColor: pal.stratTop,
      bottomColor: pal.stratBottom,
      lineWidth: 2,
      title: "AlphaVN",
    });
    const benchSeries = eqChart.addLineSeries({
      color: pal.benchLine,
      lineWidth: 1,
      title: "VN-Index",
    });

    stratSeries.setData(curve.map((pt) => ({ time: pt.date as Time, value: pt.strategy_nav })));
    benchSeries.setData(curve.map((pt) => ({ time: pt.date as Time, value: pt.benchmark_nav })));
    eqChart.timeScale().fitContent();

    const ddChart: IChartApi = createChart(ddEl, {
      width: ddEl.clientWidth,
      height: 150,
      layout: {
        background: { type: ColorType.Solid, color: pal.bg },
        textColor: pal.text,
        fontFamily: "Geist, -apple-system, BlinkMacSystemFont, sans-serif",
        fontSize: 11,
      },
      grid: { vertLines: { color: pal.gridVert }, horzLines: { color: pal.gridHorz } },
      rightPriceScale: { borderColor: pal.border },
      timeScale: { borderColor: pal.border },
    });

    const ddSeries = ddChart.addAreaSeries({
      lineColor: pal.ddLine,
      topColor: pal.ddTop,
      bottomColor: pal.ddBottom,
      lineWidth: 2,
      title: "Drawdown %",
    });
    ddSeries.setData(curve.map((pt) => ({ time: pt.date as Time, value: pt.drawdown_pct })));
    ddChart.timeScale().fitContent();

    eqChartRef.current = eqChart;
    ddChartRef.current = ddChart;
    stratSeriesRef.current = stratSeries;
    benchSeriesRef.current = benchSeries;
    ddSeriesRef.current = ddSeries;

    const ro = new ResizeObserver(() => {
      if (eqEl.clientWidth > 0) {
        eqChart.applyOptions({ width: eqEl.clientWidth });
      }
      if (ddEl.clientWidth > 0) {
        ddChart.applyOptions({ width: ddEl.clientWidth });
      }
    });
    ro.observe(eqEl);

    return () => {
      ro.disconnect();
      eqChart.remove();
      ddChart.remove();
      eqChartRef.current = null;
      ddChartRef.current = null;
      stratSeriesRef.current = null;
      benchSeriesRef.current = null;
      ddSeriesRef.current = null;
    };
  }, [curve]);

  useEffect(() => {
    const syncPalette = (isDark: boolean) => {
      const pal = backtestPalette(isDark);
      eqChartRef.current?.applyOptions({
        layout: { background: { type: ColorType.Solid, color: pal.bg }, textColor: pal.text },
        grid: { vertLines: { color: pal.gridVert }, horzLines: { color: pal.gridHorz } },
        rightPriceScale: { borderColor: pal.border },
        timeScale: { borderColor: pal.border },
      });
      stratSeriesRef.current?.applyOptions({
        lineColor: pal.stratLine,
        topColor: pal.stratTop,
        bottomColor: pal.stratBottom,
      });
      benchSeriesRef.current?.applyOptions({ color: pal.benchLine });
      ddChartRef.current?.applyOptions({
        layout: { background: { type: ColorType.Solid, color: pal.bg }, textColor: pal.text },
        grid: { vertLines: { color: pal.gridVert }, horzLines: { color: pal.gridHorz } },
        rightPriceScale: { borderColor: pal.border },
        timeScale: { borderColor: pal.border },
      });
      ddSeriesRef.current?.applyOptions({
        lineColor: pal.ddLine,
        topColor: pal.ddTop,
        bottomColor: pal.ddBottom,
      });
    };
    syncPalette(theme === "dark");
    const onSyncTheme = () => {
      syncPalette(document.documentElement.dataset.theme === "dark");
    };
    window.addEventListener("alphavn-theme-change", onSyncTheme);
    return () => {
      window.removeEventListener("alphavn-theme-change", onSyncTheme);
    };
  }, [theme]);

  return (
    <div className="space-y-5">
      <div className="lumin-card p-5">
        <div className="mb-3 flex items-center justify-between text-xs">
          <h3 className="text-sm font-semibold text-ink">Equity Curve vs VN-Index</h3>
          <div className="flex items-center gap-4 font-mono text-[11px]">
            <span className="text-ink">● AlphaVN</span>
            <span className="text-muted">● VN-Index</span>
          </div>
        </div>
        <div ref={eqRef} className="w-full" />
      </div>

      <div className="lumin-card p-5">
        <h3 className="mb-3 text-sm font-semibold text-ink">Drawdown (%)</h3>
        <div ref={ddRef} className="w-full" />
      </div>
    </div>
  );
}

export function QuantLabWorkspace({ report, loading, onRunBacktest }: QuantLabWorkspaceProps) {
  const [symbolsInput, setSymbolsInput] = useState("SHB, POW, VIX, VND, HPG, SSI");
  const [initialCapital, setInitialCapital] = useState(100_000_000);
  const [trainWindow, setTrainWindow] = useState(120);
  const [testWindow, setTestWindow] = useState(40);
  const [horizonBars, setHorizonBars] = useState(7);
  const [convictionThreshold, setConvictionThreshold] = useState(62);
  const [riskPerTradePct, setRiskPerTradePct] = useState(1.5);
  const [slippageBps, setSlippageBps] = useState(5);
  const [tradeQuery, setTradeQuery] = useState("");

  const filteredTrades = useMemo(() => {
    const list = report?.trades ?? [];
    const q = tradeQuery.trim().toLowerCase();
    if (!q) {
      return list;
    }
    return list.filter(
      (t) =>
        t.symbol.toLowerCase().includes(q) ||
        t.exit_reason.toLowerCase().includes(q) ||
        t.entry_date.includes(q),
    );
  }, [report, tradeQuery]);

  const handleTrigger = () => {
    const parsedSymbols = symbolsInput
      .split(",")
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    onRunBacktest({
      symbols: parsedSymbols.length > 0 ? parsedSymbols : ["FPT", "SSI"],
      initial_capital_vnd: initialCapital,
      train_window_bars: trainWindow,
      test_window_bars: testWindow,
      horizon_bars: horizonBars,
      conviction_threshold: convictionThreshold,
      risk_per_trade_pct: riskPerTradePct / 100,
      max_single_position_weight_pct: 0.25,
      max_total_exposure_pct: 0.85,
      stop_atr_mult: 2.2,
      tp_atr_mult: 3.8,
      slippage_bps: slippageBps,
    });
  };

  const kpis = report?.kpis;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-medium tracking-tight text-ink sm:text-[2rem]">Backtest</h1>
        <div className="flex flex-wrap gap-2">
          {PRESET_BASKETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              onClick={() => setSymbolsInput(preset.tickers.join(", "))}
              className="lumin-pill-ghost"
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      <section className="lumin-card p-5">
        <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-8">
          <div className="sm:col-span-2">
            <label htmlFor="bt-symbols" className="block text-[11px] font-medium text-muted">
              Tickers
            </label>
            <input
              id="bt-symbols"
              type="text"
              value={symbolsInput}
              onChange={(e) => setSymbolsInput(e.target.value)}
              className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3.5 py-2 font-mono text-xs text-ink"
            />
          </div>

          <div>
            <label htmlFor="bt-cap" className="block text-[11px] font-medium text-muted">
              Capital (VND)
            </label>
            <input
              id="bt-cap"
              type="number"
              step={10_000_000}
              value={initialCapital}
              onChange={(e) => setInitialCapital(Number(e.target.value))}
              className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3.5 py-2 font-mono text-xs text-ink tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="bt-train" className="block text-[11px] font-medium text-muted">
              Train / Test
            </label>
            <div className="mt-1.5 grid grid-cols-2 gap-1.5">
              <input
                id="bt-train"
                type="number"
                min={60}
                max={400}
                value={trainWindow}
                onChange={(e) => setTrainWindow(Number(e.target.value))}
                className="w-full rounded-full border border-hairline bg-elevated px-2.5 py-2 font-mono text-xs text-ink tabular-nums"
              />
              <input
                aria-label="Test window bars"
                type="number"
                min={20}
                max={180}
                value={testWindow}
                onChange={(e) => setTestWindow(Number(e.target.value))}
                className="w-full rounded-full border border-hairline bg-elevated px-2.5 py-2 font-mono text-xs text-ink tabular-nums"
              />
            </div>
          </div>

          <div>
            <label htmlFor="bt-horizon" className="block text-[11px] font-medium text-muted">
              Horizon (Days)
            </label>
            <input
              id="bt-horizon"
              type="number"
              min={5}
              max={10}
              value={horizonBars}
              onChange={(e) => setHorizonBars(Math.min(10, Math.max(5, Number(e.target.value))))}
              className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3 py-2 font-mono text-xs text-ink tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="bt-conv" className="block text-[11px] font-medium text-muted">
              Min Score
            </label>
            <input
              id="bt-conv"
              type="number"
              min={45}
              max={90}
              value={convictionThreshold}
              onChange={(e) => setConvictionThreshold(Number(e.target.value))}
              className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3 py-2 font-mono text-xs text-ink tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="bt-risk" className="block text-[11px] font-medium text-muted">
              Risk % / Slip
            </label>
            <div className="mt-1.5 grid grid-cols-2 gap-1.5">
              <input
                id="bt-risk"
                type="number"
                step={0.25}
                min={0.5}
                max={5}
                value={riskPerTradePct}
                onChange={(e) => setRiskPerTradePct(Number(e.target.value))}
                className="w-full rounded-full border border-hairline bg-elevated px-2.5 py-2 font-mono text-xs text-ink tabular-nums"
              />
              <input
                aria-label="Slippage bps"
                type="number"
                min={0}
                max={50}
                value={slippageBps}
                onChange={(e) => setSlippageBps(Number(e.target.value))}
                className="w-full rounded-full border border-hairline bg-elevated px-2.5 py-2 font-mono text-xs text-ink tabular-nums"
              />
            </div>
          </div>

          <div className="flex items-end">
            <WaterButton
              tone="black"
              onClick={handleTrigger}
              disabled={loading}
              className="w-full py-2.5 text-xs"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{loading ? "Running…" : "Run"}</span>
            </WaterButton>
          </div>
        </div>
      </section>

      {kpis && report ? (
        <>
          <section className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
            {[
              { label: "CAGR", val: formatPct(kpis.cagr_pct, 2, true), tone: kpis.cagr_pct >= 0 ? "text-gain" : "text-loss" },
              { label: "Sharpe", val: kpis.sharpe_ratio.toFixed(2), tone: kpis.sharpe_ratio >= 1 ? "text-gain" : "text-ink" },
              { label: "Sortino", val: kpis.sortino_ratio.toFixed(2), tone: kpis.sortino_ratio >= 1.2 ? "text-gain" : "text-ink" },
              { label: "Profit Factor", val: kpis.profit_factor.toFixed(2), tone: kpis.profit_factor >= 1.2 ? "text-gain" : "text-warn" },
              { label: "Max DD", val: `-${kpis.max_drawdown_pct.toFixed(2)}%`, tone: "text-loss" },
              { label: "Win Rate", val: `${kpis.win_rate_pct.toFixed(1)}%`, tone: "text-ink" },
              { label: "Expectancy", val: formatCompactVnd(kpis.expectancy_vnd), tone: kpis.expectancy_vnd >= 0 ? "text-gain" : "text-loss" },
              { label: "Alpha", val: formatPct(kpis.benchmark_alpha_pct, 2, true), tone: kpis.benchmark_alpha_pct >= 0 ? "text-gain" : "text-loss" },
            ].map((card) => (
              <div key={card.label} className="lumin-card p-4">
                <div className="text-[11px] text-muted">{card.label}</div>
                <div className={`mt-1.5 font-mono text-base font-bold tabular-nums ${card.tone}`}>
                  {card.val}
                </div>
              </div>
            ))}
          </section>

          <EquityAndDrawdownCharts curve={report.equity_curve} />

          <section className="lumin-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-5 py-4">
              <div>
                <h3 className="text-sm font-semibold text-ink">
                  Trade Ledger ({filteredTrades.length})
                </h3>
                <p className="font-mono text-[11px] text-muted tabular-nums">
                  Fees &amp; tax: {formatVnd(kpis.total_fees_and_tax_vnd)} ₫
                </p>
              </div>
              <div className="flex items-center gap-2 rounded-full border border-hairline bg-elevated px-3.5 py-1.5">
                <Search className="h-3.5 w-3.5 text-subtle" aria-hidden="true" />
                <input
                  type="search"
                  aria-label="Filter backtest trades"
                  placeholder="Filter ticker…"
                  value={tradeQuery}
                  onChange={(e) => setTradeQuery(e.target.value)}
                  className="w-40 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
                />
              </div>
            </div>

            <div
              tabIndex={0}
              role="region"
              aria-label="Backtest trade ledger"
              className="table-wrapper max-h-[340px]"
            >
              <table className="text-left text-xs">
                <thead>
                  <tr className="border-b border-hairline text-[11px] font-medium text-muted">
                    <th scope="col" className="px-4 py-3">Ticker</th>
                    <th scope="col" className="px-2.5 py-3">Entry</th>
                    <th scope="col" className="px-2.5 py-3">Exit</th>
                    <th scope="col" className="px-2.5 py-3 text-right">Qty</th>
                    <th scope="col" className="px-2.5 py-3 text-right">Buy</th>
                    <th scope="col" className="px-2.5 py-3 text-right">Sell</th>
                    <th scope="col" className="px-2.5 py-3 text-right">Fees</th>
                    <th scope="col" className="px-2.5 py-3 text-right">Net P&amp;L</th>
                    <th scope="col" className="px-2.5 py-3 text-right">Return</th>
                    <th scope="col" className="px-2.5 py-3 text-right">Bars</th>
                    <th scope="col" className="px-4 py-3">Exit Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline font-mono text-[11px]">
                  {filteredTrades.map((tr) => (
                    <tr key={tr.trade_id}>
                      <th scope="row" className="px-4 py-2.5 font-bold text-ink">{tr.symbol}</th>
                      <td className="px-2.5 py-2.5 text-muted tabular-nums">{tr.entry_date}</td>
                      <td className="px-2.5 py-2.5 text-muted tabular-nums">{tr.exit_date}</td>
                      <td className="px-2.5 py-2.5 text-right text-ink tabular-nums">{formatInt(tr.quantity)}</td>
                      <td className="px-2.5 py-2.5 text-right text-ink tabular-nums">{formatVnd(tr.entry_price_vnd)}</td>
                      <td className="px-2.5 py-2.5 text-right text-ink tabular-nums">{formatVnd(tr.exit_price_vnd)}</td>
                      <td className="px-2.5 py-2.5 text-right text-muted tabular-nums">{formatVnd(tr.fees_and_tax_vnd)}</td>
                      <td className={`px-2.5 py-2.5 text-right font-semibold tabular-nums ${tr.net_pnl_vnd >= 0 ? "text-gain" : "text-loss"}`}>
                        {formatVnd(tr.net_pnl_vnd)}
                      </td>
                      <td className={`px-2.5 py-2.5 text-right tabular-nums ${tr.net_return_pct >= 0 ? "text-gain" : "text-loss"}`}>
                        {formatPct(tr.net_return_pct * 100, 2, true)}
                      </td>
                      <td className="px-2.5 py-2.5 text-right text-muted tabular-nums">{tr.holding_bars}</td>
                      <td className="px-4 py-2.5 font-sans text-muted">
                        {tr.exit_reason === "TRAILING_TAKE_PROFIT" ? "Take Profit" : "ATR Stop"}
                      </td>
                    </tr>
                  ))}
                  {filteredTrades.length === 0 ? (
                    <tr>
                      <td colSpan={11} className="px-4 py-8 text-center font-sans text-xs text-muted">
                        No trades match the filter.
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : (
        <div className="lumin-card p-10 text-center text-xs text-muted">
          Choose a basket above and click Run to execute a T+2.5 walk-forward simulation.
        </div>
      )}
    </div>
  );
}
