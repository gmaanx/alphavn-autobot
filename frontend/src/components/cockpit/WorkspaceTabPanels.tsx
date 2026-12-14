import { useRef } from "react";
import { BeginnerGuidedWorkspace } from "../BeginnerGuidedWorkspace";
import { ExecutionRiskWorkspace } from "../ExecutionRiskWorkspace";
import { QuantLabWorkspace } from "../QuantLabWorkspace";
import { TerminalWorkspace } from "../TerminalWorkspace";
import type {
  AIAnalysisEnvelope,
  AlphaSignal,
  AuditLogEntry,
  BacktestConfigPayload,
  BacktestReport,
  BeginnerAutopilotPlan,
  BrokerMode,
  ChartCandlePoint,
  ChartExecutionMarker,
  DNSEConnectionStatus,
  DNSEOtpType,
  DNSEStopOrderRecord,
  FinalOrderDecision,
  LiveAutoBotStatus,
  OrderRecord,
  PortfolioSummary,
  PositionExitAdvice,
  ReplayStatus,
  RiskConfigState,
  RiskProfileCode,
  ScannerOpportunity,
  SymbolMeta,
  SystemProfileEnvelope,
  TradeProposal,
  WorkspaceId,
} from "../../types/terminal";

interface WorkspaceTabPanelsProps {
  activeWorkspace: WorkspaceId;
  setActiveWorkspace: (ws: WorkspaceId) => void;
  symbols: SymbolMeta[];
  selectedSymbol: string;
  setSelectedSymbol: (sym: string) => void;
  timeframe: string;
  setTimeframe: (tf: string) => void;
  brokerMode: BrokerMode;
  dnseStatus: DNSEConnectionStatus | null;
  autoBotStatus: LiveAutoBotStatus | null;
  autoBotScanning: boolean;
  otpBusy: boolean;
  budgetVnd: number;
  riskProfile: RiskProfileCode;
  setRiskProfile: (p: RiskProfileCode) => void;
  allowOddLot: boolean;
  setAllowOddLot: (v: boolean) => void;
  isLiveMode: boolean;
  budgetDecision: FinalOrderDecision | null;
  autopilotPlan: BeginnerAutopilotPlan | null;
  decisionLoading: boolean;
  manualExitAdvice: PositionExitAdvice | null;
  exitLoading: boolean;
  candles: ChartCandlePoint[];
  markers: ChartExecutionMarker[];
  signal: AlphaSignal | null;
  aiAnalysis: AIAnalysisEnvelope | null;
  aiLoading: boolean;
  opportunities: ScannerOpportunity[];
  scannerLoading: boolean;
  portfolio: PortfolioSummary | null;
  systemProfile?: SystemProfileEnvelope | null;
  riskConfig: RiskConfigState | null;
  ntfyTopicUrl: string;
  proposals: TradeProposal[];
  orders: OrderRecord[];
  stopOrders: DNSEStopOrderRecord[];
  auditLogs: AuditLogEntry[];
  replay: ReplayStatus | null;
  backtestReport: BacktestReport | null;
  backtestLoading: boolean;
  showEma: boolean;
  setShowEma: (fn: (v: boolean) => boolean) => void;
  showAtrStop: boolean;
  setShowAtrStop: (fn: (v: boolean) => boolean) => void;
  showMarkers: boolean;
  setShowMarkers: (fn: (v: boolean) => boolean) => void;
  handleBudgetChange: (nextVal: number) => void;
  handleSyncPaperWallet: () => Promise<void>;
  handleRefreshLiveAccount: () => Promise<void>;
  handleToggleAutoBot: (enabled: boolean) => Promise<void>;
  handleRunAutoBotNow: () => Promise<void>;
  handleSendSampleNtfy: () => Promise<void>;
  handleVerifyDnseOtp: (passcode: string, otpType: DNSEOtpType) => Promise<void>;
  handleRequestEmailOtp: () => Promise<void>;
  handleRequestSmartOtpHandoff: () => Promise<void>;
  handleSwitchBrokerMode: (mode: BrokerMode) => Promise<void>;
  handleBuyDirect: (sym: string, qty: number, priceVnd: number, sl: number, tp: number) => void;
  handleSellHolding: (sym: string, qty: number, priceVnd: number, oddLot: boolean) => void;
  handleCheckManualSell: (sym: string, buyPrice: number, qty: number, daysHeld: number) => Promise<void>;
  handleJumpPracticeWave: (sym: string) => Promise<void>;
  handleReplayAction: (
    action: "start" | "pause" | "resume" | "stop" | "step" | "speed",
    opts?: { symbol?: string; timeframe?: string; speed?: number },
  ) => Promise<void>;
  handleExitPracticeMode: () => Promise<void>;
  handleExecuteRecommendedOrder: (qty: number) => void;
  refreshScanner: () => Promise<void>;
  handleRunDeepAi: (force: boolean) => Promise<void>;
  handleStageProposal: () => Promise<void>;
  handleApproveProposal: (id: string) => Promise<void>;
  handleRejectProposal: (id: string) => Promise<void>;
  handleRunBacktest: (cfg: BacktestConfigPayload) => Promise<void>;
  handleCancelLiveOrder: (id: string) => Promise<void>;
  handleArmServerStopLoss: (sym: string, qty: number, px: number) => Promise<void>;
  handleCancelStopOrder: (id: string) => Promise<void>;
  handleUpdateRisk: (patch: Partial<RiskConfigState> & { ntfy_topic_url?: string }) => Promise<void>;
  handleTestNtfy: (url: string) => Promise<void>;
  openKillModal: () => void;
  openResetModal: () => void;
}

