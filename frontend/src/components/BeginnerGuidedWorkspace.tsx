import { type FormEvent, useEffect, useState } from "react";
import {
  Activity,
  Bell,
  Bot,
  Compass,
  FastForward,
  KeyRound,
  Layers,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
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
  SystemProfileEnvelope,
  ThompsonBanditSnapshot,
  ThousandCaseAndTopUpBundle,
} from "../types/terminal";
import { formatCompactVnd, formatInt, formatPct, formatVnd } from "../utils/format";
import { CornerArrowButton } from "./ui/BotanicalViz";
import { WaterButton } from "./ui/WaterButton";
import { CalibrationAndCampaignDrawers } from "./cockpit/CalibrationAndCampaignDrawers";
import { LegendsAndMathVaultDrawer } from "./cockpit/LegendsAndMathVaultDrawer";
import { ManualAdvisorAndMlDrawers } from "./cockpit/ManualAdvisorAndMlDrawers";
import { AutoBotGoalRadioCards, OtpUnlockFormPanel } from "./cockpit/OtpUnlockAndGoalCards";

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
  systemProfile?: SystemProfileEnvelope | null;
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
  onOpenOrders: () => void;
}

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
  systemProfile,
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
  onOpenOrders,
}: BeginnerGuidedWorkspaceProps) {
  const [checkSym, setCheckSym] = useState("HPG");
  const [checkBuyPx, setCheckBuyPx] = useState(20_000);
  const [checkQty, setCheckQty] = useState(100);
  const [checkDays, setCheckDays] = useState(3);
  const [masterQuery, setMasterQuery] = useState("");
  const [masterSignalFilter, setMasterSignalFilter] = useState<"ALL" | "BULL" | "BEAR">("ALL");
  const [formulaQuery, setFormulaQuery] = useState("");

  const [otpType, setOtpType] = useState<DNSEOtpType>("smart_otp");
  const [otpCode, setOtpCode] = useState("");
  const [otpFieldError, setOtpFieldError] = useState("");
  const [showOtpPanel, setShowOtpPanel] = useState(false);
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
  const pnlVnd = portfolio?.unrealized_pnl_vnd ?? 0;
  const pnlPct = portfolio?.unrealized_pnl_pct ?? 0;
  const exposurePct = Math.min(100, Math.max(0, portfolio?.total_exposure_pct ?? 0));
  const apexTel = autoBotStatus?.apex_telemetry ?? fallbackApex;
  const topupBundle = autoBotStatus?.t25_topup_bundle ?? fallbackTopup;
  const best = plan?.best_pick ?? null;
  const world = best?.world_knowledge ?? null;
  const mathReport = best?.math_report ?? null;
  const isGreenLight = Boolean(plan?.has_actionable_buy);
  const isYellowLight = !isGreenLight && (best?.market_regime.breadth_above_ema20_pct ?? 0) >= 35;

  const rlEntries = apexTel?.meta_rl_engine_weights
    ? Object.entries(apexTel.meta_rl_engine_weights).sort((a, b) => b[1] - a[1])
    : [];
  const topRlArm = rlEntries[0];

  const rawDisplayName =
    systemProfile?.profile.display_name && systemProfile.profile.display_name !== "Trader"
      ? systemProfile.profile.display_name
      : dnseStatus?.investor_name || systemProfile?.profile.display_name || "Trader";
  const firstName = rawDisplayName.trim().split(/\s+/).slice(-1)[0] || "Trader";
  const holdings = portfolio?.holdings ?? [];
  const queuePreview = autoBotStatus?.autonomous_queue_preview ?? [];

  const handleOtpBlur = () => {
    const trimmed = otpCode.trim();
    if (trimmed.length > 0 && !/^\d{4,8}$/.test(trimmed)) {
      setOtpFieldError("Enter a 4–8 digit OTP code.");
    }
  };

  const handleOtpFormSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const trimmed = otpCode.trim();
    if (!/^\d{4,8}$/.test(trimmed)) {
      setOtpFieldError("Enter a valid 4–8 digit OTP code.");
      document.getElementById("dnse-otp-input")?.focus();
      return;
    }
    setOtpFieldError("");
    await onVerifyDnseOtp(trimmed, otpType);
    setOtpCode("");
    setShowOtpPanel(false);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-medium tracking-tight text-ink sm:text-[2rem]">
          {inPracticeReplay ? `Replay · ${replay?.symbol ?? "HPG"}` : `Hello, ${firstName}`}
        </h1>

        <div className="flex flex-wrap items-center gap-2">
          {inPracticeReplay ? (
            <>
              <WaterButton type="button" tone="black" onClick={onStepPracticeDay}>
                <FastForward className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Next Bar</span>
              </WaterButton>
              <WaterButton type="button" tone="ghost" onClick={onExitPracticeMode}>
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Exit Replay</span>
              </WaterButton>
            </>
          ) : (
            <>
              <button
                type="button"
                onClick={onRefreshLiveAccount}
                aria-label="Sync balances"
                title="Sync account balances"
                className="lumin-icon-btn"
              >
                <RefreshCw className="h-4 w-4" aria-hidden="true" />
              </button>
              <span className="hidden rounded-full border border-hairline bg-panel px-3.5 py-2 font-mono text-xs text-muted sm:inline-flex">
                {isLiveMode ? `DNSE ${dnseStatus?.account_no || "—"}` : "Paper Simulator"}
              </span>
              {isLiveMode ? (
                <WaterButton
                  type="button"
                  tone="black"
                  disabled={autoBotScanning}
                  onClick={onRunAutoBotNow}
                  className="disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>{autoBotScanning ? "Scanning…" : "Run Scan"}</span>
                </WaterButton>
              ) : (
                <WaterButton
                  type="button"
                  tone="black"
                  onClick={() => onSwitchBrokerMode("DNSE_LIGHTSPEED_V2")}
                >
                  <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Switch to Live</span>
                </WaterButton>
              )}
            </>
          )}
        </div>
      </div>

      {isLiveMode && dnseStatus?.last_error ? (
        <div
          role="status"
          className="rounded-2xl border border-warn/40 bg-warn/10 px-4 py-2.5 text-xs text-warn"
        >
          DNSE Notice: {dnseStatus.last_error}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <section className="lumin-dark-card flex flex-col justify-between gap-6 p-6 lg:col-span-4 xl:col-span-3">
          <div>
            <div className="flex items-center justify-between">
              <span className="text-xs text-[#9aa59f]">Total balance</span>
              <CornerArrowButton dark onClick={onOpenOrders} ariaLabel="Open orders" />
            </div>
            <div className="mt-2 font-mono text-3xl font-semibold tracking-tight text-white tabular-nums">
              {formatVnd(liveNavVnd)} <span className="text-lg font-normal text-[#9aa59f]">₫</span>
            </div>

            <div className="mt-6 grid grid-cols-4 gap-2 text-center">
              <button
                type="button"
                disabled={autoBotScanning}
                onClick={onRunAutoBotNow}
                className="flex flex-col items-center gap-1.5 text-[11px] text-[#9aa59f] hover:text-white disabled:opacity-50"
              >
                <span className="lumin-dark-action">
                  <Play className="h-4 w-4" aria-hidden="true" />
                </span>
                <span>Scan</span>
              </button>
              <button
                type="button"
                onClick={onRefreshLiveAccount}
                className="flex flex-col items-center gap-1.5 text-[11px] text-[#9aa59f] hover:text-white"
              >
                <span className="lumin-dark-action">
                  <RefreshCw className="h-4 w-4" aria-hidden="true" />
                </span>
                <span>Sync</span>
              </button>
              <button
                type="button"
                onClick={() => setShowOtpPanel((v) => !v)}
                className="flex flex-col items-center gap-1.5 text-[11px] text-[#9aa59f] hover:text-white"
              >
                <span className="lumin-dark-action">
                  <KeyRound className="h-4 w-4" aria-hidden="true" />
                </span>
                <span>OTP</span>
              </button>
              <button
                type="button"
                onClick={onSendSampleNtfy}
                className="flex flex-col items-center gap-1.5 text-[11px] text-[#9aa59f] hover:text-white"
              >
                <span className="lumin-dark-action">
                  <Bell className="h-4 w-4" aria-hidden="true" />
                </span>
                <span>Alert</span>
              </button>
            </div>
          </div>

          <div className="space-y-4">
            <div>
              <div className="mb-2 flex items-center justify-between text-xs">
                <span className="text-[#9aa59f]">Capital deployed</span>
                <span className="font-mono font-semibold text-white tabular-nums">
                  {exposurePct.toFixed(1)}%
                </span>
              </div>
              <div className="lumin-hatched-track">
                <div
                  className="lumin-hatched-fill"
                  style={{ width: `${Math.max(4, exposurePct)}%` }}
                />
              </div>
              <div className="mt-1.5 flex items-center justify-between font-mono text-[11px] text-[#9aa59f] tabular-nums">
                <span>Cash {formatVnd(liveCashVnd)} ₫</span>
                <span>0% Margin</span>
              </div>
            </div>

            <div className="space-y-2.5">
              <div className="flex items-center justify-between rounded-2xl bg-[#1c211f] px-4 py-3">
                <div>
                  <div className="text-[11px] text-[#9aa59f]">Unrealized P&amp;L</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold text-white tabular-nums">
                    {pnlVnd >= 0 ? "+" : ""}
                    {formatVnd(pnlVnd)} ₫
                  </div>
                </div>
                <span
                  className={`font-mono text-xs font-bold tabular-nums ${
                    pnlPct >= 0 ? "text-[var(--lumin-lime)]" : "text-rose-400"
                  }`}
                >
                  {formatPct(pnlPct, 2, true)}
                </span>
              </div>

              <div className="flex items-center justify-between rounded-2xl bg-[#1c211f] px-4 py-3">
                <div>
                  <div className="text-[11px] text-[#9aa59f]">Trading account</div>
                  <div className="mt-0.5 font-mono text-sm font-semibold text-white tabular-nums">
                    {dnseStatus?.account_no || "Paper"}
                  </div>
                </div>
                <span className="rounded-full bg-white/10 px-2.5 py-0.5 font-mono text-[10px] font-semibold text-[var(--lumin-lime)]">
                  Lot G1
                </span>
              </div>
            </div>
          </div>
        </section>

        <div className="flex flex-col gap-5 lg:col-span-8 xl:col-span-5">
          <section className="lumin-card lumin-hover p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-ink">Investments</h2>
              <CornerArrowButton
                onClick={() => onOpenProChart(holdings[0]?.symbol || queuePreview[0]?.symbol || "MSB")}
                ariaLabel="Open charts"
              />
            </div>

            <div className="mt-4 space-y-2.5">
              {holdings.length > 0 ? (
                holdings.map((h) => {
                  const sellAdvice = plan?.holding_sell_advices.find((a) => a.symbol === h.symbol);
                  const canSell = h.sellable_qty > 0;
                  return (
                    <div
                      key={h.symbol}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-[#181d1b] px-4 py-3.5 text-white"
                    >
                      <button
                        type="button"
                        onClick={() => onOpenProChart(h.symbol)}
                        className="flex items-center gap-3 text-left"
                      >
                        <span className="inline-grid h-9 w-9 flex-none place-items-center rounded-full bg-[#eef2ef] font-mono text-xs font-bold text-[#141715]">
                          {h.symbol}
                        </span>
                        <div>
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-sm font-bold">{h.symbol}</span>
                            <span className="rounded-full bg-white/10 px-2 py-0.5 font-mono text-[10px] text-[#cbd3ce]">
                              {h.total_qty} sh
                            </span>
                          </div>
                          <div className="mt-0.5 font-mono text-[11px] text-[#9aa59f] tabular-nums">
                            Avg {formatVnd(h.avg_cost_vnd)} → {formatVnd(h.market_price_vnd)} ₫
                          </div>
                        </div>
                      </button>

                      <div className="flex items-center gap-3">
                        <div className="text-right font-mono tabular-nums">
                          <div
                            className={`text-sm font-bold ${
                              h.unrealized_pnl_pct >= 0
                                ? "text-[var(--lumin-lime)]"
                                : "text-rose-400"
                            }`}
                          >
                            {formatPct(h.unrealized_pnl_pct * 100, 2, true)}
                          </div>
                          <div className="text-[10px] text-[#9aa59f]">
                            {canSell ? "Sellable" : "Settling T+2.5"}
                          </div>
                        </div>
                        {canSell ? (
                          <WaterButton
                            type="button"
                            tone="lime"
                            onClick={() => onSellPosition(h.symbol, h.sellable_qty, h.market_price_vnd)}
                            className="px-3 py-1 text-[11px]"
                          >
                            Sell
                          </WaterButton>
                        ) : sellAdvice ? (
                          <span className="rounded-full border border-white/15 px-2.5 py-1 font-mono text-[10px] text-[#d1d8d4]">
                            SL {formatVnd(sellAdvice.trailing_stop_vnd)}
                          </span>
                        ) : null}
                      </div>
                    </div>
                  );
                })
              ) : (
                <div className="rounded-2xl bg-[#181d1b] px-4 py-4 text-xs text-[#cbd3ce]">
                  {loading ? "Syncing holdings…" : "100% Cash · Ready for next setup"}
                </div>
              )}

              {queuePreview.slice(0, 2).map((qc, idx) => {
                const isLime = idx === 0;
                return (
                  <button
                    key={qc.symbol}
                    type="button"
                    onClick={() => onOpenProChart(qc.underlying_symbol || qc.symbol)}
                    className={`flex w-full items-center justify-between gap-3 rounded-2xl px-4 py-3 text-left transition-colors ${
                      isLime
                        ? "bg-[var(--lumin-lime)] text-[var(--lumin-lime-ink)] hover:bg-[var(--lumin-lime-hover)]"
                        : "border border-hairline bg-panel text-ink hover:bg-elevated"
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <span
                        className={`inline-grid h-9 w-9 flex-none place-items-center rounded-full font-mono text-xs font-bold ${
                          isLime ? "bg-[#151817] text-white" : "bg-elevated text-ink"
                        }`}
                      >
                        #{qc.rank}
                      </span>
                      <div>
                        <div className="font-mono text-sm font-bold">{qc.symbol}</div>
                        <div
                          className={`font-mono text-[11px] tabular-nums ${
                            isLime ? "opacity-75" : "text-muted"
                          }`}
                        >
                          {formatVnd(qc.entry_price_vnd)} ₫ · {qc.exchange}
                        </div>
                      </div>
                    </div>
                    <div className="text-right font-mono tabular-nums">
                      <div className="text-sm font-bold">+{qc.net_upside_pct.toFixed(1)}%</div>
                      <div className={`text-[10px] ${isLime ? "opacity-75" : "text-muted"}`}>
                        g* +{qc.kelly_log_growth_g_star_pct.toFixed(2)}%
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </section>

          <section className="lumin-card lumin-hover flex flex-1 flex-col justify-between gap-5 p-5">
            <div>
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold text-ink">Strategy Mode</h2>
                <span className="font-mono text-[11px] text-muted">
                  {autoBotStatus?.enabled ? "Active" : "Paused"}
                </span>
              </div>
              <AutoBotGoalRadioCards
                autoBotStatus={autoBotStatus}
                onRefreshLiveAccount={onRefreshLiveAccount}
              />
            </div>

            <div className="grid grid-cols-2 gap-4 border-t border-hairline pt-4 sm:grid-cols-4">
              <div>
                <div className="font-mono text-lg font-semibold text-ink tabular-nums">
                  {apexTel && apexTel.board_keepalive_latency_ms > 0
                    ? `${apexTel.board_keepalive_latency_ms.toFixed(0)}ms`
                    : "—"}
                </div>
                <div className="text-[11px] text-muted">Latency</div>
              </div>
              <div>
                <div className="font-mono text-lg font-semibold text-ink tabular-nums">
                  {apexTel ? `x${apexTel.intraday_clock.buy_kelly_boost_mult.toFixed(2)}` : "—"}
                </div>
                <div className="text-[11px] text-muted">Intraday</div>
              </div>
              <div>
                <div className="font-mono text-lg font-semibold text-ink tabular-nums">
                  {apexTel ? apexTel.favored_commodity_symbols.length : 0}
                </div>
                <div className="text-[11px] text-muted">Commodities</div>
              </div>
              <div>
                <div className="font-mono text-lg font-semibold text-ink tabular-nums">
                  {topRlArm ? `${topRlArm[1].toFixed(2)}x` : "ON"}
                </div>
                <div className="text-[11px] text-muted">Meta-RL</div>
              </div>
            </div>
          </section>
        </div>

        <div className="flex flex-col gap-5 lg:col-span-12 xl:col-span-4">
          <div className="grid grid-cols-3 gap-3">
            <button
              type="button"
              onClick={() => onToggleAutoBot(!(autoBotStatus?.enabled ?? true))}
              className="lumin-lime-card lumin-hover flex flex-col justify-between p-4 text-left"
            >
              <span className="inline-flex w-fit items-center gap-1 rounded-full bg-[#151817] px-2.5 py-1 font-mono text-[10px] font-bold text-white">
                <Bot className="h-3 w-3 text-[var(--lumin-lime)]" aria-hidden="true" />
                {autoBotStatus?.enabled ? "ON" : "OFF"}
              </span>
              <div className="mt-5">
                <div className="text-xs font-bold">Auto-Bot</div>
                <div className="text-[11px] opacity-75">
                  {autoBotStatus?.interval_seconds ?? 15}s loop
                </div>
              </div>
            </button>

            <button
              type="button"
              onClick={() => setShowOtpPanel((v) => !v)}
              className="lumin-lime-card lumin-hover flex flex-col justify-between p-4 text-left"
            >
              <span className="inline-flex w-fit items-center gap-1 rounded-full bg-[#151817] px-2.5 py-1 font-mono text-[10px] font-bold text-white tabular-nums">
                <KeyRound className="h-3 w-3 text-[var(--lumin-lime)]" aria-hidden="true" />
                {otpUnlocked ? `${dnseStatus?.trading_token_minutes_left ?? 0}m` : "LOCKED"}
              </span>
              <div className="mt-5">
                <div className="text-xs font-bold">OTP Key</div>
                <div className="text-[11px] opacity-75">
                  {otpUnlocked ? "Verified" : "Unlock 8h"}
                </div>
              </div>
            </button>

            <button
              type="button"
              disabled={retuning1000}
              onClick={() => void handleRetune1000()}
              className="lumin-lime-card lumin-hover flex flex-col justify-between p-4 text-left disabled:opacity-60"
            >
              <span className="inline-flex w-fit items-center gap-1 rounded-full bg-[#151817] px-2.5 py-1 font-mono text-[10px] font-bold text-white">
                <Layers className="h-3 w-3 text-[var(--lumin-lime)]" aria-hidden="true" />
                {topupBundle?.topup_plan.should_topup_now ? "BUY" : "HOLD"}
              </span>
              <div className="mt-5">
                <div className="text-xs font-bold">{retuning1000 ? "Tuning…" : "Top-Up"}</div>
                <div className="font-mono text-[11px] opacity-75 tabular-nums">
                  {topupBundle
                    ? `${topupBundle.calibration_1000.sniper_gate_win_rate_pct.toFixed(0)}% OOS`
                    : "Lot G1"}
                </div>
              </div>
            </button>
          </div>

          {isLiveMode && (!otpUnlocked || showOtpPanel) ? (
            <OtpUnlockFormPanel
              dnseStatus={dnseStatus}
              otpUnlocked={otpUnlocked}
              otpType={otpType}
              otpCode={otpCode}
              otpFieldError={otpFieldError}
              otpBusy={otpBusy}
              onClose={() => setShowOtpPanel(false)}
              setOtpType={setOtpType}
              setOtpCode={setOtpCode}
              setOtpFieldError={setOtpFieldError}
              handleOtpBlur={handleOtpBlur}
              handleOtpFormSubmit={handleOtpFormSubmit}
              onRequestSmartOtpHandoff={onRequestSmartOtpHandoff}
              onRequestEmailOtp={onRequestEmailOtp}
            />
          ) : null}

          <section className="lumin-card lumin-hover flex-1 p-5">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-ink">Activity</h2>
              <WaterButton
                type="button"
                tone="ghost"
                onClick={() => onJumpPracticeWave("HPG")}
                className="px-3 py-1 text-[11px]"
              >
                <Sparkles className="h-3 w-3" aria-hidden="true" />
                <span>Replay</span>
              </WaterButton>
            </div>

            <div className="mt-4 divide-y divide-hairline">
              <div className="flex items-center justify-between gap-3 py-3 first:pt-0">
                <div className="flex items-center gap-3">
                  <span className="inline-grid h-9 w-9 flex-none place-items-center rounded-full bg-[var(--lumin-black)] text-[var(--lumin-lime)]">
                    <Activity className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <div className="text-xs font-semibold text-ink">Engine Scans</div>
                    <div className="text-[11px] text-muted">
                      {autoBotStatus?.auto_orders_placed ?? 0} auto orders placed
                    </div>
                  </div>
                </div>
                <span className="font-mono text-xs font-bold text-ink tabular-nums">
                  {formatInt(autoBotStatus?.scan_count ?? 0)}
                </span>
              </div>

              <div className="flex items-center justify-between gap-3 py-3">
                <div className="flex items-center gap-3">
                  <span className="inline-grid h-9 w-9 flex-none place-items-center rounded-full bg-elevated text-ink">
                    <Compass className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <div className="text-xs font-semibold text-ink">VN30F1M Futures</div>
                    <div className="text-[11px] text-muted">
                      {macroCompass ? macroCompass.global_regime_code.replace(/_/g, " ") : "Syncing"}
                    </div>
                  </div>
                </div>
                <div className="text-right font-mono tabular-nums">
                  <div className="text-xs font-bold text-ink">
                    {macroCompass ? macroCompass.vn30f_price.toFixed(1) : "—"}
                  </div>
                  <div
                    className={`text-[10px] ${
                      (macroCompass?.vn30f_change_pct ?? 0) >= 0 ? "text-gain" : "text-loss"
                    }`}
                  >
                    {macroCompass ? formatPct(macroCompass.vn30f_change_pct, 2, true) : "—"}
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between gap-3 py-3">
                <div className="flex items-center gap-3">
                  <span className="inline-grid h-9 w-9 flex-none place-items-center rounded-full bg-elevated text-ink">
                    <ShieldCheck className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <div className="text-xs font-semibold text-ink">OOS Calibration</div>
                    <div className="text-[11px] text-muted">
                      {topupBundle
                        ? `${formatInt(topupBundle.calibration_1000.cases_scanned)} historical cases`
                        : "Loading"}
                    </div>
                  </div>
                </div>
                <span className="font-mono text-xs font-bold text-ink tabular-nums">
                  {topupBundle
                    ? `${topupBundle.calibration_1000.sniper_gate_win_rate_pct.toFixed(1)}%`
                    : "—"}
                </span>
              </div>

              <div className="flex items-center justify-between gap-3 py-3 last:pb-0">
                <div className="flex items-center gap-3">
                  <span className="inline-grid h-9 w-9 flex-none place-items-center rounded-full bg-elevated text-ink">
                    <Layers className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <div className="text-xs font-semibold text-ink">Next G1 Lot Size</div>
                    <div className="text-[11px] text-muted">100-share standard board</div>
                  </div>
                </div>
                <span className="font-mono text-xs font-bold text-ink tabular-nums">
                  {topupBundle
                    ? `${formatCompactVnd(topupBundle.topup_plan.rolling_tranche_vnd)}`
                    : "—"}
                </span>
              </div>
            </div>
          </section>
        </div>
      </div>

      <section aria-labelledby="deep-vault-heading" className="apex-drawer-group">
        <div className="mb-2.5 flex items-center justify-between">
          <h2 id="deep-vault-heading" className="text-sm font-semibold text-ink">
            Advanced Analytics
          </h2>
        </div>

        <CalibrationAndCampaignDrawers
          topupBundle={topupBundle}
          plan={plan}
          goalPlan={systemProfile?.goal_plan ?? null}
          onOpenProChart={onOpenProChart}
        />

        <ManualAdvisorAndMlDrawers
          plan={plan}
          best={best}
          isGreenLight={isGreenLight}
          isYellowLight={isYellowLight}
          isLiveMode={isLiveMode}
          liveCashVnd={liveCashVnd}
          budgetVnd={budgetVnd}
          riskProfile={riskProfile}
          symbols={symbols}
          checkSym={checkSym}
          checkBuyPx={checkBuyPx}
          checkQty={checkQty}
          checkDays={checkDays}
          exitLoading={exitLoading}
          manualExitAdvice={manualExitAdvice}
          macroCompass={macroCompass}
          banditSnap={banditSnap}
          futuresSignal={futuresSignal}
          futuresLoading={futuresLoading}
          panelMlSummary={panelMlSummary}
          setCheckSym={setCheckSym}
          setCheckBuyPx={setCheckBuyPx}
          setCheckQty={setCheckQty}
          setCheckDays={setCheckDays}
          onChangeBudget={onChangeBudget}
          onChangeRiskProfile={onChangeRiskProfile}
          onSyncPaperWallet={onSyncPaperWallet}
          onBuyRecommended={onBuyRecommended}
          onCheckManualSell={onCheckManualSell}
          loadFuturesSignal={loadFuturesSignal}
        />

        <LegendsAndMathVaultDrawer
          best={best}
          world={world}
          mathReport={mathReport}
          masterQuery={masterQuery}
          masterSignalFilter={masterSignalFilter}
          formulaQuery={formulaQuery}
          setMasterQuery={setMasterQuery}
          setMasterSignalFilter={setMasterSignalFilter}
          setFormulaQuery={setFormulaQuery}
        />
      </section>
    </div>
  );
}
