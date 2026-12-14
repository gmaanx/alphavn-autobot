import { Pause, Play, SkipForward, Square } from "lucide-react";
import type {
  AIAnalysisEnvelope,
  AlphaSignal,
  ChartCandlePoint,
  ChartExecutionMarker,
  FinalOrderDecision,
  ReplayStatus,
  RiskProfileCode,
  ScannerOpportunity,
  SymbolMeta,
  TradeProposal,
} from "../types/terminal";
import { formatVnd } from "../utils/format";
import { BudgetDecisionPanel } from "./BudgetDecisionPanel";
import { CandlestickChart } from "./CandlestickChart";
import { OpportunityScanner } from "./OpportunityScanner";
import { SignalInspector } from "./SignalInspector";
import { LuminSelect } from "./ui/LuminSelect";
import { WaterButton } from "./ui/WaterButton";

interface TerminalWorkspaceProps {
  symbols: SymbolMeta[];
  selectedSymbol: string;
  timeframe: string;
  candles: ChartCandlePoint[];
  markers: ChartExecutionMarker[];
  signal: AlphaSignal | null;
  aiAnalysis: AIAnalysisEnvelope | null;
  aiLoading: boolean;
  opportunities: ScannerOpportunity[];
  scannerLoading: boolean;
  proposals: TradeProposal[];
  replay: ReplayStatus | null;
  showEma: boolean;
  showAtrStop: boolean;
  showMarkers: boolean;
  budgetVnd: number;
  riskProfile: RiskProfileCode;
  allowOddLot: boolean;
  isLiveMode: boolean;
  budgetDecision: FinalOrderDecision | null;
  decisionLoading: boolean;
  paperCashVnd: number | null;
  onChangeBudget: (val: number) => void;
  onChangeRiskProfile: (profile: RiskProfileCode) => void;
  onToggleOddLot: (allow: boolean) => void;
  onSyncPaperWallet: () => void;
  onExecuteRecommendedOrder: (qty: number) => void;
  onSelectSymbol: (sym: string) => void;
  onSelectTimeframe: (tf: string) => void;
  onToggleEma: () => void;
  onToggleAtrStop: () => void;
  onToggleMarkers: () => void;
  onRefreshScanner: () => void;
  onRunDeepAi: (forceRefresh: boolean) => void;
  onStageProposal: () => void;
  onApproveProposal: (id: string) => void;
  onRejectProposal: (id: string) => void;
  onReplayAction: (
    action: "start" | "pause" | "resume" | "stop" | "step" | "speed",
    speed?: number,
  ) => void;
}