const WORKSPACE_ORDER: WorkspaceId[] = ["beginner", "terminal", "quantlab", "execution"];

export function WorkspaceTabPanels(props: WorkspaceTabPanelsProps) {
  const { activeWorkspace } = props;
  const prevWorkspaceRef = useRef<WorkspaceId>(activeWorkspace);
  const directionRef = useRef<"none" | "forward" | "backward">("none");

  if (prevWorkspaceRef.current !== activeWorkspace) {
    const prevIdx = WORKSPACE_ORDER.indexOf(prevWorkspaceRef.current);
    const nextIdx = WORKSPACE_ORDER.indexOf(activeWorkspace);
    directionRef.current = nextIdx >= prevIdx ? "forward" : "backward";
    prevWorkspaceRef.current = activeWorkspace;
  }

  const panelMotionClass =
    directionRef.current === "forward"
      ? "workspace-panel-enter-forward"
      : directionRef.current === "backward"
        ? "workspace-panel-enter-backward"
        : "";

  return (
    <main className="lumin-frame py-6 sm:py-8">
      <div
        role="tabpanel"
        aria-labelledby="tab-beginner"
        hidden={activeWorkspace !== "beginner"}
        className={activeWorkspace === "beginner" ? panelMotionClass : undefined}
      >
        {activeWorkspace === "beginner" ? (
          <BeginnerGuidedWorkspace
            plan={props.autopilotPlan}
            loading={props.decisionLoading}
            brokerMode={props.brokerMode}
            dnseStatus={props.dnseStatus}
            autoBotStatus={props.autoBotStatus}
            autoBotScanning={props.autoBotScanning}
            otpBusy={props.otpBusy}
            budgetVnd={props.budgetVnd}
            riskProfile={props.riskProfile}
            portfolio={props.portfolio}
            systemProfile={props.systemProfile}
            replay={props.replay}
            symbols={props.symbols}
            manualExitAdvice={props.manualExitAdvice}
            exitLoading={props.exitLoading}
            onChangeBudget={props.handleBudgetChange}
            onChangeRiskProfile={props.setRiskProfile}
            onSyncPaperWallet={() => void props.handleSyncPaperWallet()}
            onRefreshLiveAccount={() => void props.handleRefreshLiveAccount()}
            onToggleAutoBot={(en) => void props.handleToggleAutoBot(en)}
            onRunAutoBotNow={() => void props.handleRunAutoBotNow()}
            onSendSampleNtfy={() => void props.handleSendSampleNtfy()}
            onVerifyDnseOtp={props.handleVerifyDnseOtp}
            onRequestEmailOtp={props.handleRequestEmailOtp}
            onRequestSmartOtpHandoff={props.handleRequestSmartOtpHandoff}
            onSwitchBrokerMode={(m) => void props.handleSwitchBrokerMode(m)}
            onBuyRecommended={props.handleBuyDirect}
            onSellPosition={(sym, qty, px) => props.handleSellHolding(sym, qty, px, true)}
            onCheckManualSell={(sym, bpx, qty, days) => void props.handleCheckManualSell(sym, bpx, qty, days)}
            onJumpPracticeWave={(sym) => void props.handleJumpPracticeWave(sym)}
            onStepPracticeDay={() => void props.handleReplayAction("step")}
            onExitPracticeMode={() => void props.handleExitPracticeMode()}
            onOpenProChart={(sym) => {
              props.setSelectedSymbol(sym);
              props.setActiveWorkspace("terminal");
            }}
            onOpenOrders={() => props.setActiveWorkspace("execution")}
          />
        ) : null}
      </div>

      <div
        role="tabpanel"
        aria-labelledby="tab-terminal"
        hidden={activeWorkspace !== "terminal"}
        className={activeWorkspace === "terminal" ? panelMotionClass : undefined}
      >
        {activeWorkspace === "terminal" ? (
          <TerminalWorkspace
            symbols={props.symbols}
            selectedSymbol={props.selectedSymbol}
            timeframe={props.timeframe}
            candles={props.candles}
            markers={props.markers}
            signal={props.signal}
            aiAnalysis={props.aiAnalysis}
            aiLoading={props.aiLoading}
            opportunities={props.opportunities}
            scannerLoading={props.scannerLoading}
            proposals={props.proposals}
            replay={props.replay}
            showEma={props.showEma}
            showAtrStop={props.showAtrStop}
            showMarkers={props.showMarkers}
            budgetVnd={props.budgetVnd}
            riskProfile={props.riskProfile}
            allowOddLot={props.allowOddLot}
            isLiveMode={props.isLiveMode}
            budgetDecision={props.budgetDecision}
            decisionLoading={props.decisionLoading}
            paperCashVnd={props.portfolio?.cash_vnd ?? null}
            onChangeBudget={props.handleBudgetChange}
            onChangeRiskProfile={props.setRiskProfile}
            onToggleOddLot={props.setAllowOddLot}
            onSyncPaperWallet={() => void props.handleSyncPaperWallet()}
            onExecuteRecommendedOrder={props.handleExecuteRecommendedOrder}
            onSelectSymbol={props.setSelectedSymbol}
            onSelectTimeframe={props.setTimeframe}
            onToggleEma={() => props.setShowEma((v) => !v)}
            onToggleAtrStop={() => props.setShowAtrStop((v) => !v)}
            onToggleMarkers={() => props.setShowMarkers((v) => !v)}
            onRefreshScanner={() => void props.refreshScanner()}
            onRunDeepAi={(force) => void props.handleRunDeepAi(force)}
            onStageProposal={() => void props.handleStageProposal()}
            onApproveProposal={(id) => void props.handleApproveProposal(id)}
            onRejectProposal={(id) => void props.handleRejectProposal(id)}
            onReplayAction={(action, speed) =>
              void props.handleReplayAction(action, speed !== undefined ? { speed } : undefined)
            }
          />
        ) : null}
      </div>

      <div
        role="tabpanel"
        aria-labelledby="tab-quantlab"
        hidden={activeWorkspace !== "quantlab"}
        className={activeWorkspace === "quantlab" ? panelMotionClass : undefined}
      >
        {activeWorkspace === "quantlab" ? (
          <QuantLabWorkspace
            report={props.backtestReport}
            loading={props.backtestLoading}
            onRunBacktest={(cfg) => void props.handleRunBacktest(cfg)}
          />
        ) : null}
      </div>

      <div
        role="tabpanel"
        aria-labelledby="tab-execution"
        hidden={activeWorkspace !== "execution"}
        className={activeWorkspace === "execution" ? panelMotionClass : undefined}
      >
        {activeWorkspace === "execution" ? (
          <ExecutionRiskWorkspace
            brokerMode={props.brokerMode}
            dnseStatus={props.dnseStatus}
            portfolio={props.portfolio}
            riskConfig={props.riskConfig}
            orders={props.orders}
            stopOrders={props.stopOrders}
            auditLogs={props.auditLogs}
            replay={props.replay}
            ntfyTopicUrl={props.ntfyTopicUrl}
            onSwitchBrokerMode={(m) => void props.handleSwitchBrokerMode(m)}
            onRefreshLiveAccount={() => void props.handleRefreshLiveAccount()}
            onCancelLiveOrder={(id) => void props.handleCancelLiveOrder(id)}
            onArmServerStopLoss={(sym, qty, px) => void props.handleArmServerStopLoss(sym, qty, px)}
            onCancelStopOrder={(id) => void props.handleCancelStopOrder(id)}
            onUpdateRisk={(patch) => void props.handleUpdateRisk(patch)}
            onTestNtfy={(url) => void props.handleTestNtfy(url)}
            onOpenKillDialog={props.openKillModal}
            onOpenResetDialog={props.openResetModal}
            onSellHolding={props.handleSellHolding}
            onReplayControl={(action, opts) => void props.handleReplayAction(action, opts)}
          />
        ) : null}
      </div>
    </main>
  );
}
