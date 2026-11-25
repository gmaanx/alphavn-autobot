import { useCallback, useEffect, useRef, useState } from "react";
import { HeaderBar } from "./components/HeaderBar";
import { BeginnerGuidedWorkspace } from "./components/BeginnerGuidedWorkspace";
import { TerminalWorkspace } from "./components/TerminalWorkspace";
import { QuantLabWorkspace } from "./components/QuantLabWorkspace";
import { ExecutionRiskWorkspace } from "./components/ExecutionRiskWorkspace";
import { LoginGate } from "./components/LoginGate";
import { terminalApi } from "./services/api";
import { TerminalStreamClient, type StreamEnvelope } from "./services/ws";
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
  OrderSide,
  PortfolioSummary,
  PositionExitAdvice,
  ReplayStatus,
  RiskConfigState,
  RiskProfileCode,
  ScannerOpportunity,
  SymbolMeta,
  TradeProposal,
  WorkspaceId,
} from "./types/terminal";

type ConfirmModalKind = "kill" | "reset" | "live_order" | null;

interface StagedLiveOrder {
  symbol: string;
  side: OrderSide;
  quantity: number;
  priceVnd: number;
  stopLossVnd?: number;
  takeProfitVnd?: number;
  allowOddLot: boolean;
}

function readInitialBudget(): number {
  try {
    const saved = window.localStorage.getItem("alphavn_budget_vnd");
    const parsed = saved ? Number(saved) : 200_000;
    return Number.isFinite(parsed) && parsed >= 10_000 ? parsed : 200_000;
  } catch {
    return 200_000;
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
  const [riskProfile, setRiskProfile] = useState<RiskProfileCode>("BAN_TIA_XAC_SUAT_CAO");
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
      notifyBanner(err instanceof Error ? err.message : "Không thể tải biểu đồ", "error");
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
      notifyBanner(err instanceof Error ? err.message : "Lỗi quét bảng giá", "error");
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
        const [symRes, healthRes] = await Promise.all([
          terminalApi.listSymbols(),
          terminalApi.getHealth(),
        ]);
        setSymbols(symRes.symbols);
        setBrokerMode(healthRes.broker_mode);
        setDnseStatus(healthRes.dnse);
        setAutoBotStatus(healthRes.autobot);
        setReplay(healthRes.replay);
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

  useEffect(() => {
    if (!authChecked || !authenticated) {
      return;
    }
    const handleStreamMessage = (envelope: StreamEnvelope) => {
      if (envelope.type === "snapshot") {
        const snapMode = envelope.data["broker_mode"] as BrokerMode | undefined;
        const snapDnse = envelope.data["dnse"] as DNSEConnectionStatus | undefined;
        const snapBot = envelope.data["autobot"] as LiveAutoBotStatus | undefined;
        const snapPort = envelope.data["portfolio"] as PortfolioSummary | undefined;
        const snapReplay = envelope.data["replay"] as ReplayStatus | undefined;
        const snapProps = envelope.data["proposals"] as TradeProposal[] | undefined;
        if (snapMode) setBrokerMode(snapMode);
        if (snapDnse) setDnseStatus(snapDnse);
        if (snapBot) setAutoBotStatus(snapBot);
        if (snapPort) setPortfolio(snapPort);
        if (snapReplay) setReplay(snapReplay);
        if (snapProps) setProposals(snapProps);
        return;
      }

      if (envelope.type === "dnse_status") {
        setDnseStatus(envelope.data as unknown as DNSEConnectionStatus);
        return;
      }

      if (envelope.type === "autobot_status") {
        setAutoBotStatus(envelope.data as unknown as LiveAutoBotStatus);
        return;
      }

      if (envelope.type === "replay_status") {
        setReplay(envelope.data as unknown as ReplayStatus);
        return;
      }

      if (envelope.type === "portfolio_update") {
        setPortfolio(envelope.data as unknown as PortfolioSummary);
        return;
      }

      if (envelope.type === "ai_verdict") {
        const env = envelope.data as unknown as AIAnalysisEnvelope;
        if (env.symbol === selectedSymbolRef.current) {
          setAiAnalysis(env);
        }
        return;
      }

      if (envelope.type === "proposal_event" || envelope.type === "order_event") {
        void refreshDeskData(false);
        void refreshChartAndSignal(selectedSymbolRef.current, timeframeRef.current);
        return;
      }

      if (envelope.type === "kill_switch") {
        void refreshDeskData(false);
        notifyBanner("Trạng thái Ngắt Khẩn Cấp đã được cập nhật", "warn");
        return;
      }

      if (envelope.type === "replay_tick") {
        const payload = envelope.data;
        const repStatus = payload["replay_status"] as ReplayStatus | undefined;
        const portAfter = payload["portfolio"] as PortfolioSummary | undefined;
        const barObj = payload["bar"] as
          | {
              symbol: string;
              timeframe: string;
              ts: string;
              time: number;
              open: number;
              high: number;
              low: number;
              close: number;
              volume: number;
              ema20: number;
              ema50: number;
              atrStop: number;
            }
          | undefined;
        const sigObj = payload["signal"] as AlphaSignal | undefined;
        const aiObj = payload["ai_analysis"] as AIAnalysisEnvelope | null | undefined;

        if (repStatus) setReplay(repStatus);
        if (portAfter) setPortfolio(portAfter);

        if (barObj && barObj.symbol === selectedSymbolRef.current && barObj.timeframe === timeframeRef.current) {
          const pointTime: string | number =
            barObj.timeframe === "1D" ? barObj.ts.slice(0, 10) : barObj.time;
          const nextCandle: ChartCandlePoint = {
            time: pointTime,
            open: barObj.open,
            high: barObj.high,
            low: barObj.low,
            close: barObj.close,
            volume: barObj.volume,
            ema20: barObj.ema20,
            ema50: barObj.ema50,
            atrStopBand: barObj.atrStop,
            atrUpperBand: null,
          };
          setCandles((prev) => {
            const last = prev[prev.length - 1];
            if (last && String(last.time) === String(nextCandle.time)) {
              return [...prev.slice(0, -1), nextCandle];
            }
            return [...prev, nextCandle];
          });
          if (sigObj) setSignal(sigObj);
          if (aiObj !== undefined) setAiAnalysis(aiObj);
          void refreshBudgetAdvisor(
            selectedSymbolRef.current,
            timeframeRef.current,
            budgetRef.current,
            profileRef.current,
            oddLotRef.current,
          );
        }

        if (payload["proposal"] || payload["auto_order"] || payload["protective_order"]) {
          void refreshDeskData(false);
        }
      }
    };

    const stream = new TerminalStreamClient(handleStreamMessage, setWsConnected);
    stream.connect();
    return () => stream.disconnect();
  }, [authChecked, authenticated, notifyBanner, refreshBudgetAdvisor, refreshChartAndSignal, refreshDeskData]);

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
          ? `Đã chuyển sang ĐÁNH THẬT trên Entrade X (Tiểu khoản ${res.dnse.account_no} · Tiền thật: ${formatVnd(res.dnse.available_cash_vnd)} đ)`
          : "Đã chuyển sang Ví Tập Giả Lập (Không ảnh hưởng tiền thật)",
        targetMode === "DNSE_LIGHTSPEED_V2" ? "info" : "warn",
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể chuyển chế độ tài khoản", "error");
    }
  };

  const handleRefreshLiveAccount = async () => {
    await refreshDeskData(true);
    await refreshBudgetAdvisor(selectedSymbol, timeframe, budgetVnd, riskProfile, allowOddLot);
    notifyBanner("Đã đồng bộ số dư tiền thật, danh mục và sổ lệnh mới nhất từ DNSE Entrade X!");
  };

  const handleToggleAutoBot = async (enabled: boolean) => {
    try {
      const res = await terminalApi.configureAutoBot({ enabled });
      setAutoBotStatus(res.autobot);
      notifyBanner(
        enabled
          ? "ĐÃ BẬT ROBOT AI TỰ ĐỘNG 100% — Hệ thống sẽ tự quét 24 Huyền thoại & tự mua/bán trong giờ giao dịch!"
          : "Đã tạm dừng Robot AI Tự Động.",
        enabled ? "info" : "warn",
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể đổi trạng thái Robot", "error");
    }
  };

  const handleRunAutoBotNow = async () => {
    setAutoBotScanning(true);
    try {
      const res = await terminalApi.runAutoBotNow();
      setAutoBotStatus(res.autobot);
      setAutopilotPlan(res.plan);
      setPortfolio(res.portfolio);
      notifyBanner(res.autobot.last_action_vi);
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Lỗi quét tự động", "error");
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
        `MỞ KHÓA THÀNH CÔNG! Bạn đã có thể đặt lệnh tiền thật trên Entrade X suốt 8 tiếng tới (${res.dnse.trading_token_minutes_left} phút).`,
      );
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Xác thực OTP thất bại", "error");
      throw err;
    } finally {
      setOtpBusy(false);
    }
  };

  const handleRequestEmailOtp = async () => {
    setOtpBusy(true);
    try {
      const res = await terminalApi.requestDnseEmailOtp();
      notifyBanner(res.message_vi);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể gửi Email OTP", "error");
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
      notifyBanner(res.message_vi, res.unlocked ? "info" : "warn");
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể đẩy Smart OTP", "error");
    } finally {
      setOtpBusy(false);
    }
  };

  const handleCancelLiveOrder = async (orderId: string) => {
    try {
      const res = await terminalApi.cancelOrder(orderId);
      setPortfolio(res.portfolio);
      setOrders(res.orders);
      notifyBanner(`Đã gửi yêu cầu hủy lệnh #${orderId} lên sàn DNSE!`);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể hủy lệnh", "error");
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
      notifyBanner(
        `ĐÃ CÀI LỆNH BẢO VỆ STOP TRÊN SERVER DNSE: Tự bán ${qty} cp ${sym} nếu giá <= ${formatVnd(stopPx)} đ (Tắt máy vẫn tự chạy)!`,
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể cài lệnh STOP", "error");
    }
  };

  const handleCancelStopOrder = async (orderId: string) => {
    try {
      const res = await terminalApi.cancelStopOrder(orderId);
      setStopOrders(res.stop_orders);
      notifyBanner(`Đã hủy lệnh điều kiện STOP #${orderId} trên server DNSE.`);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể hủy lệnh STOP", "error");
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
            ? `ĐÃ GỬI LỆNH THẬT LÊN SÀN ENTRADE X: ${req.side === "BUY" ? "MUA" : "BÁN"} ${req.quantity} cp ${req.symbol} @ ${formatVnd(req.priceVnd)} đ (${res.order.reason})`
            : `Đã khớp giả lập ${req.side === "BUY" ? "MUA" : "BÁN"} ${req.quantity} cp ${req.symbol} @ ${formatVnd(res.order.fill_price_vnd ?? req.priceVnd)} đ!`,
        );
      } else {
        notifyBanner(`Lệnh chưa gửi được: ${res.order.reason}`, "error");
      }
      await refreshDeskData(true);
      await refreshChartAndSignal(selectedSymbol, timeframe);
      await refreshBudgetAdvisor(selectedSymbol, timeframe, budgetVnd, riskProfile, allowOddLot);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Đặt lệnh thất bại", "error");
    }
  };

  const requestOrderExecution = (req: StagedLiveOrder) => {
    if (isLiveMode) {
      if (!dnseStatus?.trading_token_active) {
        setActiveWorkspace("beginner");
        notifyBanner(
          "Vui lòng nhập mã OTP 6 số (mở khóa 8 tiếng) ở ô Mở Khóa Đặt Lệnh Thật ngay đầu trang trước khi đặt lệnh tiền thật!",
          "warn",
        );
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
      notifyBanner(`Đã đặt lại số dư Ví Tập thành ${formatVnd(budgetVnd)} đ`);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể đồng bộ ví tập", "error");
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
      notifyBanner(err instanceof Error ? err.message : "Không thể kiểm tra điểm bán", "error");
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
      notifyBanner(
        `Đang ở chế độ Tập Bắt Sóng Lịch Sử mã ${sym} (${res.replay.current_timestamp?.slice(0, 10) ?? ""}) — Không dùng tiền thật. Bấm 'Quay Về Tài Khoản Thật' khi muốn đánh thật!`,
        "warn",
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Không thể tua tới chân sóng", "error");
    }
  };

  const handleExitPracticeMode = async () => {
    try {
      const res = await terminalApi.controlReplay({ action: "stop" });
      setReplay(res.replay);
      await refreshDeskData(true);
      await refreshChartAndSignal(selectedSymbol, timeframe);
      await refreshBudgetAdvisor(selectedSymbol, timeframe, budgetVnd, riskProfile, allowOddLot);
      notifyBanner("Đã quay trở lại Tài Khoản Thật DNSE & dữ liệu thị trường hôm nay!");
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
        `AI phân tích tin tức ${selectedSymbol}: ${
          res.ai_analysis.verdict.decision === "APPROVE"
            ? "DUYỆT MUA"
            : res.ai_analysis.verdict.decision === "VETO"
              ? "PHỦ QUYẾT RỦI RO"
              : "CHỜ QUAN SÁT"
        } (${res.ai_analysis.provider})`,
        res.ai_analysis.verdict.decision === "VETO" ? "warn" : "info",
      );
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Phân tích AI thất bại", "error");
    } finally {
      setAiLoading(false);
    }
  };

  const handleStageProposal = async () => {
    try {
      const res = await terminalApi.createProposalFromSignal(selectedSymbol);
      if (res.executed_order) {
        notifyBanner(
          `Đã gửi lệnh tự động ${res.executed_order.quantity} cp ${res.executed_order.symbol}`,
        );
      } else if (res.proposal) {
        notifyBanner(
          `Đã tạo đề xuất chờ duyệt: ${res.proposal.quantity} cp ${res.proposal.symbol}`,
          res.proposal.status === "VETOED_DOWNGRADED" ? "warn" : "info",
        );
      }
      await refreshDeskData(false);
      await refreshChartAndSignal(selectedSymbol, timeframe);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Bộ quản trị rủi ro đã chặn đề xuất này", "error");
    }
  };

  const handleApproveProposal = async (proposalId: string) => {
    try {
      const res = await terminalApi.approveProposal(proposalId);
      notifyBanner(
        res.order.status === "FILLED" || res.order.status === "PENDING"
          ? `Đã thực thi MUA ${res.order.quantity} cp ${res.order.symbol} (${res.order.reason})`
          : `Từ chối lệnh: ${res.order.reason}`,
        res.order.status === "FILLED" || res.order.status === "PENDING" ? "info" : "error",
      );
      await refreshDeskData(true);
      await refreshChartAndSignal(selectedSymbol, timeframe);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Lỗi duyệt lệnh", "error");
    }
  };

  const handleRejectProposal = async (proposalId: string) => {
    try {
      await terminalApi.rejectProposal(proposalId);
      notifyBanner("Đã hủy đề xuất lệnh");
      await refreshDeskData(false);
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Lỗi hủy đề xuất", "error");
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
      notifyBanner(err instanceof Error ? err.message : "Lỗi điều khiển phát lại", "error");
    }
  };

  const handleRunBacktest = async (cfg: BacktestConfigPayload) => {
    setBacktestLoading(true);
    try {
      const report = await terminalApi.runBacktest(cfg);
      setBacktestReport(report);
      notifyBanner(
        `Kiểm định hoàn tất: ${report.trades.length} lệnh lịch sử, Sharpe ${report.kpis.sharpe_ratio.toFixed(2)}`,
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Lỗi chạy kiểm định", "error");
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
      notifyBanner("Đã lưu cấu hình quản trị rủi ro");
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Lỗi cập nhật cấu hình", "error");
    }
  };

  const handleTestNtfy = async (topicUrl: string) => {
    try {
      const res = await terminalApi.testNtfyAlert(topicUrl);
      setNtfyTopicUrl(topicUrl);
      await refreshDeskData(false);
      notifyBanner(
        res.result.delivered
          ? "Đã bắn thông báo thử nghiệm về điện thoại qua ntfy!"
          : `Đã ghi nhận kiểm tra ntfy (${res.result.error || "chưa nhập link kênh"})`,
        res.result.delivered ? "info" : "warn",
      );
    } catch (err) {
      notifyBanner(err instanceof Error ? err.message : "Lỗi kiểm tra ntfy", "error");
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
        nextState ? "Người dùng bấm Ngắt Khẩn Cấp" : "Người dùng mở khóa giao dịch",
      );
      setPortfolio(res.portfolio);
      await refreshDeskData(false);
      notifyBanner(
        nextState ? "ĐÃ NGẮT KHẨN CẤP — Toàn bộ lệnh mua mới bị khóa" : "Đã mở khóa giao dịch bình thường",
        nextState ? "error" : "info",
      );
    } else if (currentKind === "reset") {
      const res = await terminalApi.resetAccount(budgetVnd, allowOddLot);
      setPortfolio(res.portfolio);
      await refreshDeskData(false);
      await refreshChartAndSignal(selectedSymbol, timeframe);
      notifyBanner(`Đã làm mới Ví Tập về mức vốn ${formatVnd(budgetVnd)} đ`);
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
        Đang kết nối AlphaVN Terminal...
      </div>
    );
  }

  if (authRequired && !authenticated) {
    return <LoginGate onLogin={handleCloudLogin} />;
  }

  return (
    <div className="min-h-dvh bg-canvas text-ink">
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
        onSwitchBrokerMode={(m) => void handleSwitchBrokerMode(m)}
        onOpenKillDialog={() => openModal("kill")}
      />

      {bannerMsg ? (
        <div
          role="status"
          className={`mx-auto max-w-[1920px] border-b px-4 py-1.5 font-mono text-xs ${
            bannerMsg.tone === "error"
              ? "border-loss/50 bg-loss/15 text-loss"
              : bannerMsg.tone === "warn"
                ? "border-warn/50 bg-warn/15 text-warn"
                : "border-gain/40 bg-gain/10 text-gain"
          }`}
        >
          {bannerMsg.text}
        </div>
      ) : null}

      <main className="mx-auto max-w-[1920px] p-3">
        <div
          role="tabpanel"
          aria-labelledby="tab-beginner"
          hidden={activeWorkspace !== "beginner"}
        >
          {activeWorkspace === "beginner" ? (
            <BeginnerGuidedWorkspace
              plan={autopilotPlan}
              loading={decisionLoading}
              brokerMode={brokerMode}
              dnseStatus={dnseStatus}
              autoBotStatus={autoBotStatus}
              autoBotScanning={autoBotScanning}
              otpBusy={otpBusy}
              budgetVnd={budgetVnd}
              riskProfile={riskProfile}
              portfolio={portfolio}
              replay={replay}
              symbols={symbols}
              manualExitAdvice={manualExitAdvice}
              exitLoading={exitLoading}
              onChangeBudget={handleBudgetChange}
              onChangeRiskProfile={setRiskProfile}
              onSyncPaperWallet={() => void handleSyncPaperWallet()}
              onRefreshLiveAccount={() => void handleRefreshLiveAccount()}
              onToggleAutoBot={(en) => void handleToggleAutoBot(en)}
              onRunAutoBotNow={() => void handleRunAutoBotNow()}
              onSendSampleNtfy={() => void handleSendSampleNtfy()}
              onVerifyDnseOtp={handleVerifyDnseOtp}
              onRequestEmailOtp={handleRequestEmailOtp}
              onRequestSmartOtpHandoff={handleRequestSmartOtpHandoff}
              onSwitchBrokerMode={(m) => void handleSwitchBrokerMode(m)}
              onBuyRecommended={handleBuyDirect}
              onSellPosition={(sym, qty, px) => handleSellHolding(sym, qty, px, true)}
              onCheckManualSell={(sym, bpx, qty, days) =>
                void handleCheckManualSell(sym, bpx, qty, days)
              }
              onJumpPracticeWave={(sym) => void handleJumpPracticeWave(sym)}
              onStepPracticeDay={() => void handleReplayAction("step")}
              onExitPracticeMode={() => void handleExitPracticeMode()}
              onOpenProChart={(sym) => {
                setSelectedSymbol(sym);
                setActiveWorkspace("terminal");
              }}
            />
          ) : null}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="tab-terminal"
          hidden={activeWorkspace !== "terminal"}
        >
          {activeWorkspace === "terminal" ? (
            <TerminalWorkspace
              symbols={symbols}
              selectedSymbol={selectedSymbol}
              timeframe={timeframe}
              candles={candles}
              markers={markers}
              signal={signal}
              aiAnalysis={aiAnalysis}
              aiLoading={aiLoading}
              opportunities={opportunities}
              scannerLoading={scannerLoading}
              proposals={proposals}
              replay={replay}
              showEma={showEma}
              showAtrStop={showAtrStop}
              showMarkers={showMarkers}
              budgetVnd={budgetVnd}
              riskProfile={riskProfile}
              allowOddLot={allowOddLot}
              isLiveMode={isLiveMode}
              budgetDecision={budgetDecision}
              decisionLoading={decisionLoading}
              paperCashVnd={portfolio?.cash_vnd ?? null}
              onChangeBudget={handleBudgetChange}
              onChangeRiskProfile={setRiskProfile}
              onToggleOddLot={setAllowOddLot}
              onSyncPaperWallet={() => void handleSyncPaperWallet()}
              onExecuteRecommendedOrder={handleExecuteRecommendedOrder}
              onSelectSymbol={setSelectedSymbol}
              onSelectTimeframe={setTimeframe}
              onToggleEma={() => setShowEma((v) => !v)}
              onToggleAtrStop={() => setShowAtrStop((v) => !v)}
              onToggleMarkers={() => setShowMarkers((v) => !v)}
              onRefreshScanner={() => void refreshScanner()}
              onRunDeepAi={(force) => void handleRunDeepAi(force)}
              onStageProposal={() => void handleStageProposal()}
              onApproveProposal={(id) => void handleApproveProposal(id)}
              onRejectProposal={(id) => void handleRejectProposal(id)}
              onReplayAction={(action, speed) =>
                void handleReplayAction(action, speed !== undefined ? { speed } : undefined)
              }
            />
          ) : null}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="tab-quantlab"
          hidden={activeWorkspace !== "quantlab"}
        >
          {activeWorkspace === "quantlab" ? (
            <QuantLabWorkspace
              report={backtestReport}
              loading={backtestLoading}
              onRunBacktest={(cfg) => void handleRunBacktest(cfg)}
            />
          ) : null}
        </div>

        <div
          role="tabpanel"
          aria-labelledby="tab-execution"
          hidden={activeWorkspace !== "execution"}
        >
          {activeWorkspace === "execution" ? (
            <ExecutionRiskWorkspace
              brokerMode={brokerMode}
              dnseStatus={dnseStatus}
              portfolio={portfolio}
              riskConfig={riskConfig}
              orders={orders}
              stopOrders={stopOrders}
              auditLogs={auditLogs}
              replay={replay}
              ntfyTopicUrl={ntfyTopicUrl}
              onSwitchBrokerMode={(m) => void handleSwitchBrokerMode(m)}
              onRefreshLiveAccount={() => void handleRefreshLiveAccount()}
              onCancelLiveOrder={(id) => void handleCancelLiveOrder(id)}
              onArmServerStopLoss={(sym, qty, px) => void handleArmServerStopLoss(sym, qty, px)}
              onCancelStopOrder={(id) => void handleCancelStopOrder(id)}
              onUpdateRisk={(patch) => void handleUpdateRisk(patch)}
              onTestNtfy={(url) => void handleTestNtfy(url)}
              onOpenKillDialog={() => openModal("kill")}
              onOpenResetDialog={() => openModal("reset")}
              onSellHolding={handleSellHolding}
              onReplayControl={(action, opts) => void handleReplayAction(action, opts)}
            />
          ) : null}
        </div>
      </main>

      <dialog
        ref={confirmDialogRef}
        aria-labelledby="confirm-dialog-heading"
        onClose={() => void handleDialogClose()}
      >
        <div className="p-5">
          <h1 id="confirm-dialog-heading" className="text-sm font-bold uppercase tracking-wider text-ink">
            {modalKind === "live_order" && stagedLiveOrder
              ? `XÁC NHẬN ĐẶT LỆNH TIỀN THẬT TRÊN ENTRADE X (${stagedLiveOrder.side === "BUY" ? "MUA" : "BÁN"} ${stagedLiveOrder.symbol})`
              : modalKind === "kill"
                ? portfolio?.kill_switch_active
                  ? "Mở Khóa Lại Hệ Thống Đặt Lệnh?"
                  : "Kích Hoạt Khóa Dừng Khẩn Cấp?"
                : `Làm Mới Ví Tập Về ${formatVnd(budgetVnd)} đ?`}
          </h1>

          {modalKind === "live_order" && stagedLiveOrder ? (
            <div className="mt-3 space-y-2 border border-hairline bg-canvas p-3 text-xs">
              <div className="flex justify-between">
                <span className="text-muted">Tài khoản thực thi:</span>
                <span className="font-mono font-bold text-gain">
                  DNSE Entrade X ({dnseStatus?.account_no || "Tiền thật"})
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Lệnh &amp; Mã cổ phiếu:</span>
                <span className="font-mono font-bold text-ink">
                  {stagedLiveOrder.side === "BUY" ? "MUA (LO)" : "BÁN (LO)"} · {stagedLiveOrder.symbol}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Số lượng đặt:</span>
                <span className="font-mono font-bold text-ink tabular-nums">
                  {stagedLiveOrder.quantity} cổ phiếu ({stagedLiveOrder.quantity < 100 ? "Lô lẻ" : "Lô chẵn"})
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Giá đặt LO:</span>
                <span className="font-mono font-bold text-ink tabular-nums">
                  {formatVnd(stagedLiveOrder.priceVnd)} đ / cổ phiếu
                </span>
              </div>
              <div className="flex justify-between border-t border-hairline pt-2">
                <span className="text-muted">Ước tính tổng giá trị lệnh:</span>
                <span className="font-mono text-sm font-bold text-warn tabular-nums">
                  ~{formatVnd(estOrderValueVnd)} đ (Gói Tiền Mặt 100% · Không Vay Nợ)
                </span>
              </div>
            </div>
          ) : (
            <p className="mt-2 text-xs leading-relaxed text-muted">
              {modalKind === "kill"
                ? portfolio?.kill_switch_active
                  ? "Sau khi mở khóa, bạn có thể tiếp tục tạo đề xuất và đặt lệnh trong giới hạn an toàn vốn."
                  : "Kích hoạt sẽ lập tức chặn mọi lệnh MUA mới, tạm dừng bộ phát lại và gửi cảnh báo khẩn qua ntfy."
                : `Hệ thống sẽ xóa các lệnh thử nghiệm cũ và nạp lại đúng ${formatVnd(budgetVnd)} đ vào Ví Tập.`}
            </p>
          )}

          <form method="dialog" className="mt-4 flex justify-end gap-2">
            <button
              value="cancel"
              autoFocus
              className="border border-hairline bg-elevated px-3.5 py-1.5 font-mono text-xs text-ink hover:border-subtle"
            >
              Hủy
            </button>
            <button
              value="confirm"
              className={`border px-3.5 py-1.5 font-mono text-xs font-semibold ${
                modalKind === "live_order"
                  ? "border-gain bg-gain/25 text-gain hover:bg-gain/35"
                  : "border-loss bg-loss/20 text-loss hover:bg-loss/30"
              }`}
            >
              {modalKind === "live_order" && stagedLiveOrder
                ? `Gửi Lệnh ${stagedLiveOrder.side === "BUY" ? "MUA" : "BÁN"} Thật (${formatVnd(estOrderValueVnd)} đ)`
                : "Xác Nhận"}
            </button>
          </form>
        </div>
      </dialog>
    </div>
  );
}
