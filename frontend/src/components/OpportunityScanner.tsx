import { RefreshCw } from "lucide-react";
import type { ScannerOpportunity } from "../types/terminal";
import { formatPct, formatVnd } from "../utils/format";
import { WaterButton } from "./ui/WaterButton";

interface OpportunityScannerProps {
  opportunities: ScannerOpportunity[];
  selectedSymbol: string;
  loading: boolean;
  onSelectSymbol: (symbol: string) => void;
  onRefresh: () => void;
}

function actionLabelEn(action: "BUY" | "HOLD" | "AVOID"): string {
  if (action === "BUY") return "Buy";
  if (action === "HOLD") return "Watch";
  return "Avoid";
}

function aiDecisionLabelEn(dec: string): string {
  if (dec === "APPROVE") return "Approved";
  if (dec === "VETO") return "Vetoed";
  return "Wait";
}

export function OpportunityScanner({
  opportunities,
  selectedSymbol,
  loading,
  onSelectSymbol,
  onRefresh,
}: OpportunityScannerProps) {
  return (
    <section className="lumin-card flex flex-col overflow-hidden">
      <div className="flex items-center justify-between gap-3 border-b border-hairline px-5 py-4">
        <h2 className="text-base font-semibold text-ink">
          Market Screener{" "}
          <span className="font-mono text-xs font-normal text-muted">({opportunities.length})</span>
        </h2>
        <WaterButton
          type="button"
          tone="ghost"
          onClick={onRefresh}
          disabled={loading}
          aria-label="Refresh screener"
          className="py-1.5 text-xs disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>Refresh</span>
        </WaterButton>
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-label="Stock opportunity screener"
        className="table-wrapper max-h-[380px]"
      >
        <table className="text-left text-xs">
          <thead>
            <tr className="border-b border-hairline text-[11px] font-medium text-muted">
              <th scope="col" className="px-4 py-3">Ticker</th>
              <th scope="col" className="px-2.5 py-3">Board</th>
              <th scope="col" className="px-2.5 py-3 text-right">Price</th>
              <th scope="col" className="px-2.5 py-3 text-right">100 Lot</th>
              <th scope="col" className="px-2.5 py-3 text-right">Change</th>
              <th scope="col" className="px-3 py-3">Score</th>
              <th scope="col" className="px-2.5 py-3 text-right">AI Prob</th>
              <th scope="col" className="px-2.5 py-3 text-right">R/R</th>
              <th scope="col" className="px-2.5 py-3 text-center">Signal</th>
              <th scope="col" className="px-4 py-3 text-center">News AI</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-hairline">
            {opportunities.map((item, idx) => {
              const isSelected = item.symbol === selectedSymbol;
              const isTopHighlight =
                isSelected || (idx === 0 && !opportunities.some((o) => o.symbol === selectedSymbol));
              const aiDecision = item.ai_analysis?.verdict.decision ?? null;
              const lot100Price = item.entry_price_vnd * 100;
              return (
                <tr
                  key={item.symbol}
                  onClick={() => onSelectSymbol(item.symbol)}
                  className={`cursor-pointer transition-colors ${
                    isTopHighlight ? "editorial-table-row-top" : ""
                  }`}
                >
                  <th scope="row" className="px-4 py-2.5 font-mono font-bold text-ink">
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-grid h-5 w-5 flex-none place-items-center rounded-full text-[10px] font-bold ${
                          isTopHighlight
                            ? "bg-[var(--lumin-lime)] text-[var(--lumin-lime-ink)]"
                            : "bg-elevated text-muted"
                        }`}
                      >
                        {idx + 1}
                      </span>
                      <span>{item.symbol}</span>
                    </div>
                  </th>
                  <td
                    className={`px-2.5 py-2.5 font-mono text-[11px] ${
                      isTopHighlight ? "row-top-muted" : "text-muted"
                    }`}
                  >
                    {item.exchange}
                  </td>
                  <td className="px-2.5 py-2.5 text-right font-mono font-semibold text-ink tabular-nums">
                    {formatVnd(item.entry_price_vnd)}
                  </td>
                  <td
                    className={`px-2.5 py-2.5 text-right font-mono text-[11px] tabular-nums ${
                      isTopHighlight ? "row-top-muted" : "text-muted"
                    }`}
                  >
                    {(lot100Price / 1_000_000).toFixed(2)}M
                  </td>
                  <td
                    className={`px-2.5 py-2.5 text-right font-mono font-semibold tabular-nums ${
                      isTopHighlight
                        ? "row-top-lime"
                        : item.change_pct > 0
                          ? "text-gain"
                          : item.change_pct < 0
                            ? "text-loss"
                            : "text-muted"
                    }`}
                  >
                    {formatPct(item.change_pct, 2, true)}
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex items-center gap-2">
                      <div
                        className={`h-1.5 w-16 overflow-hidden rounded-full ${
                          isTopHighlight ? "bg-white/20" : "bg-elevated"
                        }`}
                      >
                        <div
                          className={`h-full rounded-full ${
                            isTopHighlight
                              ? "bg-[var(--lumin-lime)]"
                              : item.conviction_score >= 70
                                ? "bg-ink"
                                : item.conviction_score >= 55
                                  ? "bg-warn"
                                  : "bg-subtle"
                          }`}
                          style={{
                            width: `${Math.min(100, Math.max(0, item.conviction_score))}%`,
                          }}
                        />
                      </div>
                      <span className="font-mono text-xs font-bold tabular-nums">
                        {item.conviction_score.toFixed(1)}
                      </span>
                    </div>
                  </td>
                  <td
                    className={`px-2.5 py-2.5 text-right font-mono tabular-nums ${
                      isTopHighlight ? "row-top-muted" : "text-muted"
                    }`}
                  >
                    {(item.ml_probability * 100).toFixed(0)}%
                  </td>
                  <td className="px-2.5 py-2.5 text-right font-mono tabular-nums">
                    1:{item.risk_reward_ratio.toFixed(1)}
                  </td>
                  <td className="px-2.5 py-2.5 text-center">
                    <span
                      className={`inline-block rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                        isTopHighlight
                          ? "bg-[var(--lumin-lime)] text-[var(--lumin-lime-ink)]"
                          : item.action === "BUY"
                            ? "bg-gain/15 text-gain"
                            : item.action === "HOLD"
                              ? "bg-elevated text-muted"
                              : "bg-loss/15 text-loss"
                      }`}
                    >
                      {actionLabelEn(item.action)}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-center">
                    {aiDecision ? (
                      <span
                        className={`inline-block rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                          isTopHighlight
                            ? "bg-white/15 text-white"
                            : aiDecision === "APPROVE"
                              ? "bg-[var(--lumin-black)] text-[var(--lumin-lime)]"
                              : aiDecision === "VETO"
                                ? "bg-loss/15 text-loss"
                                : "bg-warn/15 text-warn"
                        }`}
                      >
                        {aiDecisionLabelEn(aiDecision)}
                      </span>
                    ) : (
                      <span
                        className={`font-mono text-[10px] ${
                          isTopHighlight ? "row-top-muted" : "text-subtle"
                        }`}
                      >
                        —
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
