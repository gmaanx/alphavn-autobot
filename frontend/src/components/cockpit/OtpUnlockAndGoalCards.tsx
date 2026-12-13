import { type FormEvent } from "react";
import { Compass, Flame, KeyRound, Mail, Shield, Smartphone, Sprout } from "lucide-react";
import type { DNSEConnectionStatus, DNSEOtpType, LiveAutoBotStatus } from "../../types/terminal";
import { CornerArrowBadge } from "../ui/BotanicalViz";

interface OtpUnlockFormPanelProps {
  dnseStatus: DNSEConnectionStatus | null;
  otpUnlocked: boolean;
  showReauthOtp: boolean;
  otpType: DNSEOtpType;
  otpCode: string;
  otpFieldError: string;
  otpBusy: boolean;
  setShowReauthOtp: (val: boolean) => void;
  setOtpType: (val: DNSEOtpType) => void;
  setOtpCode: (val: string) => void;
  setOtpFieldError: (val: string) => void;
  handleOtpBlur: () => void;
  handleOtpFormSubmit: (ev: FormEvent<HTMLFormElement>) => Promise<void>;
  onRequestSmartOtpHandoff: () => Promise<void>;
  onRequestEmailOtp: () => Promise<void>;
}

export function OtpUnlockFormPanel({
  dnseStatus,
  otpUnlocked,
  showReauthOtp,
  otpType,
  otpCode,
  otpFieldError,
  otpBusy,
  setShowReauthOtp,
  setOtpType,
  setOtpCode,
  setOtpFieldError,
  handleOtpBlur,
  handleOtpFormSubmit,
  onRequestSmartOtpHandoff,
  onRequestEmailOtp,
}: OtpUnlockFormPanelProps) {
  if (otpUnlocked && !showReauthOtp) {
    return (
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#b7d69e] bg-[#eef6e6] px-4 py-2.5 text-xs">
        <div className="flex items-center gap-2 text-gain">
          <KeyRound className="h-4 w-4 flex-none" aria-hidden="true" />
          <span className="font-semibold">
            Phiên đặt lệnh thật đã mở khóa · Còn {dnseStatus?.trading_token_minutes_left ?? 0} phút hiệu lực
          </span>
        </div>
        <button
          type="button"
          onClick={() => setShowReauthOtp(true)}
          className="botanical-pill-ghost action-button py-1 text-[11px]"
        >
          Gia hạn OTP
        </button>
      </div>
    );
  }

  return (
    <form
      method="post"
      action="/api/dnse/otp/verify"
      aria-labelledby="dnse-otp-heading"
      onSubmit={(ev) => void handleOtpFormSubmit(ev)}
      className="bento-inner mt-4 border-warn/45 p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="inline-grid h-7 w-7 place-items-center rounded-lg bg-warn/15 text-warn">
            <KeyRound className="h-4 w-4" aria-hidden="true" />
          </span>
          <h3 id="dnse-otp-heading" className="text-sm font-bold text-ink">
            Mở khóa đặt lệnh thật trong 8 giờ
          </h3>
        </div>
        {otpUnlocked ? (
          <button
            type="button"
            onClick={() => setShowReauthOtp(false)}
            className="botanical-pill-ghost py-1 text-xs"
          >
            Đóng lại
          </button>
        ) : null}
      </div>

      <fieldset className="mt-3 rounded-xl border border-hairline bg-panel p-3">
        <legend className="px-1.5 text-[11px] font-semibold text-ink">
          Phương thức nhận mã OTP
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
            Nhập 6 chữ số OTP <span aria-hidden="true" className="text-warn">*</span>
          </label>
          <p id="dnse-otp-hint" className="mt-0.5 text-[11px] text-muted">
            {otpType === "smart_otp"
              ? "Mở app Entrade X → SmartOTP → Lấy mã OTP → Nhập vào ô dưới (hoặc nhắn thẳng 6 số vào Telegram Bot)."
              : "Bấm 'Gửi mã OTP về Email' bên phải trước, sau đó nhập 6 số mới nhất vào ô dưới."}
          </p>
          <div className="mt-2.5 flex flex-wrap items-center gap-2">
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
              className="botanical-pill-cta action-button px-5 py-3 disabled:opacity-50"
            >
              {otpBusy ? "Đang xác thực…" : "Xác thực OTP"}
            </button>
          </div>
          {otpFieldError ? (
            <p id="dnse-otp-error" role="status" className="mt-1.5 text-xs font-medium text-loss">
              {otpFieldError}
            </p>
          ) : null}
        </div>

        <div className="flex flex-col justify-center gap-2 border-t border-hairline pt-3 md:col-span-5 md:border-l md:border-t-0 md:pl-4 md:pt-0">
          {otpType === "smart_otp" ? (
            <button
              type="button"
              disabled={otpBusy}
              onClick={() => void onRequestSmartOtpHandoff()}
              className="botanical-pill-ghost action-button justify-center py-2.5"
            >
              <Smartphone className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
              <span>Gửi yêu cầu đến app Entrade X</span>
            </button>
          ) : (
            <button
              type="button"
              disabled={otpBusy}
              onClick={() => void onRequestEmailOtp()}
              className="botanical-pill-lime action-button justify-center py-2.5"
            >
              <Mail className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Gửi mã OTP về Email ngay</span>
            </button>
          )}
          <p className="text-[11px] text-subtle">
            Phiên xác thực có hiệu lực 8 giờ theo quy định DNSE.
          </p>
        </div>
      </div>
    </form>
  );
}

