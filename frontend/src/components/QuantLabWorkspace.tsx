import { useEffect, useMemo, useRef, useState } from "react";
import { ColorType, createChart, type IChartApi, type Time } from "lightweight-charts";
import { Play, Search } from "lucide-react";
import type { BacktestConfigPayload, BacktestReport, EquityCurvePoint } from "../types/terminal";
import { formatCompactVnd, formatInt, formatPct, formatVnd } from "../utils/format";

interface QuantLabWorkspaceProps {
  report: BacktestReport | null;
  loading: boolean;
  onRunBacktest: (cfg: BacktestConfigPayload) => void;
}

const PRESET_BASKETS: Array<{ label: string; tickers: string[] }> = [
  { label: "Rổ VN30 Chủ Lực", tickers: ["FPT", "VCB", "SSI", "HPG", "MWG", "TCB"] },
  { label: "Rổ Ngân Hàng", tickers: ["VCB", "TCB", "ACB", "MBB", "STB", "SHB"] },
  { label: "Rổ Vừa Túi Tiền (10K–25K)", tickers: ["SHB", "POW", "VIX", "VND", "HPG", "SSI"] },
];

function EquityAndDrawdownCharts({ curve }: { curve: EquityCurvePoint[] }) {
  const eqRef = useRef<HTMLDivElement | null>(null);
  const ddRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const eqEl = eqRef.current;
    const ddEl = ddRef.current;
    if (!eqEl || !ddEl || curve.length === 0) {
      return;
    }

    const eqChart: IChartApi = createChart(eqEl, {
      width: eqEl.clientWidth,
      height: 250,
      layout: {
        background: { type: ColorType.Solid, color: "#10141b" },
        textColor: "#8b98ab",
        fontFamily: "JetBrains Mono, monospace",
        fontSize: 11,
      },
      grid: { vertLines: { color: "#181f2c" }, horzLines: { color: "#181f2c" } },
      rightPriceScale: { borderColor: "#1f2735" },
      timeScale: { borderColor: "#1f2735" },
    });

    const stratSeries = eqChart.addLineSeries({
      color: "#10b981",
      lineWidth: 2,
      title: "Chiến thuật AlphaVN",
    });
    const benchSeries = eqChart.addLineSeries({
      color: "#64748b",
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
        background: { type: ColorType.Solid, color: "#10141b" },
        textColor: "#8b98ab",
        fontFamily: "JetBrains Mono, monospace",
        fontSize: 11,
      },
      grid: { vertLines: { color: "#181f2c" }, horzLines: { color: "#181f2c" } },
      rightPriceScale: { borderColor: "#1f2735" },
      timeScale: { borderColor: "#1f2735" },
    });

    const ddSeries = ddChart.addAreaSeries({
      lineColor: "#ef4444",
      topColor: "rgba(239, 68, 68, 0.04)",
      bottomColor: "rgba(239, 68, 68, 0.30)",
      lineWidth: 1,
      title: "Sụt giảm %",
    });
    ddSeries.setData(curve.map((pt) => ({ time: pt.date as Time, value: pt.drawdown_pct })));
    ddChart.timeScale().fitContent();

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
    };
  }, [curve]);

  return (
    <div className="space-y-3">
      <div className="border border-hairline bg-panel p-3">
        <div className="mb-2 flex items-center justify-between text-xs">
          <h3 className="font-semibold uppercase tracking-wider text-ink">
            Đường Tăng Trưởng Vốn Thực Tế So Với VN-Index (VND)
          </h3>
          <div className="flex items-center gap-4 font-mono text-[11px]">
            <span className="text-gain">● Chiến thuật AlphaVN</span>
            <span className="text-muted">● Chỉ số VN-Index</span>
          </div>
        </div>
        <div ref={eqRef} className="w-full" />
      </div>

      <div className="border border-hairline bg-panel p-3">
        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink">
          Mức Độ Sụt Giảm Vốn Từ Đỉnh — Drawdown (%)
        </h3>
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
    <div className="space-y-3">
      <section className="border border-hairline bg-panel p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-3">
          <div>
            <h2 className="text-sm font-semibold uppercase tracking-wider text-ink">
              Phòng Kiểm Định Chiến Thuật Quá Khứ (Walk-Forward Backtest)
            </h2>
            <p className="text-xs text-muted">
              Mô phỏng trung thực 100% luật chứng khoán Việt Nam: Khóa hàng T+2.5, trừ đủ phí sở 0.06% + thuế bán 0.10% + độ trượt giá, không nhìn trộm dữ liệu tương lai.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {PRESET_BASKETS.map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => setSymbolsInput(preset.tickers.join(", "))}
                className="border border-hairline bg-elevated px-2.5 py-1 text-xs text-muted hover:border-subtle hover:text-ink"
              >
                {preset.label}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-8">
          <div className="sm:col-span-2">
            <label htmlFor="bt-symbols" className="block text-[10px] uppercase tracking-wider text-subtle">
              Danh Sách Mã Kiểm Thử
            </label>
            <input
              id="bt-symbols"
              type="text"
              value={symbolsInput}
              onChange={(e) => setSymbolsInput(e.target.value)}
              className="mt-1 w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-ink"
            />
          </div>

          <div>
            <label htmlFor="bt-cap" className="block text-[10px] uppercase tracking-wider text-subtle">
              Vốn Mô Phỏng (VND)
            </label>
            <input
              id="bt-cap"
              type="number"
              step={10_000_000}
              value={initialCapital}
              onChange={(e) => setInitialCapital(Number(e.target.value))}
              className="mt-1 w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="bt-train" className="block text-[10px] uppercase tracking-wider text-subtle">
              Phiên Học / Phiên Test
            </label>
            <div className="mt-1 grid grid-cols-2 gap-1">
              <input
                id="bt-train"
                type="number"
                min={60}
                max={400}
                value={trainWindow}
                onChange={(e) => setTrainWindow(Number(e.target.value))}
                className="border border-hairline bg-canvas px-2 py-1.5 font-mono text-xs text-ink tabular-nums"
              />
              <input
                aria-label="Số phiên kiểm thử"
                type="number"
                min={20}
                max={180}
                value={testWindow}
                onChange={(e) => setTestWindow(Number(e.target.value))}
                className="border border-hairline bg-canvas px-2 py-1.5 font-mono text-xs text-ink tabular-nums"
              />
            </div>
          </div>

          <div>
            <label htmlFor="bt-horizon" className="block text-[10px] uppercase tracking-wider text-subtle">
              Chu Kỳ Đánh (5–10 Ngày)
            </label>
            <input
              id="bt-horizon"
              type="number"
              min={5}
              max={10}
              value={horizonBars}
              onChange={(e) => setHorizonBars(Math.min(10, Math.max(5, Number(e.target.value))))}
              className="mt-1 w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="bt-conv" className="block text-[10px] uppercase tracking-wider text-subtle">
              Điểm Mua Tối Thiểu
            </label>
            <input
              id="bt-conv"
              type="number"
              min={45}
              max={90}
              value={convictionThreshold}
              onChange={(e) => setConvictionThreshold(Number(e.target.value))}
              className="mt-1 w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
            />
          </div>

          <div>
            <label htmlFor="bt-risk" className="block text-[10px] uppercase tracking-wider text-subtle">
              Rủi Ro % / Trượt Giá bps
            </label>
            <div className="mt-1 grid grid-cols-2 gap-1">
              <input
                id="bt-risk"
                type="number"
                step={0.25}
                min={0.5}
                max={5}
                value={riskPerTradePct}
                onChange={(e) => setRiskPerTradePct(Number(e.target.value))}
                className="border border-hairline bg-canvas px-2 py-1.5 font-mono text-xs text-ink tabular-nums"
              />
              <input
                aria-label="Độ trượt giá bps"
                type="number"
                min={0}
                max={50}
                value={slippageBps}
                onChange={(e) => setSlippageBps(Number(e.target.value))}
                className="border border-hairline bg-canvas px-2 py-1.5 font-mono text-xs text-ink tabular-nums"
              />
            </div>
          </div>

          <div className="flex items-end">
            <button
              type="button"
              onClick={handleTrigger}
              disabled={loading}
              className="flex w-full items-center justify-center gap-1.5 border border-gain/60 bg-gain/15 px-3 py-1.5 font-mono text-xs font-semibold text-gain hover:bg-gain/25 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{loading ? "Đang Chạy..." : "Chạy Kiểm Định"}</span>
            </button>
          </div>
        </div>
      </section>

      {kpis && report ? (
        <>
          <section className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
            {[
              { label: "Lãi Kép Năm (CAGR)", val: formatPct(kpis.cagr_pct, 2, true), tone: kpis.cagr_pct >= 0 ? "text-gain" : "text-loss" },
              { label: "Chỉ Số Sharpe", val: kpis.sharpe_ratio.toFixed(2), tone: kpis.sharpe_ratio >= 1 ? "text-gain" : "text-ink" },
              { label: "Chỉ Số Sortino", val: kpis.sortino_ratio.toFixed(2), tone: kpis.sortino_ratio >= 1.2 ? "text-gain" : "text-ink" },
              { label: "Hệ Số Lãi/Lỗ (PF)", val: kpis.profit_factor.toFixed(2), tone: kpis.profit_factor >= 1.2 ? "text-gain" : "text-warn" },
              { label: "Sụt Giảm Tối Đa", val: `-${kpis.max_drawdown_pct.toFixed(2)}%`, tone: "text-loss" },
              { label: "Tỷ Lệ Thắng", val: `${kpis.win_rate_pct.toFixed(1)}% (${kpis.total_trades} lệnh)`, tone: "text-ink" },
              { label: "Kỳ Vọng / Lệnh", val: formatCompactVnd(kpis.expectancy_vnd), tone: kpis.expectancy_vnd >= 0 ? "text-gain" : "text-loss" },
              { label: "Vượt VN-Index", val: formatPct(kpis.benchmark_alpha_pct, 2, true), tone: kpis.benchmark_alpha_pct >= 0 ? "text-gain" : "text-loss" },
            ].map((card) => (
              <div key={card.label} className="border border-hairline bg-panel p-3">
                <div className="text-[10px] uppercase tracking-wider text-subtle">{card.label}</div>
                <div className={`mt-1 font-mono text-sm font-bold tabular-nums ${card.tone}`}>
                  {card.val}
                </div>
              </div>
            ))}
          </section>

          <EquityAndDrawdownCharts curve={report.equity_curve} />

          <section className="border border-hairline bg-panel">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-3 py-2">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink">
                  Nhật Ký Từng Lệnh Mua Bán Trong Quá Khứ ({filteredTrades.length})
                </h3>
                <p className="text-[11px] text-muted tabular-nums">
                  Tổng phí sàn 0.06% + thuế bán 0.10% đã khấu trừ thực tế: {formatVnd(kpis.total_fees_and_tax_vnd)} VND
                </p>
              </div>
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-subtle" aria-hidden="true" />
                <input
                  type="search"
                  aria-label="Tìm mã cổ phiếu trong lịch sử kiểm định"
                  placeholder="Tìm mã hoặc lý do bán..."
                  value={tradeQuery}
                  onChange={(e) => setTradeQuery(e.target.value)}
                  className="border border-hairline bg-canvas py-1 pl-8 pr-3 text-xs text-ink"
                />
              </div>
            </div>

            <div
              tabIndex={0}
              role="region"
              aria-label="Sổ lệnh kiểm định chiến thuật"
              className="table-wrapper max-h-[340px] border-0"
            >
              <table className="text-left text-xs">
                <thead>
                  <tr className="border-b border-hairline text-[10px] uppercase tracking-wider text-muted">
                    <th scope="col" className="px-3 py-2">Mã CP</th>
                    <th scope="col" className="px-2.5 py-2">Ngày Mua</th>
                    <th scope="col" className="px-2.5 py-2">Ngày Bán</th>
                    <th scope="col" className="px-2.5 py-2 text-right">Số Lượng</th>
                    <th scope="col" className="px-2.5 py-2 text-right">Giá Mua</th>
                    <th scope="col" className="px-2.5 py-2 text-right">Giá Bán</th>
                    <th scope="col" className="px-2.5 py-2 text-right">Phí + Thuế</th>
                    <th scope="col" className="px-2.5 py-2 text-right">Lãi/Lỗ Ròng</th>
                    <th scope="col" className="px-2.5 py-2 text-right">Tỷ Suất</th>
                    <th scope="col" className="px-2.5 py-2 text-right">Số Phiên</th>
                    <th scope="col" className="px-3 py-2">Lý Do Bán</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-hairline font-mono text-[11px]">
                  {filteredTrades.map((tr) => (
                    <tr key={tr.trade_id}>
                      <th scope="row" className="px-3 py-2 font-semibold text-ink">{tr.symbol}</th>
                      <td className="px-2.5 py-2 text-muted tabular-nums">{tr.entry_date}</td>
                      <td className="px-2.5 py-2 text-muted tabular-nums">{tr.exit_date}</td>
                      <td className="px-2.5 py-2 text-right text-ink tabular-nums">{formatInt(tr.quantity)}</td>
                      <td className="px-2.5 py-2 text-right text-ink tabular-nums">{formatVnd(tr.entry_price_vnd)}</td>
                      <td className="px-2.5 py-2 text-right text-ink tabular-nums">{formatVnd(tr.exit_price_vnd)}</td>
                      <td className="px-2.5 py-2 text-right text-muted tabular-nums">{formatVnd(tr.fees_and_tax_vnd)}</td>
                      <td className={`px-2.5 py-2 text-right font-semibold tabular-nums ${tr.net_pnl_vnd >= 0 ? "text-gain" : "text-loss"}`}>
                        {formatVnd(tr.net_pnl_vnd)}
                      </td>
                      <td className={`px-2.5 py-2 text-right tabular-nums ${tr.net_return_pct >= 0 ? "text-gain" : "text-loss"}`}>
                        {formatPct(tr.net_return_pct * 100, 2, true)}
                      </td>
                      <td className="px-2.5 py-2 text-right text-muted tabular-nums">{tr.holding_bars}</td>
                      <td className="px-3 py-2 text-muted">
                        {tr.exit_reason === "TRAILING_TAKE_PROFIT" ? "Chốt lời mục tiêu" : "Chạm cắt lỗ ATR"}
                      </td>
                    </tr>
                  ))}
                  {filteredTrades.length === 0 ? (
                    <tr>
                      <td colSpan={11} className="px-3 py-6 text-center font-sans text-xs text-muted">
                        Không có lệnh nào khớp với bộ lọc hiện tại.
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>
          </section>
        </>
      ) : (
        <div className="border border-hairline bg-panel p-10 text-center text-xs text-muted">
          Chọn rổ cổ phiếu bên trên và bấm &ldquo;Chạy Kiểm Định&rdquo; để xem hiệu quả sinh lời thực tế qua 500+ phiên giao dịch lịch sử.
        </div>
      )}
    </div>
  );
}
