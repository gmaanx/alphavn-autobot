import { RefreshCw } from "lucide-react";
import type {
  BeginnerAutopilotPlan,
  DerivativeTournamentSignal,
  FinalOrderDecision,
  InterMarketMacroCompass,
  PanelMLTrainingSummary,
  PositionExitAdvice,
  RiskProfileCode,
  SymbolMeta,
  ThompsonBanditSnapshot,
} from "../../types/terminal";
import { formatCompactVnd, formatInt, formatPct, formatVnd } from "../../utils/format";
import { LuminSelect } from "../ui/LuminSelect";
import { WaterButton } from "../ui/WaterButton";

interface ManualAdvisorAndMlDrawersProps {
  plan: BeginnerAutopilotPlan | null;
  best: FinalOrderDecision | null;
  isGreenLight: boolean;
  isYellowLight: boolean;
  isLiveMode: boolean;
  liveCashVnd: number;
  budgetVnd: number;
  riskProfile: RiskProfileCode;
  symbols: SymbolMeta[];
  checkSym: string;
  checkBuyPx: number;
  checkQty: number;
  checkDays: number;
  exitLoading: boolean;
  manualExitAdvice: PositionExitAdvice | null;
  macroCompass: InterMarketMacroCompass | null;
  banditSnap: ThompsonBanditSnapshot | null;
  futuresSignal: DerivativeTournamentSignal | null;
  futuresLoading: boolean;
  panelMlSummary: PanelMLTrainingSummary | null;
  setCheckSym: (val: string) => void;
  setCheckBuyPx: (val: number) => void;
  setCheckQty: (val: number) => void;
  setCheckDays: (val: number) => void;
  onChangeBudget: (val: number) => void;
  onChangeRiskProfile: (profile: RiskProfileCode) => void;
  onSyncPaperWallet: () => void;
  onBuyRecommended: (symbol: string, qty: number, priceVnd: number, sl: number, tp: number) => void;
  onCheckManualSell: (symbol: string, buyPrice: number, qty: number, daysHeld: number) => void;
  loadFuturesSignal: (forceRefresh?: boolean) => Promise<void>;
}