export function AutoBotGoalRadioCards({
  autoBotStatus,
  onRefreshLiveAccount,
}: {
  autoBotStatus: LiveAutoBotStatus | null;
  onRefreshLiveAccount: () => void;
}) {
  const activeMode = autoBotStatus?.goal_mode ?? "AUTO_MAX_COMPOUND_NEXUS";
  const modes = [
    {
      code: "AUTO_MAX_COMPOUND_NEXUS",
      tag: "Mặc định",
      title: "Cân bằng Kelly",
      desc: "Phân bổ tỷ trọng tự động theo xác suất thắng và biến động",
      icon: <Sprout className="h-4 w-4" />,
    },
    {
      code: "AUTO_TURBO_200PCT_MONTH1",
      tag: "Chủ động",
      title: "Tăng trưởng nhanh",
      desc: "Ưu tiên cổ phiếu biến động mạnh và CW định giá thấp",
      icon: <Flame className="h-4 w-4" />,
    },
    {
      code: "AUTO_CAMPAIGN_1M_VND",
      tag: "Ngắn hạn",
      title: "Quay vòng T+2.5",
      desc: "Xoay vòng vốn nhanh theo chu kỳ thanh toán T+2.5",
      icon: <Compass className="h-4 w-4" />,
    },
    {
      code: "AUTO_HOUSE_VAULT_COMPOUNDER",
      tag: "An toàn",
      title: "Phòng thủ vốn",
      desc: "Siết rủi ro, ưu tiên cổ phiếu cơ bản thanh khoản cao",
      icon: <Shield className="h-4 w-4" />,
    },
  ] as const;

  return (
    <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
      {modes.map((gm) => {
        const selected = activeMode === gm.code;
        return (
          <label
            key={gm.code}
            className="impact-card text-xs"
            data-selected={selected ? "true" : "false"}
          >
            <input
              type="radio"
              name="autobot-goal-mode"
              value={gm.code}
              checked={selected}
              onChange={() => {
                void fetch("/api/autobot/goal", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  credentials: "include",
                  body: JSON.stringify({ goal_mode: gm.code }),
                }).then(() => onRefreshLiveAccount());
              }}
              className="sr-only"
            />
            <div className="flex items-start justify-between gap-2">
              <span
                className={`inline-grid h-8 w-8 place-items-center rounded-xl ${
                  selected ? "bg-[#c5ed82] text-[#1b1f1c]" : "bg-[#eef5e6] text-[#2f4f35]"
                }`}
                aria-hidden="true"
              >
                {gm.icon}
              </span>
              {selected ? (
                <CornerArrowBadge variant="lime" />
              ) : (
                <span className="rounded-full border border-hairline bg-elevated px-2 py-0.5 text-[10px] font-semibold text-muted">
                  {gm.tag}
                </span>
              )}
            </div>
            <div className="mt-2">
              <div className={`text-sm font-bold ${selected ? "text-white" : "text-ink"}`}>
                {gm.title}
              </div>
              <p className="impact-muted mt-1 text-[11px] leading-snug text-muted">
                {gm.desc}
              </p>
            </div>
          </label>
        );
      })}
    </div>
  );
}
