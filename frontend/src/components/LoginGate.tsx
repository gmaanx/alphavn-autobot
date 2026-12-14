import { type FormEvent, useState } from "react";
import { Eye, EyeOff, Lock, ShieldCheck } from "lucide-react";
import { WaterButton } from "./ui/WaterButton";

interface LoginGateProps {
  onLogin: (password: string) => Promise<void>;
}

export function LoginGate({ onLogin }: LoginGateProps) {
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");

  const handleSubmit = async (ev: FormEvent<HTMLFormElement>) => {
    ev.preventDefault();
    if (!password.trim()) {
      setErrorMsg("Enter your access password.");
      document.getElementById("cloud-access-password")?.focus();
      return;
    }
    setSubmitting(true);
    setErrorMsg("");
    try {
      await onLogin(password);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Invalid password.");
      document.getElementById("cloud-access-password")?.focus();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-dvh items-center justify-center bg-canvas p-4 text-ink">
      <section className="lumin-card w-full max-w-md overflow-hidden">
        <div className="lumin-dark-card rounded-none p-7">
          <div className="flex items-center gap-2.5 text-lg font-bold tracking-tight text-[#f2f5f3]">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <rect width="24" height="24" rx="12" fill="var(--lumin-lime)" />
              <path
                d="M12 4.5C12.7 9.1 14.9 11.3 19.5 12C14.9 12.7 12.7 14.9 12 19.5C11.3 14.9 9.1 12.7 4.5 12C9.1 11.3 11.3 9.1 12 4.5Z"
                fill="#151817"
              />
            </svg>
            <span>alphavn</span>
          </div>
          <h1 id="cloud-login-heading" className="mt-4 text-2xl font-semibold text-[#f2f5f3]">
            Sign in
          </h1>
          <p className="mt-1 text-xs text-[#9aa59f]">DNSE Entrade X Execution Terminal</p>
        </div>

        <form
          method="post"
          action="/api/auth/login"
          aria-labelledby="cloud-login-heading"
          onSubmit={(ev) => void handleSubmit(ev)}
          className="space-y-4 p-6"
        >
          <div>
            <label htmlFor="cloud-access-password" className="block text-xs font-semibold text-ink">
              Access Password
            </label>
            <div className="mt-2 flex gap-2">
              <input
                id="cloud-access-password"
                name="password"
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                enterKeyHint="done"
                required
                value={password}
                onChange={(ev) => {
                  setPassword(ev.target.value);
                  if (errorMsg) {
                    setErrorMsg("");
                  }
                }}
                aria-invalid={errorMsg ? "true" : undefined}
                className="min-w-0 flex-1 rounded-full border border-hairline bg-elevated px-4 py-2.5 font-mono text-sm text-ink"
              />
              <button
                type="button"
                aria-pressed={showPassword}
                aria-label={showPassword ? "Hide password" : "Show password"}
                onClick={() => setShowPassword((v) => !v)}
                className="lumin-icon-btn h-10 w-10"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
            {errorMsg ? (
              <p role="status" className="mt-1.5 text-xs font-medium text-loss">
                {errorMsg}
              </p>
            ) : null}
          </div>

          <WaterButton
            type="submit"
            tone="black"
            disabled={submitting}
            className="w-full py-3 text-xs"
          >
            <Lock className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{submitting ? "Signing in…" : "Sign in"}</span>
          </WaterButton>

          <div className="flex items-center gap-2 border-t border-hairline pt-3 text-[11px] text-subtle">
            <ShieldCheck className="h-4 w-4 flex-none text-gain" aria-hidden="true" />
            <span>Session remains valid for 24 hours.</span>
          </div>
        </form>
      </section>
    </div>
  );
}
