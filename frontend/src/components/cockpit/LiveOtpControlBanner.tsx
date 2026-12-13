import { type FormEvent } from "react";
import {
  Bell,
  Bot,
  FastForward,
  Layers,
  Play,
  Radar,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Target,
} from "lucide-react";
import type {
  BrokerMode,
  DNSEConnectionStatus,
  DNSEOtpType,
  LiveAutoBotStatus,
  ReplayStatus,
} from "../../types/terminal";
import { formatVnd } from "../../utils/format";
import { BotanicalRoadmap } from "../ui/BotanicalViz";
import { AutoBotGoalRadioCards, OtpUnlockFormPanel } from "./OtpUnlockAndGoalCards";

interface LiveOtpControlBannerProps {
  inPracticeReplay: boolean;
  isLiveMode: boolean;
  replay: ReplayStatus | null;
  dnseStatus: DNSEConnectionStatus | null;
  liveNavVnd: number;
  liveCashVnd: number;
  otpUnlocked: boolean;
  showReauthOtp: boolean;
  otpType: DNSEOtpType;
  otpCode: string;
  otpFieldError: string;
  otpBusy: boolean;
  autoBotStatus: LiveAutoBotStatus | null;
  autoBotScanning: boolean;
  setShowReauthOtp: (val: boolean) => void;
  setOtpType: (val: DNSEOtpType) => void;
  setOtpCode: (val: string) => void;
  setOtpFieldError: (val: string) => void;
  handleOtpBlur: () => void;
  handleOtpFormSubmit: (ev: FormEvent<HTMLFormElement>) => Promise<void>;
  onStepPracticeDay: () => void;
  onExitPracticeMode: () => void;
  onRefreshLiveAccount: () => void;
  onJumpPracticeWave: (symbol: string) => void;
  onSwitchBrokerMode: (mode: BrokerMode) => void;
  onRequestSmartOtpHandoff: () => Promise<void>;
  onRequestEmailOtp: () => Promise<void>;
  onToggleAutoBot: (enabled: boolean) => void;
  onRunAutoBotNow: () => void;
  onSendSampleNtfy: () => void;
  children?: React.ReactNode;
}

