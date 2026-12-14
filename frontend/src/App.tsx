import { useCallback, useEffect, useRef, useState } from "react";
import { HeaderBar } from "./components/HeaderBar";
import { LoginGate } from "./components/LoginGate";
import { WorkspaceTabPanels } from "./components/cockpit/WorkspaceTabPanels";
import { terminalApi } from "./services/api";
import { AppConfirmDialog, type ConfirmModalKind, type StagedLiveOrder } from "./components/cockpit/AppConfirmDialog";
import { SetupSettingsModal } from "./components/cockpit/SetupSettingsModal";
import { useTerminalStreamEffect } from "./components/cockpit/useTerminalStreamEffect";
import { formatVnd } from "./utils/format";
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
} from "./types/terminal";


function readInitialBudget(): number {
  try {
    const saved = window.localStorage.getItem("alphavn_budget_vnd");
    const parsed = saved ? Number(saved) : 20_000_000;
    return Number.isFinite(parsed) && parsed >= 10_000 ? parsed : 20_000_000;
  } catch {
    return 20_000_000;
  }
}

export function App() {
  const [authChecked, setAuthChecked] = useState(false);
  const [authRequired, setAuthRequired] = useState(false);
  const [authenticated, setAuthenticated] = useState(true);

  const [activeWorkspace, setActiveWorkspace] = useState<WorkspaceId>("beginner");
  const [symbols, setSymbols] = useState<SymbolMeta[]>([]);
  const [selectedSymbol, setSelectedSymbol] = useState("HPG");
  const [timeframe, setTimeframe] = useState("1D");

  const [brokerMode, setBrokerMode] = useState<BrokerMode>("DNSE_LIGHTSPEED_V2");
  const [dnseStatus, setDnseStatus] = useState<DNSEConnectionStatus | null>(null);
  const [autoBotStatus, setAutoBotStatus] = useState<LiveAutoBotStatus | null>(null);
  const [autoBotScanning, setAutoBotScanning] = useState<boolean>(false);
  const [otpBusy, setOtpBusy] = useState<boolean>(false);

  const [budgetVnd, setBudgetVnd] = useState<number>(readInitialBudget);
  const [riskProfile, setRiskProfile] = useState<RiskProfileCode>("SAN_SONG_MANH_BAO");
  const [allowOddLot, setAllowOddLot] = useState<boolean>(true);
  const [budgetDecision, setBudgetDecision] = useState<FinalOrderDecision | null>(null);
  const [autopilotPlan, setAutopilotPlan] = useState<BeginnerAutopilotPlan | null>(null);
  const [decisionLoading, setDecisionLoading] = useState<boolean>(false);
  const [manualExitAdvice, setManualExitAdvice] = useState<PositionExitAdvice | null>(null);
  const [exitLoading, setExitLoading] = useState<boolean>(false);

  const [candles, setCandles] = useState<ChartCandlePoint[]>([]);
  const [markers, setMarkers] = useState<ChartExecutionMarker[]>([]);
  const [signal, setSignal] = useState<AlphaSignal | null>(null);
  const [aiAnalysis, setAiAnalysis] = useState<AIAnalysisEnvelope | null>(null);
  const [aiLoading, setAiLoading] = useState(false);

  const [opportunities, setOpportunities] = useState<ScannerOpportunity[]>([]);
  const [scannerLoading, setScannerLoading] = useState(false);

  const [portfolio, setPortfolio] = useState<PortfolioSummary | null>(null);
  const [riskConfig, setRiskConfig] = useState<RiskConfigState | null>(null);
  const [ntfyTopicUrl, setNtfyTopicUrl] = useState("");
  const [proposals, setProposals] = useState<TradeProposal[]>([]);
  const [orders, setOrders] = useState<OrderRecord[]>([]);
  const [stopOrders, setStopOrders] = useState<DNSEStopOrderRecord[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [replay, setReplay] = useState<ReplayStatus | null>(null);

  const [backtestReport, setBacktestReport] = useState<BacktestReport | null>(null);
  const [backtestLoading, setBacktestLoading] = useState(false);

  const [showEma, setShowEma] = useState(true);
  const [showAtrStop, setShowAtrStop] = useState(true);
  const [showMarkers, setShowMarkers] = useState(true);

  const [wsConnected, setWsConnected] = useState(false);
  const [bannerMsg, setBannerMsg] = useState<{ text: string; tone: "info" | "warn" | "error" } | null>(null);
  const [systemProfile, setSystemProfile] = useState<SystemProfileEnvelope | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);

  const confirmDialogRef = useRef<HTMLDialogElement | null>(null);
  const [modalKind, setModalKind] = useState<ConfirmModalKind>(null);
  const [stagedLiveOrder, setStagedLiveOrder] = useState<StagedLiveOrder | null>(null);

  const autoSyncedLiveBudgetRef = useRef(false);
  const selectedSymbolRef = useRef(selectedSymbol);
  const timeframeRef = useRef(timeframe);
  const budgetRef = useRef(budgetVnd);
  const profileRef = useRef(riskProfile);
  const oddLotRef = useRef(allowOddLot);
  selectedSymbolRef.current = selectedSymbol;
  timeframeRef.current = timeframe;
  budgetRef.current = budgetVnd;
  profileRef.current = riskProfile;
  oddLotRef.current = allowOddLot;

  const inReplay = Boolean(replay && (replay.running || replay.paused));
  const isLiveMode = brokerMode === "DNSE_LIGHTSPEED_V2" && !inReplay;

  const notifyBanner = useCallback((text: string, tone: "info" | "warn" | "error" = "info") => {
    setBannerMsg({ text, tone });
    window.setTimeout(() => {
      setBannerMsg((prev) => (prev?.text === text ? null : prev));
    }, 6500);
  }, []);

  const handleBudgetChange = useCallback((nextVal: number) => {
    setBudgetVnd(nextVal);
    try {
      window.localStorage.setItem("alphavn_budget_vnd", String(nextVal));
    } catch {
      return;
    }
  }, []);

  const refreshBudgetAdvisor = useCallback(
    async (sym: string, tf: string, budget: number, profile: RiskProfileCode, oddLot: boolean) => {
      setDecisionLoading(true);
      try {
        const [decRes, autoRes] = await Promise.all([
          terminalApi.getBudgetDecision({
            symbol: sym,
            budget_vnd: budget,
            risk_profile: profile,
            allow_odd_lot: oddLot,
            timeframe: tf,
          }),
          terminalApi.getBeginnerAutopilot({
            budget_vnd: budget,
            risk_profile: profile,
            allow_odd_lot: oddLot,
          }),
        ]);
        setBudgetDecision(decRes.decision);
        setAutopilotPlan(autoRes.plan);
        setPortfolio(autoRes.portfolio);
      } catch {
        return;
      } finally {
        setDecisionLoading(false);
      }
    },
    [],
  );

  const refreshChartAndSignal = useCallback(async (sym: string, tf: string) => {
    try {
      const chartRes = await terminalApi.getChart(sym, tf, 240);
      setCandles(chartRes.candles);
      setMarkers(chartRes.markers);
      setSignal(chartRes.signal);
      setAiAnalysis(chartRes.ai_analysis);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to load chart", "error");
    }
  }, [notifyBanner]);

  const refreshDeskData = useCallback(async (forceSync = false) => {
    try {
      const [portRes, ordRes, stopRes, propRes, logRes] = await Promise.all([
        terminalApi.getPortfolio(forceSync),
        terminalApi.getOrders(80, forceSync),
        terminalApi.listStopOrders().catch(() => ({ stop_orders: [] as DNSEStopOrderRecord[] })),
        terminalApi.listProposals(),
        terminalApi.getAuditLogs(50),
      ]);
      setBrokerMode(portRes.broker_mode);
      setDnseStatus(portRes.dnse);
      setPortfolio(portRes.portfolio);
      setRiskConfig(portRes.risk_config);
      setNtfyTopicUrl(portRes.ntfy_topic_url);
      setOrders(ordRes.orders);
      setStopOrders(stopRes.stop_orders);
      setProposals(propRes.proposals);
      setAuditLogs(logRes.logs);

      if (
        !autoSyncedLiveBudgetRef.current &&
        portRes.broker_mode === "DNSE_LIGHTSPEED_V2" &&
        portRes.dnse.connected &&
        portRes.dnse.available_cash_vnd >= 10_000
      ) {
        autoSyncedLiveBudgetRef.current = true;
        handleBudgetChange(Math.floor(portRes.dnse.available_cash_vnd));
      }
    } catch {
      return;
    }
  }, [handleBudgetChange]);

  const refreshScanner = useCallback(async () => {
    setScannerLoading(true);
    try {
      const scanRes = await terminalApi.getScanner("1D");
      setOpportunities(scanRes.opportunities);
      const top = scanRes.opportunities[0];
      if (top) {
        setSelectedSymbol((cur) => (cur === "HPG" ? top.symbol : cur));
      }
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to scan market", "error");
    } finally {
      setScannerLoading(false);
    }
  }, [notifyBanner]);

  useEffect(() => {
    void (async () => {
      try {
        const authRes = await terminalApi.getAuthStatus();
        setAuthRequired(authRes.auth_required);
        setAuthenticated(authRes.authenticated);
      } catch {
        setAuthRequired(false);
        setAuthenticated(true);
      } finally {
        setAuthChecked(true);
      }
    })();
  }, []);

  useEffect(() => {
    if (!authChecked || !authenticated) {
      return;
    }
    void (async () => {
      try {
        const [symRes, healthRes, profRes] = await Promise.all([
          terminalApi.listSymbols(),
          terminalApi.getHealth(),
          terminalApi.getSystemProfile().catch(() => null),
        ]);
        setSymbols(symRes.symbols);
        setBrokerMode(healthRes.broker_mode);
        setDnseStatus(healthRes.dnse);
        setAutoBotStatus(healthRes.autobot);
        setReplay(healthRes.replay);
        if (profRes) {
          setSystemProfile(profRes);
          if (!profRes.profile.setup_completed) {
            setSettingsOpen(true);
          }
        }
      } catch {
        return;
      }
      await Promise.all([refreshDeskData(true), refreshScanner()]);
    })();
  }, [authChecked, authenticated, refreshDeskData, refreshScanner]);

  useEffect(() => {
    if (!authChecked || !authenticated) {
      return;
    }
    void refreshChartAndSignal(selectedSymbol, timeframe);
  }, [authChecked, authenticated, selectedSymbol, timeframe, refreshChartAndSignal]);

  useEffect(() => {
    if (!authChecked || !authenticated) {
      return;
    }
    const timer = window.setTimeout(() => {
      void refreshBudgetAdvisor(selectedSymbol, timeframe, budgetVnd, riskProfile, allowOddLot);
    }, 120);
    return () => window.clearTimeout(timer);
  }, [authChecked, authenticated, selectedSymbol, timeframe, budgetVnd, riskProfile, allowOddLot, aiAnalysis, refreshBudgetAdvisor]);


  useTerminalStreamEffect({
    authChecked,
    authenticated,
    selectedSymbolRef,
    timeframeRef,
    budgetRef,
    profileRef,
    oddLotRef,
    setBrokerMode,
    setDnseStatus,
    setAutoBotStatus,
    setPortfolio,
    setReplay,
    setProposals,
    setAiAnalysis,
    setCandles,
    setSignal,
    setWsConnected,
    refreshDeskData,
    refreshChartAndSignal,
    refreshBudgetAdvisor,
    notifyBanner,
  });

  const openModal = (kind: ConfirmModalKind) => {
    setModalKind(kind);
    const dlg = confirmDialogRef.current;
    if (dlg && !dlg.open) {
      dlg.showModal();
    }
  };

  const handleSwitchBrokerMode = async (targetMode: BrokerMode) => {
    try {
      const res = await terminalApi.switchBrokerMode(targetMode);
      setBrokerMode(res.broker_mode);
      setDnseStatus(res.dnse);
      setPortfolio(res.portfolio);
      setRiskConfig(res.risk_config);
      if (targetMode === "DNSE_LIGHTSPEED_V2" && res.dnse.available_cash_vnd >= 10_000) {
        handleBudgetChange(Math.floor(res.dnse.available_cash_vnd));
      }
      await refreshDeskData(false);
      await refreshBudgetAdvisor(selectedSymbol, timeframe, budgetRef.current, riskProfile, allowOddLot);
      notifyBanner(
        targetMode === "DNSE_LIGHTSPEED_V2"
          ? `Switched to Live DNSE (${res.dnse.account_no} · Cash ${formatVnd(res.dnse.available_cash_vnd)} ₫)`
          : "Switched to Paper Simulator",
        targetMode === "DNSE_LIGHTSPEED_V2" ? "info" : "warn",
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to switch broker mode", "error");
    }
  };

  const handleRefreshLiveAccount = async () => {
    await refreshDeskData(true);
    await refreshBudgetAdvisor(selectedSymbol, timeframe, budgetVnd, riskProfile, allowOddLot);
    notifyBanner("Synced live balances, holdings, and orders from DNSE.");
  };

  const handleToggleAutoBot = async (enabled: boolean) => {
    try {
      const res = await terminalApi.configureAutoBot({ enabled });
      setAutoBotStatus(res.autobot);
      notifyBanner(
        enabled ? "Auto-Bot enabled." : "Auto-Bot paused.",
        enabled ? "info" : "warn",
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to update Auto-Bot state", "error");
    }
  };

  const handleRunAutoBotNow = async () => {
    setAutoBotScanning(true);
    try {
      const res = await terminalApi.runAutoBotNow();
      setAutoBotStatus(res.autobot);
      setAutopilotPlan(res.plan);
      setPortfolio(res.portfolio);
      notifyBanner(`Scan complete (${res.autobot.scan_count} cycles).`);
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Auto-scan failed", "error");
    } finally {
      setAutoBotScanning(false);
    }
  };

  const handleSendSampleNtfy = async () => {
    await handleTestNtfy(ntfyTopicUrl);
  };

  const handleVerifyDnseOtp = async (passcode: string, otpType: DNSEOtpType) => {
    setOtpBusy(true);
    try {
      const res = await terminalApi.verifyDnseOtp(passcode, otpType);
      setDnseStatus(res.dnse);
      setBrokerMode(res.broker_mode);
      setPortfolio(res.portfolio);
      notifyBanner(
        `OTP verified. Live session active for ${res.dnse.trading_token_minutes_left} minutes.`,
      );
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "OTP verification failed", "error");
      throw err;
    } finally {
      setOtpBusy(false);
    }
  };

  const handleRequestEmailOtp = async () => {
    setOtpBusy(true);
    try {
      await terminalApi.requestDnseEmailOtp();
      notifyBanner("Email OTP sent.");
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to send Email OTP", "error");
    } finally {
      setOtpBusy(false);
    }
  };

  const handleRequestSmartOtpHandoff = async () => {
    setOtpBusy(true);
    try {
      const res = await terminalApi.requestDnseSmartOtpHandoff();
      if (res.dnse_status) {
        setDnseStatus(res.dnse_status);
      }
      notifyBanner(res.unlocked ? "Smart OTP unlocked." : "Smart OTP request pushed to Entrade X.", res.unlocked ? "info" : "warn");
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Smart OTP push failed", "error");
    } finally {
      setOtpBusy(false);
    }
  };

  const handleCancelLiveOrder = async (orderId: string) => {
    try {
      const res = await terminalApi.cancelOrder(orderId);
      setPortfolio(res.portfolio);
      setOrders(res.orders);
      notifyBanner(`Cancel requested for order #${orderId}.`);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to cancel order", "error");
    }
  };

  const handleArmServerStopLoss = async (sym: string, qty: number, stopPx: number) => {
    try {
      const limitPx = Math.max(100, Math.floor((stopPx * 0.992) / 50) * 50);
      const res = await terminalApi.createStopOrder({
        symbol: sym,
        side: "SELL",
        quantity: qty,
        stop_price_vnd: stopPx,
        order_price_vnd: limitPx,
        condition_operator: "<=",
        valid_days: 20,
      });
      setStopOrders(res.stop_orders);
      notifyBanner(`Server STOP armed: SELL ${qty} ${sym} <= ${formatVnd(stopPx)} ₫`);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to arm server STOP", "error");
    }
  };

  const handleCancelStopOrder = async (orderId: string) => {
    try {
      const res = await terminalApi.cancelStopOrder(orderId);
      setStopOrders(res.stop_orders);
      notifyBanner(`Cancelled server STOP #${orderId}.`);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to cancel STOP order", "error");
    }
  };

  const handleCloudLogin = async (password: string) => {
    const res = await terminalApi.login(password);
    setAuthenticated(res.authenticated);
  };

  const transmitOrderNow = async (req: StagedLiveOrder) => {
    try {
      const res = await terminalApi.placeManualOrder({
        symbol: req.symbol,
        side: req.side,
        quantity: req.quantity,
        price_vnd: req.priceVnd,
        stop_loss_vnd: req.stopLossVnd,
        take_profit_vnd: req.takeProfitVnd,
        allow_odd_lot: req.allowOddLot,
      });

      const isReal = res.broker_mode === "DNSE_LIGHTSPEED_V2";
      if (res.order.status === "FILLED" || res.order.status === "PENDING") {
        notifyBanner(
          isReal
            ? `Live order sent: ${req.side} ${req.quantity} ${req.symbol} @ ${formatVnd(req.priceVnd)} ₫`
            : `Paper filled: ${req.side} ${req.quantity} ${req.symbol} @ ${formatVnd(res.order.fill_price_vnd ?? req.priceVnd)} ₫`,
        );
      } else {
        notifyBanner(`Order rejected: ${res.order.reason}`, "error");
      }
      await refreshDeskData(true);
      await refreshChartAndSignal(selectedSymbol, timeframe);
      await refreshBudgetAdvisor(selectedSymbol, timeframe, budgetVnd, riskProfile, allowOddLot);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Order submission failed", "error");
    }
  };

  const requestOrderExecution = (req: StagedLiveOrder) => {
    if (isLiveMode) {
      if (!dnseStatus?.trading_token_active) {
        setActiveWorkspace("beginner");
        notifyBanner("Verify 6-digit OTP on Dashboard before placing live orders.", "warn");
        return;
      }
      setStagedLiveOrder(req);
      openModal("live_order");
      return;
    }
    void transmitOrderNow(req);
  };

  const handleSyncPaperWallet = async () => {
    try {
      const res = await terminalApi.resetAccount(budgetVnd, allowOddLot);
      setPortfolio(res.portfolio);
      if (res.risk_config) {
        setRiskConfig(res.risk_config);
      }
      await refreshDeskData(false);
      await refreshChartAndSignal(selectedSymbol, timeframe);
      notifyBanner(`Paper balance set to ${formatVnd(budgetVnd)} ₫`);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to reset paper wallet", "error");
    }
  };

  const handleBuyDirect = (
    sym: string,
    qty: number,
    priceVnd: number,
    sl: number,
    tp: number,
  ) => {
    requestOrderExecution({
      symbol: sym,
      side: "BUY",
      quantity: qty,
      priceVnd,
      stopLossVnd: sl,
      takeProfitVnd: tp,
      allowOddLot: allowOddLot || qty < 100,
    });
  };

  const handleExecuteRecommendedOrder = (qty: number) => {
    if (!budgetDecision || qty <= 0) {
      return;
    }
    requestOrderExecution({
      symbol: budgetDecision.symbol,
      side: "BUY",
      quantity: qty,
      priceVnd: budgetDecision.recommended_entry_vnd,
      stopLossVnd: budgetDecision.stop_loss_vnd,
      takeProfitVnd: budgetDecision.take_profit_vnd,
      allowOddLot: allowOddLot || qty < 100,
    });
  };

  const handleSellHolding = (sym: string, qty: number, priceVnd: number, oddLot: boolean) => {
    requestOrderExecution({
      symbol: sym,
      side: "SELL",
      quantity: qty,
      priceVnd,
      allowOddLot: oddLot || qty < 100,
    });
  };

  const handleCheckManualSell = async (
    sym: string,
    buyPrice: number,
    qty: number,
    daysHeld: number,
  ) => {
    setExitLoading(true);
    try {
      const res = await terminalApi.checkWhenToSell({
        symbol: sym,
        buy_price_vnd: buyPrice,
        quantity: qty,
        days_held: daysHeld,
      });
      setManualExitAdvice(res.advice);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Exit check failed", "error");
    } finally {
      setExitLoading(false);
    }
  };

  const handleJumpPracticeWave = async (sym: string) => {
    try {
      setSelectedSymbol(sym);
      setTimeframe("1D");
      const res = await terminalApi.controlReplay({
        action: "jump_wave",
        symbol: sym,
        timeframe: "1D",
      });
      setReplay(res.replay);
      await refreshDeskData(false);
      await refreshChartAndSignal(sym, "1D");
      await refreshBudgetAdvisor(sym, "1D", budgetVnd, riskProfile, allowOddLot);
      notifyBanner(`Replay started on ${sym} (${res.replay.current_timestamp?.slice(0, 10) ?? ""}).`, "warn");
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to start replay", "error");
    }
  };

  const handleExitPracticeMode = async () => {
    try {
      const res = await terminalApi.controlReplay({ action: "stop" });
      setReplay(res.replay);
      await refreshDeskData(true);
      await refreshChartAndSignal(selectedSymbol, timeframe);
      await refreshBudgetAdvisor(selectedSymbol, timeframe, budgetVnd, riskProfile, allowOddLot);
      notifyBanner("Returned to live DNSE feed.");
    } catch {
      return;
    }
  };

  const handleRunDeepAi = async (forceRefresh: boolean) => {
    setAiLoading(true);
    try {
      const res = await terminalApi.runDeepAiAnalysis(selectedSymbol, forceRefresh, timeframe);
      setAiAnalysis(res.ai_analysis);
      setSignal(res.signal);
      setOpportunities((prev) =>
        prev.map((item) =>
          item.symbol === selectedSymbol ? { ...item, ai_analysis: res.ai_analysis } : item,
        ),
      );
      notifyBanner(
        `AI News ${selectedSymbol}: ${res.ai_analysis.verdict.decision} (${res.ai_analysis.provider})`,
        res.ai_analysis.verdict.decision === "VETO" ? "warn" : "info",
      );
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "AI news audit failed", "error");
    } finally {
      setAiLoading(false);
    }
  };

  const handleStageProposal = async () => {
    try {
      const res = await terminalApi.createProposalFromSignal(selectedSymbol);
      if (res.executed_order) {
        notifyBanner(`Auto-order sent: ${res.executed_order.quantity} ${res.executed_order.symbol}`);
      } else if (res.proposal) {
        notifyBanner(
          `Proposal staged: ${res.proposal.quantity} ${res.proposal.symbol}`,
          res.proposal.status === "VETOED_DOWNGRADED" ? "warn" : "info",
        );
      }
      await refreshDeskData(false);
      await refreshChartAndSignal(selectedSymbol, timeframe);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Risk manager rejected proposal", "error");
    }
  };

  const handleApproveProposal = async (proposalId: string) => {
    try {
      const res = await terminalApi.approveProposal(proposalId);
      notifyBanner(
        res.order.status === "FILLED" || res.order.status === "PENDING"
          ? `Executed BUY ${res.order.quantity} ${res.order.symbol}`
          : `Order rejected: ${res.order.reason}`,
        res.order.status === "FILLED" || res.order.status === "PENDING" ? "info" : "error",
      );
      await refreshDeskData(true);
      await refreshChartAndSignal(selectedSymbol, timeframe);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to approve proposal", "error");
    }
  };

  const handleRejectProposal = async (proposalId: string) => {
    try {
      await terminalApi.rejectProposal(proposalId);
      notifyBanner("Proposal rejected.");
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to reject proposal", "error");
    }
  };

  const handleReplayAction = async (
    action: "start" | "pause" | "resume" | "stop" | "step" | "speed",
    opts?: { symbol?: string; timeframe?: string; speed?: number },
  ) => {
    const targetSym = opts?.symbol ?? selectedSymbol;
    const targetTf = opts?.timeframe ?? timeframe;
    if (opts?.symbol && opts.symbol !== selectedSymbol) {
      setSelectedSymbol(opts.symbol);
    }
    if (opts?.timeframe && opts.timeframe !== timeframe) {
      setTimeframe(opts.timeframe);
    }
    try {
      const res = await terminalApi.controlReplay({
        action,
        symbol: targetSym,
        timeframe: targetTf,
        speed_multiplier: opts?.speed,
      });
      setReplay(res.replay);
      if (action === "start" || action === "step" || action === "stop") {
        await refreshDeskData(action === "stop");
        await refreshChartAndSignal(targetSym, targetTf);
        await refreshBudgetAdvisor(targetSym, targetTf, budgetVnd, riskProfile, allowOddLot);
      }
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Replay control failed", "error");
    }
  };

  const handleRunBacktest = async (cfg: BacktestConfigPayload) => {
    setBacktestLoading(true);
    try {
      const report = await terminalApi.runBacktest(cfg);
      setBacktestReport(report);
      notifyBanner(
        `Backtest complete: ${report.trades.length} trades · Sharpe ${report.kpis.sharpe_ratio.toFixed(2)}`,
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Backtest failed", "error");
    } finally {
      setBacktestLoading(false);
    }
  };

  const handleUpdateRisk = async (
    patch: Partial<RiskConfigState> & { ntfy_topic_url?: string },
  ) => {
    try {
      const res = await terminalApi.updateRiskSettings(patch);
      setRiskConfig(res.risk_config);
      setPortfolio(res.portfolio);
      setNtfyTopicUrl(res.ntfy_topic_url);
      if (patch.allow_odd_lot !== undefined) {
        setAllowOddLot(patch.allow_odd_lot);
      }
      notifyBanner("Risk settings saved.");
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Failed to save risk settings", "error");
    }
  };

  const handleTestNtfy = async (topicUrl: string) => {
    try {
      const res = await terminalApi.testNtfyAlert(topicUrl);
      setNtfyTopicUrl(topicUrl);
      await refreshDeskData(false);
      notifyBanner(
        res.result.delivered
          ? "Test push notification delivered."
          : `Push test failed (${res.result.error || "topic missing"}).`,
        res.result.delivered ? "info" : "warn",
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Notification test failed", "error");
    }
  };

  const handleDialogClose = async () => {
    const dlg = confirmDialogRef.current;
    if (!dlg) {
      return;
    }
    const choice = dlg.returnValue;
    dlg.returnValue = "";
    const currentKind = modalKind;
    const orderToFire = stagedLiveOrder;
    setModalKind(null);
    setStagedLiveOrder(null);

    if (choice !== "confirm") {
      return;
    }

    if (currentKind === "live_order" && orderToFire) {
      await transmitOrderNow(orderToFire);
    } else if (currentKind === "kill") {
      const nextState = !(portfolio?.kill_switch_active ?? false);
      const res = await terminalApi.setKillSwitch(
        nextState,
        nextState ? "User triggered Kill Switch" : "User unlocked trading",
      );
      setPortfolio(res.portfolio);
      await refreshDeskData(false);
      notifyBanner(
        nextState ? "Kill switch armed — new buy orders halted." : "Trading engine unlocked.",
        nextState ? "error" : "info",
      );
    } else if (currentKind === "reset") {
      const res = await terminalApi.resetAccount(budgetVnd, allowOddLot);
      setPortfolio(res.portfolio);
      await refreshDeskData(false);
      await refreshChartAndSignal(selectedSymbol, timeframe);
      notifyBanner(`Paper balance reset to ${formatVnd(budgetVnd)} ₫`);
    }
  };

  const pendingProposalsCount = proposals.filter(
    (p) => p.status === "PENDING" || p.status === "VETOED_DOWNGRADED",
  ).length;

  const estOrderValueVnd = stagedLiveOrder
    ? Math.round(stagedLiveOrder.quantity * stagedLiveOrder.priceVnd * 1.0003)
    : 0;

  if (!authChecked) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-canvas font-mono text-xs text-muted">
        Connecting to AlphaVN…
      </div>
    );
  }

  if (authRequired && !authenticated) {
    return <LoginGate onLogin={handleCloudLogin} />;
  }

  return (
    <div id="top" className="min-h-dvh bg-canvas text-ink">
      <HeaderBar
        activeWorkspace={activeWorkspace}
        onSelectWorkspace={setActiveWorkspace}
        brokerMode={brokerMode}
        dnseStatus={dnseStatus}
        autoBotStatus={autoBotStatus}
        portfolio={portfolio}
        replay={replay}
        wsConnected={wsConnected}
        pendingProposalsCount={pendingProposalsCount}
        displayName={systemProfile?.profile.display_name}
        onSwitchBrokerMode={(m) => void handleSwitchBrokerMode(m)}
        onOpenKillDialog={() => openModal("kill")}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      {bannerMsg ? (
        <div
          role="status"
          className={`lumin-frame mt-3`}
        >
          <div
            className={`rounded-2xl border px-4 py-2 font-mono text-xs ${
              bannerMsg.tone === "error"
                ? "border-loss/30 bg-loss/15 text-loss"
                : bannerMsg.tone === "warn"
                  ? "border-warn/30 bg-warn/15 text-warn"
                  : "border-hairline bg-panel text-ink"
            }`}
          >
            {bannerMsg.text}
          </div>
        </div>
      ) : null}

      <WorkspaceTabPanels
        activeWorkspace={activeWorkspace}
        setActiveWorkspace={setActiveWorkspace}
        symbols={symbols}
        selectedSymbol={selectedSymbol}
        setSelectedSymbol={setSelectedSymbol}
        timeframe={timeframe}
        setTimeframe={setTimeframe}
        brokerMode={brokerMode}
        dnseStatus={dnseStatus}
        autoBotStatus={autoBotStatus}
        autoBotScanning={autoBotScanning}
        otpBusy={otpBusy}
        budgetVnd={budgetVnd}
        riskProfile={riskProfile}
        setRiskProfile={setRiskProfile}
        allowOddLot={allowOddLot}
        setAllowOddLot={setAllowOddLot}
        isLiveMode={isLiveMode}
        budgetDecision={budgetDecision}
        autopilotPlan={autopilotPlan}
        decisionLoading={decisionLoading}
        manualExitAdvice={manualExitAdvice}
        exitLoading={exitLoading}
        candles={candles}
        markers={markers}
        signal={signal}
        aiAnalysis={aiAnalysis}
        aiLoading={aiLoading}
        opportunities={opportunities}
        scannerLoading={scannerLoading}
        portfolio={portfolio}
        systemProfile={systemProfile}
        riskConfig={riskConfig}
        ntfyTopicUrl={ntfyTopicUrl}
        proposals={proposals}
        orders={orders}
        stopOrders={stopOrders}
        auditLogs={auditLogs}
        replay={replay}
        backtestReport={backtestReport}
        backtestLoading={backtestLoading}
        showEma={showEma}
        setShowEma={setShowEma}
        showAtrStop={showAtrStop}
        setShowAtrStop={setShowAtrStop}
        showMarkers={showMarkers}
        setShowMarkers={setShowMarkers}
        handleBudgetChange={handleBudgetChange}
        handleSyncPaperWallet={handleSyncPaperWallet}
        handleRefreshLiveAccount={handleRefreshLiveAccount}
        handleToggleAutoBot={handleToggleAutoBot}
        handleRunAutoBotNow={handleRunAutoBotNow}
        handleSendSampleNtfy={handleSendSampleNtfy}
        handleVerifyDnseOtp={handleVerifyDnseOtp}
        handleRequestEmailOtp={handleRequestEmailOtp}
        handleRequestSmartOtpHandoff={handleRequestSmartOtpHandoff}
        handleSwitchBrokerMode={handleSwitchBrokerMode}
        handleBuyDirect={handleBuyDirect}
        handleSellHolding={handleSellHolding}
        handleCheckManualSell={handleCheckManualSell}
        handleJumpPracticeWave={handleJumpPracticeWave}
        handleReplayAction={handleReplayAction}
        handleExitPracticeMode={handleExitPracticeMode}
        handleExecuteRecommendedOrder={handleExecuteRecommendedOrder}
        refreshScanner={refreshScanner}
        handleRunDeepAi={handleRunDeepAi}
        handleStageProposal={handleStageProposal}
        handleApproveProposal={handleApproveProposal}
        handleRejectProposal={handleRejectProposal}
        handleRunBacktest={handleRunBacktest}
        handleCancelLiveOrder={handleCancelLiveOrder}
        handleArmServerStopLoss={handleArmServerStopLoss}
        handleCancelStopOrder={handleCancelStopOrder}
        handleUpdateRisk={handleUpdateRisk}
        handleTestNtfy={handleTestNtfy}
        openKillModal={() => openModal("kill")}
        openResetModal={() => openModal("reset")}
      />

      <AppConfirmDialog
        confirmDialogRef={confirmDialogRef}
        modalKind={modalKind}
        stagedLiveOrder={stagedLiveOrder}
        portfolio={portfolio}
        dnseStatus={dnseStatus}
        budgetVnd={budgetVnd}
        estOrderValueVnd={estOrderValueVnd}
        onDialogClose={handleDialogClose}
      />

      <SetupSettingsModal
        open={settingsOpen}
        envelope={systemProfile}
        onClose={() => setSettingsOpen(false)}
        onSaved={(nextEnv) => {
          setSystemProfile(nextEnv);
          if (nextEnv.broker_mode === "PAPER" && nextEnv.profile.default_paper_capital_vnd >= 100_000) {
            handleBudgetChange(nextEnv.profile.default_paper_capital_vnd);
          }
          notifyBanner(`Local settings saved (${nextEnv.capital_tier.tier_label} · 0% Margin).`);
          void refreshDeskData(true);
        }}
      />
    </div>
  );
}
