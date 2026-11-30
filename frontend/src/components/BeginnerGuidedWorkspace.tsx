import { type FormEvent, useEffect, useState } from "react";
import {
  Award,
  Bell,
  BookOpen,
  Bot,
  CheckCircle2,
  Clock,
  Cpu,
  FastForward,
  KeyRound,
  Mail,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Smartphone,
  Sparkles,
  TrendingUp,
  XCircle,
  Zap,
} from "lucide-react";
import type {
  ApexOmniscientTelemetry,
  BeginnerAutopilotPlan,
  BrokerMode,
  DerivativeTournamentSignal,
  DNSEConnectionStatus,
  DNSEOtpType,
  InterMarketMacroCompass,
  LiveAutoBotStatus,
  PanelMLTrainingSummary,
  PortfolioSummary,
  PositionExitAdvice,
  ReplayStatus,
  RiskProfileCode,
  SymbolMeta,
  ThompsonBanditSnapshot,
  ThousandCaseAndTopUpBundle,
} from "../types/terminal";
import { formatCompactVnd, formatInt, formatPct, formatVnd } from "../utils/format";

interface BeginnerGuidedWorkspaceProps {
  plan: BeginnerAutopilotPlan | null;
  loading: boolean;
  brokerMode: BrokerMode;
  dnseStatus: DNSEConnectionStatus | null;
  autoBotStatus: LiveAutoBotStatus | null;
  autoBotScanning: boolean;
  otpBusy: boolean;
  budgetVnd: number;
  riskProfile: RiskProfileCode;
  portfolio: PortfolioSummary | null;
  replay: ReplayStatus | null;
  symbols: SymbolMeta[];
  manualExitAdvice: PositionExitAdvice | null;
  exitLoading: boolean;
  onChangeBudget: (val: number) => void;
  onChangeRiskProfile: (profile: RiskProfileCode) => void;
  onSyncPaperWallet: () => void;
  onRefreshLiveAccount: () => void;
  onToggleAutoBot: (enabled: boolean) => void;
  onRunAutoBotNow: () => void;
  onSendSampleNtfy: () => void;
  onVerifyDnseOtp: (passcode: string, otpType: DNSEOtpType) => Promise<void>;
  onRequestEmailOtp: () => Promise<void>;
  onRequestSmartOtpHandoff: () => Promise<void>;
  onSwitchBrokerMode: (mode: BrokerMode) => void;
  onBuyRecommended: (symbol: string, qty: number, priceVnd: number, sl: number, tp: number) => void;
  onSellPosition: (symbol: string, qty: number, priceVnd: number) => void;
  onCheckManualSell: (symbol: string, buyPrice: number, qty: number, daysHeld: number) => void;
  onJumpPracticeWave: (symbol: string) => void;
  onStepPracticeDay: () => void;
  onExitPracticeMode: () => void;
  onOpenProChart: (symbol: string) => void;
}

const QUICK_BUDGETS: Array<{ label: string; value: number }> = [
  { label: "200K", value: 200_000 },
  { label: "500K", value: 500_000 },
  { label: "1 Triệu", value: 1_000_000 },
  { label: "2 Triệu", value: 2_000_000 },
  { label: "5 Triệu", value: 5_000_000 },
  { label: "10 Triệu", value: 10_000_000 },
  { label: "50 Triệu", value: 50_000_000 },
];