export function TerminalWorkspace({
  symbols,
  selectedSymbol,
  timeframe,
  candles,
  markers,
  signal,
  aiAnalysis,
  aiLoading,
  opportunities,
  scannerLoading,
  proposals,
  replay,
  showEma,
  showAtrStop,
  showMarkers,
  budgetVnd,
  riskProfile,
  allowOddLot,
  isLiveMode,
  budgetDecision,
  decisionLoading,
  paperCashVnd,
  onChangeBudget,
  onChangeRiskProfile,
  onToggleOddLot,
  onSyncPaperWallet,
  onExecuteRecommendedOrder,
  onSelectSymbol,
  onSelectTimeframe,
  onToggleEma,
  onToggleAtrStop,
  onToggleMarkers,
  onRefreshScanner,
  onRunDeepAi,
  onStageProposal,
  onApproveProposal,
  onRejectProposal,
  onReplayAction,
}: TerminalWorkspaceProps) {
  const lastCandle = candles[candles.length - 1];
  const replayActive = Boolean(replay?.running && !replay?.paused);
  const symbolOptions = symbols.map((s) => ({
    value: s.symbol,
    label: s.symbol,
    badge: s.exchange,
  }));

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-medium tracking-tight text-ink sm:text-[2rem]">Markets</h1>

        <div className="flex flex-wrap items-center gap-2">
          <LuminSelect
            id="terminal-symbol-select"
            ariaLabel="Select ticker"
            value={selectedSymbol}
            options={symbolOptions}
            onChange={onSelectSymbol}
            searchable
            searchPlaceholder="Search ticker…"
            className="w-40"
          />

          <div className="flex rounded-full border border-hairline bg-panel p-0.5">
            {(
              [
                { id: "1D", label: "1D" },
                { id: "15m", label: "15m" },
              ] as const
            ).map((tf) => (
              <button
                key={tf.id}
                type="button"
                onClick={() => onSelectTimeframe(tf.id)}
                className={`rounded-full px-3 py-1 font-mono text-xs font-semibold transition-colors ${
                  timeframe === tf.id
                    ? "bg-[var(--lumin-black)] text-white"
                    : "text-muted hover:text-ink"
                }`}
              >
                {tf.label}
              </button>
            ))}
          </div>

          {replayActive ? (
            <WaterButton type="button" tone="ghost" onClick={() => onReplayAction("pause")}>
              <Pause className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Pause</span>
            </WaterButton>
          ) : (
            <WaterButton
              type="button"
              tone="lime"
              onClick={() => onReplayAction(replay?.paused ? "resume" : "start")}
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Replay</span>
            </WaterButton>
          )}

          {replay?.running || replay?.paused ? (
            <>
              <WaterButton type="button" tone="ghost" onClick={() => onReplayAction("step")}>
                <SkipForward className="h-3.5 w-3.5" aria-hidden="true" />
                <span>+1</span>
              </WaterButton>
              <button
                type="button"
                onClick={() => onReplayAction("stop")}
                aria-label="Stop replay"
                className="lumin-icon-btn"
              >
                <Square className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </>
          ) : null}
        </div>
      </div>

      <BudgetDecisionPanel
        budgetVnd={budgetVnd}
        riskProfile={riskProfile}
        allowOddLot={allowOddLot}
        isLiveMode={isLiveMode}
        decision={budgetDecision}
        loading={decisionLoading}
        paperCashVnd={paperCashVnd}
        onChangeBudget={onChangeBudget}
        onChangeRiskProfile={onChangeRiskProfile}
        onToggleOddLot={onToggleOddLot}
        onSyncPaperWallet={onSyncPaperWallet}
        onSelectSymbol={onSelectSymbol}
        onExecuteRecommendedOrder={onExecuteRecommendedOrder}
      />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="flex min-w-0 flex-col gap-5 lg:col-span-8 xl:col-span-9">
          <section className="lumin-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-5 py-3.5">
              <div className="flex flex-wrap items-center gap-3">
                <h2 className="font-mono text-base font-bold text-ink">{selectedSymbol}</h2>
                {lastCandle ? (
                  <div className="flex flex-wrap items-center gap-3 font-mono text-xs text-muted tabular-nums">
                    <span>O {formatVnd(lastCandle.open)}</span>
                    <span>H {formatVnd(lastCandle.high)}</span>
                    <span>L {formatVnd(lastCandle.low)}</span>
                    <span className="rounded-full bg-elevated px-2.5 py-0.5 font-semibold text-ink">
                      C {formatVnd(lastCandle.close)}
                    </span>
                  </div>
                ) : null}
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <button
                  type="button"
                  onClick={onToggleEma}
                  className={`rounded-full px-3 py-1 font-mono text-[11px] font-semibold transition-colors ${
                    showEma
                      ? "bg-[var(--lumin-black)] text-white"
                      : "bg-elevated text-muted hover:text-ink"
                  }`}
                >
                  EMA 20/50
                </button>
                <button
                  type="button"
                  onClick={onToggleAtrStop}
                  className={`rounded-full px-3 py-1 font-mono text-[11px] font-semibold transition-colors ${
                    showAtrStop
                      ? "bg-[var(--lumin-black)] text-white"
                      : "bg-elevated text-muted hover:text-ink"
                  }`}
                >
                  ATR Stop
                </button>
                <button
                  type="button"
                  onClick={onToggleMarkers}
                  className={`rounded-full px-3 py-1 font-mono text-[11px] font-semibold transition-colors ${
                    showMarkers
                      ? "bg-[var(--lumin-black)] text-white"
                      : "bg-elevated text-muted hover:text-ink"
                  }`}
                >
                  Fills
                </button>
              </div>
            </div>

            <div className="p-2">
              <CandlestickChart
                candles={candles}
                markers={markers}
                showEma={showEma}
                showAtrStop={showAtrStop}
                showMarkers={showMarkers}
              />
            </div>
          </section>

          <OpportunityScanner
            opportunities={opportunities}
            selectedSymbol={selectedSymbol}
            loading={scannerLoading}
            onSelectSymbol={onSelectSymbol}
            onRefresh={onRefreshScanner}
          />
        </div>

        <div className="min-w-0 lg:col-span-4 xl:col-span-3">
          <SignalInspector
            signal={signal}
            aiAnalysis={aiAnalysis}
            aiLoading={aiLoading}
            proposals={proposals}
            onRunDeepAi={onRunDeepAi}
            onStageProposal={onStageProposal}
            onApproveProposal={onApproveProposal}
            onRejectProposal={onRejectProposal}
          />
        </div>
      </div>
    </div>
  );
}