export function LiveOtpControlBanner({
  inPracticeReplay,
  isLiveMode,
  replay,
  dnseStatus,
  liveNavVnd,
  liveCashVnd,
  otpUnlocked,
  showReauthOtp,
  otpType,
  otpCode,
  otpFieldError,
  otpBusy,
  autoBotStatus,
  autoBotScanning,
  setShowReauthOtp,
  setOtpType,
  setOtpCode,
  setOtpFieldError,
  handleOtpBlur,
  handleOtpFormSubmit,
  onStepPracticeDay,
  onExitPracticeMode,
  onRefreshLiveAccount,
  onJumpPracticeWave,
  onSwitchBrokerMode,
  onRequestSmartOtpHandoff,
  onRequestEmailOtp,
  onToggleAutoBot,
  onRunAutoBotNow,
  onSendSampleNtfy,
  children,
}: LiveOtpControlBannerProps) {
  const pipelineSteps = [
    {
      id: "scan",
      tag: "Bước 1",
      title: "Quét 197 mã",
      subtitle: `Chu kỳ ${autoBotStatus?.interval_seconds ?? 15}s · ${autoBotStatus?.scan_count ?? 0} vòng`,
      icon: <Radar className="h-4 w-4" />,
      active: Boolean(autoBotStatus?.enabled),
    },
    {
      id: "verify",
      tag: "Bước 2",
      title: "Kiểm toán 1.000 case",
      subtitle: "5 Trụ cột trực giao + VSA",
      icon: <Layers className="h-4 w-4" />,
      active: false,
    },
    {
      id: "execute",
      tag: "Bước 3",
      title: "Lệnh G1 · 0% Margin",
      subtitle: otpUnlocked ? "OTP 8h đã mở khóa" : "Chờ mở khóa OTP",
      icon: <ShieldCheck className="h-4 w-4" />,
      active: otpUnlocked,
    },
    {
      id: "harvest",
      tag: "Bước 4",
      title: "Chốt trượt đỉnh T+2.5",
      subtitle: "STOP server DNSE 24/7",
      icon: <Target className="h-4 w-4" />,
      active: (autoBotStatus?.auto_orders_placed ?? 0) > 0,
    },
  ];

  return (
    <section
      className={`bento-card p-5 sm:p-6 ${
        inPracticeReplay ? "border-warn/60" : ""
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="kpi-divider-icon">
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            </span>
            <h2 className="text-lg font-bold tracking-tight text-ink">
              {inPracticeReplay
                ? `Mô phỏng lịch sử (${replay?.symbol} · ${replay?.current_timestamp?.slice(0, 10) ?? ""})`
                : isLiveMode
                  ? "Điều khiển giao dịch"
                  : "Giao dịch mô phỏng"}
            </h2>
            {isLiveMode && dnseStatus?.connected ? (
              <span className="rounded-full border border-[#b7d69e] bg-[#eef6e6] px-3 py-0.5 font-mono text-[11px] font-semibold text-gain tabular-nums">
                TK {dnseStatus.account_no} · NAV {formatVnd(liveNavVnd)} đ · Sẵn {formatVnd(liveCashVnd)} đ
              </span>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {inPracticeReplay ? (
            <>
              <button
                type="button"
                onClick={onStepPracticeDay}
                className="botanical-pill-cta action-button"
              >
                <FastForward className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Qua ngày tiếp theo (+1 phiên)</span>
              </button>
              <button
                type="button"
                onClick={onExitPracticeMode}
                className="botanical-pill-ghost action-button"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Quay về tài khoản thật</span>
              </button>
            </>
          ) : isLiveMode ? (
            <>
              <button
                type="button"
                onClick={onRefreshLiveAccount}
                className="botanical-pill-lime action-button"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Đồng bộ số dư</span>
              </button>
              <button
                type="button"
                onClick={() => onJumpPracticeWave("HPG")}
                className="botanical-pill-ghost action-button"
              >
                <Sparkles className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
                <span>Mô phỏng ngoài giờ</span>
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => onSwitchBrokerMode("DNSE_LIGHTSPEED_V2")}
              className="botanical-pill-cta action-button"
            >
              <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Chuyển sang tiền thật Entrade X</span>
            </button>
          )}
        </div>
      </div>

      {isLiveMode && dnseStatus?.last_error ? (
        <div role="status" className="mt-3 rounded-xl border border-warn/45 bg-warn/10 px-3.5 py-2.5 text-xs text-warn">
          Lưu ý từ DNSE: {dnseStatus.last_error}
        </div>
      ) : null}

      {isLiveMode ? (
        <OtpUnlockFormPanel
          dnseStatus={dnseStatus}
          otpUnlocked={otpUnlocked}
          showReauthOtp={showReauthOtp}
          otpType={otpType}
          otpCode={otpCode}
          otpFieldError={otpFieldError}
          otpBusy={otpBusy}
          setShowReauthOtp={setShowReauthOtp}
          setOtpType={setOtpType}
          setOtpCode={setOtpCode}
          setOtpFieldError={setOtpFieldError}
          handleOtpBlur={handleOtpBlur}
          handleOtpFormSubmit={handleOtpFormSubmit}
          onRequestSmartOtpHandoff={onRequestSmartOtpHandoff}
          onRequestEmailOtp={onRequestEmailOtp}
        />
      ) : null}

      {isLiveMode ? (
        <div className="mt-4 space-y-4">
          <BotanicalRoadmap steps={pipelineSteps} />

          <div className="bento-inner p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-start gap-3">
                <span className="kpi-divider-icon mt-0.5">
                  <Bot className="h-4 w-4" aria-hidden="true" />
                </span>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-bold text-ink">Trạng thái Robot giao dịch</h3>
                    <span
                      className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                        autoBotStatus?.enabled
                          ? "bg-[#2f4f35] text-[#c5ed82]"
                          : "border border-hairline bg-panel text-muted"
                      }`}
                    >
                      {autoBotStatus?.enabled ? "Đang chạy" : "Tạm dừng"}
                    </span>
                    <span className="font-mono text-[11px] text-muted tabular-nums">
                      {autoBotStatus?.session_label_vi ?? "—"}
                    </span>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-ink">
                    {autoBotStatus?.last_action_vi ?? "Đang chờ dữ liệu từ robot."}
                  </p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <label
                  htmlFor="autobot-master-toggle"
                  className="botanical-pill-ghost cursor-pointer select-none"
                >
                  <input
                    type="checkbox"
                    id="autobot-master-toggle"
                    checked={autoBotStatus?.enabled ?? true}
                    onChange={(ev) => onToggleAutoBot(ev.target.checked)}
                  />
                  <span className="font-semibold text-ink">Tự động mua &amp; bán</span>
                </label>

                <button
                  type="button"
                  disabled={autoBotScanning}
                  onClick={onRunAutoBotNow}
                  className="botanical-pill-cta action-button disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{autoBotScanning ? "Đang quét…" : "Quét và thực thi ngay"}</span>
                </button>

                <button
                  type="button"
                  onClick={onSendSampleNtfy}
                  className="botanical-pill-ghost action-button"
                >
                  <Bell className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
                  <span>Gửi thông báo thử</span>
                </button>
              </div>
            </div>

            <div className="mt-4 border-t border-hairline pt-4">
              <h3 className="text-sm font-bold text-ink">Chiến lược tự động</h3>
              <AutoBotGoalRadioCards
                autoBotStatus={autoBotStatus}
                onRefreshLiveAccount={onRefreshLiveAccount}
              />
              {children}
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