export function BeginnerGuidedWorkspace({
  plan,
  loading,
  brokerMode,
  dnseStatus,
  autoBotStatus,
  autoBotScanning,
  otpBusy,
  budgetVnd,
  riskProfile,
  portfolio,
  replay,
  symbols,
  manualExitAdvice,
  exitLoading,
  onChangeBudget,
  onChangeRiskProfile,
  onSyncPaperWallet,
  onRefreshLiveAccount,
  onToggleAutoBot,
  onRunAutoBotNow,
  onSendSampleNtfy,
  onVerifyDnseOtp,
  onRequestEmailOtp,
  onRequestSmartOtpHandoff,
  onSwitchBrokerMode,
  onBuyRecommended,
  onSellPosition,
  onCheckManualSell,
  onJumpPracticeWave,
  onStepPracticeDay,
  onExitPracticeMode,
  onOpenProChart,
}: BeginnerGuidedWorkspaceProps) {
  const [checkSym, setCheckSym] = useState("HPG");
  const [checkBuyPx, setCheckBuyPx] = useState(20_000);
  const [checkQty, setCheckQty] = useState(20);
  const [checkDays, setCheckDays] = useState(3);
  const [masterQuery, setMasterQuery] = useState("");
  const [masterSignalFilter, setMasterSignalFilter] = useState<"ALL" | "BULL" | "BEAR">("ALL");
  const [formulaQuery, setFormulaQuery] = useState("");

  const [otpType, setOtpType] = useState<DNSEOtpType>("smart_otp");
  const [otpCode, setOtpCode] = useState("");
  const [otpFieldError, setOtpFieldError] = useState("");
  const [showReauthOtp, setShowReauthOtp] = useState(false);
  const [futuresSignal, setFuturesSignal] = useState<DerivativeTournamentSignal | null>(null);
  const [futuresLoading, setFuturesLoading] = useState(false);
  const [panelMlSummary, setPanelMlSummary] = useState<PanelMLTrainingSummary | null>(null);
  const [macroCompass, setMacroCompass] = useState<InterMarketMacroCompass | null>(null);
  const [banditSnap, setBanditSnap] = useState<ThompsonBanditSnapshot | null>(null);
  const [fallbackApex, setFallbackApex] = useState<ApexOmniscientTelemetry | null>(null);
  const [fallbackTopup, setFallbackTopup] = useState<ThousandCaseAndTopUpBundle | null>(null);
  const [retuning1000, setRetuning1000] = useState(false);

  const loadTopupAdvisor = async () => {
    try {
      const rt = await fetch("/api/v22/topup-advisor", { credentials: "include" });
      if (rt.ok) {
        const dt = (await rt.json()) as { bundle?: ThousandCaseAndTopUpBundle };
        if (dt.bundle) {
          setFallbackTopup(dt.bundle);
        }
      }
    } catch {
      setFallbackTopup((prev) => prev);
    }
  };

  const handleRetune1000 = async () => {
    setRetuning1000(true);
    try {
      const rr = await fetch("/api/v22/retune-1000-cases", {
        method: "POST",
        credentials: "include",
      });
      if (rr.ok) {
        await loadTopupAdvisor();
        onRefreshLiveAccount();
      }
    } catch {
      setFallbackTopup((prev) => prev);
    } finally {
      setRetuning1000(false);
    }
  };

  const loadFuturesSignal = async (forceRefresh = false) => {
    setFuturesLoading(true);
    try {
      const resp = await fetch(`/api/derivatives/signal${forceRefresh ? "?force=true" : ""}`, {
        credentials: "include",
      });
      if (resp.ok) {
        const raw = (await resp.json()) as { signal?: DerivativeTournamentSignal } & DerivativeTournamentSignal;
        setFuturesSignal(raw.signal ?? raw);
      }
    } catch {
      setFuturesSignal((prev) => prev);
    } finally {
      setFuturesLoading(false);
    }
  };

  useEffect(() => {
    void loadFuturesSignal();
    void loadTopupAdvisor();
    void (async () => {
      try {
        const ra = await fetch("/api/apex/telemetry?allow_network=true", { credentials: "include" });
        if (ra.ok) {
          const da = (await ra.json()) as { apex_telemetry?: ApexOmniscientTelemetry };
          if (da.apex_telemetry) {
            setFallbackApex(da.apex_telemetry);
          }
        }
      } catch {
        setFallbackApex((prev) => prev);
      }
      try {
        const r = await fetch("/api/ml/panel-status", { credentials: "include" });
        if (r.ok) {
          const d = (await r.json()) as { summary?: PanelMLTrainingSummary };
          if (d.summary) {
            setPanelMlSummary(d.summary);
          }
        }
      } catch {
        setPanelMlSummary((prev) => prev);
      }
      try {
        const rc = await fetch("/api/v13/compass", { credentials: "include" });
        if (rc.ok) {
          const dc = (await rc.json()) as {
            macro_compass?: InterMarketMacroCompass;
            bandit_memory?: ThompsonBanditSnapshot;
          };
          if (dc.macro_compass) {
            setMacroCompass(dc.macro_compass);
          }
          if (dc.bandit_memory) {
            setBanditSnap(dc.bandit_memory);
          }
        }
      } catch {
        setMacroCompass((prev) => prev);
      }
    })();
  }, []);

  const inPracticeReplay = Boolean(replay && (replay.running || replay.paused));
  const isLiveMode = brokerMode === "DNSE_LIGHTSPEED_V2" && !inPracticeReplay;
  const otpUnlocked = Boolean(dnseStatus?.trading_token_active);
  const liveCashVnd = dnseStatus?.available_cash_vnd ?? portfolio?.cash_vnd ?? 0;
  const liveNavVnd = portfolio?.nav_vnd ?? dnseStatus?.nav_vnd ?? 0;
  const apexTel = autoBotStatus?.apex_telemetry ?? fallbackApex;
  const topupBundle = autoBotStatus?.t25_topup_bundle ?? fallbackTopup;

  const best = plan?.best_pick ?? null;
  const world = best?.world_knowledge ?? null;
  const mathReport = best?.math_report ?? null;

  const isGreenLight = Boolean(plan?.has_actionable_buy);
  const isYellowLight =
    !isGreenLight && (best?.market_regime.breadth_above_ema20_pct ?? 0) >= 35;

  const rlEntries = apexTel?.meta_rl_engine_weights
    ? Object.entries(apexTel.meta_rl_engine_weights).sort((a, b) => b[1] - a[1])
    : [];
  const topRlArm = rlEntries[0];

  const handleOtpBlur = () => {
    const trimmed = otpCode.trim();
    if (trimmed.length > 0 && !/^\d{4,8}$/.test(trimmed)) {
      setOtpFieldError("Mã OTP phải gồm từ 4 đến 8 chữ số (ví dụ: 012345).");
    }
  };

  const handleOtpFormSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const trimmed = otpCode.trim();
    if (!/^\d{4,8}$/.test(trimmed)) {
      setOtpFieldError("Vui lòng nhập đúng mã số OTP từ 4 đến 8 chữ số.");
      const el = document.getElementById("dnse-otp-input");
      el?.focus();
      return;
    }
    setOtpFieldError("");
    await onVerifyDnseOtp(trimmed, otpType);
    setOtpCode("");
    setShowReauthOtp(false);
  };

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <section
        className={`border p-4 ${
          isLiveMode
            ? "border-gain/60 bg-panel"
            : inPracticeReplay
              ? "border-warn/50 bg-panel"
              : "border-hairline bg-panel"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-gain" aria-hidden="true" />
              <h2 className="text-sm font-bold text-ink">
                {inPracticeReplay
                  ? `CHẾ ĐỘ TẬP SÓNG LỊCH SỬ (${replay?.symbol} · Ngày ${replay?.current_timestamp?.slice(0, 10) ?? ""})`
                  : isLiveMode
                    ? "BUỒNG LÁI TỐI GIẢN TỐI CƯỜNG v22.0 — 1.000 CASE T+2.5 & KẾT NỐI ENTRADE X (100% TIỀN MẶT)"
                    : "CHẾ ĐỘ TẬP GIẢ LẬP (BẤM NÚT BÊN PHẢI ĐỂ QUAY LẠI TIỀN THẬT DNSE)"}
              </h2>
              {isLiveMode && dnseStatus?.connected ? (
                <span className="border border-gain/50 bg-gain/15 px-2 py-0.5 font-mono text-[11px] font-bold text-gain tabular-nums">
                  TK {dnseStatus.account_no} · NAV {formatVnd(liveNavVnd)} đ · Tiền sẵn {formatVnd(liveCashVnd)} đ
                </span>
              ) : null}
            </div>
            <p className="mt-1 text-xs text-muted">
              {inPracticeReplay
                ? "Đang tua nhanh dữ liệu lịch sử bằng ví ảo. Bấm 'Quay Về Tài Khoản Thật' khi muốn giao dịch thật."
                : isLiveMode
                  ? "Tự động kiểm chuẩn 1.000 case thực tế, dự báo xu hướng T+2.5, gợi ý nạp thêm Min–Max Kelly & gài STOP khóa lãi 24/7 trên DNSE."
                  : "Đang ở chế độ ví tập thử nghiệm."}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {inPracticeReplay ? (
              <>
                <button
                  type="button"
                  onClick={onStepPracticeDay}
                  className="flex items-center gap-1.5 border border-gain bg-gain/20 px-3.5 py-1.5 font-mono text-xs font-bold text-gain hover:bg-gain/30"
                >
                  <FastForward className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Qua Ngày Tiếp Theo (+1 Phiên)</span>
                </button>
                <button
                  type="button"
                  onClick={onExitPracticeMode}
                  className="flex items-center gap-1.5 border border-gain/50 bg-elevated px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/15"
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Quay Về Tài Khoản Thật</span>
                </button>
              </>
            ) : isLiveMode ? (
              <>
                <button
                  type="button"
                  onClick={onRefreshLiveAccount}
                  className="flex items-center gap-1.5 border border-gain/40 bg-gain/10 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/20"
                >
                  <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Đồng Bộ Số Dư</span>
                </button>
                <button
                  type="button"
                  onClick={() => onJumpPracticeWave("HPG")}
                  className="flex items-center gap-1.5 border border-hairline bg-elevated px-3 py-1.5 text-xs text-muted hover:text-ink"
                >
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Tập Sóng Ngoài Giờ</span>
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => onSwitchBrokerMode("DNSE_LIGHTSPEED_V2")}
                className="flex items-center gap-1.5 border border-gain bg-gain/20 px-3.5 py-1.5 font-mono text-xs font-bold text-gain hover:bg-gain/30"
              >
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Chuyển Sang Tiền Thật Entrade X</span>
              </button>
            )}
          </div>
        </div>

        {isLiveMode && dnseStatus?.last_error ? (
          <div role="status" className="mt-2.5 border border-warn/50 bg-warn/10 px-3 py-2 text-xs text-warn">
            Lưu ý từ DNSE: {dnseStatus.last_error}
          </div>
        ) : null}

        {isLiveMode ? (
          otpUnlocked && !showReauthOtp ? (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border border-gain/40 bg-gain/10 px-3.5 py-2 text-xs">
              <div className="flex items-center gap-2 text-gain">
                <KeyRound className="h-4 w-4 flex-none" aria-hidden="true" />
                <span className="font-semibold">
                  ĐÃ MỞ KHÓA PHIÊN ĐẶT LỆNH THẬT 8 TIẾNG — Robot tự động thực thi tức thì (Còn {dnseStatus?.trading_token_minutes_left ?? 0} phút).
                </span>
              </div>
              <button
                type="button"
                onClick={() => setShowReauthOtp(true)}
                className="border border-hairline bg-panel px-2.5 py-1 text-[11px] text-muted hover:text-ink"
              >
                Gia hạn OTP
              </button>
            </div>
          ) : (
            <form
              method="post"
              action="/api/dnse/otp/verify"
              aria-labelledby="dnse-otp-heading"
              onSubmit={(ev) => void handleOtpFormSubmit(ev)}
              className="mt-3 border border-warn/50 bg-canvas p-3.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <KeyRound className="h-4 w-4 text-warn" aria-hidden="true" />
                  <h3 id="dnse-otp-heading" className="text-xs font-bold uppercase tracking-wider text-warn">
                    MỞ KHÓA PHIÊN ĐẶT LỆNH THẬT 8 TIẾNG (NHẬP 6 SỐ OTP 1 LẦN DUY NHẤT ĐẦU NGÀY)
                  </h3>
                </div>
                {otpUnlocked ? (
                  <button
                    type="button"
                    onClick={() => setShowReauthOtp(false)}
                    className="text-xs text-muted hover:text-ink"
                  >
                    Đóng lại
                  </button>
                ) : null}
              </div>

              <fieldset className="mt-2.5 border border-hairline bg-panel p-2.5">
                <legend className="px-1.5 text-[11px] font-semibold text-ink">
                  Phương thức nhận mã OTP:
                </legend>
                <div className="flex flex-wrap gap-4 text-xs">
                  <div className="flex items-center gap-1.5">
                    <input
                      type="radio"
                      id="otp-method-smart"
                      name="otp_type"
                      value="smart_otp"
                      checked={otpType === "smart_otp"}
                      onChange={() => setOtpType("smart_otp")}
                    />
                    <label htmlFor="otp-method-smart" className="cursor-pointer font-medium text-ink">
                      Smart OTP trên App Entrade X
                    </label>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <input
                      type="radio"
                      id="otp-method-email"
                      name="otp_type"
                      value="email_otp"
                      checked={otpType === "email_otp"}
                      onChange={() => setOtpType("email_otp")}
                    />
                    <label htmlFor="otp-method-email" className="cursor-pointer font-medium text-ink">
                      Mã OTP qua Email
                    </label>
                  </div>
                </div>
              </fieldset>

              <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-12">
                <div className="md:col-span-7">
                  <label htmlFor="dnse-otp-input" className="block text-xs font-semibold text-ink">
                    Nhập 6 chữ số OTP: <span aria-hidden="true" className="text-warn">*</span>
                  </label>
                  <p id="dnse-otp-hint" className="mt-0.5 text-[11px] text-muted">
                    {otpType === "smart_otp"
                      ? "Mở app Entrade X → SmartOTP → Lấy mã OTP → Nhập vào ô dưới (hoặc nhắn thẳng 6 số vào Telegram Bot):"
                      : "Bấm 'Gửi Mã OTP Về Email' bên phải trước, sau đó nhập 6 số mới nhất vào ô dưới:"}
                  </p>
                  <div className="mt-2 flex flex-wrap items-center gap-2">
                    <input
                      type="text"
                      id="dnse-otp-input"
                      name="passcode"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      autoCorrect="off"
                      autoCapitalize="none"
                      spellCheck={false}
                      enterKeyHint="done"
                      pattern="[0-9]{4,8}"
                      maxLength={8}
                      value={otpCode}
                      onChange={(ev) => {
                        setOtpCode(ev.target.value);
                        if (otpFieldError) {
                          setOtpFieldError("");
                        }
                      }}
                      onBlur={handleOtpBlur}
                      aria-describedby={otpFieldError ? "dnse-otp-hint dnse-otp-error" : "dnse-otp-hint"}
                      aria-invalid={otpFieldError ? "true" : undefined}
                      required
                      className="otp-code-input w-48 border border-hairline bg-panel text-ink"
                    />
                    <button
                      type="submit"
                      disabled={otpBusy}
                      className="border border-gain bg-gain/25 px-4 py-2.5 font-mono text-xs font-bold text-gain hover:bg-gain/35 disabled:opacity-50"
                    >
                      {otpBusy ? "Đang xác thực..." : "Mở Khóa 8 Tiếng"}
                    </button>
                  </div>
                  {otpFieldError ? (
                    <p id="dnse-otp-error" role="status" className="mt-1.5 text-xs font-medium text-loss">
                      {otpFieldError}
                    </p>
                  ) : null}
                </div>

                <div className="flex flex-col justify-center gap-2 border-t border-hairline pt-2 md:col-span-5 md:border-l md:border-t-0 md:pl-3 md:pt-0">
                  {otpType === "smart_otp" ? (
                    <button
                      type="button"
                      disabled={otpBusy}
                      onClick={() => void onRequestSmartOtpHandoff()}
                      className="flex items-center justify-center gap-1.5 border border-hairline bg-panel px-3 py-2 text-xs font-medium text-ink hover:border-gain hover:text-gain"
                    >
                      <Smartphone className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
                      <span>Đẩy Popup Lên App Entrade X</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={otpBusy}
                      onClick={() => void onRequestEmailOtp()}
                      className="flex items-center justify-center gap-1.5 border border-gain/50 bg-gain/15 px-3 py-2 text-xs font-semibold text-gain hover:bg-gain/25"
                    >
                      <Mail className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Gửi Mã OTP Về Email Ngay</span>
                    </button>
                  )}
                  <p className="text-[11px] text-subtle">
                    Chuẩn bảo mật UBCK &amp; DNSE yêu cầu xác thực OTP 1 lần cho mỗi phiên giao dịch 8 tiếng.
                  </p>
                </div>
              </div>
            </form>
          )
        ) : null}

        {isLiveMode ? (
          <div
            className={`mt-3 border p-3.5 ${
              autoBotStatus?.enabled
                ? "border-gain/50 bg-gain/5"
                : "border-hairline bg-canvas"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-start gap-2.5">
                <Bot
                  className={`mt-0.5 h-5 w-5 flex-none ${
                    autoBotStatus?.enabled ? "text-gain" : "text-muted"
                  }`}
                  aria-hidden="true"
                />
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-ink">
                      SIÊU LÕI TỰ TRỊ 8 NGÁCH TINH HOA — PHẢN XẠ KEEP-ALIVE {autoBotStatus?.interval_seconds ?? 15} GIÂY
                    </h3>
                    <span
                      className={`border px-2 py-0.5 font-mono text-[10px] font-bold ${
                        autoBotStatus?.enabled
                          ? "border-gain bg-gain/20 text-gain"
                          : "border-hairline bg-panel text-muted"
                      }`}
                    >
                      {autoBotStatus?.enabled ? "TỰ TRỊ KHÉP KÍN 100%" : "ĐANG TẠM DỪNG"}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-ink">
                    {autoBotStatus?.last_action_vi ??
                      "Đang trực chiến 15s trên 482 Chứng quyền CW + 3 Sàn HOSE/HNX/UPCOM bằng 160 Huyền thoại + 148 Toán + 8 Ngách Tinh Hoa."}
                  </p>
                  <div className="mt-1.5 flex flex-wrap gap-3 font-mono text-[11px] text-muted tabular-nums">
                    <span>{autoBotStatus?.session_label_vi ?? "—"}</span>
                    <span>Chu kỳ: {autoBotStatus?.interval_seconds ?? 15}s</span>
                    <span>Đã quét: {autoBotStatus?.scan_count ?? 0} vòng</span>
                    <span>Lệnh tự đặt: {autoBotStatus?.auto_orders_placed ?? 0}</span>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-2 border border-hairline bg-panel px-3 py-1.5 text-xs">
                  <input
                    type="checkbox"
                    id="autobot-master-toggle"
                    checked={autoBotStatus?.enabled ?? true}
                    onChange={(ev) => onToggleAutoBot(ev.target.checked)}
                  />
                  <label htmlFor="autobot-master-toggle" className="cursor-pointer font-semibold text-ink">
                    Tự Động Mua &amp; Bán
                  </label>
                </div>

                <button
                  type="button"
                  disabled={autoBotScanning}
                  onClick={onRunAutoBotNow}
                  className="flex items-center gap-1.5 border border-gain/50 bg-gain/15 px-3 py-1.5 font-mono text-xs font-semibold text-gain hover:bg-gain/25 disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{autoBotScanning ? "Đang quét 8 Ngách..." : "Quét & Thực Thi Ngay"}</span>
                </button>

                <button
                  type="button"
                  onClick={onSendSampleNtfy}
                  className="flex items-center gap-1.5 border border-hairline bg-panel px-3 py-1.5 text-xs text-ink hover:border-gain hover:text-gain"
                >
                  <Bell className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
                  <span>Test Báo Điện Thoại</span>
                </button>
              </div>
            </div>

            <div className="mt-3 border-t border-hairline pt-3">
              <div className="text-[11px] font-bold uppercase tracking-wider text-gain">
                CHỌN MỤC TIÊU TỰ TRỊ (BẤM LÀ ĐỔI THUẬT TOÁN MUA BÁN THẬT NGAY):
              </div>
              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {(
                  [
                    {
                      code: "AUTO_MAX_COMPOUND_NEXUS",
                      title: "Tối Giản Tối Cường (Khuyên dùng)",
                      desc: "Tự động leo thang +200% → +1 Triệu → Mua Nhà theo Kelly g* cao nhất",
                    },
                    {
                      code: "AUTO_TURBO_200PCT_MONTH1",
                      title: "Xung Kích +200% Tháng Đầu",
                      desc: "Ưu tiên Lô 100 CW IV Rẻ (5x–8x) & UPCOM ±15% (cầu chì -18%)",
                    },
                    {
                      code: "AUTO_CAMPAIGN_1M_VND",
                      title: "Băng Chuyền +1.000.000 Đ",
                      desc: "Quay vòng lệch pha T+2.5 liên tục & lấy lãi mồi bắn CW Mỡ Nó Rán Nó",
                    },
                    {
                      code: "AUTO_HOUSE_VAULT_COMPOUNDER",
                      title: "Két Sắt Tích Sản Mua Nhà",
                      desc: "Siết chặt rủi ro, ưu tiên Siêu cổ Bền Vững & tự khóa CW bảo vệ vốn lớn",
                    },
                  ] as const
                ).map((gm) => {
                  const activeMode = autoBotStatus?.goal_mode ?? "AUTO_MAX_COMPOUND_NEXUS";
                  return (
                    <label
                      key={gm.code}
                      className="cursor-pointer border-2 border-transparent bg-panel p-2.5 text-xs outline outline-1 outline-hairline has-[:checked]:border-gain has-[:checked]:bg-gain/10"
                    >
                      <input
                        type="radio"
                        name="autobot-goal-mode"
                        value={gm.code}
                        checked={activeMode === gm.code}
                        onChange={() => {
                          void fetch("/api/autobot/goal", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            credentials: "include",
                            body: JSON.stringify({ goal_mode: gm.code }),
                          }).then(() => onRefreshLiveAccount());
                        }}
                        className="mr-1.5 accent-emerald-400"
                      />
                      <span className="font-bold text-ink">{gm.title}</span>
                      <p className="mt-1 text-[11px] text-muted">{gm.desc}</p>
                    </label>
                  );
                })}
              </div>

              {apexTel ? (
                <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  <article className="[container-type:inline-size] border border-hairline bg-panel p-2.5 text-xs">
                    <header className="flex items-center justify-between gap-1">
                      <span className="flex items-center gap-1 text-[10px] font-bold uppercase text-gain">
                        <Zap className="h-3 w-3" aria-hidden="true" />
                        Tốc Độ Mạng &amp; Lõi Toán
                      </span>
                      <span className="font-mono text-[10px] font-bold text-ink tabular-nums">
                        {autoBotStatus?.interval_seconds ?? 15}s/vòng
                      </span>
                    </header>
                    <p className="mt-1 font-mono text-[11px] font-bold text-ink tabular-nums">
                      Keep-Alive {apexTel.board_keepalive_latency_ms > 0 ? `${apexTel.board_keepalive_latency_ms.toFixed(0)} ms` : "Sẵn sàng"} · Tính 8 Ngách {apexTel.computed_in_ms.toFixed(1)} ms
                    </p>
                  </article>

                  <article className="[container-type:inline-size] border border-hairline bg-panel p-2.5 text-xs">
                    <header className="flex items-center justify-between gap-1">
                      <span className="text-[10px] font-bold uppercase text-gain">Đồng Hồ T+2.5 Intraday</span>
                      <span className="font-mono text-[10px] font-bold text-ink tabular-nums">
                        x{apexTel.intraday_clock.buy_kelly_boost_mult.toFixed(2)}
                      </span>
                    </header>
                    <p className="mt-1 text-[11px] text-ink">{apexTel.intraday_clock.window_title_vi}</p>
                  </article>

                  <article className="[container-type:inline-size] border border-hairline bg-panel p-2.5 text-xs">
                    <header className="flex items-center justify-between gap-1">
                      <span className="text-[10px] font-bold uppercase text-gain">Hàng Hóa Thế Giới Dẫn Sóng</span>
                      <span className="font-mono text-[10px] text-muted tabular-nums">
                        {apexTel.favored_commodity_symbols.length} mã hưởng lợi
                      </span>
                    </header>
                    <p className="mt-1 font-mono text-[11px] text-ink tabular-nums">
                      {apexTel.commodity_pulses.length > 0
                        ? apexTel.commodity_pulses
                            .slice(0, 3)
                            .map((cp) => `${cp.yahoo_code.replace("=F", "")} ${cp.change_1d_pct >= 0 ? "+" : ""}${cp.change_1d_pct.toFixed(1)}%`)
                            .join(" · ")
                        : "Đang đồng bộ Dầu Brent, Khí/Đạm, Đồng, Vàng"}
                    </p>
                  </article>

                  <article className="[container-type:inline-size] border border-hairline bg-panel p-2.5 text-xs">
                    <header className="flex items-center justify-between gap-1">
                      <span className="text-[10px] font-bold uppercase text-gain">Lô Lẻ G4 · Meta-RL · Cloud 90s</span>
                      <span className="font-mono text-[10px] font-bold text-gain">ONLINE</span>
                    </header>
                    <p className="mt-1 font-mono text-[11px] text-ink tabular-nums">
                      {apexTel.odd_lot_arbitrage_opportunities.length > 0
                        ? `Lô lẻ hời: ${apexTel.odd_lot_arbitrage_opportunities.slice(0, 2).join(", ")}`
                        : topRlArm
                          ? `Ưu tiên ${topRlArm[0]} (${topRlArm[1].toFixed(2)}x) · Dự phòng Cloud 90s`
                          : "Tự học EXP3 & Dự phòng Cloud 90s"}
                    </p>
                  </article>
                </div>
              ) : null}

              {autoBotStatus?.autonomous_queue_preview && autoBotStatus.autonomous_queue_preview.length > 0 ? (
                <div className="mt-3 border border-gain/40 bg-panel p-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] font-bold text-gain">
                    <span>
                      HÀNG ĐỢI THỰC THI KELLY g* THỜI GIAN THỰC (1.000 CASE T+2.5 + 160 HUYỀN THOẠI + 148 TOÁN):
                    </span>
                    <span className="text-[10px] text-ink tabular-nums">
                      LIVE {autoBotStatus.autonomous_queue_preview[0]?.synced_at_hms ?? "Tức thời"} · Chống mua đuổi &gt;+{topupBundle?.calibration_1000.learned_anti_chase_3d_max_pct.toFixed(1) ?? "3.2"}% · Lọc tương quan ρ
                    </span>
                  </div>
                  <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                    {autoBotStatus.autonomous_queue_preview.map((qc) => (
                      <article
                        key={qc.symbol}
                        className="[container-type:inline-size] flex flex-col justify-between border border-hairline bg-canvas p-2.5 font-mono text-[11px] tabular-nums"
                      >
                        <header className="flex items-center justify-between gap-1">
                          <strong className="text-ink">
                            #{qc.rank} {qc.symbol} ({qc.asset_kind === "COVERED_WARRANT" ? `100 CW · ${qc.underlying_symbol ?? ""}` : qc.exchange})
                          </strong>
                          <span className="font-bold text-gain">g* +{qc.kelly_log_growth_g_star_pct.toFixed(2)}%</span>
                        </header>
                        <div className="mt-1 space-y-0.5">
                          <p className="text-[10px] text-gain">
                            Thắng T+2.5 (1.000c): {(qc.empirical_1000case_t25_win_pct ?? qc.win_prob_pct).toFixed(1)}% · {qc.bullish_legends_count ?? 96}/{qc.total_legends ?? 160} HT · {qc.bullish_math_count ?? 88}/{qc.total_math_formulas ?? 148} Toán
                          </p>
                          <p className="text-[10px] text-ink">
                            {qc.affordable_now
                              ? `Múc ngay ${qc.recommended_qty} đv @ ${formatVnd(qc.entry_price_vnd)}đ`
                              : `Cần ~${formatVnd(qc.estimated_cost_vnd)}đ (${qc.preview_qty} đv @ ${formatVnd(qc.entry_price_vnd)}đ)`}
                          </p>
                        </div>
                        <footer className="mt-1.5 flex items-center justify-between gap-1 border-t border-hairline pt-1.5 text-[10px] text-muted">
                          <span>
                            +{qc.net_upside_pct.toFixed(1)}%
                            {qc.asset_kind === "COVERED_WARRANT" && (qc.cw_iv_edge_pct ?? 0) !== 0
                              ? ` · IV ${(qc.cw_iv_edge_pct ?? 0) >= 0 ? "Rẻ " : ""}${(qc.cw_iv_edge_pct ?? 0).toFixed(0)}%`
                              : (qc.odd_lot_discount_pct ?? 0) >= 1.5
                                ? ` · Lô lẻ -${(qc.odd_lot_discount_pct ?? 0).toFixed(1)}%`
                                : qc.is_pyramid_addon
                                  ? " · Nhồi Livermore"
                                  : ` · ρ=${(qc.holding_correlation ?? 0).toFixed(2)}`}
                          </span>
                          <button
                            type="button"
                            onClick={() => onOpenProChart(qc.underlying_symbol || qc.symbol)}
                            className="border border-hairline bg-panel px-1.5 py-0.5 text-[10px] text-ink hover:border-gain hover:text-gain"
                          >
                            Nến
                          </button>
                        </footer>
                      </article>
                    ))}
                  </div>
                </div>
              ) : null}

              {topupBundle ? (
                <article
                  className={`topup-advisor-card mt-3 border p-3 text-xs ${
                    topupBundle.topup_plan.urgency_code === "DIAMOND_TOPUP_NOW"
                      ? "border-gain bg-gain/10"
                      : topupBundle.topup_plan.urgency_code === "GOLD_OPTIONAL_TOPUP"
                        ? "border-warn/60 bg-warn/5"
                        : "border-hairline bg-panel"
                  }`}
                >
                  <header className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[11px] font-bold uppercase tracking-wider text-gain">
                        CỐ VẤN NẠP THÊM T+2.5 (MIN – LÔ 100 G1 – MAX KELLY) · KIỂM CHUẨN {formatInt(topupBundle.calibration_1000.cases_scanned)} CASE THỰC TẾ
                      </span>
                      <span
                        className={`border px-2 py-0.5 font-mono text-[10px] font-bold tabular-nums ${
                          topupBundle.topup_plan.should_topup_now
                            ? "border-gain bg-gain/20 text-gain"
                            : "border-hairline bg-canvas text-muted"
                        }`}
                      >
                        {topupBundle.topup_plan.urgency_code === "DIAMOND_TOPUP_NOW"
                          ? "KIM CƯƠNG S+ — NÊN NẠP NGAY"
                          : topupBundle.topup_plan.urgency_code === "GOLD_OPTIONAL_TOPUP"
                            ? "VÀNG A+ — NẠP TÙY CHỌN"
                            : "CHƯA CẦN NẠP THÊM"}
                      </span>
                    </div>
                    <span className="font-mono text-[11px] text-ink tabular-nums">
                      Diamond S+ OOS: <strong className="text-gain">{topupBundle.calibration_1000.diamond_gate_win_rate_pct.toFixed(1)}%</strong> · PF {topupBundle.calibration_1000.diamond_profit_factor.toFixed(2)}
                    </span>
                  </header>

                  <div className="mt-2.5 space-y-2.5">
                    <p className="font-bold text-ink">{topupBundle.topup_plan.headline_vi}</p>
                    <p className="text-[11px] text-muted">{topupBundle.topup_plan.action_guide_vi}</p>

                    {topupBundle.topup_plan.should_topup_now ? (
                      <div className="topup-tier-grid font-mono text-[11px] tabular-nums">
                        <div className="border border-hairline bg-canvas p-2.5">
                          <div className="text-[10px] font-bold uppercase text-muted">1. Nạp Tối Thiểu (Min Đủ Phí)</div>
                          <div className="mt-1 text-sm font-bold text-ink">
                            +{formatVnd(topupBundle.topup_plan.min_topup_vnd)} đ
                          </div>
                          <div className="mt-1 text-[10px] text-gain">
                            Mua {topupBundle.topup_plan.min_total_qty} đv {topupBundle.topup_plan.target_symbol} · Kỳ vọng T+2.5 +{formatVnd(topupBundle.topup_plan.expected_t25_profit_min_vnd)} đ (Sóng +{formatVnd(topupBundle.topup_plan.expected_wave_profit_min_vnd)} đ)
                          </div>
                          <div className="mt-0.5 text-[10px] text-loss">
                            Rủi ro cắt lỗ tối đa: -{formatVnd(topupBundle.topup_plan.max_risk_loss_min_vnd)} đ
                          </div>
                        </div>

                        <div className="border border-gain/50 bg-canvas p-2.5">
                          <div className="text-[10px] font-bold uppercase text-gain">2. Nạp Lô Chẵn 100 G1 (0% Vênh Lẻ)</div>
                          <div className="mt-1 text-sm font-bold text-gain">
                            +{formatVnd(topupBundle.topup_plan.optimal_lot100_topup_vnd)} đ
                          </div>
                          <div className="mt-1 text-[10px] text-ink">
                            Mở khóa {topupBundle.topup_plan.optimal_lot100_qty} đv bảng chính G1 · Khớp &lt;1 giây
                          </div>
                          <div className="mt-0.5 text-[10px] text-gain">
                            Lãi T+2.5 kỳ vọng: +{formatVnd(topupBundle.topup_plan.expected_t25_profit_lot100_vnd)} đ
                          </div>
                        </div>

                        <div className="border border-warn/50 bg-canvas p-2.5">
                          <div className="text-[10px] font-bold uppercase text-warn">
                            3. Nạp Tối Đa Sinh Lời Tối Đại (Max Kelly {topupBundle.topup_plan.kelly_optimal_fraction_pct.toFixed(1)}%)
                          </div>
                          <div className="mt-1 text-sm font-bold text-warn">
                            +{formatVnd(topupBundle.topup_plan.max_topup_vnd)} đ
                          </div>
                          <div className="mt-1 text-[10px] text-gain">
                            Tối đa {topupBundle.topup_plan.max_total_qty} đv · Lãi T+2.5 +{formatVnd(topupBundle.topup_plan.expected_t25_profit_max_vnd)} đ (Sóng +{formatVnd(topupBundle.topup_plan.expected_wave_profit_max_vnd)} đ)
                          </div>
                          <div className="mt-0.5 text-[10px] text-loss">
                            Rủi ro cắt lỗ tối đa: -{formatVnd(topupBundle.topup_plan.max_risk_loss_max_vnd)} đ
                          </div>
                        </div>
                      </div>
                    ) : null}

                    {topupBundle.topup_plan.overbet_warning_vi ? (
                      <p className="border border-hairline bg-canvas px-2.5 py-1.5 text-[11px] text-muted">
                        {topupBundle.topup_plan.overbet_warning_vi}
                      </p>
                    ) : null}
                  </div>

                  <footer className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px] tabular-nums">
                    <span className="text-muted">
                      Top T+2.5:{" "}
                      {topupBundle.top_t25_picks.length > 0
                        ? topupBundle.top_t25_picks
                            .slice(0, 3)
                            .map((pk) => `${pk.symbol} (${pk.empirical_t25_win_prob_pct.toFixed(1)}% · +${pk.expected_t25_net_gain_pct.toFixed(1)}%)`)
                            .join(" · ")
                        : "Đang quét tín hiệu T+2.5..."}
                    </span>
                    <div className="flex flex-wrap items-center gap-2">
                      {topupBundle.topup_plan.target_symbol && topupBundle.topup_plan.target_symbol !== "NONE" ? (
                        <button
                          type="button"
                          onClick={() => onOpenProChart(topupBundle.topup_plan.target_symbol)}
                          className="border border-hairline bg-canvas px-2.5 py-1 text-[11px] text-ink hover:border-gain hover:text-gain"
                        >
                          Soi Nến {topupBundle.topup_plan.target_symbol}
                        </button>
                      ) : null}
                      <button
                        type="button"
                        disabled={retuning1000}
                        onClick={() => void handleRetune1000()}
                        className="flex items-center gap-1 border border-gain/50 bg-gain/15 px-2.5 py-1 text-[11px] font-bold text-gain hover:bg-gain/25 disabled:opacity-50"
                      >
                        <RefreshCw className="h-3 w-3" aria-hidden="true" />
                        <span>{retuning1000 ? "Đang quét 1.000 case..." : "Quét & Chỉnh Lại 1.000 Case"}</span>
                      </button>
                    </div>
                  </footer>
                </article>
              ) : null}
            </div>
          </div>
        ) : null}
      </section>

      <section className="border border-hairline bg-panel p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2.5">
          <div className="flex items-center gap-2">
            <TrendingUp className="h-4 w-4 text-gain" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
                DANH MỤC CỔ PHIẾU THẬT ĐANG GIỮ &amp; TỰ ĐỘNG GỒNG / CHỐT T+2.5
              </h2>
              <p className="text-xs text-muted">
                Robot tự động hoãn bán non khung rũ hàng 13:00–13:38, tự dời lệnh STOP 3 bậc khóa lãi trên server DNSE và tự đảo vốn trong 15s khi chốt lời!
              </p>
            </div>
          </div>
          {portfolio ? (
            <span className="border border-hairline bg-canvas px-2.5 py-1 font-mono text-xs font-bold text-ink tabular-nums">
              Lãi/Lỗ ròng sau phí &amp; thuế:{" "}
              <strong className={portfolio.unrealized_pnl_vnd >= 0 ? "text-gain" : "text-loss"}>
                {portfolio.unrealized_pnl_vnd >= 0 ? "+" : ""}
                {formatVnd(portfolio.unrealized_pnl_vnd)} đ ({formatPct(portfolio.unrealized_pnl_pct, 2, true)})
              </strong>
            </span>
          ) : null}
        </div>

        {plan && plan.holding_sell_advices.length > 0 ? (
          <div className="mt-3 grid grid-cols-1 gap-2.5 md:grid-cols-3">
            {plan.holding_sell_advices.map((adv) => {
              const mustSell =
                adv.action_code === "CAT_LO_NGAY" || adv.action_code === "CHOT_LOI_TOAN_BO";
              const sellHalf = adv.action_code === "CHOT_LOI_MOT_NUA";
              return (
                <article
                  key={adv.symbol}
                  className={`[container-type:inline-size] flex flex-col justify-between border p-3 text-xs ${
                    mustSell
                      ? "border-loss/60 bg-loss/10"
                      : sellHalf
                        ? "border-warn/60 bg-warn/10"
                        : "border-gain/40 bg-canvas"
                  }`}
                >
                  <div>
                    <header className="flex items-center justify-between gap-2">
                      <strong className="font-mono text-sm text-ink">
                        {adv.symbol} · {adv.quantity} cp
                      </strong>
                      <span
                        className={`font-mono text-xs font-bold tabular-nums ${
                          adv.gross_pnl_pct >= 0 ? "text-gain" : "text-loss"
                        }`}
                      >
                        {formatPct(adv.gross_pnl_pct, 2, true)}
                      </span>
                    </header>
                    <div className="mt-1 font-mono text-[11px] text-muted tabular-nums">
                      Vốn {formatVnd(adv.buy_price_vnd)}đ → Nay {formatVnd(adv.current_price_vnd)}đ
                    </div>
                    <p
                      className={`mt-1.5 font-bold ${
                        mustSell ? "text-loss" : sellHalf ? "text-warn" : "text-gain"
                      }`}
                    >
                      {adv.headline_vi}
                    </p>
                    <p className="mt-1 text-[11px] text-ink">{adv.instruction_vi}</p>
                  </div>

                  <footer className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px] tabular-nums">
                    <span className="text-muted">
                      STOP {formatVnd(adv.trailing_stop_vnd)}đ · Đích {formatVnd(adv.next_profit_target_vnd)}đ
                    </span>
                    {adv.settled_t25 ? (
                      <button
                        type="button"
                        onClick={() =>
                          onSellPosition(
                            adv.symbol,
                            sellHalf ? Math.max(1, Math.floor(adv.quantity / 2)) : adv.quantity,
                            adv.current_price_vnd,
                          )
                        }
                        className={`border px-2.5 py-1 text-[11px] font-bold ${
                          mustSell
                            ? "border-loss bg-loss/25 text-loss"
                            : "border-hairline bg-panel text-ink hover:border-gain hover:text-gain"
                        }`}
                      >
                        {sellHalf
                          ? `Bán 1/2 (${Math.max(1, Math.floor(adv.quantity / 2))})`
                          : `Bán ${adv.quantity} cp`}
                      </button>
                    ) : (
                      <span className="border border-warn/40 bg-warn/15 px-2 py-0.5 text-[10px] text-warn">
                        Chờ về T+2.5
                      </span>
                    )}
                  </footer>
                </article>
              );
            })}
          </div>
        ) : (
          <div className="mt-3 border border-hairline bg-canvas p-3 text-xs text-muted">
            {loading
              ? "Đang đồng bộ danh mục cổ phiếu & tính toán điểm chốt lời T+2.5..."
              : isLiveMode
                ? "Hiện đang giữ 100% tiền mặt, sẵn sàng giải ngân vào ứng viên số #1 trong Hàng Đợi Kelly g* ngay khi mở phiên."
                : "Ví Tập hiện chưa giữ cổ phiếu nào."}
          </div>
        )}
      </section>

      <section aria-labelledby="deep-vault-heading" className="apex-drawer-group">
        <div className="mb-2 flex items-center justify-between">
          <h2 id="deep-vault-heading" className="text-xs font-bold uppercase tracking-wider text-muted">
            KHO PHÂN TÍCH CHUYÊN SÂU THEO YÊU CẦU (BẤM VÀO TỪNG NGĂN ĐỂ MỞ — GIỮ MÀN HÌNH CHÍNH TỐI GIẢN &amp; SIÊU MƯỢT)
          </h2>
        </div>

        {topupBundle ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Kiểm Định {formatInt(topupBundle.calibration_1000.cases_scanned)} Case Lịch Sử Thực Tế (Out-of-Sample T+2.5) &amp; Siêu Tham Số Tự Chỉnh
              </span>
              <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                Sniper {topupBundle.calibration_1000.sniper_gate_win_rate_pct.toFixed(1)}% (CI95 {topupBundle.calibration_1000.sniper_ci95_low_pct.toFixed(1)}%–{topupBundle.calibration_1000.sniper_ci95_high_pct.toFixed(1)}%) · Diamond {topupBundle.calibration_1000.diamond_gate_win_rate_pct.toFixed(1)}%
              </span>
            </summary>

            <div className="space-y-3 p-4 text-xs">
              <p className="border border-gain/40 bg-canvas p-2.5 text-ink">
                {topupBundle.calibration_1000.summary_vi}
              </p>

              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4 font-mono text-[11px] tabular-nums">
                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-muted">Baseline Ngẫu Nhiên OOS</div>
                  <div className="mt-1 font-bold text-ink">
                    Thắng {topupBundle.calibration_1000.random_baseline_win_rate_pct.toFixed(2)}% ({formatPct(topupBundle.calibration_1000.random_baseline_net_ret_pct, 2, true)})
                  </div>
                  <div className="mt-0.5 text-[10px] text-subtle">
                    {topupBundle.calibration_1000.distinct_symbols} mã · Embargo {topupBundle.calibration_1000.purge_embargo_bars} phiên
                  </div>
                </div>

                <div className="border border-gain/50 bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-gain">Cổng Sniper T+2.5 (Top 8%)</div>
                  <div className="mt-1 font-bold text-gain">
                    Thắng {topupBundle.calibration_1000.sniper_gate_win_rate_pct.toFixed(2)}% · PF {topupBundle.calibration_1000.sniper_profit_factor.toFixed(2)}
                  </div>
                  <div className="mt-0.5 text-[10px] text-ink">
                    Lãi ròng TB: {formatPct(topupBundle.calibration_1000.sniper_avg_net_return_pct, 2, true)}
                  </div>
                </div>

                <div className="border border-gain bg-gain/10 p-2.5">
                  <div className="text-[10px] uppercase text-gain">Cổng Kim Cương S+ (Top 3%)</div>
                  <div className="mt-1 font-bold text-gain">
                    Thắng {topupBundle.calibration_1000.diamond_gate_win_rate_pct.toFixed(2)}% · PF {topupBundle.calibration_1000.diamond_profit_factor.toFixed(2)}
                  </div>
                  <div className="mt-0.5 text-[10px] text-ink">
                    Lãi ròng TB: {formatPct(topupBundle.calibration_1000.diamond_avg_net_return_pct, 2, true)}
                  </div>
                </div>

                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-muted">Ma Trận Nhầm Lẫn &amp; Tự Chỉnh</div>
                  <div className="mt-1 font-bold text-ink">
                    TP {topupBundle.calibration_1000.confusion_tp} · FP {topupBundle.calibration_1000.confusion_fp} · TN {topupBundle.calibration_1000.confusion_tn} · FN {topupBundle.calibration_1000.confusion_fn}
                  </div>
                  <div className="mt-0.5 text-[10px] text-gain">
                    Chặn mua đuổi &gt;+{topupBundle.calibration_1000.learned_anti_chase_3d_max_pct.toFixed(1)}% · TP {topupBundle.calibration_1000.learned_tp_atr_mult.toFixed(1)}x ATR
                  </div>
                </div>
              </div>

              {topupBundle.calibration_1000.slice_metrics.length > 0 ? (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3 lg:grid-cols-5 font-mono text-[11px] tabular-nums">
                  {topupBundle.calibration_1000.slice_metrics.map((sl) => (
                    <div key={sl.slice_name} className="border border-hairline bg-canvas p-2">
                      <div className="font-bold text-ink">{sl.slice_name} (n={sl.sample_count})</div>
                      <div className="mt-0.5 text-gain">
                        Thắng {sl.sniper_win_rate_pct.toFixed(1)}% · PF {sl.profit_factor.toFixed(2)}
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}

              {topupBundle.calibration_1000.verified_case_samples.length > 0 ? (
                <div
                  tabIndex={0}
                  role="region"
                  aria-labelledby="verified-1000-cases-caption"
                  className="table-wrapper"
                >
                  <table className="w-full border-separate border-spacing-0 text-left font-mono text-[11px] tabular-nums">
                    <caption
                      id="verified-1000-cases-caption"
                      className="border-b border-hairline bg-canvas px-2.5 py-1.5 text-left font-sans text-xs font-bold uppercase tracking-wider text-gain"
                    >
                      Mẫu Case Lịch Sử Độc Lập Điển Hình Đã Kiểm Chứng (Sau Phí &amp; Thuế 0.20% T+2.5)
                    </caption>
                    <thead>
                      <tr className="text-[10px] uppercase text-subtle">
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Mã &amp; Sàn</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Ngày Mua T+0</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Giá Mua</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Xác Suất Dự Báo</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Đỉnh T+2.5..T+7</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Lãi/Lỗ Ròng Thực Tế</th>
                      </tr>
                    </thead>
                    <tbody>
                      {topupBundle.calibration_1000.verified_case_samples.map((cs, idxCs) => (
                        <tr key={`${cs.symbol}-${cs.trade_date}-${idxCs}`} className="odd:bg-panel even:bg-canvas/70">
                          <th scope="row" className="border-b border-hairline px-2.5 py-1.5 font-bold text-ink">
                            {cs.symbol} ({cs.exchange})
                          </th>
                          <td className="border-b border-hairline px-2.5 py-1.5 text-muted">{cs.trade_date}</td>
                          <td className="border-b border-hairline px-2.5 py-1.5 text-ink">{formatVnd(cs.entry_price_vnd)} đ</td>
                          <td className="border-b border-hairline px-2.5 py-1.5 text-gain">{cs.predicted_t25_prob_pct.toFixed(1)}%</td>
                          <td className="border-b border-hairline px-2.5 py-1.5 text-ink">+{cs.peak_t25_pct.toFixed(2)}%</td>
                          <td
                            className={`border-b border-hairline px-2.5 py-1.5 font-bold ${
                              cs.won_t25 ? "text-gain" : "text-loss"
                            }`}
                          >
                            {formatPct(cs.realized_t25_net_pct, 2, true)}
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

        {plan?.campaign_1m ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Chiến Dịch +{plan.campaign_1m.house_shield?.month1_challenge_target_pct.toFixed(0) ?? "200"}% Tháng Đầu, Pháo 100 CW Black-Scholes IV &amp; Bản Đồ Mua Nhà
              </span>
              <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                Đích Tháng 1: {formatVnd(plan.campaign_1m.house_shield?.month1_challenge_target_nav_vnd ?? plan.campaign_1m.target_nav_vnd)} đ · {plan.campaign_1m.cw_sniper_report.passed_safety_cws} CW chuẩn IV
              </span>
            </summary>

            <div className="space-y-3 p-4 text-xs">
              <div className="border border-hairline bg-canvas p-3">
                <div className="flex flex-wrap items-center justify-between gap-2 font-mono tabular-nums">
                  <span>
                    Vốn gốc: <strong>{formatVnd(plan.campaign_1m.baseline_principal_vnd)} đ</strong> → NAV:{" "}
                    <strong className="text-ink">{formatVnd(plan.campaign_1m.current_nav_vnd)} đ</strong> (
                    <strong className={plan.campaign_1m.cumulative_net_profit_vnd >= 0 ? "text-gain" : "text-loss"}>
                      {plan.campaign_1m.cumulative_net_profit_vnd >= 0 ? "+" : ""}
                      {formatVnd(plan.campaign_1m.cumulative_net_profit_vnd)} đ
                    </strong>
                    )
                  </span>
                  <span className="text-warn">
                    Cầu chì bảo vệ vốn: <strong>{formatVnd(plan.campaign_1m.house_shield?.circuit_breaker_nav_vnd ?? plan.campaign_1m.locked_floor_nav_vnd)} đ</strong>
                  </span>
                </div>

                {plan.campaign_1m.staggered_conveyor_status_vi ? (
                  <div className="mt-2 border border-gain/40 bg-panel p-2 font-mono text-[11px] text-ink tabular-nums">
                    <strong className="text-gain">BĂNG CHUYỀN T+2.5:</strong> {plan.campaign_1m.staggered_conveyor_status_vi}
                  </div>
                ) : null}

                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  {plan.campaign_1m.milestones.map((ms) => (
                    <div
                      key={ms.step_index}
                      className={`border p-2 font-mono text-[11px] tabular-nums ${
                        ms.achieved ? "border-gain bg-gain/15 text-gain" : "border-hairline bg-panel text-muted"
                      }`}
                    >
                      <div className="font-bold">{ms.milestone_label_vi}</div>
                      <div className="mt-0.5">
                        NAV: {formatVnd(ms.target_nav_vnd)} đ · Sàn {formatVnd(ms.locked_floor_nav_vnd)} đ
                      </div>
                    </div>
                  ))}
                </div>

                {plan.campaign_1m.house_shield ? (
                  <div className="mt-3 space-y-2 border-t border-hairline pt-2.5">
                    <p className="border border-warn/50 bg-warn/10 p-2 text-[11px] text-ink">
                      <strong className="text-warn">HỘP SỐ BẢO VỆ TIỀN MUA NHÀ:</strong>{" "}
                      {plan.campaign_1m.house_shield.reality_warning_vi}
                    </p>
                    <div
                      tabIndex={0}
                      role="region"
                      aria-labelledby="house-roadmap-caption"
                      className="[container-type:inline-size] max-w-full overflow-auto border border-hairline bg-panel"
                    >
                      <table className="w-full border-separate border-spacing-0 text-left font-mono text-[11px] tabular-nums">
                        <caption
                          id="house-roadmap-caption"
                          className="border-b border-hairline bg-canvas px-2.5 py-1.5 text-left font-sans text-xs font-bold uppercase tracking-wider text-gain"
                        >
                          Bản Đồ Thời Gian Mua Nhà (Cọc 30% = 750 Triệu đ · Mua Đứt = 2,5 Tỷ đ)
                        </caption>
                        <thead className="sticky top-0 z-10 bg-canvas text-[10px] uppercase text-subtle">
                          <tr>
                            <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Phương Án Tích Sản &amp; Lãi Kép</th>
                            <th scope="col" className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5">Nạp Đều/Tháng</th>
                            <th scope="col" className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5">Đủ Cọc 750 Triệu</th>
                            <th scope="col" className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5">Mua Đứt 2,5 Tỷ</th>
                          </tr>
                        </thead>
                        <tbody>
                          {plan.campaign_1m.house_shield.house_scenarios.map((sc, idxSc) => (
                            <tr key={idxSc} className="odd:bg-panel even:bg-canvas/70">
                              <th scope="row" className="sticky left-0 border-b border-hairline bg-inherit px-2.5 py-1.5 font-sans font-semibold text-ink">
                                {sc.scenario_name_vi}
                              </th>
                              <td className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5 text-ink">
                                {formatVnd(sc.monthly_topup_vnd)} đ
                              </td>
                              <td className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5 font-bold text-gain">
                                {sc.months_to_downpayment_750m} tháng ({sc.years_to_downpayment_750m.toFixed(1)} năm)
                              </td>
                              <td className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5 text-ink">
                                {sc.months_to_full_house_2500m} tháng ({sc.years_to_full_house_2500m.toFixed(1)} năm)
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ) : null}
              </div>

              {plan.campaign_1m.cw_sniper_report.watchlist.length > 0 ? (
                <div>
                  <div className="font-bold uppercase tracking-wider text-ink">
                    PHÁO 100 CHỨNG QUYỀN BLACK-SCHOLES + GIẢI NGƯỢC NEWTON-RAPHSON IMPLIED VOLATILITY (IV vs HV):
                  </div>
                  <div className="mt-2 grid grid-cols-1 gap-3 lg:grid-cols-3">
                    {plan.campaign_1m.cw_sniper_report.watchlist.slice(0, 3).map((cw) => (
                      <article
                        key={cw.cw_symbol}
                        className={`[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-2 border p-3 ${
                          cw.snipe_grade === "S_PLUS_SNIPE" ? "border-gain/65 bg-gain/5" : "border-hairline bg-canvas"
                        }`}
                      >
                        <header className="flex items-center justify-between gap-2 border-b border-hairline pb-2">
                          <div>
                            <span className="inline-block border border-gain/50 bg-gain/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-gain">
                              {cw.effective_gearing.toFixed(1)}x · IV {(cw.implied_vol_pct ?? cw.underlying_hv_pct).toFixed(0)}% vs HV {cw.underlying_hv_pct.toFixed(0)}%
                            </span>
                            <h3 className="mt-1 font-mono text-sm font-bold text-ink">
                              {cw.cw_symbol} (Mẹ {cw.underlying_symbol} · {cw.issuer_name})
                            </h3>
                          </div>
                          <div className="text-right font-mono text-xs tabular-nums">
                            <div className="font-bold text-gain">+{cw.expected_cw_gain_pct.toFixed(1)}%</div>
                            <div className="text-[10px] text-muted">100 CW = {formatVnd(cw.cw_price_vnd * 100)} đ</div>
                          </div>
                        </header>
                        <p className="text-[11px] text-muted">{cw.rationale_vi}</p>
                        <footer className="flex items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px]">
                          <span className="text-loss tabular-nums">SL: {formatVnd(cw.stop_loss_vnd)} đ · Còn {cw.days_to_last_trading}ng</span>
                          <button
                            type="button"
                            onClick={() => onOpenProChart(cw.underlying_symbol)}
                            className="border border-hairline bg-panel px-2 py-0.5 font-semibold text-ink hover:border-gain hover:text-gain"
                          >
                            Soi Mẹ {cw.underlying_symbol}
                          </button>
                        </footer>
                      </article>
                    ))}
                  </div>
                </div>
              ) : null}

              {plan.campaign_1m.all_weather_report && plan.campaign_1m.all_weather_report.top_picks.length > 0 ? (
                <div>
                  <div className="font-bold uppercase tracking-wider text-ink">
                    MŨI NHỌN ĐA THỜI TIẾT 4 MÙA ({plan.campaign_1m.all_weather_report.active_weapon_vi}):
                  </div>
                  <div className="mt-2 grid grid-cols-1 gap-3 lg:grid-cols-3">
                    {plan.campaign_1m.all_weather_report.top_picks.slice(0, 3).map((aw) => (
                      <article
                        key={aw.symbol}
                        className="[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-2 border border-gain/45 bg-canvas p-3"
                      >
                        <header className="flex items-center justify-between gap-2 border-b border-hairline pb-2">
                          <div>
                            <span className="inline-block border border-gain/50 bg-gain/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-gain">
                              {aw.strategy_engine} · {aw.all_weather_score.toFixed(1)}đ
                            </span>
                            <h3 className="mt-1 font-mono text-sm font-bold text-ink">
                              {aw.symbol} ({aw.exchange}) — {aw.company_name}
                            </h3>
                          </div>
                          <div className="text-right font-mono text-xs tabular-nums">
                            <div className="font-bold text-gain">+{aw.expected_quick_gain_pct.toFixed(1)}%</div>
                            <div className="text-[10px] text-muted">RSI(2) {aw.rsi_2.toFixed(1)}</div>
                          </div>
                        </header>
                        <p className="text-[11px] text-muted">{aw.rationale_vi}</p>
                        <footer className="flex items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px]">
                          <span className="text-ink tabular-nums">
                            Vào {formatVnd(aw.entry_price_vnd)}đ · TP {formatVnd(aw.quick_harvest_tp_vnd)}đ
                          </span>
                          <button
                            type="button"
                            onClick={() => onOpenProChart(aw.symbol)}
                            className="border border-hairline bg-panel px-2 py-0.5 font-semibold text-ink hover:border-gain hover:text-gain"
                          >
                            Soi Nến
                          </button>
                        </footer>
                      </article>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          </details>
        ) : null}

        {plan?.barbell_plan ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Tháp 3 Tầng Tự Trị (&gt;50% Siêu Đột Biến · &gt;10% Tên Lửa · Dự Phòng) &amp; AI Chia Tiền Lẻ
              </span>
              <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
                Ưu tiên: {plan.barbell_plan.next_priority_sleeve}
              </span>
            </summary>

            <div className="space-y-3 p-4 text-xs">
              {plan.barbell_plan.ai_residual_cash_plan ? (
                <div className="border border-gain/40 bg-canvas p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-ink">
                      AI Tối Ưu Hạn Mức Tiền Lẻ ({formatVnd(plan.barbell_plan.ai_residual_cash_plan.available_cash_vnd)} đ):
                    </strong>
                    <span className="font-mono text-[11px] text-gain tabular-nums">
                      {plan.barbell_plan.ai_residual_cash_plan.market_regime_mode_vi}
                    </span>
                  </div>
                  <p className="mt-1 text-muted">{plan.barbell_plan.ai_residual_cash_plan.ai_explanation_vi}</p>
                </div>
              ) : null}

              <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
                {[
                  ...(plan.barbell_plan.moonshot_sleeve ? [plan.barbell_plan.moonshot_sleeve] : []),
                  plan.barbell_plan.rocket_sleeve,
                  plan.barbell_plan.reserve_sleeve,
                ].map((slv) => (
                  <article
                    key={slv.sleeve_code}
                    className="[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-2.5 border border-hairline bg-canvas p-3"
                  >
                    <header className="flex items-center justify-between gap-2 border-b border-hairline pb-2">
                      <div>
                        <span className="inline-block border border-gain/50 bg-gain/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-gain">
                          {slv.sleeve_code} ({slv.allocation_pct.toFixed(0)}%)
                        </span>
                        <h3 className="mt-1 font-mono text-sm font-bold text-ink">
                          {slv.symbol} ({slv.exchange}) — {slv.company_name}
                        </h3>
                      </div>
                      <span className="font-mono text-xs font-bold text-gain tabular-nums">
                        +{slv.expected_gain_pct.toFixed(1)}%
                      </span>
                    </header>
                    <p className="text-[11px] text-ink">{slv.rationale_vi}</p>
                    <footer className="flex items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px] tabular-nums">
                      <span>
                        {slv.recommended_shares} cp @ {formatVnd(slv.entry_price_vnd)}đ → {formatVnd(slv.take_profit_target_vnd)}đ
                      </span>
                      <button
                        type="button"
                        onClick={() => onOpenProChart(slv.symbol)}
                        className="border border-hairline bg-panel px-2 py-0.5 font-semibold text-ink hover:border-gain hover:text-gain"
                      >
                        Soi Nến
                      </button>
                    </footer>
                  </article>
                ))}
              </div>
            </div>
          </details>
        ) : null}

        <details>
          <summary className="text-xs font-semibold text-ink">
            <span className="font-bold text-ink">
              Máy Tính Ngân Sách Tay, Phán Quyết Kèo Lẻ ({best?.symbol ?? "—"}) &amp; Công Cụ Hỏi Điểm Bán
            </span>
            <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
              {plan ? `${plan.market_status_badge_vi} · ${plan.compute_latency_ms.toFixed(0)} ms` : `Ngân sách ${formatCompactVnd(budgetVnd)}`}
            </span>
          </summary>

          <div className="space-y-4 p-4 text-xs">
            <div className="grid grid-cols-1 gap-3 border border-hairline bg-canvas p-3 md:grid-cols-12">
              <div className="md:col-span-7">
                <div className="flex flex-wrap gap-1.5">
                  {QUICK_BUDGETS.map((item) => {
                    const selected = Math.abs(budgetVnd - item.value) < 1_000;
                    return (
                      <button
                        key={item.value}
                        type="button"
                        onClick={() => onChangeBudget(item.value)}
                        className={`border px-3 py-1.5 font-mono text-xs font-semibold tabular-nums ${
                          selected
                            ? "border-gain bg-gain/20 text-gain"
                            : "border-hairline bg-panel text-muted hover:text-ink"
                        }`}
                      >
                        {item.label}
                      </button>
                    );
                  })}
                </div>
                <div className="mt-2.5 flex flex-wrap gap-2">
                  <label htmlFor="beginner-budget-input" className="sr-only">
                    Nhập số tiền vốn VND
                  </label>
                  <input
                    id="beginner-budget-input"
                    type="number"
                    min={10_000}
                    step={50_000}
                    value={budgetVnd}
                    onChange={(e) => onChangeBudget(Math.max(10_000, Number(e.target.value) || 200_000))}
                    className="w-48 border border-hairline bg-panel px-3 py-1.5 font-mono text-sm font-bold text-ink tabular-nums"
                  />
                  {isLiveMode ? (
                    liveCashVnd >= 10_000 ? (
                      <button
                        type="button"
                        onClick={() => onChangeBudget(Math.floor(liveCashVnd))}
                        className="border border-gain/50 bg-gain/15 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/25"
                      >
                        Dùng Tiền Thật ({formatVnd(liveCashVnd)} đ)
                      </button>
                    ) : null
                  ) : (
                    <button
                      type="button"
                      onClick={onSyncPaperWallet}
                      className="border border-gain/50 bg-gain/15 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/25"
                    >
                      Nạp {formatCompactVnd(budgetVnd)} Vào Ví Tập
                    </button>
                  )}
                </div>
              </div>

              <div className="flex flex-col justify-between border border-hairline bg-panel p-3 md:col-span-5">
                <div className="flex items-center justify-between">
                  <span className="text-muted">Khẩu vị định lượng:</span>
                  <select
                    id="beginner-profile"
                    aria-label="Mức phân bổ vốn"
                    value={riskProfile}
                    onChange={(e) => onChangeRiskProfile(e.target.value as RiskProfileCode)}
                    className="border border-hairline bg-canvas px-2 py-1 text-xs text-ink"
                  >
                    <option value="SAN_SONG_MANH_BAO">Săn sóng xung kích 500 Alpha</option>
                    <option value="BAN_TIA_XAC_SUAT_CAO">Bắn tỉa xác suất cao</option>
                    <option value="TAP_TRUNG_VON_NHO">Tối ưu vốn nhỏ</option>
                    <option value="CAN_BANG">Cân bằng</option>
                    <option value="AN_TOAN">An toàn cao</option>
                  </select>
                </div>
                {(macroCompass || banditSnap) ? (
                  <p className="mt-2 text-[11px] text-muted">
                    {banditSnap?.summary_vi ?? macroCompass?.summary_vi ?? ""}
                  </p>
                ) : null}
              </div>
            </div>

            {plan && best ? (
              <div className="border border-hairline bg-canvas p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {isGreenLight ? (
                      <CheckCircle2 className="h-4 w-4 text-gain" aria-hidden="true" />
                    ) : isYellowLight ? (
                      <Clock className="h-4 w-4 text-warn" aria-hidden="true" />
                    ) : (
                      <XCircle className="h-4 w-4 text-loss" aria-hidden="true" />
                    )}
                    <strong className="text-ink">
                      {best.verdict_title_vi} ({best.symbol} · {best.master_score.toFixed(1)}/100đ)
                    </strong>
                  </div>
                  {best.should_place_order && best.recommended_shares > 0 ? (
                    <button
                      type="button"
                      onClick={() =>
                        onBuyRecommended(
                          best.symbol,
                          best.recommended_shares,
                          best.recommended_entry_vnd,
                          best.stop_loss_vnd,
                          best.big_wave_target_vnd ?? best.take_profit_vnd,
                        )
                      }
                      className="border border-gain bg-gain/25 px-3 py-1.5 font-mono text-xs font-bold text-gain hover:bg-gain/35"
                    >
                      Đặt Mua Tay {best.recommended_shares} cp {best.symbol} @ {formatVnd(best.recommended_entry_vnd)}đ
                    </button>
                  ) : null}
                </div>
                <p className="mt-1.5 text-muted">{plan.market_advice_plain_vi}</p>
              </div>
            ) : null}

            <div className="border border-hairline bg-canvas p-3">
              <div className="font-semibold text-ink">Kiểm Tra Điểm Bán Cho Bất Kỳ Mã Cổ Phiếu Nào:</div>
              <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-5">
                <div>
                  <label htmlFor="sell-check-sym" className="block text-[10px] text-subtle">
                    Mã Cổ Phiếu
                  </label>
                  <select
                    id="sell-check-sym"
                    value={checkSym}
                    onChange={(e) => setCheckSym(e.target.value)}
                    className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 font-mono text-xs text-ink"
                  >
                    {symbols.map((s) => (
                      <option key={s.symbol} value={s.symbol}>
                        {s.symbol}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="sell-check-px" className="block text-[10px] text-subtle">
                    Giá Mua (VND)
                  </label>
                  <input
                    id="sell-check-px"
                    type="number"
                    step={100}
                    value={checkBuyPx}
                    onChange={(e) => setCheckBuyPx(Number(e.target.value))}
                    className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
                  />
                </div>
                <div>
                  <label htmlFor="sell-check-qty" className="block text-[10px] text-subtle">
                    Số Lượng
                  </label>
                  <input
                    id="sell-check-qty"
                    type="number"
                    min={1}
                    value={checkQty}
                    onChange={(e) => setCheckQty(Number(e.target.value))}
                    className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
                  />
                </div>
                <div>
                  <label htmlFor="sell-check-days" className="block text-[10px] text-subtle">
                    Số Ngày Giữ
                  </label>
                  <input
                    id="sell-check-days"
                    type="number"
                    min={0}
                    value={checkDays}
                    onChange={(e) => setCheckDays(Number(e.target.value))}
                    className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
                  />
                </div>
                <div className="col-span-2 flex items-end sm:col-span-1">
                  <button
                    type="button"
                    disabled={exitLoading}
                    onClick={() => onCheckManualSell(checkSym, checkBuyPx, checkQty, checkDays)}
                    className="w-full border border-gain/50 bg-gain/15 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/25"
                  >
                    {exitLoading ? "Đang tính..." : "Hỏi: Giữ Hay Bán?"}
                  </button>
                </div>
              </div>
              {manualExitAdvice ? (
                <div className="mt-2.5 border border-hairline bg-panel p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-ink">{manualExitAdvice.headline_vi}</strong>
                    <span className="font-mono text-muted tabular-nums">
                      Thị giá: {formatVnd(manualExitAdvice.current_price_vnd)} đ ({formatPct(manualExitAdvice.gross_pnl_pct, 2, true)})
                    </span>
                  </div>
                  <p className="mt-1 text-gain">{manualExitAdvice.instruction_vi}</p>
                </div>
              ) : null}
            </div>
          </div>
        </details>

        {(futuresSignal || (panelMlSummary && panelMlSummary.total_panel_rows > 0)) ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Đấu Trường Phái Sinh VN30F1M (T+0) &amp; Kiểm Định Stacking AI ({panelMlSummary ? `${formatInt(panelMlSummary.total_panel_rows)} mẫu` : "OOS"})
              </span>
              <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                {futuresSignal ? `${futuresSignal.action_title_vi} (${futuresSignal.futures_price.toFixed(1)})` : ""}
              </span>
            </summary>

            <div className="space-y-4 p-4 text-xs">
              {futuresSignal ? (
                <div className="border border-hairline bg-canvas p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-ink">
                      Phái Sinh {futuresSignal.continuous_symbol} ({futuresSignal.krx_order_symbol}) — {futuresSignal.action_title_vi}
                    </strong>
                    <button
                      type="button"
                      disabled={futuresLoading}
                      onClick={() => void loadFuturesSignal(true)}
                      className="flex items-center gap-1 border border-gain/50 bg-gain/15 px-2.5 py-1 font-mono text-[11px] text-gain"
                    >
                      <RefreshCw className="h-3 w-3" aria-hidden="true" />
                      <span>{futuresLoading ? "Đang quét..." : "Làm Mới VN30F1M"}</span>
                    </button>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-muted tabular-nums">
                    Vào {futuresSignal.entry_price.toFixed(1)} · TP1 {futuresSignal.tp1_lock_win_price.toFixed(1)} · TP2 {futuresSignal.tp2_runner_price.toFixed(1)} · SL {futuresSignal.stop_loss_price.toFixed(1)} · Backtest thắng {futuresSignal.backtest_5d.win_rate_pct.toFixed(1)}%
                  </p>
                </div>
              ) : null}

              {panelMlSummary && panelMlSummary.total_panel_rows > 0 ? (
                <div>
                  <div className="mb-2 flex items-center gap-2 font-bold text-ink">
                    <Cpu className="h-4 w-4 text-gain" aria-hidden="true" />
                    <span>
                      Kiểm Thử Độc Lập Out-of-Sample ({formatInt(panelMlSummary.test_rows)} mẫu · Thắng T+2.5: {panelMlSummary.oos_top_decile_t25_win_rate_pct.toFixed(2)}%)
                    </span>
                  </div>
                  <div
                    tabIndex={0}
                    role="region"
                    aria-labelledby="ml-compare-caption"
                    className="table-wrapper"
                  >
                    <table className="ml-compare-table text-left text-xs tabular-nums">
                      <caption id="ml-compare-caption" className="sr-only">
                        Bảng đối chiếu kết quả kiểm thử độc lập giữa 6 mô hình Học máy định lượng
                      </caption>
                      <thead>
                        <tr className="border-b border-hairline text-[11px] uppercase text-subtle">
                          <th scope="col" className="px-3 py-2">Mô Hình Định Lượng</th>
                          <th scope="col" className="px-3 py-2">ROC-AUC</th>
                          <th scope="col" className="px-3 py-2">PR-AUC</th>
                          <th scope="col" className="px-3 py-2">Sai Số Brier</th>
                          <th scope="col" className="px-3 py-2">Tỷ Lệ Thắng T+2.5</th>
                          <th scope="col" className="px-3 py-2">Nổ Sóng Lớn (&ge;+6%..+15%)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {panelMlSummary.model_comparisons.map((mc) => (
                          <tr key={mc.model_name} className="border-b border-hairline/60">
                            <th scope="row" className="px-3 py-2 font-mono font-bold text-ink">
                              {mc.model_name}
                            </th>
                            <td className="px-3 py-2 font-mono text-ink">{mc.roc_auc.toFixed(4)}</td>
                            <td className="px-3 py-2 font-mono text-ink">{mc.pr_auc.toFixed(4)}</td>
                            <td className="px-3 py-2 font-mono text-muted">{mc.brier_score.toFixed(4)}</td>
                            <td className="px-3 py-2 font-mono font-bold text-gain">
                              {mc.top_decile_win_rate_pct.toFixed(2)}%
                            </td>
                            <td className="px-3 py-2 font-mono text-ink">
                              {mc.top_decile_explosive_rate_pct.toFixed(2)}%
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </div>
          </details>
        ) : null}

        {(world || mathReport) ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Kho Tri Thức {world?.total_masters ?? 160} Huyền Thoại Thế Giới &amp; {mathReport?.total_formulas ?? 148} Công Thức Toán Học ({best?.symbol ?? "—"})
              </span>
              <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                {world ? `${world.bullish_masters_count}/${world.total_masters} Huyền thoại` : ""} · {mathReport ? `${mathReport.bullish_formulas_count}/${mathReport.total_formulas} Toán` : ""}
              </span>
            </summary>

            <div className="space-y-4 p-4 text-xs">
              {world ? (
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
                    <div className="flex items-center gap-1.5 font-bold text-ink">
                      <Award className="h-4 w-4 text-gain" aria-hidden="true" />
                      <span>Hội Đồng {world.total_masters} Huyền Thoại Thế Giới ({world.composite_world_score.toFixed(1)}/100đ)</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="flex items-center gap-1.5 border border-hairline bg-canvas px-2.5 py-1">
                        <Search className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                        <label htmlFor="legend-search-input" className="sr-only">
                          Tìm tên huyền thoại
                        </label>
                        <input
                          id="legend-search-input"
                          type="search"
                          value={masterQuery}
                          onChange={(e) => setMasterQuery(e.target.value)}
                          placeholder="Tìm huyền thoại (Simons, Livermore...)"
                          className="w-48 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
                        />
                      </div>
                      <select
                        aria-label="Lọc tín hiệu huyền thoại"
                        value={masterSignalFilter}
                        onChange={(e) => setMasterSignalFilter(e.target.value as "ALL" | "BULL" | "BEAR")}
                        className="border border-hairline bg-canvas px-2.5 py-1 text-xs text-ink"
                      >
                        <option value="ALL">Tất cả ({world.total_masters})</option>
                        <option value="BULL">Ủng hộ mua ({world.bullish_masters_count})</option>
                        <option value="BEAR">Cảnh báo tránh ({world.bearish_masters_count})</option>
                      </select>
                    </div>
                  </div>

                  <div className="quant-accordion">
                    {(world.school_summaries && world.school_summaries.length > 0
                      ? world.school_summaries
                      : [
                          {
                            school_code: "SCH_ALL",
                            school_name_vi: "Hội đồng Huyền thoại Thế giới",
                            master_count: world.master_votes.length,
                            avg_score: world.composite_world_score,
                            bullish_count: world.bullish_masters_count,
                            bearish_count: world.bearish_masters_count,
                          },
                        ]
                    ).map((sch, schIdx) => {
                      const qNorm = masterQuery.trim().toLowerCase();
                      const schoolVotes = world.master_votes.filter((mv) => {
                        const matchSchool =
                          sch.school_code === "SCH_ALL" || (mv.school_vi ?? "") === sch.school_name_vi;
                        if (!matchSchool) return false;
                        if (
                          masterSignalFilter === "BULL" &&
                          mv.signal !== "MUA_MANH" &&
                          mv.signal !== "UNG_HO_MUA"
                        ) {
                          return false;
                        }
                        if (masterSignalFilter === "BEAR" && mv.signal !== "CANH_BAO_BAN") {
                          return false;
                        }
                        if (!qNorm) return true;
                        return (
                          mv.master_name.toLowerCase().includes(qNorm) ||
                          mv.origin_book_or_school.toLowerCase().includes(qNorm) ||
                          mv.finding_vi.toLowerCase().includes(qNorm)
                        );
                      });
                      if (schoolVotes.length === 0) {
                        return null;
                      }
                      return (
                        <details
                          key={sch.school_code}
                          open={schIdx === 0 || qNorm.length > 0 || masterSignalFilter !== "ALL"}
                        >
                          <summary className="text-xs font-semibold text-ink">
                            <span className="font-bold text-ink">{sch.school_name_vi}</span>
                            <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                              {sch.bullish_count}/{sch.master_count} Ủng hộ · TB {sch.avg_score.toFixed(1)}
                            </span>
                          </summary>
                          <div className="grid grid-cols-1 gap-2 border-t border-hairline p-3 md:grid-cols-2 lg:grid-cols-3">
                            {schoolVotes.map((vote) => (
                              <div
                                key={vote.framework_id}
                                className="deferred-quant-card flex flex-col justify-between border border-hairline bg-panel p-2.5 text-xs"
                              >
                                <div>
                                  <div className="flex items-start justify-between gap-2">
                                    <span className="font-bold text-ink">{vote.master_name}</span>
                                    <span className="font-mono text-[10px] font-bold text-gain tabular-nums">
                                      {vote.score.toFixed(0)}đ
                                    </span>
                                  </div>
                                  <p className="mt-1 text-ink">{vote.finding_vi}</p>
                                </div>
                                <div className="mt-2 flex items-start gap-1 border-t border-hairline pt-1.5 text-[11px] text-muted">
                                  <BookOpen className="mt-0.5 h-3 w-3 flex-none text-gain" aria-hidden="true" />
                                  <span>{vote.core_lesson_vi}</span>
                                </div>
                              </div>
                            ))}
                          </div>
                        </details>
                      );
                    })}
                  </div>
                </div>
              ) : null}

              {mathReport ? (
                <div className="border-t border-hairline pt-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
                    <span className="font-bold text-ink">
                      Hệ Thống {mathReport.total_formulas} Công Thức Toán Định Lượng (PSR {mathReport.probabilistic_sharpe_pct.toFixed(1)}% · Omega {mathReport.omega_ratio.toFixed(2)}x)
                    </span>
                    <div className="flex items-center gap-1.5 border border-hairline bg-canvas px-2.5 py-1">
                      <Search className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                      <label htmlFor="formula-search-input" className="sr-only">
                        Tìm công thức toán học
                      </label>
                      <input
                        id="formula-search-input"
                        type="search"
                        value={formulaQuery}
                        onChange={(e) => setFormulaQuery(e.target.value)}
                        placeholder="Tìm công thức (Kalman, VPIN, Hawkes...)"
                        className="w-52 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
                      />
                    </div>
                  </div>

                  <div className="quant-accordion">
                    {mathReport.domain_summaries.map((dom, domIdx) => {
                      const fq = formulaQuery.trim().toLowerCase();
                      const domFormulas = mathReport.formulas.filter((fm) => {
                        if (fm.domain_vi !== dom.domain_name_vi) return false;
                        if (!fq) return true;
                        return (
                          fm.formula_id.toLowerCase().includes(fq) ||
                          fm.name_vi.toLowerCase().includes(fq) ||
                          fm.citation.toLowerCase().includes(fq)
                        );
                      });
                      if (domFormulas.length === 0) {
                        return null;
                      }
                      return (
                        <details key={dom.domain_code} open={domIdx === 0 || fq.length > 0}>
                          <summary className="text-xs font-semibold text-ink">
                            <span className="font-bold text-ink">{dom.domain_name_vi}</span>
                            <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                              {dom.bullish_count}/{dom.formula_count} Tích cực · TB {dom.avg_score.toFixed(1)}
                            </span>
                          </summary>
                          <div className="grid grid-cols-1 gap-2 border-t border-hairline p-3 md:grid-cols-2 lg:grid-cols-3">
                            {domFormulas.map((fm) => (
                              <div
                                key={fm.formula_id}
                                className="flex flex-col justify-between border border-hairline bg-panel p-2.5 text-xs"
                              >
                                <div className="flex items-start justify-between gap-2">
                                  <span className="font-semibold text-ink">
                                    <span className="font-mono text-gain">{fm.formula_id}</span> · {fm.name_vi}
                                  </span>
                                  <span className="font-mono text-[10px] font-bold text-gain tabular-nums">
                                    {fm.score.toFixed(1)}/100
                                  </span>
                                </div>
                                <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-subtle tabular-nums">
                                  <span>{fm.citation}</span>
                                  <span className="text-ink">= {fm.raw_value}</span>
                                </div>
                              </div>
                            ))}
                          </div>
                        </details>
                      );
                    })}
                  </div>
                </div>
              ) : null}
            </div>
          </details>
        ) : null}
      </section>
    </div>
  );
}
