import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Download,
  KeyRound,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  X,
} from "lucide-react";
import { terminalApi } from "../../services/api";
import type {
  GoalModeType,
  ProfileSecretsPatch,
  ProfileUpdatePayload,
  ReleaseUpdateCheck,
  SystemProfileEnvelope,
} from "../../types/terminal";
import { formatCompactVnd, formatVnd } from "../../utils/format";
import { WaterButton } from "../ui/WaterButton";

interface SetupSettingsModalProps {
  open: boolean;
  envelope: SystemProfileEnvelope | null;
  onClose: () => void;
  onSaved: (next: SystemProfileEnvelope) => void;
}

type ModalTab = "profile" | "keys" | "system";

function inferPreviewTier(nav: number): { label: string; maxPos: number; minEdge: string } {
  if (nav < 5_000_000) return { label: "Starter (< 5M)", maxPos: 1, minEdge: "+6.0%" };
  if (nav < 30_000_000) return { label: "Retail (5M - 30M)", maxPos: 2, minEdge: "+5.5%" };
  if (nav < 150_000_000) return { label: "Growth (30M - 150M)", maxPos: 4, minEdge: "+5.0%" };
  if (nav < 1_000_000_000) return { label: "Core (150M - 1B)", maxPos: 6, minEdge: "+4.5%" };
  return { label: "High-NAV (1B+)", maxPos: 10, minEdge: "+4.0%" };
}

