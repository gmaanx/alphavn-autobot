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

  return (
    <div className="space-y-4">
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

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="flex flex-col gap-4 lg:col-span-8 xl:col-span-9">
          <section className="bento-card overflow-hidden">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-5 py-3.5">
              <div className="flex flex-wrap items-center gap-2.5">
                <h2 className="text-base font-bold text-ink">Biểu đồ nến</h2>
                <label htmlFor="terminal-symbol-select" className="sr-only">
                  Chọn mã cổ phiếu
                </label>
                <select
                  id="terminal-symbol-select"
                  value={selectedSymbol}
                  onChange={(e) => onSelectSymbol(e.target.value)}
                  className="rounded-full border border-hairline bg-elevated px-3.5 py-1.5 font-mono text-xs font-bold text-ink"
                >
                  {symbols.map((s) => (
                    <option key={s.symbol} value={s.symbol}>
                      {s.symbol} · {s.exchange} ({s.sector})
                    </option>
                  ))}
                </select>

                <div className="flex rounded-full border border-hairline bg-elevated p-0.5">
                  {(
                    [
                      { id: "1D", label: "Ngày (1D)" },
                      { id: "15m", label: "15 Phút" },
                    ] as const
                  ).map((tf) => (
                    <button
                      key={tf.id}
                      type="button"
                      onClick={() => onSelectTimeframe(tf.id)}
                      className={`rounded-full px-3 py-1 font-mono text-xs transition-colors ${
                        timeframe === tf.id
                          ? "bg-[#2f4f35] font-semibold text-[#c5ed82]"
                          : "text-muted hover:text-ink"
                      }`}
                    >
                      {tf.label}
                    </button>
                  ))}
                </div>

                {lastCandle ? (
                  <div className="hidden items-center gap-3 pl-1 font-mono text-[11px] text-muted tabular-nums xl:flex">
                    <span>Mở {formatVnd(lastCandle.open)}</span>
                    <span>Cao {formatVnd(lastCandle.high)}</span>
                    <span>Thấp {formatVnd(lastCandle.low)}</span>
                    <span className="rounded-full bg-[#eef5e6] px-2.5 py-0.5 font-bold text-gain">
                      Đóng {formatVnd(lastCandle.close)}
                    </span>
                  </div>
                ) : null}
              </div>

              <div className="flex flex-wrap items-center gap-3 text-xs">
                <div className="flex items-center gap-3 text-[11px] text-muted">
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input type="checkbox" checked={showEma} onChange={onToggleEma} />
                    <span>EMA 20/50</span>
                  </label>
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input type="checkbox" checked={showAtrStop} onChange={onToggleAtrStop} />
                    <span>ATR Stop</span>
                  </label>
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input type="checkbox" checked={showMarkers} onChange={onToggleMarkers} />
                    <span>Điểm khớp</span>
                  </label>
                </div>

                <div className="flex items-center gap-1.5 border-l border-hairline pl-3">
                  {replayActive ? (
                    <button
                      type="button"
                      onClick={() => onReplayAction("pause")}
                      aria-label="Tạm dừng phát lại"
                      className="flex items-center gap-1 rounded-full border border-warn/45 bg-warn/15 px-3 py-1 font-mono text-[11px] font-semibold text-warn"
                    >
                      <Pause className="h-3 w-3" aria-hidden="true" />
                      <span>Tạm dừng</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onReplayAction(replay?.paused ? "resume" : "start")}
                      aria-label="Bắt đầu phát lại lịch sử"
                      title="Tua lại các phiên trong quá khứ để luyện tập bắt sóng ngoài giờ giao dịch"
                      className="botanical-pill-lime action-button py-1 text-[11px]"
                    >
                      <Play className="h-3 w-3" aria-hidden="true" />
                      <span>Phát lại</span>
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onReplayAction("step")}
                    aria-label="Qua 1 nến tiếp theo"
                    title="Nhích từng cây nến một để xem quyết định của AI thay đổi thế nào"
                    className="botanical-pill-ghost action-button py-1 text-[11px]"
                  >
                    <SkipForward className="h-3 w-3" aria-hidden="true" />
                    <span>+1 Nến</span>
                  </button>
                  {replay?.running || replay?.paused ? (
                    <button
                      type="button"
                      onClick={() => onReplayAction("stop")}
                      aria-label="Dừng phát lại"
                      className="botanical-pill-ghost action-button px-2 py-1 text-[11px] text-muted hover:text-loss"
                    >
                      <Square className="h-3 w-3" aria-hidden="true" />
                    </button>
                  ) : null}
                  <select
                    aria-label="Tốc độ phát lại"
                    value={String(replay?.speed_multiplier ?? 2)}
                    onChange={(e) => onReplayAction("speed", Number(e.target.value))}
                    className="rounded-full border border-hairline bg-elevated px-2.5 py-1 font-mono text-[11px] text-muted"
                  >
                    <option value="1">1x</option>
                    <option value="2">2x</option>
                    <option value="5">5x</option>
                    <option value="10">10x</option>
                  </select>
                </div>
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

        <div className="lg:col-span-4 xl:col-span-3">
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
