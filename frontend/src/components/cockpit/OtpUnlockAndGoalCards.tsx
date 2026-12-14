import { type FormEvent } from "react";
import { KeyRound, Mail, Smartphone, X } from "lucide-react";
import type { DNSEConnectionStatus, DNSEOtpType, LiveAutoBotStatus } from "../../types/terminal";
import { WaterButton } from "../ui/WaterButton";

interface OtpUnlockFormPanelProps {
  dnseStatus: DNSEConnectionStatus | null;
  otpUnlocked: boolean;
  otpType: DNSEOtpType;
  otpCode: string;
  otpFieldError: string;
  otpBusy: boolean;
  onClose: () => void;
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
  otpType,
  otpCode,
  otpFieldError,
  otpBusy,
  onClose,
  setOtpType,
  setOtpCode,
  setOtpFieldError,
  handleOtpBlur,
  handleOtpFormSubmit,
  onRequestSmartOtpHandoff,
  onRequestEmailOtp,
}: OtpUnlockFormPanelProps) {
  return (
    <form
      method="post"
      action="/api/dnse/otp/verify"
      aria-labelledby="dnse-otp-heading"
      onSubmit={(ev) => void handleOtpFormSubmit(ev)}
      className="lumin-card p-5"
    >
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <KeyRound className="h-4 w-4 text-ink" aria-hidden="true" />
          <h3 id="dnse-otp-heading" className="text-sm font-semibold text-ink">
            {otpUnlocked
              ? `Renew OTP (${dnseStatus?.trading_token_minutes_left ?? 0}m left)`
              : "Unlock 8h Trading Session"}
          </h3>
        </div>
        {otpUnlocked ? (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close OTP form"
            className="lumin-icon-btn h-7 w-7"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        ) : null}
      </div>

      <div className="mt-3 flex gap-1.5 rounded-full bg-elevated p-1">
        <button
          type="button"
          onClick={() => setOtpType("smart_otp")}
          className={`flex-1 rounded-full py-1.5 text-xs font-semibold transition-colors ${
            otpType === "smart_otp"
              ? "bg-[var(--lumin-black)] text-[var(--lumin-black-fg)]"
              : "text-muted hover:text-ink"
          }`}
        >
          Smart OTP
        </button>
        <button
          type="button"
          onClick={() => setOtpType("email_otp")}
          className={`flex-1 rounded-full py-1.5 text-xs font-semibold transition-colors ${
            otpType === "email_otp"
              ? "bg-[var(--lumin-black)] text-[var(--lumin-black-fg)]"
              : "text-muted hover:text-ink"
          }`}
        >
          Email OTP
        </button>
      </div>

      <div className="mt-3 flex gap-2">
        <input
          type="text"
          id="dnse-otp-input"
          name="passcode"
          placeholder="6-digit OTP"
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
          aria-invalid={otpFieldError ? "true" : undefined}
          required
          className="otp-code-input min-w-0 flex-1 border border-hairline bg-elevated text-ink"
        />
        <WaterButton type="submit" tone="black" disabled={otpBusy} className="px-5 disabled:opacity-50">
          {otpBusy ? "…" : "Verify"}
        </WaterButton>
      </div>

      {otpFieldError ? (
        <p role="status" className="mt-1.5 text-xs font-medium text-loss">
          {otpFieldError}
        </p>
      ) : null}

      <div className="mt-3 flex items-center justify-between gap-2">
        {otpType === "smart_otp" ? (
          <WaterButton
            type="button"
            tone="ghost"
            disabled={otpBusy}
            onClick={() => void onRequestSmartOtpHandoff()}
            className="text-[11px]"
          >
            <Smartphone className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Push to Entrade X</span>
          </WaterButton>
        ) : (
          <WaterButton
            type="button"
            tone="ghost"
            disabled={otpBusy}
            onClick={() => void onRequestEmailOtp()}
            className="text-[11px]"
          >
            <Mail className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Send Email OTP</span>
          </WaterButton>
        )}
        <span className="text-[11px] text-subtle">Valid 8h</span>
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
      title: "Kelly Balanced",
      desc: "Adaptive position sizing",
    },
    {
      code: "AUTO_TURBO_200PCT_MONTH1",
      title: "Momentum",
      desc: "High beta & CW",
    },
    {
      code: "AUTO_CAMPAIGN_1M_VND",
      title: "T+2.5 Cycle",
      desc: "Fast settlement rotation",
    },
    {
      code: "AUTO_HOUSE_VAULT_COMPOUNDER",
      title: "Defensive",
      desc: "Low drawdown core",
    },
  ] as const;

  return (
    <div className="mt-3 grid grid-cols-2 gap-2.5">
      {modes.map((gm) => {
        const selected = activeMode === gm.code;
        return (
          <label
            key={gm.code}
            className={`cursor-pointer rounded-2xl border p-3.5 transition-all ${
              selected
                ? "border-[var(--lumin-black)] bg-[var(--lumin-black)] text-white"
                : "border-hairline bg-elevated text-ink hover:bg-panel"
            }`}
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
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold">{gm.title}</span>
              {selected ? (
                <span className="h-2 w-2 rounded-full bg-[var(--lumin-lime)]" aria-hidden="true" />
              ) : null}
            </div>
            <div className={`mt-1 text-[11px] ${selected ? "text-[#9aa59f]" : "text-muted"}`}>
              {gm.desc}
            </div>
          </label>
        );
      })}
    </div>
  );
}