export function ManualAdvisorAndMlDrawers({
  best,
  budgetVnd,
  symbols,
  checkSym,
  checkBuyPx,
  checkQty,
  checkDays,
  exitLoading,
  manualExitAdvice,
  futuresSignal,
  futuresLoading,
  panelMlSummary,
  setCheckSym,
  setCheckBuyPx,
  setCheckQty,
  setCheckDays,
  onCheckManualSell,
  loadFuturesSignal,
}: ManualAdvisorAndMlDrawersProps) {
  const symbolOptions = symbols.map((s) => ({
    value: s.symbol,
    label: s.symbol,
    badge: s.exchange,
  }));

  return (
    <>
      <details>
        <summary className="text-xs font-semibold text-ink">
          <span>Position Exit Calculator ({best?.symbol ?? checkSym})</span>
          <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
            Budget {formatCompactVnd(budgetVnd)}
          </span>
        </summary>

        <div className="space-y-3 p-4 text-xs">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
            <div>
              <span className="mb-1 block text-[11px] text-muted">Ticker</span>
              <LuminSelect
                ariaLabel="Select ticker for exit check"
                value={checkSym}
                options={symbolOptions}
                onChange={setCheckSym}
                searchable
                className="w-full"
              />
            </div>
            <div>
              <label htmlFor="sell-check-px" className="mb-1 block text-[11px] text-muted">
                Entry Price
              </label>
              <input
                id="sell-check-px"
                type="number"
                step={100}
                value={checkBuyPx}
                onChange={(e) => setCheckBuyPx(Number(e.target.value))}
                className="w-full rounded-full border border-hairline bg-elevated px-3 py-2 font-mono text-xs text-ink tabular-nums"
              />
            </div>
            <div>
              <label htmlFor="sell-check-qty" className="mb-1 block text-[11px] text-muted">
                Shares
              </label>
              <input
                id="sell-check-qty"
                type="number"
                min={1}
                value={checkQty}
                onChange={(e) => setCheckQty(Number(e.target.value))}
                className="w-full rounded-full border border-hairline bg-elevated px-3 py-2 font-mono text-xs text-ink tabular-nums"
              />
            </div>
            <div>
              <label htmlFor="sell-check-days" className="mb-1 block text-[11px] text-muted">
                Days Held
              </label>
              <input
                id="sell-check-days"
                type="number"
                min={0}
                value={checkDays}
                onChange={(e) => setCheckDays(Number(e.target.value))}
                className="w-full rounded-full border border-hairline bg-elevated px-3 py-2 font-mono text-xs text-ink tabular-nums"
              />
            </div>
            <div className="col-span-2 flex items-end sm:col-span-1">
              <WaterButton
                tone="black"
                disabled={exitLoading}
                onClick={() => onCheckManualSell(checkSym, checkBuyPx, checkQty, checkDays)}
                className="w-full py-2 text-xs"
              >
                {exitLoading ? "…" : "Evaluate"}
              </WaterButton>
            </div>
          </div>

          {manualExitAdvice ? (
            <div className="rounded-2xl bg-elevated p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <strong className="text-ink">{manualExitAdvice.action_code.replace(/_/g, " ")}</strong>
                <span className="font-mono text-muted tabular-nums">
                  {formatVnd(manualExitAdvice.current_price_vnd)} ₫ (
                  {formatPct(manualExitAdvice.gross_pnl_pct, 2, true)})
                </span>
              </div>
              <div className="mt-1.5 font-mono text-[11px] text-muted tabular-nums">
                Stop {formatVnd(manualExitAdvice.trailing_stop_vnd)} ₫ · Target{" "}
                {formatVnd(manualExitAdvice.next_profit_target_vnd)} ₫
              </div>
            </div>
          ) : null}
        </div>
      </details>

      {futuresSignal || (panelMlSummary && panelMlSummary.total_panel_rows > 0) ? (
        <details>
          <summary className="text-xs font-semibold text-ink">
            <span>VN30F1M Futures &amp; ML Benchmarks</span>
            <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
              {panelMlSummary ? `${formatInt(panelMlSummary.total_panel_rows)} rows` : "OOS"}
            </span>
          </summary>

          <div className="space-y-4 p-4 text-xs">
            {futuresSignal ? (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-elevated p-3.5">
                <div className="font-mono tabular-nums">
                  <div className="font-sans text-xs font-semibold text-ink">
                    {futuresSignal.continuous_symbol} ({futuresSignal.krx_order_symbol})
                  </div>
                  <div className="mt-1 text-[11px] text-muted">
                    Entry {futuresSignal.entry_price.toFixed(1)} · TP1{" "}
                    {futuresSignal.tp1_lock_win_price.toFixed(1)} · SL{" "}
                    {futuresSignal.stop_loss_price.toFixed(1)} · Win{" "}
                    {futuresSignal.backtest_5d.win_rate_pct.toFixed(1)}%
                  </div>
                </div>
                <WaterButton
                  tone="ghost"
                  disabled={futuresLoading}
                  onClick={() => void loadFuturesSignal(true)}
                  className="px-3.5 py-1.5 text-[11px]"
                >
                  <RefreshCw className="h-3 w-3" aria-hidden="true" />
                  <span>Refresh</span>
                </WaterButton>
              </div>
            ) : null}

            {panelMlSummary && panelMlSummary.total_panel_rows > 0 ? (
              <div
                tabIndex={0}
                role="region"
                aria-label="Out-of-sample ML model comparison"
                className="table-wrapper rounded-2xl border border-hairline"
              >
                <table className="w-full text-left text-xs tabular-nums">
                  <thead>
                    <tr className="border-b border-hairline text-[11px] text-muted">
                      <th scope="col" className="px-3 py-2.5">Model</th>
                      <th scope="col" className="px-3 py-2.5 text-right">ROC-AUC</th>
                      <th scope="col" className="px-3 py-2.5 text-right">PR-AUC</th>
                      <th scope="col" className="px-3 py-2.5 text-right">Brier</th>
                      <th scope="col" className="px-3 py-2.5 text-right">Top Decile Win</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline font-mono text-[11px]">
                    {panelMlSummary.model_comparisons.map((mc) => (
                      <tr key={mc.model_name}>
                        <th scope="row" className="px-3 py-2 font-semibold text-ink">
                          {mc.model_name}
                        </th>
                        <td className="px-3 py-2 text-right text-ink">{mc.roc_auc.toFixed(4)}</td>
                        <td className="px-3 py-2 text-right text-ink">{mc.pr_auc.toFixed(4)}</td>
                        <td className="px-3 py-2 text-right text-muted">{mc.brier_score.toFixed(4)}</td>
                        <td className="px-3 py-2 text-right font-bold text-gain">
                          {mc.top_decile_win_rate_pct.toFixed(2)}%
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        </details>
      ) : null}
    </>
  );
}