export function SetupSettingsModal({
  open,
  envelope,
  onClose,
  onSaved,
}: SetupSettingsModalProps) {
  const dlgRef = useRef<HTMLDialogElement | null>(null);
  const [tab, setTab] = useState<ModalTab>("profile");
  const [saving, setSaving] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string>("");

  const [displayName, setDisplayName] = useState("Trader");
  const [paperCapital, setPaperCapital] = useState(20_000_000);
  const [applyPaperNow, setApplyPaperNow] = useState(false);
  const [goalType, setGoalType] = useState<GoalModeType>("PCT_TARGET");
  const [goalPct, setGoalPct] = useState(50);
  const [goalMult, setGoalMult] = useState(2.0);
  const [goalVnd, setGoalVnd] = useState(50_000_000);
  const [monthlyTopup, setMonthlyTopup] = useState(0);
  const [antiMicro, setAntiMicro] = useState(true);
  const [autoScaleTier, setAutoScaleTier] = useState(false);
  const [minUpside, setMinUpside] = useState(0);
  const [allowCw, setAllowCw] = useState(false);
  const [lanAccess, setLanAccess] = useState(false);
  const [disclaimerAccepted, setDisclaimerAccepted] = useState(false);

  const [dnseKey, setDnseKey] = useState("");
  const [dnseSecret, setDnseSecret] = useState("");
  const [dnseAccount, setDnseAccount] = useState("");
  const [geminiKey, setGeminiKey] = useState("");
  const [groqKey, setGroqKey] = useState("");
  const [ntfyUrl, setNtfyUrl] = useState("");
  const [testNote, setTestNote] = useState<string>("");
  const [testingTarget, setTestingTarget] = useState<string>("");
  const [updateInfo, setUpdateInfo] = useState<ReleaseUpdateCheck | null>(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  useEffect(() => {
    const dlg = dlgRef.current;
    if (!dlg) return;
    if (open && !dlg.open) {
      dlg.showModal();
    } else if (!open && dlg.open) {
      dlg.close();
    }
  }, [open]);

  useEffect(() => {
    if (!envelope) return;
    const p = envelope.profile;
    setDisplayName(p.display_name || "Trader");
    setPaperCapital(p.default_paper_capital_vnd || 20_000_000);
    setApplyPaperNow(!p.setup_completed);
    setGoalType(p.goal_type || "PCT_TARGET");
    setGoalPct(p.goal_target_pct || 50);
    setGoalMult(p.goal_multiplier || 2.0);
    setGoalVnd(p.goal_target_vnd || Math.round((p.default_paper_capital_vnd || 20_000_000) * 1.5));
    setMonthlyTopup(p.monthly_topup_vnd || 0);
    setAntiMicro(p.anti_micro_profit_enabled);
    setAutoScaleTier(Boolean(p.auto_scale_risk_by_tier));
    setMinUpside(p.min_net_upside_pct || 0);
    setAllowCw(p.allow_cw_high_velocity);
    setLanAccess(p.lan_access_enabled);
    setDisclaimerAccepted(p.risk_disclaimer_accepted || p.setup_completed);
  }, [envelope]);

  const previewTier = inferPreviewTier(paperCapital);
  const isFirstRun = Boolean(envelope && !envelope.profile.setup_completed);

  const handleTest = async (target: "dnse" | "ai" | "ntfy") => {
    setTestingTarget(target);
    setTestNote("");
    try {
      const res = await terminalApi.testServiceConnection({
        target,
        dnse_api_key: dnseKey || undefined,
        dnse_api_secret: dnseSecret || undefined,
        dnse_account_no: dnseAccount || undefined,
        gemini_api_key: geminiKey || undefined,
        groq_api_key: groqKey || undefined,
        ntfy_topic_url: ntfyUrl || undefined,
      });
      setTestNote(`${res.ok ? "OK" : "Notice"}: ${res.message}`);
    } catch (err) {
      setTestNote(err instanceof Error ? err.message : "Connection test failed.");
    } finally {
      setTestingTarget("");
    }
  };

  const handleCheckUpdate = async () => {
    setCheckingUpdate(true);
    try {
      const res = await terminalApi.checkReleaseUpdate();
      setUpdateInfo(res);
    } finally {
      setCheckingUpdate(false);
    }
  };

  const handleExportDiagnostics = async () => {
    try {
      const data = await terminalApi.exportDiagnostics();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `alphavn-diagnostics-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setStatusMsg("Sanitized diagnostic report downloaded.");
    } catch {
      setStatusMsg("Failed to export diagnostics.");
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setStatusMsg("");
    try {
      const secrets: ProfileSecretsPatch = {};
      if (dnseKey.trim()) secrets.dnse_api_key = dnseKey.trim();
      if (dnseSecret.trim()) secrets.dnse_api_secret = dnseSecret.trim();
      if (dnseAccount.trim()) secrets.dnse_account_no = dnseAccount.trim();
      if (geminiKey.trim()) secrets.gemini_api_key = geminiKey.trim();
      if (groqKey.trim()) secrets.groq_api_key = groqKey.trim();
      if (ntfyUrl.trim()) secrets.ntfy_topic_url = ntfyUrl.trim();

      const payload: ProfileUpdatePayload = {
        setup_completed: true,
        display_name: displayName.trim() || "Trader",
        default_paper_capital_vnd: paperCapital,
        goal_type: goalType,
        goal_target_pct: goalPct,
        goal_multiplier: goalMult,
        goal_target_vnd: goalVnd,
        monthly_topup_vnd: monthlyTopup,
        anti_micro_profit_enabled: antiMicro,
        auto_scale_risk_by_tier: autoScaleTier,
        min_net_upside_pct: minUpside,
        allow_cw_high_velocity: allowCw,
        lan_access_enabled: lanAccess,
        risk_disclaimer_accepted: disclaimerAccepted,
        apply_paper_capital_now: applyPaperNow,
        secrets: Object.keys(secrets).length > 0 ? secrets : undefined,
      };

      const saved = await terminalApi.updateSystemProfile(payload);
      setDnseKey("");
      setDnseSecret("");
      setGeminiKey("");
      setGroqKey("");
      onSaved(saved);
      onClose();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <dialog
      ref={dlgRef}
      aria-labelledby="setup-modal-title"
      onCancel={(ev) => {
        ev.preventDefault();
        onClose();
      }}
      className="max-w-2xl"
    >
      <div className="p-6">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="setup-modal-title" className="text-lg font-semibold text-ink">
              {isFirstRun ? "Welcome to AlphaVN Local" : "Local Setup & Settings"}
            </h2>
            <p className="mt-0.5 text-xs text-muted">
              Runs 100% locally on your machine. Keys are stored in your OS keychain.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close settings"
            className="lumin-icon-btn h-8 w-8"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="mt-4 grid grid-cols-3 gap-1.5 rounded-full bg-elevated p-1 text-xs">
          {(
            [
              { id: "profile", label: "Profile & Goals", icon: SlidersHorizontal },
              { id: "keys", label: "Broker & AI Keys", icon: KeyRound },
              { id: "system", label: "System & Safety", icon: ShieldCheck },
            ] as const
          ).map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`inline-flex items-center justify-center gap-1.5 rounded-full py-2 font-semibold transition-colors ${
                  active
                    ? "bg-[var(--lumin-black)] text-[var(--lumin-black-fg)]"
                    : "text-muted hover:text-ink"
                }`}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </div>

        {tab === "profile" ? (
          <div className="mt-5 space-y-4 text-xs">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="prof-name" className="block text-[11px] font-medium text-muted">
                  Display Name
                </label>
                <input
                  id="prof-name"
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3.5 py-2 text-xs text-ink"
                />
              </div>
              <div>
                <label htmlFor="prof-cap" className="block text-[11px] font-medium text-muted">
                  Starting / Paper Capital (VND)
                </label>
                <input
                  id="prof-cap"
                  type="number"
                  step={1_000_000}
                  min={100_000}
                  value={paperCapital}
                  onChange={(e) => setPaperCapital(Math.max(100_000, Number(e.target.value) || 100_000))}
                  className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3.5 py-2 font-mono text-xs text-ink tabular-nums"
                />
              </div>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {[2_000_000, 10_000_000, 50_000_000, 200_000_000, 1_000_000_000].map((v) => (
                <button
                  key={v}
                  type="button"
                  onClick={() => setPaperCapital(v)}
                  className={`rounded-full px-3 py-1 font-mono text-[11px] font-semibold transition-colors ${
                    paperCapital === v
                      ? "bg-[var(--lumin-lime)] text-[var(--lumin-lime-fg)]"
                      : "bg-elevated text-muted hover:text-ink"
                  }`}
                >
                  {formatCompactVnd(v)}
                </button>
              ))}
            </div>

            <div className="rounded-2xl border border-hairline bg-elevated p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-semibold text-ink">
                  <Sparkles className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
                  <span>Auto Tier: {previewTier.label}</span>
                </span>
                <span className="font-mono text-[11px] text-muted">
                  Max {previewTier.maxPos} G1 slots · Min edge {previewTier.minEdge}
                </span>
              </div>
              <p className="mt-1 text-[11px] text-muted">
                Concentrates capital into standard 100-share G1 leaders with trailing peak harvest to maximize net compounding.
              </p>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="prof-goal-type" className="block text-[11px] font-medium text-muted">
                  Goal Style
                </label>
                <select
                  id="prof-goal-type"
                  value={goalType}
                  onChange={(e) => setGoalType(e.target.value as GoalModeType)}
                  className="lumin-select mt-1.5 w-full"
                >
                  <option value="PCT_TARGET">+Percentage</option>
                  <option value="MULTIPLIER">Multiplier (x)</option>
                  <option value="CUSTOM_VND">Custom VND Target</option>
                </select>
              </div>
              <div>
                <label htmlFor="prof-goal-val" className="block text-[11px] font-medium text-muted">
                  {goalType === "PCT_TARGET"
                    ? "Target Gain (%)"
                    : goalType === "MULTIPLIER"
                      ? "Target Multiplier"
                      : "Target NAV (VND)"}
                </label>
                {goalType === "PCT_TARGET" ? (
                  <input
                    id="prof-goal-val"
                    type="number"
                    min={5}
                    max={2000}
                    value={goalPct}
                    onChange={(e) => setGoalPct(Number(e.target.value) || 50)}
                    className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3.5 py-2 font-mono text-xs text-ink"
                  />
                ) : goalType === "MULTIPLIER" ? (
                  <input
                    id="prof-goal-val"
                    type="number"
                    step={0.1}
                    min={1.1}
                    max={20}
                    value={goalMult}
                    onChange={(e) => setGoalMult(Number(e.target.value) || 2)}
                    className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3.5 py-2 font-mono text-xs text-ink"
                  />
                ) : (
                  <input
                    id="prof-goal-val"
                    type="number"
                    step={5_000_000}
                    min={1_000_000}
                    value={goalVnd}
                    onChange={(e) => setGoalVnd(Number(e.target.value) || 50_000_000)}
                    className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3.5 py-2 font-mono text-xs text-ink"
                  />
                )}
              </div>
              <div>
                <label htmlFor="prof-topup" className="block text-[11px] font-medium text-muted">
                  Monthly Top-Up (VND)
                </label>
                <input
                  id="prof-topup"
                  type="number"
                  step={1_000_000}
                  min={0}
                  value={monthlyTopup}
                  onChange={(e) => setMonthlyTopup(Math.max(0, Number(e.target.value) || 0))}
                  className="mt-1.5 w-full rounded-full border border-hairline bg-elevated px-3.5 py-2 font-mono text-xs text-ink"
                />
              </div>
            </div>

            <div className="space-y-2">
              <label className="flex cursor-pointer items-center justify-between rounded-2xl bg-elevated px-3.5 py-2.5">
                <div>
                  <div className="font-medium text-ink">Anti-Micro-Profit Gate</div>
                  <div className="text-[11px] text-muted">
                    Skip flat stocks and thin trades; require worthwhile net upside &amp; R:R &ge; 2.0
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={antiMicro}
                  onChange={(e) => setAntiMicro(e.target.checked)}
                />
              </label>

              <label className="flex cursor-pointer items-center justify-between rounded-2xl bg-elevated px-3.5 py-2.5">
                <div>
                  <div className="font-medium text-ink">Auto-Scale Risk Caps by Capital Tier</div>
                  <div className="text-[11px] text-muted">
                    Auto-adjust max position &amp; drawdown as NAV grows (&lt;5M: 100% G1 · 5M–30M: 55% · 30M–150M: 35% · 150M+: 22%)
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={autoScaleTier}
                  onChange={(e) => setAutoScaleTier(e.target.checked)}
                />
              </label>

              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <label className="flex cursor-pointer items-center justify-between rounded-2xl bg-elevated px-3.5 py-2.5">
                  <span className="text-ink">Allow CW High-Velocity</span>
                  <input
                    type="checkbox"
                    checked={allowCw}
                    onChange={(e) => setAllowCw(e.target.checked)}
                  />
                </label>
                <div className="flex items-center justify-between gap-2 rounded-2xl bg-elevated px-3.5 py-2">
                  <label htmlFor="prof-min-up" className="text-ink">Min Upside % (0 = auto)</label>
                  <input
                    id="prof-min-up"
                    type="number"
                    step={0.5}
                    min={0}
                    max={30}
                    value={minUpside}
                    onChange={(e) => setMinUpside(Math.max(0, Number(e.target.value) || 0))}
                    className="w-16 rounded-full border border-hairline bg-panel px-2.5 py-1 text-right font-mono text-xs text-ink"
                  />
                </div>
              </div>

              {envelope?.broker_mode === "PAPER" ? (
                <label className="flex cursor-pointer items-center justify-between rounded-2xl bg-elevated px-3.5 py-2.5">
                  <span className="text-ink">
                    Sync Paper balance to {formatVnd(paperCapital)} ₫ on save
                  </span>
                  <input
                    type="checkbox"
                    checked={applyPaperNow}
                    onChange={(e) => setApplyPaperNow(e.target.checked)}
                  />
                </label>
              ) : null}
            </div>
          </div>
        ) : null}

        {tab === "keys" ? (
          <div className="mt-5 space-y-4 text-xs">
            <div className="rounded-2xl border border-hairline bg-elevated p-4">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-ink">DNSE Entrade X (Optional · 0% Margin)</span>
                <span className="font-mono text-[11px] text-gain">
                  {envelope?.secrets.has_dnse_keys
                    ? `Connected (${envelope.secrets.dnse_account_masked || "Configured"})`
                    : "Paper Only"}
                </span>
              </div>
              <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-3">
                <input
                  type="password"
                  placeholder="DNSE API Key (leave blank to keep)"
                  value={dnseKey}
                  onChange={(e) => setDnseKey(e.target.value)}
                  className="rounded-full border border-hairline bg-panel px-3 py-2 font-mono text-xs text-ink"
                />
                <input
                  type="password"
                  placeholder="DNSE API Secret"
                  value={dnseSecret}
                  onChange={(e) => setDnseSecret(e.target.value)}
                  className="rounded-full border border-hairline bg-panel px-3 py-2 font-mono text-xs text-ink"
                />
                <input
                  type="text"
                  placeholder="Account No (e.g. 0001234567)"
                  value={dnseAccount}
                  onChange={(e) => setDnseAccount(e.target.value)}
                  className="rounded-full border border-hairline bg-panel px-3 py-2 font-mono text-xs text-ink"
                />
              </div>
              <div className="mt-2.5 flex justify-end">
                <WaterButton
                  tone="ghost"
                  disabled={testingTarget === "dnse"}
                  onClick={() => void handleTest("dnse")}
                  className="px-3.5 py-1.5 text-[11px]"
                >
                  {testingTarget === "dnse" ? "Testing…" : "Test DNSE"}
                </WaterButton>
              </div>
            </div>

            <div className="rounded-2xl border border-hairline bg-elevated p-4">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-ink">AI News Analyst (BYOK · Optional)</span>
                <span className="font-mono text-[11px] text-muted">
                  {envelope?.secrets.has_gemini_key || envelope?.secrets.has_groq_key
                    ? "Key Saved"
                    : "Quant-Only Mode"}
                </span>
              </div>
              <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                <input
                  type="password"
                  placeholder="Gemini API Key"
                  value={geminiKey}
                  onChange={(e) => setGeminiKey(e.target.value)}
                  className="rounded-full border border-hairline bg-panel px-3 py-2 font-mono text-xs text-ink"
                />
                <input
                  type="password"
                  placeholder="Groq API Key (Free tier fallback)"
                  value={groqKey}
                  onChange={(e) => setGroqKey(e.target.value)}
                  className="rounded-full border border-hairline bg-panel px-3 py-2 font-mono text-xs text-ink"
                />
              </div>
              <div className="mt-2.5 flex justify-end">
                <WaterButton
                  tone="ghost"
                  disabled={testingTarget === "ai"}
                  onClick={() => void handleTest("ai")}
                  className="px-3.5 py-1.5 text-[11px]"
                >
                  {testingTarget === "ai" ? "Checking…" : "Test AI"}
                </WaterButton>
              </div>
            </div>

            <div className="rounded-2xl border border-hairline bg-elevated p-4">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-ink">Push Notifications (ntfy)</span>
                <span className="font-mono text-[11px] text-muted">
                  {envelope?.secrets.has_ntfy ? "Configured" : "Optional"}
                </span>
              </div>
              <div className="mt-2.5 flex gap-2">
                <input
                  type="text"
                  placeholder="https://ntfy.sh/your-private-topic"
                  value={ntfyUrl}
                  onChange={(e) => setNtfyUrl(e.target.value)}
                  className="min-w-0 flex-1 rounded-full border border-hairline bg-panel px-3 py-2 font-mono text-xs text-ink"
                />
                <WaterButton
                  tone="ghost"
                  disabled={testingTarget === "ntfy"}
                  onClick={() => void handleTest("ntfy")}
                  className="px-3.5 py-1.5 text-[11px]"
                >
                  {testingTarget === "ntfy" ? "Sending…" : "Test Push"}
                </WaterButton>
              </div>
            </div>

            {testNote ? (
              <div role="status" className="rounded-2xl border border-hairline bg-panel px-3.5 py-2 font-mono text-[11px] text-ink">
                {testNote}
              </div>
            ) : null}
          </div>
        ) : null}

        {tab === "system" ? (
          <div className="mt-5 space-y-4 text-xs">
            <div className="space-y-2 rounded-2xl border border-hairline bg-elevated p-4">
              <div className="flex justify-between">
                <span className="text-muted">Version</span>
                <span className="font-mono font-semibold text-ink">
                  v{envelope?.app_version ?? "29.0.0"}
                </span>
              </div>
              <div className="flex justify-between gap-4">
                <span className="text-muted">Local Data Folder</span>
                <span className="truncate font-mono text-[11px] text-ink">
                  {envelope?.data_dir ?? "storage"}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Margin Guard</span>
                <span className="font-mono font-semibold text-gain">Locked 0% Margin</span>
              </div>
            </div>

            <label className="flex cursor-pointer items-center justify-between rounded-2xl bg-elevated px-3.5 py-2.5">
              <div>
                <div className="font-medium text-ink">Allow LAN Access (Phone on same Wi-Fi)</div>
                <div className="text-[11px] text-muted">
                  Off by default (bound strictly to 127.0.0.1 for local security)
                </div>
              </div>
              <input
                type="checkbox"
                checked={lanAccess}
                onChange={(e) => setLanAccess(e.target.checked)}
              />
            </label>

            <div className="flex flex-wrap gap-2">
              <WaterButton
                tone="ghost"
                disabled={checkingUpdate}
                onClick={() => void handleCheckUpdate()}
                className="px-4 py-2 text-xs"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{checkingUpdate ? "Checking…" : "Check GitHub Updates"}</span>
              </WaterButton>
              <WaterButton
                tone="ghost"
                onClick={() => void handleExportDiagnostics()}
                className="px-4 py-2 text-xs"
              >
                <Download className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Export Sanitized Diagnostics</span>
              </WaterButton>
            </div>

            {updateInfo ? (
              <div className="rounded-2xl border border-hairline bg-panel p-3 text-[11px]">
                {updateInfo.update_available ? (
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-gain">
                      Update v{updateInfo.latest_version} available
                    </span>
                    <a
                      href={updateInfo.release_url}
                      target="_blank"
                      rel="noreferrer"
                      className="font-mono underline text-ink"
                    >
                      Download Release
                    </a>
                  </div>
                ) : updateInfo.status === "offline" ? (
                  <span className="text-muted">Could not reach GitHub Releases (offline).</span>
                ) : (
                  <span className="inline-flex items-center gap-1.5 text-gain">
                    <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>You are on the latest release (v{updateInfo.current_version}).</span>
                  </span>
                )}
              </div>
            ) : null}

            <label className="flex cursor-pointer items-start gap-2.5 rounded-2xl border border-hairline bg-elevated p-3.5">
              <input
                type="checkbox"
                checked={disclaimerAccepted}
                onChange={(e) => setDisclaimerAccepted(e.target.checked)}
                className="mt-0.5"
              />
              <span className="text-[11px] leading-relaxed text-muted">
                I understand AlphaVN is a local quantitative decision &amp; rule-automation tool. Markets carry T+2.5 settlement and capital risk; I remain solely responsible for all live orders.
              </span>
            </label>
          </div>
        ) : null}

        {statusMsg ? (
          <p role="status" className="mt-3 text-xs font-medium text-warn">
            {statusMsg}
          </p>
        ) : null}

        <div className="mt-6 flex items-center justify-end gap-2 border-t border-hairline pt-4">
          <WaterButton tone="ghost" onClick={onClose} className="px-4 py-2 text-xs">
            Cancel
          </WaterButton>
          <WaterButton
            tone="lime"
            disabled={saving}
            onClick={() => void handleSave()}
            className="px-5 py-2 text-xs"
          >
            {saving ? "Saving…" : isFirstRun ? "Complete Setup" : "Save Settings"}
          </WaterButton>
        </div>
      </div>
    </dialog>
  );
}
