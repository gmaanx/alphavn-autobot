import { type FormEvent, useEffect, useState } from "react";
import {
  Award,
  Bell,
  BookOpen,
  Bot,
  Calculator,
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
  Wallet,
  XCircle,
} from "lucide-react";
import type {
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
    void (async () => {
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

  const best = plan?.best_pick ?? null;
  const world = best?.world_knowledge ?? null;
  const mathReport = best?.math_report ?? null;

  const isGreenLight = Boolean(plan?.has_actionable_buy);
  const isYellowLight =
    !isGreenLight && (best?.market_regime.breadth_above_ema20_pct ?? 0) >= 35;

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
                    ? "ĐANG KẾT NỐI TÀI KHOẢN THẬT DNSE ENTRADE X — ĐÁNH TIỀN THẬT TRỰC TIẾP"
                    : "ĐANG Ở CHẾ ĐỘ TẬP GIẢ LẬP (BẤM NÚT BÊN PHẢI ĐỂ QUAY LẠI TIỀN THẬT DNSE)"}
              </h2>
              {isLiveMode && dnseStatus?.connected ? (
                <span className="border border-gain/50 bg-gain/15 px-2 py-0.5 font-mono text-[11px] font-bold text-gain tabular-nums">
                  Tiểu khoản {dnseStatus.account_no} · Lưu ký {dnseStatus.custody_code || "DNSE"}
                </span>
              ) : null}
            </div>
            <p className="mt-1 text-xs text-muted">
              {inPracticeReplay
                ? "Chế độ này chỉ dùng tiền ảo để bạn tua nhanh qua các ngày xem cách bắt sóng. Bấm 'Quay Về Tài Khoản Thật' khi muốn đánh thật!"
                : isLiveMode
                  ? `Số dư tiền mặt thật sẵn có trên Entrade X: ${formatVnd(liveCashVnd)} đ · Mọi lệnh đặt đều dùng Gói Tiền Mặt 100% (Tuyệt đối không tự vay nợ Margin).`
                  : "Hiện đang dùng ví tập đánh thử. Bạn có thể chuyển sang Tài Khoản Thật Entrade X bất cứ lúc nào."}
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
                  <span>Quay Về Tài Khoản Thật Hôm Nay</span>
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
                  <span>Làm Mới Số Dư Thật</span>
                </button>
                <button
                  type="button"
                  onClick={() => onJumpPracticeWave("HPG")}
                  className="flex items-center gap-1.5 border border-hairline bg-elevated px-3 py-1.5 text-xs text-muted hover:text-ink"
                >
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Tập Thử Sóng Lịch Sử (Ngoài Giờ)</span>
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => onSwitchBrokerMode("DNSE_LIGHTSPEED_V2")}
                className="flex items-center gap-1.5 border border-gain bg-gain/20 px-3.5 py-1.5 font-mono text-xs font-bold text-gain hover:bg-gain/30"
              >
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Chuyển Sang Đánh Tiền Thật Entrade X</span>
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
                  ĐÃ MỞ KHÓA ĐẶT LỆNH THẬT ENTRADE X — Bạn có thể bấm Mua / Bán tiền thật ngay mà không cần nhập lại OTP (Còn hiệu lực {dnseStatus?.trading_token_minutes_left ?? 0} phút).
                </span>
              </div>
              <button
                type="button"
                onClick={() => setShowReauthOtp(true)}
                className="border border-hairline bg-panel px-2.5 py-1 text-[11px] text-muted hover:text-ink"
              >
                Gia hạn / Nhập lại OTP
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
                    MỞ KHÓA ĐẶT LỆNH THẬT 2 LỚP (NHẬP OTP 1 LẦN — DÙNG SUỐT 8 TIẾNG)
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
                  Chọn phương thức OTP bạn đang cài trên tài khoản Entrade X:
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
                      Smart OTP trên App điện thoại Entrade X (Phổ biến nhất)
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
                      Mã OTP nhận qua Email
                    </label>
                  </div>
                </div>
              </fieldset>

              <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-12">
                <div className="md:col-span-7">
                  <label htmlFor="dnse-otp-input" className="block text-xs font-semibold text-ink">
                    Nhập mã OTP mở khóa giao dịch: <span aria-hidden="true" className="text-warn">*</span>
                  </label>
                  <p id="dnse-otp-hint" className="mt-0.5 text-[11px] text-muted">
                    {otpType === "smart_otp"
                      ? "Cách lấy 6 số Smart OTP (10 giây): Mở app Entrade X trên điện thoại → Menu góc trái → SmartOTP → Lấy mã OTP cho thiết bị khác → Nhập ngay vào ô dưới:"
                      : "Bấm nút 'Gửi Mã Về Email' bên phải trước, sau đó kiểm tra hộp thư Email và nhập mã số vào ô dưới:"}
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
                      {otpBusy ? "Đang xác thực..." : "Mở Khóa Đặt Lệnh Thật (8 Tiếng)"}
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
                      <span>Đẩy Popup Xác Nhận Lên App Entrade X</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={otpBusy}
                      onClick={() => void onRequestEmailOtp()}
                      className="flex items-center justify-center gap-1.5 border border-gain/50 bg-gain/15 px-3 py-2 text-xs font-semibold text-gain hover:bg-gain/25"
                    >
                      <Mail className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Bấm Để Gửi Mã OTP Về Email Ngay</span>
                    </button>
                  )}
                  <p className="text-[11px] text-subtle">
                    Theo quy định bảo mật của Ủy ban Chứng khoán &amp; DNSE, API Key chỉ được xem số dư, còn muốn đặt lệnh mua/bán tiền thật bắt buộc phải mở khóa OTP 1 lần mỗi phiên 8 tiếng.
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
                      SIÊU LÕI TỰ TRỊ v19.0 — TỰ ĐỘNG PHÂN TÍCH, MUA BÁN &amp; GỒNG LÃI KÉP KELLY g* (482 CW + 3 SÀN)
                    </h3>
                    <span
                      className={`border px-2 py-0.5 font-mono text-[10px] font-bold ${
                        autoBotStatus?.enabled
                          ? "border-gain bg-gain/20 text-gain"
                          : "border-hairline bg-panel text-muted"
                      }`}
                    >
                      {autoBotStatus?.enabled ? "ĐANG TỰ ĐỘNG ĐẶT LỆNH 100%" : "ĐANG TẠM DỪNG"}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-ink">
                    {autoBotStatus?.last_action_vi ??
                      "Robot tự động chấm điểm tốc độ nhân vốn Kelly g* mỗi 45 giây, tự mua Chứng quyền CW / UPCOM / HNX / HOSE và tự gài lệnh STOP khóa lãi trên máy chủ DNSE."}
                  </p>
                  <div className="mt-1.5 flex flex-wrap gap-3 font-mono text-[11px] text-muted tabular-nums">
                    <span>Phiên hiện tại: {autoBotStatus?.session_label_vi ?? "—"}</span>
                    <span>Chu kỳ tự động: {autoBotStatus?.interval_seconds ?? 45}s</span>
                    <span>Số vòng đã quét: {autoBotStatus?.scan_count ?? 0}</span>
                    <span>Lệnh thật đã tự đặt: {autoBotStatus?.auto_orders_placed ?? 0}</span>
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
                    Tự Động Mua &amp; Bán Sinh Lời
                  </label>
                </div>

                <button
                  type="button"
                  disabled={autoBotScanning}
                  onClick={onRunAutoBotNow}
                  className="flex items-center gap-1.5 border border-gain/50 bg-gain/15 px-3 py-1.5 font-mono text-xs font-semibold text-gain hover:bg-gain/25 disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{autoBotScanning ? "Đang thực thi..." : "Chạy Lõi Tự Trị Ngay"}</span>
                </button>

                <button
                  type="button"
                  onClick={onSendSampleNtfy}
                  className="flex items-center gap-1.5 border border-hairline bg-panel px-3 py-1.5 text-xs text-ink hover:border-gain hover:text-gain"
                >
                  <Bell className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
                  <span>Gửi Mẫu Báo Mua/Bán Về ntfy</span>
                </button>
              </div>
            </div>

            <div className="mt-3 border-t border-hairline pt-3">
              <div className="text-[11px] font-bold uppercase tracking-wider text-gain">
                CHỌN MỤC TIÊU ĐỂ ROBOT TỰ ĐỘNG MUA BÁN 100% (KHÔNG CHỈ ĐỂ ĐỌC — BẤM LÀ ĐỔI THUẬT TOÁN ĐẶT LỆNH THẬT NGAY):
              </div>
              <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {(
                  [
                    {
                      code: "AUTO_MAX_COMPOUND_NEXUS",
                      title: "Tự Trị Lãi Kép Khổng Lồ (Khuyên dùng)",
                      desc: "Tự động leo thang +200% → +1 Triệu → Mua Nhà, chọn vũ khí có Kelly g* cao nhất",
                    },
                    {
                      code: "AUTO_TURBO_200PCT_MONTH1",
                      title: "Tự Trị Xung Kích +200% Tháng 1",
                      desc: "Dồn tối đa 58% vốn cho Lô 100 CW 5x–8x & UPCOM ±15% (có cầu chì -18%)",
                    },
                    {
                      code: "AUTO_CAMPAIGN_1M_VND",
                      title: "Tự Trị Băng Chuyền +1 Triệu",
                      desc: "Quay vòng lệch pha T+2.5 liên tục & lấy lãi mồi bắn CW Mỡ Nó Rán Nó",
                    },
                    {
                      code: "AUTO_HOUSE_VAULT_COMPOUNDER",
                      title: "Tự Trị Tích Sản Mua Nhà",
                      desc: "Siết chặt rủi ro, ưu tiên Siêu cổ Bền Vững & tự khóa CW bảo vệ tiền cọc nhà",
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

              {autoBotStatus?.autonomous_queue_preview && autoBotStatus.autonomous_queue_preview.length > 0 ? (
                <div className="mt-2.5 border border-gain/40 bg-panel p-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px] font-bold text-gain">
                    <span>
                      HÀNG ĐỢI THỜI GIAN THỰC (TỰ ĐỘNG ĐỔI MÃ MỖI 30S · ĐÃ KIỂM DUYỆT 160 HUYỀN THOẠI + 148 TOÁN + 500 ALPHA):
                    </span>
                    <span className="text-[10px] text-ink tabular-nums">
                      Đồng bộ LIVE: {autoBotStatus.autonomous_queue_preview[0]?.synced_at_hms ?? "Tức thời"} · Chống mua đuổi &gt;+3.2%
                    </span>
                  </div>
                  <div className="mt-1.5 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                    {autoBotStatus.autonomous_queue_preview.map((qc) => (
                      <div key={qc.symbol} className="border border-hairline bg-canvas p-2 font-mono text-[11px] tabular-nums">
                        <div className="flex items-center justify-between gap-1">
                          <strong className="text-ink">
                            #{qc.rank} {qc.symbol} ({qc.asset_kind === "COVERED_WARRANT" ? `100 CW · Mẹ ${qc.underlying_symbol ?? ""}` : qc.exchange})
                          </strong>
                          <span className="font-bold text-gain">g* +{qc.kelly_log_growth_g_star_pct.toFixed(2)}%</span>
                        </div>
                        <div className="mt-0.5 text-[10px] text-gain">
                          {qc.bullish_legends_count ?? 96}/{qc.total_legends ?? 160} Huyền thoại · {qc.bullish_math_count ?? 88}/{qc.total_math_formulas ?? 148} Toán · Alpha500 {(qc.alpha_500_score ?? 65).toFixed(0)}đ
                        </div>
                        <div className="mt-0.5 text-[10px] text-muted">
                          {qc.affordable_now
                            ? `Đủ tiền múc ngay ${qc.recommended_qty} đv @ ${formatVnd(qc.entry_price_vnd)}đ`
                            : `Chờ tiền T+ về (~${formatVnd(qc.estimated_cost_vnd)}đ) tự múc ${qc.preview_qty} đv`}
                        </div>
                        <div className="mt-0.5 text-[10px] text-subtle">
                          Đích +{qc.net_upside_pct.toFixed(1)}% · Tỷ lệ B {qc.payoff_b_ratio.toFixed(1)}x
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        ) : null}
      </section>

      <section className="border border-hairline bg-panel p-4">
        <div className="flex items-center gap-2 border-b border-hairline pb-2.5">
          <Wallet className="h-4 w-4 text-gain" aria-hidden="true" />
          <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
            BƯỚC 1 — NGÂN SÁCH BẠN MUỐN DÙNG ĐỂ ĐÁNH HÔM NAY
          </h2>
        </div>

        <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-12">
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
                        : "border-hairline bg-canvas text-muted hover:text-ink"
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
                className="w-48 border border-hairline bg-canvas px-3 py-1.5 font-mono text-sm font-bold text-ink tabular-nums"
              />
              {isLiveMode ? (
                liveCashVnd >= 10_000 ? (
                  <button
                    type="button"
                    onClick={() => onChangeBudget(Math.floor(liveCashVnd))}
                    className="border border-gain/50 bg-gain/15 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/25"
                  >
                    Dùng Đúng Tiền Thật Hiện Có ({formatVnd(liveCashVnd)} đ)
                  </button>
                ) : null
              ) : (
                <button
                  type="button"
                  onClick={onSyncPaperWallet}
                  className="border border-gain/50 bg-gain/15 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/25"
                >
                  Nạp Đúng {formatCompactVnd(budgetVnd)} Vào Ví Tập
                </button>
              )}
            </div>
          </div>

          <div className="flex flex-col justify-between border border-hairline bg-canvas p-3 text-xs md:col-span-5">
            <div className="flex items-center justify-between">
              <span className="text-muted">
                {isLiveMode ? "Tiền mặt THẬT sẵn mua (Entrade X):" : "Tiền mặt trong Ví Tập:"}
              </span>
              <span className="font-mono font-bold text-ink tabular-nums">
                {portfolio ? `${formatVnd(portfolio.cash_vnd)} đ` : "—"}
              </span>
            </div>
            <div className="mt-1.5 flex items-center justify-between">
              <span className="text-muted">
                {isLiveMode ? "Tổng tài sản THẬT (Tiền + CP):" : "Tổng tài sản Ví Tập:"}
              </span>
              <span className="font-mono font-bold text-gain tabular-nums">
                {portfolio ? `${formatVnd(portfolio.nav_vnd)} đ` : "—"}
              </span>
            </div>
            <div className="mt-2 flex items-center justify-between border-t border-hairline pt-2">
              <label htmlFor="beginner-profile" className="text-muted">
                Mức phân bổ vốn:
              </label>
              <select
                id="beginner-profile"
                value={riskProfile}
                onChange={(e) => onChangeRiskProfile(e.target.value as RiskProfileCode)}
                className="border border-hairline bg-panel px-2 py-1 text-xs text-ink"
              >
                <option value="SAN_SONG_MANH_BAO">Săn sóng xung kích v12.0 — 500 Alpha RankIC + Stacking Conformal 90%</option>
                <option value="BAN_TIA_XAC_SUAT_CAO">Bắn tỉa xác suất cao (500 Tinh hoa + Conformal 90%)</option>
                <option value="TAP_TRUNG_VON_NHO">Tối ưu vốn nhỏ (200K–5Tr)</option>
                <option value="CAN_BANG">Cân bằng tiêu chuẩn</option>
                <option value="AN_TOAN">Cẩn thận (An toàn cao)</option>
              </select>
            </div>
          </div>
        </div>
      </section>

      <section
        className={`border p-4 ${
          isGreenLight
            ? "border-gain/60 bg-gain/5"
            : isYellowLight
              ? "border-warn/50 bg-warn/5"
              : "border-loss/50 bg-panel"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-3">
          <div className="flex items-center gap-2">
            {isGreenLight ? (
              <CheckCircle2 className="h-5 w-5 text-gain" aria-hidden="true" />
            ) : isYellowLight ? (
              <Clock className="h-5 w-5 text-warn" aria-hidden="true" />
            ) : (
              <XCircle className="h-5 w-5 text-loss" aria-hidden="true" />
            )}
            <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
              BƯỚC 2 — HÔM NAY NÊN MUA GÌ? (500 TINH HOA ALPHA RANKIC + STACKING AI 100.000+ MẪU CONFORMAL 90%)
            </h2>
          </div>

          {plan ? (
            <span
              className={`border px-2.5 py-1 font-mono text-xs font-bold ${
                isGreenLight
                  ? "border-gain bg-gain/20 text-gain"
                  : isYellowLight
                    ? "border-warn bg-warn/20 text-warn"
                    : "border-loss bg-loss/20 text-loss"
              }`}
            >
              {plan.market_status_badge_vi}
            </span>
          ) : null}
        </div>

        {loading && !plan ? (
          <div className="py-10 text-center text-xs text-muted">
            Đang huy động đa luồng 160 Huyền thoại thế giới + 148 Công thức Toán học &amp; Hiệu chuẩn xác suất thắng Bayes...
          </div>
        ) : plan && best ? (
          <div className="mt-3 space-y-4">
            <p className="text-sm leading-relaxed text-ink">{plan.market_advice_plain_vi}</p>

            <div className="border border-hairline bg-canvas p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2.5">
                <div className="flex items-center gap-2">
                  <Cpu className="h-4 w-4 text-gain" aria-hidden="true" />
                  <span className="text-xs font-bold uppercase tracking-wider text-ink">
                    THƯỚC ĐO HỘI TỤ 4 TRỤ CỘT ĐỊNH LƯỢNG ({best.symbol}) — {best.sniper_tier_vi ?? "Đang phân tích"}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-muted tabular-nums">
                  Xử lý song song {best.parallel_workers_used ?? 4} luồng CPU · Tốc độ {plan.compute_latency_ms.toFixed(0)} ms
                </span>
              </div>

              <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                <div className="border border-hairline bg-panel p-2.5 text-xs">
                  <div className="text-[10px] uppercase text-subtle">Độ Hội Tụ Thực Chiến</div>
                  <div className="mt-0.5 font-mono text-base font-bold text-gain tabular-nums">
                    {(best.confluence_win_prob_pct ?? best.master_score).toFixed(1)}%
                  </div>
                  <div className="mt-0.5 text-[11px] text-muted">
                    Điểm tổng hợp: {best.master_score.toFixed(1)}/100
                  </div>
                </div>

                <div className="border border-hairline bg-panel p-2.5 text-xs">
                  <div className="text-[10px] uppercase text-subtle">
                    {world?.total_masters ?? 160} Huyền Thoại Thế Giới
                  </div>
                  <div className="mt-0.5 font-mono text-base font-bold text-ink tabular-nums">
                    {world ? `${world.bullish_masters_count}/${world.total_masters} Ủng hộ` : "—"}
                  </div>
                  <div className="mt-0.5 text-[11px] text-muted">
                    Điểm hội đồng: {world ? `${world.composite_world_score.toFixed(1)}/100` : "—"}
                  </div>
                </div>

                <div className="border border-hairline bg-panel p-2.5 text-xs">
                  <div className="text-[10px] uppercase text-subtle">
                    {mathReport?.total_formulas ?? 148} Công Thức Toán &amp; Bắt Đáy
                  </div>
                  <div className="mt-0.5 font-mono text-base font-bold text-ink tabular-nums">
                    {mathReport ? `${mathReport.bullish_formulas_count}/${mathReport.total_formulas} Tích cực` : "—"}
                  </div>
                  <div className="mt-0.5 text-[11px] text-muted tabular-nums">
                    {mathReport
                      ? `Toán ${mathReport.composite_math_score.toFixed(1)} · PSR ${mathReport.probabilistic_sharpe_pct.toFixed(0)}% · Omega ${mathReport.omega_ratio.toFixed(2)}`
                      : "—"}
                  </div>
                </div>

                <div className="border border-hairline bg-panel p-2.5 text-xs">
                  <div className="text-[10px] uppercase text-subtle">3 AI Học Máy &amp; Khiên STOP 3 Bậc</div>
                  <div className="mt-0.5 font-mono text-base font-bold text-ink tabular-nums">
                    AI Tăng {best.ai_votes.ensemble_prob_pct.toFixed(1)}%
                  </div>
                  <div className="mt-0.5 text-[11px] text-muted tabular-nums">
                    {mathReport
                      ? `CVaR(95%) -${mathReport.cvar_95_pct.toFixed(2)}% · Tự dời STOP Hòa vốn`
                      : `Đồng thuận AI ${best.ai_votes.consensus_score_pct.toFixed(0)}%`}
                  </div>
                </div>
              </div>

              {best.omni_intel ? (
                <div className="mt-2.5 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                  <article className="[container-type:inline-size] border border-hairline bg-panel p-2.5 text-xs">
                    <header className="flex items-center justify-between gap-1">
                      <h4 className="text-[10px] font-semibold uppercase text-subtle">Mắt Thần Nến 15 Phút</h4>
                      <span className={`font-mono text-[10px] font-bold ${best.omni_intel.pulse_15m.intraday_breakout ? "text-gain" : "text-muted"}`}>
                        {best.omni_intel.pulse_15m.intraday_breakout ? "NỔ VOL 15M" : "TÍCH LŨY"}
                      </span>
                    </header>
                    <p className="mt-1 text-[11px] text-ink">{best.omni_intel.pulse_15m.summary_vi}</p>
                  </article>

                  <article className="[container-type:inline-size] border border-hairline bg-panel p-2.5 text-xs">
                    <header className="flex items-center justify-between gap-1">
                      <h4 className="text-[10px] font-semibold uppercase text-subtle">Sóng Ngành &amp; Khối Ngoại</h4>
                      <span className={`font-mono text-[10px] font-bold tabular-nums ${best.omni_intel.board.foreign_net_value_vnd >= 0 ? "text-gain" : "text-loss"}`}>
                        NN {(best.omni_intel.board.foreign_net_value_vnd / 1_000_000).toFixed(0)}Tr
                      </span>
                    </header>
                    <p className="mt-1 text-[11px] text-ink">{best.omni_intel.sector_wave.summary_vi}</p>
                  </article>

                  <article className="[container-type:inline-size] border border-hairline bg-panel p-2.5 text-xs">
                    <header className="flex items-center justify-between gap-1">
                      <h4 className="text-[10px] font-semibold uppercase text-subtle">Khiên Kiểm Toán BCTC</h4>
                      <span className={`font-mono text-[10px] font-bold ${best.omni_intel.fundamental.hard_blocked ? "text-loss" : "text-gain"}`}>
                        {best.omni_intel.fundamental.tier_code === "CO_BAN_KIM_CUONG" ? "KIM CƯƠNG" : "AN TOÀN"}
                      </span>
                    </header>
                    <p className="mt-1 text-[11px] text-ink">{best.omni_intel.fundamental.summary_vi}</p>
                  </article>

                  <article className="[container-type:inline-size] border border-hairline bg-panel p-2.5 text-xs">
                    <header className="flex items-center justify-between gap-1">
                      <h4 className="text-[10px] font-semibold uppercase text-subtle">Vi Cấu Trúc Cá Mập 3 Tầng</h4>
                      <span className="font-mono text-[10px] font-bold text-gain tabular-nums">
                        {best.omni_intel.board.whale_lot_asymmetry_ratio ? `${best.omni_intel.board.whale_lot_asymmetry_ratio.toFixed(2)}x Lệnh` : "LO Khớp Nhanh"}
                      </span>
                    </header>
                    <p className="mt-1 text-[11px] text-ink">
                      {best.omni_intel.board.whale_signal_vi ?? plan?.capital_pacing_mode_vi ?? "Đánh gọn 1 nhịp (<350K)"}
                    </p>
                  </article>
                </div>
              ) : null}

              {best.alpha_500 ? (
                <article className="mt-2.5 [container-type:inline-size] border border-gain/50 bg-panel p-3 text-xs">
                  <header className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-[11px] font-bold uppercase tracking-wider text-gain">
                      Hệ Sinh Thái {best.alpha_500.total_ecosystem_count} Tinh Hoa Alpha + Máy Tự Cắt Nhiễu RankIC ({best.alpha_500.smart_money_phase_vi})
                    </h4>
                    <span className="font-mono text-[11px] font-bold text-ink tabular-nums">
                      Giữ {best.alpha_500.active_ic_verified_count}/{best.alpha_500.total_ecosystem_count} Alpha chuẩn · Khử nhiễu {best.alpha_500.pruned_redundant_or_noisy_count} · Điểm {best.alpha_500.orthogonal_alpha_score.toFixed(1)}/100 (IC-IR {best.alpha_500.ic_ir_ratio.toFixed(2)})
                    </span>
                  </header>
                  <p className="mt-1 text-[11px] text-ink">
                    {best.panel_ml ? best.panel_ml.summary_vi : best.alpha_500.summary_vi} · Độ hút trần {best.alpha_500.ceiling_magnet_score.toFixed(0)}/100 · {best.kelly_conviction_tier_vi ?? "Phân bổ Kelly Thích nghi"}
                  </p>
                </article>
              ) : null}

              {best.monte_carlo ? (
                <article className="mt-2.5 [container-type:inline-size] border border-gain/40 bg-panel p-3 text-xs">
                  <header className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-[11px] font-bold uppercase tracking-wider text-gain">
                      Giả Lập 1.000 Kịch Bản Monte Carlo Đuôi Dày &amp; Chống Spoofing Băng Khớp Lệnh (v13.0)
                    </h4>
                    <span className="font-mono text-[11px] font-bold text-ink tabular-nums">
                      Xác suất Lãi T+2.5: {best.monte_carlo.prob_profit_post_t25_pct.toFixed(1)}% · Nổ Sóng Lớn {best.monte_carlo.prob_hit_big_wave_pct.toFixed(1)}% · Đỉnh P90 +{best.monte_carlo.p90_bull_case_pct.toFixed(1)}% / Đáy P10 {best.monte_carlo.p10_bear_case_pct.toFixed(1)}%
                    </span>
                  </header>
                  <p className="mt-1 text-[11px] text-ink">
                    Chiến thuật bóp cò: {best.execution_tactic_vi ?? "Khớp LO chuẩn"} · {best.omni_intel?.active_tape?.summary_vi ?? "Chờ băng khớp lệnh liên tục"} · {best.omni_intel?.event_shield?.summary_vi ?? "Không có bẫy cổ tức giấy"}
                  </p>
                </article>
              ) : null}

              {(macroCompass || best.bandit_memory || banditSnap) ? (
                <article className="mt-2.5 [container-type:inline-size] border border-hairline bg-panel p-3 text-xs">
                  <header className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-[11px] font-bold uppercase tracking-wider text-ink">
                      La Bàn Liên Thị Trường 08:45 &amp; Trí Nhớ Tự Tiến Hóa Thompson Sampling Tuần Này
                    </h4>
                    {macroCompass ? (
                      <span className={`font-mono text-[11px] font-bold tabular-nums ${macroCompass.morning_bull_trap_warning ? "text-warn" : "text-gain"}`}>
                        S&amp;P500 {macroCompass.sp500.change_1d_pct >= 0 ? "+" : ""}{macroCompass.sp500.change_1d_pct.toFixed(2)}% · DXY {macroCompass.dxy.last_value.toFixed(2)} · Brent {macroCompass.brent_oil.last_value.toFixed(1)} USD · USD/VND {formatVnd(macroCompass.usdvnd.last_value)}
                      </span>
                    ) : null}
                  </header>
                  <p className="mt-1 text-[11px] text-muted">
                    {(best.bandit_memory ?? banditSnap)?.summary_vi ?? macroCompass?.summary_vi ?? ""}
                  </p>
                </article>
              ) : null}

              {best.winrate_calibration ? (
                <article className="mt-2.5 [container-type:inline-size] border border-gain/40 bg-panel p-3 text-xs">
                  <header className="flex flex-wrap items-center justify-between gap-2">
                    <h4 className="text-[11px] font-bold uppercase tracking-wider text-gain">
                      Lõi Hiệu Chuẩn Xác Suất Thắng Thực Nghiệm Bayes &amp; Meta-Labeling ({best.winrate_calibration.tier_vi})
                    </h4>
                    <span className="font-mono text-[11px] font-bold text-ink tabular-nums">
                      Hậu nghiệm Bayes {best.winrate_calibration.bayesian_win_rate_pct.toFixed(1)}% · Cùng pha {best.winrate_calibration.conditional_regime_win_rate_pct.toFixed(1)}% · Profit Factor {best.winrate_calibration.profit_factor.toFixed(2)}x
                    </span>
                  </header>
                  <p className="mt-1 text-[11px] text-ink">
                    {best.winrate_calibration.summary_vi} · Mục tiêu tối ưu +{best.winrate_calibration.optimal_tp_pct.toFixed(1)}% · Chốt bảo vệ -{best.winrate_calibration.optimal_sl_pct.toFixed(1)}%
                  </p>
                </article>
              ) : null}

              <p className="mt-2.5 text-[11px] text-subtle">
                Nguyên tắc trung thực định lượng: Không thuật toán nào đảm bảo thắng cứng 100% trước thiên nga đen; Hệ thống v11.0 dùng Kiểm định Hậu nghiệm Bayes + Meta-Labeling từ chối kèo nhiễu để chỉ đánh khi 160 Huyền thoại + 148 Công thức Toán + 3 AI cùng hội tụ xác suất cao nhất, đồng thời khóa rủi ro bằng lệnh STOP 3 bậc trên máy chủ DNSE.
              </p>
            </div>

            {best.should_place_order && best.recommended_shares > 0 ? (
              <div className="border border-gain/50 bg-canvas p-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="text-xs uppercase tracking-wider text-gain">
                      KÈO MẠNH SỐ #1 PHÙ HỢP TÚI TIỀN {formatVnd(budgetVnd)} Đ HÔM NAY
                    </div>
                    <h3 className="mt-0.5 text-xl font-bold text-ink">
                      MUA {formatInt(best.recommended_shares)} CỔ PHIẾU{" "}
                      <span className="font-mono text-gain">{best.symbol}</span> ({best.company_name ?? best.symbol})
                    </h3>
                    <p className="mt-0.5 text-xs text-muted">
                      Sàn {best.exchange} · Ngành {best.sector} · Điểm hội tụ {best.master_score.toFixed(1)}/100 ·{" "}
                      {world ? `${world.bullish_masters_count}/${world.total_masters} Huyền thoại thế giới đồng thuận mua` : ""}
                    </p>
                  </div>

                  <div className="flex flex-wrap gap-2">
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
                      className="border border-gain bg-gain/25 px-4 py-2 font-mono text-xs font-bold text-gain hover:bg-gain/35"
                    >
                      {isLiveMode
                        ? `ĐẶT LỆNH MUA THẬT ${best.recommended_shares} CP ${best.symbol} TRÊN ENTRADE X`
                        : `Bấm Mua Tập ${best.recommended_shares} cp ${best.symbol}`}
                    </button>
                    <button
                      type="button"
                      onClick={() => onOpenProChart(best.symbol)}
                      className="border border-hairline bg-panel px-3 py-2 text-xs text-muted hover:text-ink"
                    >
                      Xem Biểu Đồ Nến
                    </button>
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-1 gap-2.5 sm:grid-cols-4">
                  <div className="border border-hairline bg-panel p-3">
                    <div className="text-[11px] text-muted">Giá Đặt Mua (Lệnh LO)</div>
                    <div className="mt-1 font-mono text-base font-bold text-ink tabular-nums">
                      {formatVnd(best.recommended_entry_vnd)} đ/cp
                    </div>
                    <div className="mt-0.5 text-[11px] text-subtle">
                      {best.lot_type === "LO_LE" ? "Khớp Lô lẻ (1–99 cp)" : "Khớp Lô chẵn chuẩn"}
                    </div>
                  </div>

                  <div className="border border-hairline bg-panel p-3">
                    <div className="text-[11px] text-muted">Tổng Tiền Tốn (Gồm Phí)</div>
                    <div className="mt-1 font-mono text-base font-bold text-ink tabular-nums">
                      {formatVnd(best.estimated_total_cost_vnd)} đ
                    </div>
                    <div className="mt-0.5 text-[11px] text-subtle tabular-nums">
                      Số dư còn lại: {formatVnd(best.remaining_budget_vnd)} đ
                    </div>
                  </div>

                  <div className="border border-hairline bg-panel p-3">
                    <div className="text-[11px] text-muted">Nếu Sai Thì Mất Tối Đa</div>
                    <div className="mt-1 font-mono text-base font-bold text-loss tabular-nums">
                      -{formatVnd(best.max_loss_if_stopped_vnd)} đ
                    </div>
                    <div className="mt-0.5 text-[11px] text-loss tabular-nums">
                      Cắt lỗ ngay ở {formatVnd(best.stop_loss_vnd)} đ
                    </div>
                  </div>

                  <div className="border border-hairline bg-panel p-3">
                    <div className="text-[11px] text-muted">Mục Tiêu Ăn Sóng Lớn</div>
                    <div className="mt-1 font-mono text-base font-bold text-gain tabular-nums">
                      +{formatVnd(best.expected_profit_at_tp_vnd)} đ
                    </div>
                    <div className="mt-0.5 text-[11px] text-gain tabular-nums">
                      Hướng tới {formatVnd(best.big_wave_target_vnd ?? best.take_profit_vnd)} đ
                    </div>
                  </div>
                </div>

                {best.entrade_steps_vi && best.entrade_steps_vi.length > 0 ? (
                  <div className="mt-4 border-t border-hairline pt-3">
                    <div className="text-xs font-bold uppercase tracking-wider text-ink">
                      Quy Trình Thực Chiến 4 Bước Trực Tiếp Trên Tài Khoản Entrade X:
                    </div>
                    <ol className="mt-2 space-y-1.5 text-xs text-muted">
                      {best.entrade_steps_vi.map((st, idx) => (
                        <li key={idx} className="leading-relaxed text-ink">
                          {st}
                        </li>
                      ))}
                    </ol>
                  </div>
                ) : null}
              </div>
            ) : (
              <div className="border border-hairline bg-canvas p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-base font-bold text-warn">
                      KẾT LUẬN THỰC CHIẾN: HÔM NAY KHÔNG MUA — GIỮ AN TOÀN 100% ({formatVnd(budgetVnd)} Đ TIỀN THẬT)!
                    </h3>
                    <p className="mt-1 text-xs text-muted">
                      Đánh tiền thật khác hẳn chơi game: Khi thị trường chung đang yếu, không xuống tiền hôm nay chính là cách giữ nguyên đạn để ăn trọn con sóng tăng tiếp theo!
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onOpenProChart(best.symbol)}
                    className="border border-hairline bg-panel px-3 py-2 text-xs font-semibold text-ink hover:border-gain hover:text-gain"
                  >
                    Mở Bảng Đặt Lệnh Chuyên Sâu ({best.symbol})
                  </button>
                </div>

                <div className="mt-3 border-t border-hairline pt-3">
                  <div className="text-xs font-semibold text-ink">
                    Top 4 Cổ Phiếu Khỏe Nhất Đang Trong Tầm Ngắm (Bấm Vào Mã Để Xem Hoặc Đặt Lệnh Tay):
                  </div>
                  <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                    {plan.watchlist_candidates.map((cand) => (
                      <button
                        key={cand.symbol}
                        type="button"
                        onClick={() => onOpenProChart(cand.symbol)}
                        className="border border-hairline bg-panel p-2.5 text-left text-xs transition-colors hover:border-gain/60"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-mono font-bold text-ink">
                            #{cand.rank} {cand.symbol}
                          </span>
                          <span className="font-mono text-[11px] text-muted tabular-nums">
                            Điểm {cand.master_score.toFixed(1)}
                          </span>
                        </div>
                        <div className="mt-1 font-mono text-[11px] text-muted tabular-nums">
                          Giá hiện tại: {formatVnd(cand.price_vnd)} đ
                        </div>
                        <div className="mt-0.5 font-mono text-[11px] text-gain tabular-nums">
                          Điểm nổ sóng: {formatVnd(cand.trigger_buy_price_vnd ?? cand.price_vnd * 1.03)} đ
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        ) : null}
      </section>

      {plan?.campaign_1m ? (
        <section className="border border-gain/60 bg-panel p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2.5">
            <div className="flex items-center gap-2">
              <Award className="h-4 w-4 text-gain" aria-hidden="true" />
              <div>
                <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
                  THỬ THÁCH XUNG KÍCH +{plan.campaign_1m.house_shield?.month1_challenge_target_pct.toFixed(0) ?? "200"}% THÁNG ĐẦU &amp; HỘP SỐ MUA NHÀ (v18.0)
                </h2>
                <p className="text-xs text-muted">
                  {plan.campaign_1m.house_shield?.active_gear_title_vi ?? plan.campaign_1m.all_weather_report?.weather_title_vi ?? plan.campaign_1m.hmm_regime_vi}
                </p>
              </div>
            </div>
            <span className="border border-gain bg-gain/15 px-2.5 py-1 font-mono text-[11px] font-bold text-gain tabular-nums">
              Đích +200%: {formatVnd(plan.campaign_1m.house_shield?.month1_challenge_target_nav_vnd ?? plan.campaign_1m.target_nav_vnd)} đ (Cầu chì CW: {formatVnd(plan.campaign_1m.house_shield?.circuit_breaker_nav_vnd ?? plan.campaign_1m.locked_floor_nav_vnd)} đ)
            </span>
          </div>

          <div className="mt-3 border border-hairline bg-canvas p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2 font-mono tabular-nums">
              <span>
                Vốn gốc tham chiếu: <strong>{formatVnd(plan.campaign_1m.baseline_principal_vnd)} đ</strong> → NAV hiện tại:{" "}
                <strong className="text-ink">{formatVnd(plan.campaign_1m.current_nav_vnd)} đ</strong> (Lãi/Lỗ lũy kế:{" "}
                <strong className={plan.campaign_1m.cumulative_net_profit_vnd >= 0 ? "text-gain" : "text-loss"}>
                  {plan.campaign_1m.cumulative_net_profit_vnd >= 0 ? "+" : ""}
                  {formatVnd(plan.campaign_1m.cumulative_net_profit_vnd)} đ
                </strong>
                )
              </span>
              <span className="text-warn">
                Sàn bảo vệ High-Water Mark: <strong>{formatVnd(plan.campaign_1m.locked_floor_nav_vnd)} đ</strong>
              </span>
            </div>

            {plan.campaign_1m.staggered_conveyor_status_vi ? (
              <div className="mt-2 border border-gain/40 bg-panel p-2 font-mono text-[11px] text-ink tabular-nums">
                <strong className="text-gain">BĂNG CHUYỀN T+2.5 LỆCH PHA:</strong> {plan.campaign_1m.staggered_conveyor_status_vi}
              </div>
            ) : null}

            <div className="mt-2 h-2.5 w-full overflow-hidden border border-hairline bg-panel">
              <div
                className="h-full bg-gain transition-all"
                style={{ width: `${Math.max(3, Math.min(100, plan.campaign_1m.progress_to_1m_pct))}%` }}
              />
            </div>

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
                    Mốc NAV: {formatVnd(ms.target_nav_vnd)} đ · Khóa sàn {formatVnd(ms.locked_floor_nav_vnd)} đ
                  </div>
                </div>
              ))}
            </div>

            <p className="mt-2.5 border-l-2 border-gain pl-2.5 text-ink">{plan.campaign_1m.mindset_coaching_vi}</p>

            {plan.campaign_1m.house_shield ? (
              <div className="mt-2.5 space-y-2 border-t border-hairline pt-2.5">
                <p className="border border-warn/50 bg-warn/10 p-2 text-[11px] text-ink">
                  <strong className="text-warn">CẢNH BÁO RỦI RO &amp; HỘP SỐ TỰ ĐỘNG BẢO VỆ TIỀN MUA NHÀ:</strong>{" "}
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
                      Bản Đồ Thời Gian Cầm Chìa Khóa Nhà Thực Tế (Cọc 30% = 750 Triệu đ · Mua Đứt = 2,5 Tỷ đ)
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

            {plan.campaign_1m.scale_up_roadmap_vi && plan.campaign_1m.scale_up_roadmap_vi.length > 0 ? (
              <div className="mt-2.5 border-t border-hairline pt-2.5">
                <div className="font-bold uppercase tracking-wider text-gain">
                  3 Nguyên Tắc Vàng Đi Từ Vốn Nhỏ Thử Lửa Đến Mua Được Nhà:
                </div>
                <ul className="mt-1.5 space-y-1 text-[11px] text-muted">
                  {plan.campaign_1m.scale_up_roadmap_vi.map((stepTxt, idxStep) => (
                    <li key={idxStep} className="border border-hairline bg-panel px-2.5 py-1.5 text-ink">
                      {stepTxt}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>

          {plan.campaign_1m.all_weather_report && plan.campaign_1m.all_weather_report.top_picks.length > 0 ? (
            <div className="mt-3">
              <div className="text-xs font-bold uppercase tracking-wider text-ink">
                MŨI NHỌN ĐA THỜI TIẾT 4 MÙA ({plan.campaign_1m.all_weather_report.active_weapon_vi}):
              </div>
              <div className="mt-2 grid grid-cols-1 gap-3 lg:grid-cols-3">
                {plan.campaign_1m.all_weather_report.top_picks.slice(0, 3).map((aw) => (
                  <article
                    key={aw.symbol}
                    className="[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-2.5 border border-gain/55 bg-canvas p-3"
                  >
                    <header className="flex items-center justify-between gap-2 border-b border-hairline pb-2">
                      <div>
                        <span className="inline-block border border-gain/50 bg-gain/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-gain">
                          {aw.strategy_engine} · ĐIỂM {aw.all_weather_score.toFixed(1)}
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

                    <div className="space-y-2 text-xs">
                      <div className="grid grid-cols-1 gap-1.5 @[20rem]:grid-cols-3 font-mono tabular-nums">
                        <div className="border border-hairline bg-panel p-1.5">
                          <div className="text-[10px] text-subtle">Giá Vào</div>
                          <div className="font-bold text-ink">{formatVnd(aw.entry_price_vnd)} đ</div>
                        </div>
                        <div className="border border-hairline bg-panel p-1.5">
                          <div className="text-[10px] text-subtle">Chốt Nhanh T+</div>
                          <div className="font-bold text-gain">{formatVnd(aw.quick_harvest_tp_vnd)} đ</div>
                        </div>
                        <div className="border border-hairline bg-panel p-1.5">
                          <div className="text-[10px] text-subtle">Gồng Mở Rộng</div>
                          <div className="font-bold text-ink">{formatVnd(aw.runner_tp_vnd)} đ</div>
                        </div>
                      </div>
                      <p className="text-[11px] text-muted">{aw.rationale_vi}</p>
                    </div>

                    <footer className="flex items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px]">
                      <span className="text-loss tabular-nums">Cắt lỗ: {formatVnd(aw.stop_loss_vnd)} đ</span>
                      <button
                        type="button"
                        onClick={() => onOpenProChart(aw.symbol)}
                        className="border border-hairline bg-panel px-2 py-0.5 font-semibold text-ink hover:border-gain hover:text-gain"
                      >
                        Soi Nến {aw.symbol}
                      </button>
                    </footer>
                  </article>
                ))}
              </div>
            </div>
          ) : null}

          {plan.campaign_1m.cw_sniper_report.watchlist.length > 0 ? (
            <div className="mt-3">
              <div className="text-xs font-bold uppercase tracking-wider text-ink">
                VŨ KHÍ ĐÒN BẨY HỢP PHÁP LÔ CHẴN 100 CW BLACK-SCHOLES (KHỚP 1 GIÂY BẢNG CHÍNH HOSE · CHỐNG MÒN GIÁ THETA):
              </div>
              <div className="mt-2 grid grid-cols-1 gap-3 lg:grid-cols-3">
                {plan.campaign_1m.cw_sniper_report.watchlist.slice(0, 3).map((cw) => (
                  <article
                    key={cw.cw_symbol}
                    className={`[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-2.5 border p-3 ${
                      cw.snipe_grade === "S_PLUS_SNIPE" ? "border-gain/65 bg-gain/5" : "border-hairline bg-canvas"
                    }`}
                  >
                    <header className="flex items-center justify-between gap-2 border-b border-hairline pb-2">
                      <div>
                        <span className="inline-block border border-gain/50 bg-gain/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-gain">
                          ĐÒN BẨY {cw.effective_gearing.toFixed(1)}x · LÔ CHẴN 100 CW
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

                    <div className="space-y-2 text-xs">
                      <div className="grid grid-cols-1 gap-1.5 @[20rem]:grid-cols-3 font-mono tabular-nums">
                        <div className="border border-hairline bg-panel p-1.5">
                          <div className="text-[10px] text-subtle">Giá Mua / Đích</div>
                          <div className="font-bold text-ink">
                            {formatVnd(cw.cw_price_vnd)} → {formatVnd(cw.take_profit_target_vnd)} đ
                          </div>
                        </div>
                        <div className="border border-hairline bg-panel p-1.5">
                          <div className="text-[10px] text-subtle">Delta &amp; Theta</div>
                          <div className="font-bold text-ink">
                            Δ {cw.delta.toFixed(2)} · -{cw.daily_theta_decay_pct.toFixed(2)}%/ng
                          </div>
                        </div>
                        <div className="border border-hairline bg-panel p-1.5">
                          <div className="text-[10px] text-subtle">Còn Hạn</div>
                          <div className="font-bold text-gain">{cw.days_to_last_trading} ngày</div>
                        </div>
                      </div>
                      <p className="text-[11px] text-muted">{cw.rationale_vi}</p>
                    </div>

                    <footer className="flex items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px]">
                      <span className="text-loss tabular-nums">Cắt lỗ: {formatVnd(cw.stop_loss_vnd)} đ</span>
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
        </section>
      ) : null}

      {plan?.barbell_plan ? (
        <section className="border border-gain/45 bg-panel p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2.5">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-gain" aria-hidden="true" />
              <div>
                <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
                  THÁP 3 TẦNG TỰ TRỊ v15.0 — SIÊU ĐỘT BIẾN &gt;50% · TÊN LỬA &gt;10% · DỰ PHÒNG LẮT NHẮT + AI TỐI ƯU TIỀN LẺ
                </h2>
                <p className="text-xs text-muted">{plan.barbell_plan.strategy_summary_vi}</p>
              </div>
            </div>
            <span className="border border-gain/50 bg-gain/15 px-2.5 py-1 font-mono text-[11px] font-bold text-gain tabular-nums">
              Mũi nhọn kế tiếp:{" "}
              {plan.barbell_plan.next_priority_sleeve === "MOONSHOT_50_PLUS"
                ? "NẤC 3 SIÊU ĐỘT BIẾN (>50%)"
                : plan.barbell_plan.next_priority_sleeve === "ROCKET_10_25"
                  ? "NẤC 2 TÊN LỬA (>10%)"
                  : "NẤC 1 DỰ PHÒNG (+3.6%..+5%)"}
            </span>
          </div>

          {plan.barbell_plan.ai_residual_cash_plan ? (
            <div className="mt-3 border border-gain/40 bg-canvas p-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-bold text-ink">
                  AI TỰ CHIA HẠN MỨC TIỀN CÒN SÓT LẠI ({formatVnd(plan.barbell_plan.ai_residual_cash_plan.available_cash_vnd)} đ khả dụng):
                </div>
                <span className="font-mono text-[11px] text-gain tabular-nums">
                  {plan.barbell_plan.ai_residual_cash_plan.market_regime_mode_vi}
                </span>
              </div>
              <p className="mt-1 text-muted">{plan.barbell_plan.ai_residual_cash_plan.ai_explanation_vi}</p>
              {plan.barbell_plan.ai_residual_cash_plan.optimal_legs.length > 0 ? (
                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
                  {plan.barbell_plan.ai_residual_cash_plan.optimal_legs.map((lg) => (
                    <div key={`${lg.symbol}-${lg.sleeve_code}`} className="border border-hairline bg-panel p-2 font-mono tabular-nums">
                      <div className="text-[10px] font-bold text-gain">{lg.sleeve_badge_vi}</div>
                      <div className="mt-0.5 text-xs font-bold text-ink">
                        Mua {lg.shares} cp {lg.symbol} ({lg.exchange}) @ {formatVnd(lg.entry_price_vnd)} đ
                      </div>
                      <div className="mt-0.5 text-[11px] text-muted">
                        Vốn: ~{formatVnd(lg.estimated_cost_vnd)} đ ({lg.share_of_available_cash_pct.toFixed(1)}%) → Lãi mục tiêu: +{formatVnd(lg.expected_profit_at_target_vnd)} đ (+{lg.target_gain_pct.toFixed(1)}%)
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          ) : null}

          <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-3">
            {[
              ...(plan.barbell_plan.moonshot_sleeve ? [plan.barbell_plan.moonshot_sleeve] : []),
              plan.barbell_plan.rocket_sleeve,
              plan.barbell_plan.reserve_sleeve,
            ].map((slv) => {
              const isMoon = slv.sleeve_code === "MOONSHOT_50_PLUS";
              const isRocket = slv.sleeve_code === "ROCKET_10_25";
              return (
                <article
                  key={slv.sleeve_code}
                  className={`[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-3 border p-3.5 ${
                    isMoon
                      ? "border-gain bg-gain/10"
                      : isRocket
                        ? "border-gain/55 bg-gain/5"
                        : "border-warn/50 bg-canvas"
                  }`}
                >
                  <header className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-2">
                    <div>
                      <span
                        className={`inline-block border px-2 py-0.5 font-mono text-[10px] font-bold ${
                          isMoon || isRocket
                            ? "border-gain bg-gain/20 text-gain"
                            : "border-warn bg-warn/15 text-warn"
                        }`}
                      >
                        {isMoon
                          ? `NẤC 3 (${slv.allocation_pct.toFixed(0)}%) · SIÊU ĐỘT BIẾN >50%–100%`
                          : isRocket
                            ? `NẤC 2 (${slv.allocation_pct.toFixed(0)}%) · TÊN LỬA >10%–25%`
                            : `NẤC 1 (${slv.allocation_pct.toFixed(0)}%) · DỰ PHÒNG +3.6%–5%`}
                      </span>
                      <h3 className="mt-1.5 font-mono text-sm font-bold text-ink">
                        {slv.symbol} ({slv.exchange}) — {slv.company_name}
                      </h3>
                    </div>
                    <div className="text-right font-mono text-xs tabular-nums">
                      <div className="font-bold text-gain">+{slv.expected_gain_pct.toFixed(1)}% mục tiêu</div>
                      <div className="text-[11px] text-muted">Ngân sách ngăn: {formatVnd(slv.allocated_budget_vnd)} đ</div>
                    </div>
                  </header>

                  <div className="space-y-2.5 text-xs">
                    <div className="grid grid-cols-1 gap-2 @[22rem]:grid-cols-3">
                      <div className="border border-hairline bg-panel p-2">
                        <div className="text-[10px] text-subtle">Giá Vào &amp; Khối Lượng</div>
                        <div className="mt-0.5 font-mono font-bold text-ink tabular-nums">
                          {slv.recommended_shares} cp @ {formatVnd(slv.entry_price_vnd)} đ
                        </div>
                      </div>
                      <div className="border border-hairline bg-panel p-2">
                        <div className="text-[10px] text-subtle">Đích Chốt Lời</div>
                        <div className="mt-0.5 font-mono font-bold text-gain tabular-nums">
                          {formatVnd(slv.take_profit_target_vnd)} đ (+{slv.expected_gain_pct.toFixed(1)}%)
                        </div>
                      </div>
                      <div className="border border-hairline bg-panel p-2">
                        <div className="text-[10px] text-subtle">Cắt Lỗ Bảo Vệ</div>
                        <div className="mt-0.5 font-mono font-bold text-loss tabular-nums">
                          {formatVnd(slv.stop_loss_vnd)} đ (ATR {slv.daily_atr_pct.toFixed(2)}%)
                        </div>
                      </div>
                    </div>

                    <p className="text-ink">{slv.rationale_vi}</p>
                    <p className="border-l-2 border-gain/60 pl-2.5 text-[11px] text-muted">
                      Kỷ luật thoát lệnh: {slv.exit_rule_vi}
                    </p>
                  </div>

                  <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-2.5">
                    <span className="font-mono text-[11px] text-muted tabular-nums">
                      {isMoon ? (
                        <>
                          AI Siêu Sóng &gt;50%:{" "}
                          <strong className="text-gain">{(slv.moonshot_50pct_prob_pct ?? 20).toFixed(1)}%</strong> · Nổ &gt;10%:{" "}
                          <strong className="text-ink">{slv.super_surge_10pct_prob_pct.toFixed(1)}%</strong>
                        </>
                      ) : (
                        <>
                          AI Nổ &gt;=+10%: <strong className="text-gain">{slv.super_surge_10pct_prob_pct.toFixed(1)}%</strong> · Thắng T+2.5:{" "}
                          <strong className="text-ink">{slv.calibrated_win_prob_pct.toFixed(1)}%</strong>
                        </>
                      )}
                    </span>
                    <button
                      type="button"
                      onClick={() => onOpenProChart(slv.symbol)}
                      className="border border-hairline bg-panel px-2.5 py-1 font-mono text-[11px] font-semibold text-ink hover:border-gain hover:text-gain"
                    >
                      Soi Sâu {slv.symbol}
                    </button>
                  </footer>
                </article>
              );
            })}
          </div>
        </section>
      ) : null}

      <section className="border border-hairline bg-panel p-4">
        <div className="flex items-center gap-2 border-b border-hairline pb-2.5">
          <TrendingUp className="h-4 w-4 text-gain" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
              BƯỚC 3 — THEO DÕI CỔ PHIẾU THẬT ĐANG GIỮ &amp; KHI NÀO BÁN ĐỂ LỜI NHẤT
            </h2>
            <p className="text-xs text-muted">
              Hệ thống tự động đọc danh mục cổ phiếu bạn đang nắm giữ trên Entrade X và báo ngay khi chạm điểm chốt lời hoặc khóa lãi động!
            </p>
          </div>
        </div>

        {plan && plan.holding_sell_advices.length > 0 ? (
          <div className="mt-3 space-y-2.5">
            <div className="text-xs font-semibold text-ink">
              {isLiveMode
                ? `Cổ Phiếu Đang Có Thực Tế Trên Tài Khoản Entrade X (${plan.holding_sell_advices.length} mã):`
                : `Cổ Phiếu Trong Ví Tập (${plan.holding_sell_advices.length} mã):`}
            </div>
            {plan.holding_sell_advices.map((adv) => {
              const mustSell =
                adv.action_code === "CAT_LO_NGAY" || adv.action_code === "CHOT_LOI_TOAN_BO";
              const sellHalf = adv.action_code === "CHOT_LOI_MOT_NUA";
              return (
                <div
                  key={adv.symbol}
                  className={`border p-3.5 text-xs ${
                    mustSell
                      ? "border-loss/60 bg-loss/10"
                      : sellHalf
                        ? "border-warn/60 bg-warn/10"
                        : "border-gain/40 bg-canvas"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-mono text-sm font-bold text-ink">
                        {adv.symbol} ({adv.quantity} cp · Giá vốn {formatVnd(adv.buy_price_vnd)}đ → Nay {formatVnd(adv.current_price_vnd)}đ)
                      </span>
                      <div
                        className={`mt-1 text-sm font-bold ${
                          mustSell ? "text-loss" : sellHalf ? "text-warn" : "text-gain"
                        }`}
                      >
                        {adv.headline_vi}
                      </div>
                    </div>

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
                        className={`border px-3 py-1.5 font-mono text-xs font-bold ${
                          mustSell
                            ? "border-loss bg-loss/25 text-loss"
                            : "border-hairline bg-panel text-ink hover:border-gain hover:text-gain"
                        }`}
                      >
                        {isLiveMode
                          ? sellHalf
                            ? `ĐẶT BÁN THẬT 1/2 (${Math.max(1, Math.floor(adv.quantity / 2))} cp)`
                            : `ĐẶT BÁN THẬT ${adv.quantity} cp`
                          : sellHalf
                            ? `Bán Thử 1/2 (${Math.max(1, Math.floor(adv.quantity / 2))} cp)`
                            : `Bán Thử ${adv.quantity} cp`}
                      </button>
                    ) : (
                      <span className="border border-warn/40 bg-warn/15 px-2.5 py-1 font-mono text-[11px] text-warn">
                        Đang chờ hàng T+2.5 về tài khoản
                      </span>
                    )}
                  </div>

                  <p className="mt-1.5 font-medium text-ink">{adv.instruction_vi}</p>
                  <div className="mt-2 flex flex-wrap gap-4 font-mono text-[11px] text-muted tabular-nums">
                    <span>Mốc khóa lãi / bảo vệ động: {formatVnd(adv.trailing_stop_vnd)} đ</span>
                    <span>Mục tiêu sóng lớn kế tiếp: {formatVnd(adv.next_profit_target_vnd)} đ</span>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="mt-3 border border-hairline bg-canvas p-3 text-xs text-muted">
            {isLiveMode
              ? "Tài khoản Entrade X của bạn hiện đang cầm 100% tiền mặt, chưa nắm giữ cổ phiếu nào. Khi bạn mua cổ phiếu, hệ thống sẽ tự động hiện lời khuyên canh bán chốt lời ngay tại đây!"
              : "Ví Tập hiện chưa giữ cổ phiếu nào."}
          </div>
        )}

        <div className="mt-4 border-t border-hairline pt-3">
          <div className="text-xs font-semibold text-ink">
            Công Cụ Phụ: Kiểm Tra Nhanh Điểm Bán Cho Bất Kỳ Mã Cổ Phiếu Nào:
          </div>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-5">
            <div>
              <label htmlFor="sell-check-sym" className="block text-[10px] text-subtle">
                Mã Cổ Phiếu
              </label>
              <select
                id="sell-check-sym"
                value={checkSym}
                onChange={(e) => setCheckSym(e.target.value)}
                className="mt-1 w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-ink"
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
                Giá Lúc Mua (VND)
              </label>
              <input
                id="sell-check-px"
                type="number"
                step={100}
                value={checkBuyPx}
                onChange={(e) => setCheckBuyPx(Number(e.target.value))}
                className="mt-1 w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
              />
            </div>
            <div>
              <label htmlFor="sell-check-qty" className="block text-[10px] text-subtle">
                Số Cổ Phiếu
              </label>
              <input
                id="sell-check-qty"
                type="number"
                min={1}
                value={checkQty}
                onChange={(e) => setCheckQty(Number(e.target.value))}
                className="mt-1 w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
              />
            </div>
            <div>
              <label htmlFor="sell-check-days" className="block text-[10px] text-subtle">
                Số Ngày Đã Giữ
              </label>
              <input
                id="sell-check-days"
                type="number"
                min={0}
                value={checkDays}
                onChange={(e) => setCheckDays(Number(e.target.value))}
                className="mt-1 w-full border border-hairline bg-canvas px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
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
            <div className="mt-3 border border-hairline bg-canvas p-3.5 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-bold text-ink">{manualExitAdvice.headline_vi}</span>
                <span className="font-mono text-muted tabular-nums">
                  Giá thị trường hiện tại: {formatVnd(manualExitAdvice.current_price_vnd)} đ ({formatPct(manualExitAdvice.gross_pnl_pct, 2, true)})
                </span>
              </div>
              <p className="mt-1 font-medium text-gain">{manualExitAdvice.instruction_vi}</p>
              <ul className="mt-2 space-y-1 text-muted">
                {manualExitAdvice.reasons_vi.map((r, i) => (
                  <li key={i}>• {r}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      </section>

      {panelMlSummary && panelMlSummary.total_panel_rows > 0 ? (
        <article className="[container-type:inline-size] border border-hairline bg-panel p-4">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline pb-3">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-gain" aria-hidden="true" />
              <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
                KIỂM ĐỊNH THỰC NGHIỆM SIÊU MÔ HÌNH STACKING TOÀN SÀN ({formatInt(panelMlSummary.total_panel_rows)} MẪU × {panelMlSummary.distinct_symbols} MÃ · CONFORMAL 90%)
              </h2>
            </div>
            <span className="border border-gain/50 bg-gain/15 px-2.5 py-1 font-mono text-xs font-bold text-gain tabular-nums">
              OOS Thắng T+2.5: {panelMlSummary.oos_top_decile_t25_win_rate_pct.toFixed(2)}% (CI 95%: {panelMlSummary.oos_ci95_win_low_pct.toFixed(1)}%–{panelMlSummary.oos_ci95_win_high_pct.toFixed(1)}%)
            </span>
          </header>

          <div className="mt-3 space-y-2.5 text-xs">
            <p className="text-muted">
              Phân tách Purged &amp; Embargoed chống nhìn trộm tương lai ({panelMlSummary.purge_embargo_bars} phiên cách ly): Train {formatInt(panelMlSummary.train_rows)} mẫu · Calibration {formatInt(panelMlSummary.calibration_rows)} mẫu · Out-of-Sample Test độc lập {formatInt(panelMlSummary.test_rows)} mẫu.
            </p>
            <div
              tabIndex={0}
              role="region"
              aria-labelledby="ml-compare-caption"
              className="table-wrapper"
            >
              <table className="ml-compare-table text-left text-xs tabular-nums">
                <caption id="ml-compare-caption" className="sr-only">
                  Bảng đối chiếu kết quả kiểm thử độc lập giữa 6 mô hình Học máy định lượng trên toàn thị trường Việt Nam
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
        </article>
      ) : null}

      {futuresSignal ? (
        <article className="[container-type:inline-size] border border-gain/50 bg-panel p-4">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline pb-3">
            <div className="flex items-center gap-2">
              <TrendingUp className="h-4 w-4 text-gain" aria-hidden="true" />
              <h2 className="text-sm font-bold uppercase tracking-wider text-ink">
                ĐẤU TRƯỜNG PHÁI SINH {futuresSignal.continuous_symbol} ({futuresSignal.krx_order_symbol}) — BẮN TỈA GIẢI TÂN BINH 1.000.000Đ (T+0 HAI CHIỀU)
              </h2>
            </div>
            <span className="border border-gain/50 bg-gain/15 px-2.5 py-1 font-mono text-xs font-bold text-gain tabular-nums">
              Backtest Thực Nghiệm: {futuresSignal.backtest_5d.win_rate_pct.toFixed(2)}% Thắng ({futuresSignal.backtest_5d.winning_trades}/{futuresSignal.backtest_5d.total_trades} kèo · +{futuresSignal.backtest_5d.total_net_points.toFixed(2)} điểm)
            </span>
          </header>

          <div className="mt-3 space-y-3 text-xs">
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              <div className="border border-hairline bg-canvas p-2.5">
                <div className="text-[10px] uppercase text-subtle">Tín Hiệu Nến 5 Phút Hiện Tại</div>
                <div className="mt-0.5 font-mono text-sm font-bold text-gain">{futuresSignal.action_title_vi}</div>
                <div className="mt-0.5 text-[11px] text-muted tabular-nums">
                  Xác suất thắng ước tính: {futuresSignal.confidence_win_prob_pct.toFixed(1)}% · Áp lực: {futuresSignal.cvd_pressure_vi}
                </div>
              </div>
              <div className="border border-hairline bg-canvas p-2.5">
                <div className="text-[10px] uppercase text-subtle">Giá HĐTL &amp; Độ Lệch Basis</div>
                <div className="mt-0.5 font-mono text-sm font-bold text-ink tabular-nums">
                  {futuresSignal.futures_price.toFixed(1)} điểm
                </div>
                <div className="mt-0.5 text-[11px] text-muted tabular-nums">
                  VN30: {futuresSignal.vn30_spot_price.toFixed(2)} · Basis: {futuresSignal.basis_points >= 0 ? "+" : ""}{futuresSignal.basis_points.toFixed(2)}
                </div>
              </div>
              <div className="border border-hairline bg-canvas p-2.5">
                <div className="text-[10px] uppercase text-subtle">Mốc Bắn Tỉa TP1 / TP2 / SL</div>
                <div className="mt-0.5 font-mono text-sm font-bold text-ink tabular-nums">
                  Vào {futuresSignal.entry_price.toFixed(1)} · SL {futuresSignal.stop_loss_price.toFixed(1)}
                </div>
                <div className="mt-0.5 text-[11px] text-gain tabular-nums">
                  Khóa thắng TP1 {futuresSignal.tp1_lock_win_price.toFixed(1)} · Gồng TP2 {futuresSignal.tp2_runner_price.toFixed(1)}
                </div>
              </div>
              <div className="border border-hairline bg-canvas p-2.5">
                <div className="text-[10px] uppercase text-subtle">Ký Quỹ Tối Thiểu 1 Hợp Đồng</div>
                <div className="mt-0.5 font-mono text-sm font-bold text-ink tabular-nums">
                  {formatVnd(futuresSignal.min_margin_1_contract_vnd)} đ
                </div>
                <div className="mt-0.5 text-[11px] text-muted tabular-nums">
                  Tỷ lệ ký quỹ DNSE: {futuresSignal.dnse_initial_margin_rate_pct.toFixed(2)}% (Gói #{futuresSignal.dnse_loan_package_id})
                </div>
              </div>
            </div>

            <ul className="space-y-1 border border-hairline bg-canvas p-3 text-[11px] text-muted">
              {futuresSignal.tournament_playbook_vi.slice(0, 4).map((note, idx) => (
                <li key={idx} className="text-ink">• {note}</li>
              ))}
            </ul>
          </div>

          <footer className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-3 text-xs">
            <span className="text-[11px] text-subtle">
              Điều khiển đặt lệnh LONG / SHORT 2 bước an toàn trực tiếp qua Telegram @gmaanx_alphavn_bot (bấm nút Đấu Trường Phái Sinh hoặc gõ /ps).
            </span>
            <button
              type="button"
              disabled={futuresLoading}
              onClick={() => void loadFuturesSignal(true)}
              className="flex items-center gap-1.5 border border-gain/50 bg-gain/15 px-3 py-1.5 font-mono text-xs font-semibold text-gain hover:bg-gain/25 disabled:opacity-50"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{futuresLoading ? "Đang quét VN30F1M..." : "Làm Mới Tín Hiệu Phái Sinh"}</span>
            </button>
          </footer>
        </article>
      ) : null}

      {world ? (
        <section
          aria-labelledby="legends-104-heading"
          className="deferred-quant-section border border-hairline bg-panel p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline pb-3">
            <div className="flex items-center gap-2">
              <Award className="h-4 w-4 text-gain" aria-hidden="true" />
              <div>
                <h2 id="legends-104-heading" className="text-sm font-bold uppercase tracking-wider text-ink">
                  HỘI ĐỒNG {world.total_masters} HUYỀN THOẠI ĐẦU TƯ, GIẢI NOBEL &amp; QUỸ ĐỊNH LƯỢNG THẾ GIỚI ({best?.symbol})
                </h2>
                <p className="text-xs text-muted">
                  10 trường phái uy tín toàn cầu · {world.bullish_masters_count}/{world.total_masters} ủng hộ mua · {world.bearish_masters_count} cảnh báo tránh · Điểm hội đồng {world.composite_world_score.toFixed(1)}/100
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="flex items-center gap-1.5 border border-hairline bg-canvas px-2.5 py-1">
                <Search className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                <label htmlFor="legend-search-input" className="sr-only">
                  Tìm tên huyền thoại hoặc phương pháp
                </label>
                <input
                  id="legend-search-input"
                  type="search"
                  value={masterQuery}
                  onChange={(e) => setMasterQuery(e.target.value)}
                  placeholder="Tìm tên huyền thoại (Simons, Minervini...)"
                  className="w-52 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
                />
              </div>

              <select
                aria-label="Lọc tín hiệu huyền thoại"
                value={masterSignalFilter}
                onChange={(e) => setMasterSignalFilter(e.target.value as "ALL" | "BULL" | "BEAR")}
                className="border border-hairline bg-canvas px-2.5 py-1 text-xs text-ink"
              >
                <option value="ALL">Tất cả ({world.total_masters})</option>
                <option value="BULL">Chỉ xem Ủng hộ mua ({world.bullish_masters_count})</option>
                <option value="BEAR">Chỉ xem Cảnh báo tránh ({world.bearish_masters_count})</option>
              </select>
            </div>
          </div>

          <div className="quant-accordion mt-3">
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
                    <span className="ml-auto flex flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
                      <span className="text-gain">{sch.bullish_count}/{sch.master_count} Ủng hộ</span>
                      <span className="border border-hairline bg-panel px-2 py-0.5 text-ink">
                        TB {sch.avg_score.toFixed(1)}/100
                      </span>
                    </span>
                  </summary>

                  <div className="grid grid-cols-1 gap-2.5 border-t border-hairline p-3 md:grid-cols-2 lg:grid-cols-3">
                    {schoolVotes.map((vote) => {
                      const isBull = vote.signal === "MUA_MANH" || vote.signal === "UNG_HO_MUA";
                      const isBear = vote.signal === "CANH_BAO_BAN";
                      return (
                        <div
                          key={vote.framework_id}
                          className="deferred-quant-card flex flex-col justify-between border border-hairline bg-panel p-3 text-xs"
                        >
                          <div>
                            <div className="flex items-start justify-between gap-2">
                              <span className="font-bold text-ink">{vote.master_name}</span>
                              <span
                                className={`flex-none border px-1.5 py-0.5 font-mono text-[10px] font-semibold tabular-nums ${
                                  isBull
                                    ? "border-gain/50 bg-gain/15 text-gain"
                                    : isBear
                                      ? "border-loss/50 bg-loss/15 text-loss"
                                      : "border-hairline bg-canvas text-muted"
                                }`}
                              >
                                {vote.score.toFixed(0)}đ ·{" "}
                                {vote.signal === "MUA_MANH"
                                  ? "MUA MẠNH"
                                  : vote.signal === "UNG_HO_MUA"
                                    ? "ỦNG HỘ"
                                    : vote.signal === "CANH_BAO_BAN"
                                      ? "TRÁNH"
                                      : "TRUNG LẬP"}
                              </span>
                            </div>
                            <div className="mt-0.5 text-[10px] text-subtle">{vote.origin_book_or_school}</div>
                            <p className="mt-1.5 leading-relaxed text-ink">{vote.finding_vi}</p>
                          </div>

                          <div className="mt-2 flex items-start gap-1.5 border-t border-hairline pt-2 text-[11px] text-muted">
                            <BookOpen className="mt-0.5 h-3.5 w-3.5 flex-none text-gain" aria-hidden="true" />
                            <span>
                              <strong className="text-ink">Nguyên lý:</strong> {vote.core_lesson_vi}
                            </span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </details>
              );
            })}
          </div>
        </section>
      ) : null}

      {mathReport ? (
        <section
          aria-labelledby="math-108-heading"
          className="deferred-quant-section border border-hairline bg-panel p-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline pb-3">
            <div className="flex items-center gap-2">
              <Calculator className="h-4 w-4 text-gain" aria-hidden="true" />
              <div>
                <h2 id="math-108-heading" className="text-sm font-bold uppercase tracking-wider text-ink">
                  HỆ THỐNG {mathReport.total_formulas} CÔNG THỨC TOÁN ĐỊNH LƯỢNG, KINH TẾ LƯỢNG &amp; XỬ LÝ TÍN HIỆU ({best?.symbol})
                </h2>
                <p className="text-xs text-muted">
                  11 chuyên ngành toán tài chính chuẩn học thuật · {mathReport.bullish_formulas_count}/{mathReport.total_formulas} công thức tích cực · Điểm toán tổng hợp {mathReport.composite_math_score.toFixed(1)}/100
                </p>
              </div>
            </div>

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
                placeholder="Tìm công thức (GARCH, Kalman, Sharpe, VPIN...)"
                className="w-60 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
              />
            </div>
          </div>

          <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
            <div className="border border-hairline bg-canvas p-2.5 text-xs">
              <div className="text-[10px] text-subtle">Xác Suất Sharpe (PSR)</div>
              <div className="mt-0.5 font-mono font-bold text-gain tabular-nums">
                {mathReport.probabilistic_sharpe_pct.toFixed(1)}%
              </div>
            </div>
            <div className="border border-hairline bg-canvas p-2.5 text-xs">
              <div className="text-[10px] text-subtle">Tỷ Số Omega</div>
              <div className="mt-0.5 font-mono font-bold text-ink tabular-nums">
                {mathReport.omega_ratio.toFixed(2)}x
              </div>
            </div>
            <div className="border border-hairline bg-canvas p-2.5 text-xs">
              <div className="text-[10px] text-subtle">Vận Tốc Lọc Kalman</div>
              <div className="mt-0.5 font-mono font-bold text-ink tabular-nums">
                {formatPct(mathReport.kalman_velocity_pct, 2, true)}
              </div>
            </div>
            <div className="border border-hairline bg-canvas p-2.5 text-xs">
              <div className="text-[10px] text-subtle">Độc Tính Lệnh VPIN</div>
              <div className="mt-0.5 font-mono font-bold text-ink tabular-nums">
                {mathReport.vpin_order_toxicity.toFixed(3)}
              </div>
            </div>
            <div className="border border-hairline bg-canvas p-2.5 text-xs">
              <div className="text-[10px] text-subtle">Tổn Thất Đuôi CVaR 95%</div>
              <div className="mt-0.5 font-mono font-bold text-loss tabular-nums">
                -{mathReport.cvar_95_pct.toFixed(2)}%
              </div>
            </div>
            <div className="border border-hairline bg-canvas p-2.5 text-xs">
              <div className="text-[10px] text-subtle">Bán Rã OU / Entropy</div>
              <div className="mt-0.5 font-mono font-bold text-ink tabular-nums">
                {mathReport.ou_half_life_bars.toFixed(1)}P · H={mathReport.shannon_entropy_norm.toFixed(2)}
              </div>
            </div>
          </div>

          <div className="quant-accordion mt-3">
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
                    <span className="ml-auto flex flex-wrap items-center gap-2 font-mono text-[11px] tabular-nums">
                      <span className="text-gain">{dom.bullish_count}/{dom.formula_count} Tích cực</span>
                      <span className="border border-hairline bg-panel px-2 py-0.5 text-ink">
                        TB {dom.avg_score.toFixed(1)}/100
                      </span>
                    </span>
                  </summary>

                  <div className="grid grid-cols-1 gap-2 border-t border-hairline p-3 md:grid-cols-2 lg:grid-cols-3">
                    {domFormulas.map((fm) => {
                      const isBull = fm.signal === "MUA_MANH" || fm.signal === "UNG_HO_MUA";
                      const isBear = fm.signal === "CANH_BAO_BAN";
                      return (
                        <div
                          key={fm.formula_id}
                          className="flex flex-col justify-between border border-hairline bg-panel p-2.5 text-xs"
                        >
                          <div className="flex items-start justify-between gap-2">
                            <span className="font-semibold text-ink">
                              <span className="font-mono text-gain">{fm.formula_id}</span> · {fm.name_vi}
                            </span>
                            <span
                              className={`flex-none border px-1.5 py-0.5 font-mono text-[10px] font-bold tabular-nums ${
                                isBull
                                  ? "border-gain/50 bg-gain/15 text-gain"
                                  : isBear
                                    ? "border-loss/50 bg-loss/15 text-loss"
                                    : "border-hairline bg-canvas text-muted"
                              }`}
                            >
                              {fm.score.toFixed(1)}/100
                            </span>
                          </div>
                          <div className="mt-1 flex items-center justify-between gap-2 font-mono text-[10px] text-subtle tabular-nums">
                            <span>{fm.citation}</span>
                            <span className="text-ink">Giá trị = {fm.raw_value}</span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </details>
              );
            })}
          </div>
        </section>
      ) : null}
    </div>
  );
}
