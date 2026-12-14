import type {
  AIAnalysisEnvelope,
  AlphaSignal,
  AuditLogEntry,
  BacktestConfigPayload,
  BacktestReport,
  BeginnerAutopilotPlan,
  BrokerMode,
  ChartSeriesResponse,
  DNSEConnectionStatus,
  DNSEOtpType,
  DNSEStopOrderRecord,
  FinalOrderDecision,
  LiveAutoBotStatus,
  OrderRecord,
  OrderSide,
  PortfolioSummary,
  PositionExitAdvice,
  ProfileUpdatePayload,
  ReleaseUpdateCheck,
  ReplayStatus,
  RiskConfigState,
  RiskProfileCode,
  ScannerOpportunity,
  SymbolMeta,
  SystemProfileEnvelope,
  TradeProposal,
} from "../types/terminal";

export function getStoredCloudToken(): string {
  try {
    return window.sessionStorage.getItem("alphavn_cloud_token") ?? "";
  } catch {
    return "";
  }
}

export function setStoredCloudToken(token: string): void {
  try {
    if (token) {
      window.sessionStorage.setItem("alphavn_cloud_token", token);
    } else {
      window.sessionStorage.removeItem("alphavn_cloud_token");
    }
  } catch {
    return;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const token = getStoredCloudToken();
  const response = await fetch(url, {
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { "X-AlphaVN-Token": token } : {}),
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!response.ok) {
    let detail = `Lỗi HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody.detail) {
        detail = errBody.detail;
      }
    } catch {
      detail = response.statusText || detail;
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export const terminalApi = {
  getAuthStatus: () =>
    requestJson<{ auth_required: boolean; authenticated: boolean }>("/api/auth/status"),

  login: async (password: string) => {
    const res = await requestJson<{
      auth_required: boolean;
      authenticated: boolean;
      token: string;
    }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    });
    if (res.token) {
      setStoredCloudToken(res.token);
    }
    return res;
  },

  logout: async () => {
    setStoredCloudToken("");
    return requestJson<{ authenticated: boolean }>("/api/auth/logout", { method: "POST" });
  },

  listStopOrders: () =>
    requestJson<{ stop_orders: DNSEStopOrderRecord[] }>("/api/dnse/stop-orders"),

  createStopOrder: (payload: {
    symbol: string;
    side: OrderSide;
    quantity: number;
    stop_price_vnd: number;
    order_price_vnd: number;
    condition_operator: "<=" | ">=";
    valid_days?: number;
  }) =>
    requestJson<{
      stop_order: DNSEStopOrderRecord;
      stop_orders: DNSEStopOrderRecord[];
    }>("/api/dnse/stop-orders", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  cancelStopOrder: (orderId: string) =>
    requestJson<{
      cancelled_stop_order_id: string;
      stop_orders: DNSEStopOrderRecord[];
    }>(`/api/dnse/stop-orders/${encodeURIComponent(orderId)}`, { method: "DELETE" }),
  getHealth: () =>
    requestJson<{
      status: string;
      broker_mode: BrokerMode;
      active_broker_mode: BrokerMode;
      dnse_ready: boolean;
      dnse: DNSEConnectionStatus;
      autobot: LiveAutoBotStatus;
      live_trading_enabled: boolean;
      execution_mode: string;
      kill_switch_active: boolean;
      gemini_model: string;
      replay: ReplayStatus;
    }>("/api/health"),

  getDnseStatus: (force = false) =>
    requestJson<{
      broker_mode: BrokerMode;
      active_broker_mode: BrokerMode;
      dnse: DNSEConnectionStatus;
      autobot: LiveAutoBotStatus;
    }>(`/api/dnse/status?force=${String(force)}`),

  getAutoBotStatus: () =>
    requestJson<{ autobot: LiveAutoBotStatus }>("/api/autobot/status"),

  configureAutoBot: (payload: { enabled?: boolean; interval_seconds?: number }) =>
    requestJson<{ autobot: LiveAutoBotStatus }>("/api/autobot/config", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  runAutoBotNow: () =>
    requestJson<{
      autobot: LiveAutoBotStatus;
      plan: BeginnerAutopilotPlan;
      portfolio: PortfolioSummary;
      executed_orders: OrderRecord[];
    }>("/api/autobot/run-now", { method: "POST" }),

  requestDnseEmailOtp: () =>
    requestJson<{ sent: boolean; otp_type: string; message_vi: string }>("/api/dnse/otp/email", {
      method: "POST",
    }),

  requestDnseSmartOtpHandoff: () =>
    requestJson<{
      unlocked: boolean;
      message_vi: string;
      dnse_status?: DNSEConnectionStatus;
    }>("/api/dnse/otp/handoff", { method: "POST" }),

  verifyDnseOtp: (passcode: string, otpType: DNSEOtpType) =>
    requestJson<{
      dnse: DNSEConnectionStatus;
      broker_mode: BrokerMode;
      portfolio: PortfolioSummary;
    }>("/api/dnse/otp/verify", {
      method: "POST",
      body: JSON.stringify({ passcode, otp_type: otpType }),
    }),

  switchBrokerMode: (mode: BrokerMode) =>
    requestJson<{
      broker_mode: BrokerMode;
      active_broker_mode: BrokerMode;
      dnse: DNSEConnectionStatus;
      portfolio: PortfolioSummary;
      risk_config: RiskConfigState;
    }>("/api/broker/mode", {
      method: "POST",
      body: JSON.stringify({ mode }),
    }),

  listSymbols: () => requestJson<{ symbols: SymbolMeta[] }>("/api/symbols"),

  getChart: (symbol: string, timeframe = "1D", limit = 240) =>
    requestJson<ChartSeriesResponse>(
      `/api/chart/${encodeURIComponent(symbol)}?timeframe=${encodeURIComponent(timeframe)}&limit=${limit}`,
    ),

  getScanner: (timeframe = "1D") =>
    requestJson<{ as_of: string; count: number; opportunities: ScannerOpportunity[] }>(
      `/api/scanner?timeframe=${encodeURIComponent(timeframe)}`,
    ),

  getSignalDetail: (symbol: string, timeframe = "1D") =>
    requestJson<{ signal: AlphaSignal; ai_analysis: AIAnalysisEnvelope | null }>(
      `/api/signals/${encodeURIComponent(symbol)}?timeframe=${encodeURIComponent(timeframe)}`,
    ),

  getBudgetDecision: (payload: {
    symbol: string;
    budget_vnd: number;
    risk_profile: RiskProfileCode;
    allow_odd_lot: boolean;
    timeframe?: string;
  }) =>
    requestJson<{ decision: FinalOrderDecision }>("/api/advisor/decide", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getBeginnerAutopilot: (payload: {
    budget_vnd: number;
    risk_profile: RiskProfileCode;
    allow_odd_lot: boolean;
  }) =>
    requestJson<{ plan: BeginnerAutopilotPlan; portfolio: PortfolioSummary }>("/api/advisor/autopilot", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  checkWhenToSell: (payload: {
    symbol: string;
    buy_price_vnd: number;
    quantity: number;
    days_held: number;
  }) =>
    requestJson<{ advice: PositionExitAdvice }>("/api/advisor/sell-check", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  runDeepAiAnalysis: (symbol: string, forceRefresh = true, timeframe = "1D") =>
    requestJson<{ ai_analysis: AIAnalysisEnvelope; signal: AlphaSignal }>(
      `/api/ai/analyze/${encodeURIComponent(symbol)}?force_refresh=${String(forceRefresh)}&timeframe=${encodeURIComponent(timeframe)}`,
      { method: "POST" },
    ),

  runBacktest: (payload: BacktestConfigPayload) =>
    requestJson<BacktestReport>("/api/backtest/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getPortfolio: (forceSync = false) =>
    requestJson<{
      broker_mode: BrokerMode;
      active_broker_mode: BrokerMode;
      dnse: DNSEConnectionStatus;
      portfolio: PortfolioSummary;
      risk_config: RiskConfigState;
      ntfy_configured: boolean;
      ntfy_topic_url: string;
    }>(`/api/portfolio?force_sync=${String(forceSync)}`),

  getOrders: (limit = 100, forceSync = false) =>
    requestJson<{ broker_mode: BrokerMode; orders: OrderRecord[] }>(
      `/api/orders?limit=${limit}&force_sync=${String(forceSync)}`,
    ),

  cancelOrder: (orderId: string) =>
    requestJson<{
      cancelled_order_id: string;
      portfolio: PortfolioSummary;
      orders: OrderRecord[];
    }>(`/api/orders/${encodeURIComponent(orderId)}`, { method: "DELETE" }),

  placeManualOrder: (payload: {
    symbol: string;
    side: OrderSide;
    quantity: number;
    price_vnd: number;
    stop_loss_vnd?: number;
    take_profit_vnd?: number;
    allow_odd_lot?: boolean;
  }) =>
    requestJson<{ broker_mode: BrokerMode; order: OrderRecord; portfolio: PortfolioSummary }>(
      "/api/orders",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    ),

  createProposalFromSignal: (symbol: string) =>
    requestJson<{
      proposal?: TradeProposal;
      executed_order?: OrderRecord;
      portfolio?: PortfolioSummary;
    }>(`/api/proposals/from-signal/${encodeURIComponent(symbol)}`, { method: "POST" }),

  listProposals: () => requestJson<{ proposals: TradeProposal[] }>("/api/proposals"),

  approveProposal: (proposalId: string) =>
    requestJson<{ proposal: TradeProposal; order: OrderRecord; portfolio: PortfolioSummary }>(
      `/api/proposals/${encodeURIComponent(proposalId)}/approve`,
      { method: "POST" },
    ),

  rejectProposal: (proposalId: string) =>
    requestJson<{ proposal: TradeProposal }>(
      `/api/proposals/${encodeURIComponent(proposalId)}/reject`,
      { method: "POST" },
    ),

  updateRiskSettings: (payload: Partial<RiskConfigState> & { ntfy_topic_url?: string }) =>
    requestJson<{
      risk_config: RiskConfigState;
      ntfy_topic_url: string;
      portfolio: PortfolioSummary;
    }>("/api/risk/settings", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  setKillSwitch: (active: boolean, reason = "Kích hoạt Khóa Khẩn Cấp") =>
    requestJson<{ portfolio: PortfolioSummary }>("/api/risk/kill-switch", {
      method: "POST",
      body: JSON.stringify({ active, reason }),
    }),

  resetAccount: (initialCashVnd?: number, allowOddLot?: boolean) =>
    requestJson<{ portfolio: PortfolioSummary; risk_config?: RiskConfigState }>("/api/account/reset", {
      method: "POST",
      body: JSON.stringify({
        initial_cash_vnd: initialCashVnd,
        allow_odd_lot: allowOddLot,
      }),
    }),

  controlReplay: (payload: {
    action: "start" | "pause" | "resume" | "stop" | "step" | "speed" | "load" | "jump_wave";
    symbol?: string;
    timeframe?: string;
    speed_multiplier?: number;
  }) =>
    requestJson<{ replay: ReplayStatus; step?: Record<string, unknown> }>("/api/replay/control", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  testNtfyAlert: (topicUrl?: string) => {
    const query = topicUrl ? `?topic_url=${encodeURIComponent(topicUrl)}` : "";
    return requestJson<{
      result: { delivered: boolean; dry_run: boolean; error: string; title: string };
    }>(`/api/alerts/test${query}`, { method: "POST" });
  },

  getAuditLogs: (limit = 60) =>
    requestJson<{ logs: AuditLogEntry[] }>(`/api/audit-logs?limit=${limit}`),

  getSystemProfile: (navVnd?: number) => {
    const query = navVnd !== undefined && navVnd > 0 ? `?nav_vnd=${encodeURIComponent(String(navVnd))}` : "";
    return requestJson<SystemProfileEnvelope>(`/api/system/profile${query}`);
  },

  updateSystemProfile: (payload: ProfileUpdatePayload) =>
    requestJson<SystemProfileEnvelope>("/api/system/profile", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  testServiceConnection: (payload: {
    target: "dnse" | "ai" | "ntfy";
    dnse_api_key?: string;
    dnse_api_secret?: string;
    dnse_account_no?: string;
    gemini_api_key?: string;
    groq_api_key?: string;
    ntfy_topic_url?: string;
  }) =>
    requestJson<{ ok: boolean; target: string; message: string }>("/api/system/test-connection", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  checkReleaseUpdate: () => requestJson<ReleaseUpdateCheck>("/api/system/check-update"),

  exportDiagnostics: () => requestJson<Record<string, unknown>>("/api/system/export-diagnostics"),
};
