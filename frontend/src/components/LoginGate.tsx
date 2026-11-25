import { type FormEvent, useState } from "react";
import { Eye, EyeOff, Lock, ShieldCheck } from "lucide-react";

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
      setErrorMsg("Vui lòng nhập mật khẩu bảo vệ tài khoản.");
      document.getElementById("cloud-access-password")?.focus();
      return;
    }
    setSubmitting(true);
    setErrorMsg("");
    try {
      await onLogin(password);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Mật khẩu không chính xác.");
      document.getElementById("cloud-access-password")?.focus();
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-dvh items-center justify-center bg-canvas p-4 text-ink">
      <section className="w-full max-w-md border border-hairline bg-panel p-6">
        <div className="flex items-center gap-2.5 border-b border-hairline pb-4">
          <div className="flex h-9 w-9 items-center justify-center border border-gain/50 bg-gain/15 font-mono text-sm font-bold text-gain">
            AVN
          </div>
          <div>
            <h1 id="cloud-login-heading" className="text-base font-bold text-ink">
              AlphaVN Cloud — Bảo Vệ Tài Khoản Thật
            </h1>
            <p className="text-xs text-muted">
              Nhập mật khẩu riêng của bạn để truy cập Robot AI &amp; DNSE Entrade X
            </p>
          </div>
        </div>

        <form
          method="post"
          action="/api/auth/login"
          aria-labelledby="cloud-login-heading"
          onSubmit={(ev) => void handleSubmit(ev)}
          className="mt-4 space-y-4"
        >
          <div>
            <label htmlFor="cloud-access-password" className="block text-xs font-semibold text-ink">
              Mật khẩu truy cập (`APP_ACCESS_PASSWORD`) <span aria-hidden="true" className="text-warn">*</span>
            </label>
            <p id="cloud-login-hint" className="mt-0.5 text-[11px] text-muted">
              Mật khẩu bạn đã cài trong phần Secrets trên Hugging Face Spaces hoặc Render.
            </p>
            <div className="mt-2 flex gap-1.5">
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
                aria-describedby={errorMsg ? "cloud-login-hint cloud-login-error" : "cloud-login-hint"}
                aria-invalid={errorMsg ? "true" : undefined}
                className="min-w-0 flex-1 border border-hairline bg-canvas px-3 py-2 font-mono text-base text-ink"
              />
              <button
                type="button"
                aria-pressed={showPassword}
                aria-label={showPassword ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
                onClick={() => setShowPassword((v) => !v)}
                className="flex items-center justify-center border border-hairline bg-elevated px-3 text-muted hover:text-ink"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
            {errorMsg ? (
              <p id="cloud-login-error" role="status" className="mt-1.5 text-xs font-medium text-loss">
                {errorMsg}
              </p>
            ) : null}
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full items-center justify-center gap-2 border border-gain bg-gain/25 py-2.5 font-mono text-xs font-bold text-gain hover:bg-gain/35 disabled:opacity-50"
          >
            <Lock className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{submitting ? "Đang mở khóa..." : "Đăng Nhập Vào Hệ Thống Giao Dịch"}</span>
          </button>

          <div className="flex items-start gap-2 border-t border-hairline pt-3 text-[11px] text-subtle">
            <ShieldCheck className="mt-0.5 h-4 w-4 flex-none text-gain" aria-hidden="true" />
            <span>
              Phiên đăng nhập được mã hóa ký số an toàn 24 tiếng. Ngay cả trên Cloud miễn phí, không ai khác có thể xem số dư hay bấm lệnh tài khoản của bạn.
            </span>
          </div>
        </form>
      </section>
    </div>
  );
}
