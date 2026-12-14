import { AlertTriangle, Check, ExternalLink, RefreshCw, X } from "lucide-react";
import type { AIAnalysisEnvelope, AlphaSignal, TradeProposal } from "../types/terminal";
import { formatInt, formatVnd } from "../utils/format";
import { CapsuleProgressRow, DonutRingGauge } from "./ui/BotanicalViz";
import { WaterButton } from "./ui/WaterButton";

interface SignalInspectorProps {
  signal: AlphaSignal | null;
  aiAnalysis: AIAnalysisEnvelope | null;
  aiLoading: boolean;
  proposals: TradeProposal[];
  onRunDeepAi: (forceRefresh: boolean) => void;
  onStageProposal: () => void;
  onApproveProposal: (proposalId: string) => void;
  onRejectProposal: (proposalId: string) => void;
}

const FACTOR_LABELS_EN: Record<string, string> = {
  mtf_trend: "Multi-EMA Trend",
  trend_alignment: "Multi-EMA Trend",
  breakout_slope: "EMA Slope & Breakout",
  ema_slope_breakout: "EMA Slope & Breakout",
  relative_volume: "Relative Volume",
  oscillator_divergence: "RSI / MACD Momentum",
  momentum_oscillators: "RSI / MACD Momentum",
  volatility_regime: "ATR Volatility",
  atr_volatility: "ATR Volatility",
  candle_structure: "Candle Structure",
};

export function SignalInspector({
  signal,
  aiAnalysis,
  aiLoading,
  proposals,
  onRunDeepAi,
  onStageProposal,
  onApproveProposal,
  onRejectProposal,
}: SignalInspectorProps) {
  const activeProposals = proposals.filter(
    (p) => p.status === "PENDING" || p.status === "VETOED_DOWNGRADED",
  );

  if (!signal) {
    return (
      <aside className="lumin-card flex h-full flex-col justify-center p-6 text-center text-xs text-muted">
        Select a ticker from the screener to inspect technical scores and AI news audit.
      </aside>
    );
  }

  const verdict = aiAnalysis?.verdict ?? null;
  const scoreVal = Math.min(100, Math.max(0, signal.conviction_score));

  return (
    <aside className="flex flex-col gap-4">
      <section className="lumin-card p-5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-ink">AI News Audit</h3>
          <WaterButton
            type="button"
            tone="lime"
            onClick={() => onRunDeepAi(true)}
            disabled={aiLoading}
            className="px-3 py-1 text-[11px] disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3 w-3 ${aiLoading ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>{verdict ? "Re-scan" : "Scan News"}</span>
          </WaterButton>
        </div>

        {verdict && aiAnalysis ? (
          <div className="mt-3.5 space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span
                className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                  verdict.decision === "APPROVE"
                    ? "bg-[var(--lumin-black)] text-[var(--lumin-lime)]"
                    : verdict.decision === "VETO"
                      ? "bg-loss/15 text-loss"
                      : "bg-warn/15 text-warn"
                }`}
              >
                {verdict.decision} · {verdict.ai_confidence}%
              </span>
              <span className="font-mono text-[10px] text-subtle tabular-nums">
                {aiAnalysis.provider} · {aiAnalysis.latency_ms.toFixed(0)}ms
              </span>
            </div>

            <p className="rounded-2xl bg-elevated p-3 text-[11px] leading-relaxed text-ink">
              {verdict.catalyst_summary}
            </p>

            {aiAnalysis.news_sources.length > 0 ? (
              <ul className="space-y-1.5 text-[11px]">
                {aiAnalysis.news_sources.slice(0, 3).map((n, idx) => (
                  <li
                    key={idx}
                    className="flex items-center justify-between gap-2 rounded-xl px-2 py-1 text-muted hover:bg-elevated hover:text-ink"
                  >
                    <span className="line-clamp-1">
                      [{n.source}] {n.title}
                    </span>
                    {n.url ? (
                      <a
                        href={n.url}
                        target="_blank"
                        rel="noreferrer"
                        aria-label={`Open article ${n.title}`}
                        className="flex-none text-ink"
                      >
                        <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                      </a>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : (
          <p className="mt-3 text-xs text-muted">
            Run an on-demand news audit for {signal.symbol}.
          </p>
        )}
      </section>

      <section className="lumin-card p-5">
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-sm font-semibold text-ink">Technical KPIs ({signal.symbol})</h3>
          <DonutRingGauge
            segments={[
              {
                id: "score",
                label: "Score",
                value: scoreVal,
                color: scoreVal >= 65 ? "#52bd78" : scoreVal >= 50 ? "#c48424" : "#c63e37",
              },
            ]}
            centerValue={scoreVal.toFixed(0)}
            centerLabel="/100"
            size={60}
            strokeWidth={7}
            showLegend={false}
          />
        </div>

        <div className="mt-3.5 space-y-2">
          {signal.factor_breakdown.map((f) => {
            const tone =
              f.normalized_score >= 70
                ? "forest"
                : f.normalized_score >= 55
                  ? "matcha"
                  : f.normalized_score >= 45
                    ? "warn"
                    : "loss";
            return (
              <CapsuleProgressRow
                key={f.factor_key}
                label={FACTOR_LABELS_EN[f.factor_key] ?? f.factor_key.replace(/_/g, " ")}
                pct={f.normalized_score}
                valueText={`${f.normalized_score.toFixed(0)}%`}
                tone={tone}
              />
            );
          })}
        </div>

        <WaterButton type="button" tone="black" onClick={onStageProposal} className="mt-4 w-full py-2.5">
          Stage Order Proposal (1.5% Risk)
        </WaterButton>
      </section>

      {activeProposals.length > 0 ? (
        <section className="lumin-card p-5">
          <h3 className="text-sm font-semibold text-ink">
            Pending Proposals ({activeProposals.length})
          </h3>
          <div className="mt-3 space-y-2.5">
            {activeProposals.map((prop) => (
              <div key={prop.proposal_id} className="rounded-2xl bg-elevated p-3 text-xs">
                <div className="flex items-center justify-between font-mono">
                  <span className="font-bold text-ink">
                    BUY {formatInt(prop.quantity)} {prop.symbol}
                  </span>
                  <span className="font-semibold text-ink tabular-nums">
                    @ {formatVnd(prop.entry_price_vnd)}
                  </span>
                </div>
                {prop.status === "VETOED_DOWNGRADED" ? (
                  <div className="mt-2 flex items-center gap-1.5 rounded-xl bg-warn/15 px-2.5 py-1 text-[10px] font-medium text-warn">
                    <AlertTriangle className="h-3.5 w-3.5 flex-none" aria-hidden="true" />
                    <span>AI Veto Warning</span>
                  </div>
                ) : null}
                <div className="mt-1.5 flex items-center justify-between font-mono text-[10px] text-muted tabular-nums">
                  <span>SL {formatVnd(prop.stop_loss_vnd)}</span>
                  <span>TP {formatVnd(prop.take_profit_vnd)}</span>
                </div>
                <div className="mt-2.5 grid grid-cols-2 gap-2">
                  <WaterButton
                    type="button"
                    tone="black"
                    onClick={() => onApproveProposal(prop.proposal_id)}
                    className="py-1.5 text-[11px]"
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Approve</span>
                  </WaterButton>
                  <WaterButton
                    type="button"
                    tone="danger"
                    onClick={() => onRejectProposal(prop.proposal_id)}
                    className="py-1.5 text-[11px]"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Reject</span>
                  </WaterButton>
                </div>
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </aside>
  );
}
