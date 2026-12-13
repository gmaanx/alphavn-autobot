import { type FormEvent, useEffect, useState } from "react";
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
import { ApexQueueAndTopUpPanel } from "./cockpit/ApexQueueAndTopUpPanel";
import { CalibrationAndCampaignDrawers } from "./cockpit/CalibrationAndCampaignDrawers";
import { HoldingsExitPanel } from "./cockpit/HoldingsExitPanel";
import { LegendsAndMathVaultDrawer } from "./cockpit/LegendsAndMathVaultDrawer";
import { LiveOtpControlBanner } from "./cockpit/LiveOtpControlBanner";
import { ManualAdvisorAndMlDrawers } from "./cockpit/ManualAdvisorAndMlDrawers";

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
      <LiveOtpControlBanner
        inPracticeReplay={inPracticeReplay}
        isLiveMode={isLiveMode}
        replay={replay}
        dnseStatus={dnseStatus}
        liveNavVnd={liveNavVnd}
        liveCashVnd={liveCashVnd}
        otpUnlocked={otpUnlocked}
        showReauthOtp={showReauthOtp}
        otpType={otpType}
        otpCode={otpCode}
        otpFieldError={otpFieldError}
        otpBusy={otpBusy}
        autoBotStatus={autoBotStatus}
        autoBotScanning={autoBotScanning}
        setShowReauthOtp={setShowReauthOtp}
        setOtpType={setOtpType}
        setOtpCode={setOtpCode}
        setOtpFieldError={setOtpFieldError}
        handleOtpBlur={handleOtpBlur}
        handleOtpFormSubmit={handleOtpFormSubmit}
        onStepPracticeDay={onStepPracticeDay}
        onExitPracticeMode={onExitPracticeMode}
        onRefreshLiveAccount={onRefreshLiveAccount}
        onJumpPracticeWave={onJumpPracticeWave}
        onSwitchBrokerMode={onSwitchBrokerMode}
        onRequestSmartOtpHandoff={onRequestSmartOtpHandoff}
        onRequestEmailOtp={onRequestEmailOtp}
        onToggleAutoBot={onToggleAutoBot}
        onRunAutoBotNow={onRunAutoBotNow}
        onSendSampleNtfy={onSendSampleNtfy}
      >
        <ApexQueueAndTopUpPanel
          apexTel={apexTel}
          autoBotStatus={autoBotStatus}
          topupBundle={topupBundle}
          topRlArm={topRlArm}
          retuning1000={retuning1000}
          onOpenProChart={onOpenProChart}
          handleRetune1000={handleRetune1000}
        />
      </LiveOtpControlBanner>

      <HoldingsExitPanel
        plan={plan}
        portfolio={portfolio}
        loading={loading}
        isLiveMode={isLiveMode}
        onSellPosition={onSellPosition}
      />

      <section aria-labelledby="deep-vault-heading" className="apex-drawer-group">
        <div className="mb-2 flex items-center justify-between">
          <h2 id="deep-vault-heading" className="text-sm font-bold text-ink">
            Phân tích chuyên sâu
          </h2>
        </div>

        <CalibrationAndCampaignDrawers
          topupBundle={topupBundle}
          plan={plan}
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
