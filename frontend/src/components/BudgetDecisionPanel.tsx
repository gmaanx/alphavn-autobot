import type { FinalOrderDecision, RiskProfileCode } from "../types/terminal";
import { formatCompactVnd, formatInt, formatVnd } from "../utils/format";
import { DonutRingGauge } from "./ui/BotanicalViz";
import { LuminSelect } from "./ui/LuminSelect";

interface BudgetDecisionPanelProps {
  budgetVnd: number;
  riskProfile: RiskProfileCode;
  allowOddLot: boolean;
  isLiveMode: boolean;
  decision: FinalOrderDecision | null;
  loading: boolean;
  paperCashVnd: number | null;
  onChangeBudget: (val: number) => void;
  onChangeRiskProfile: (profile: RiskProfileCode) => void;
  onToggleOddLot: (allow: boolean) => void;
  onSyncPaperWallet: () => void;
  onSelectSymbol: (sym: string) => void;
  onExecuteRecommendedOrder: (qty: number) => void;
}

const BUDGET_PRESETS: Array<{ label: string; value: number }> = [
  { label: "500K", value: 500_000 },
  { label: "1M", value: 1_000_000 },
  { label: "2M", value: 2_000_000 },
  { label: "5M", value: 5_000_000 },
  { label: "10M", value: 10_000_000 },
];

const RISK_OPTIONS: Array<{ value: RiskProfileCode; label: string }> = [
  { value: "SAN_SONG_MANH_BAO", label: "Momentum" },
  { value: "BAN_TIA_XAC_SUAT_CAO", label: "High Probability" },
  { value: "TAP_TRUNG_VON_NHO", label: "Small Capital" },
  { value: "CAN_BANG", label: "Balanced" },
  { value: "AN_TOAN", label: "Conservative" },
];

function verdictLabelEn(code: string): string {
  if (code === "MUA_NGAY") return "Buy Now";
  if (code === "MUA_THAM_DO") return "Probe Entry";
  if (code === "CHO_THEM") return "Wait";
  return "Avoid";
}

export function BudgetDecisionPanel({
  budgetVnd,
  riskProfile,
  allowOddLot,
  isLiveMode,
  decision,
  loading,
  paperCashVnd,
  onChangeBudget,
  onChangeRiskProfile,
  onToggleOddLot,
  onSyncPaperWallet,
  onExecuteRecommendedOrder,
}: BudgetDecisionPanelProps) {
  const verdictCode = decision?.verdict_code ?? "CHO_THEM";
  const isBuy = verdictCode === "MUA_NGAY" || verdictCode === "MUA_THAM_DO";
  const isWait = verdictCode === "CHO_THEM";

  return (
    <section className="lumin-card p-5">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="flex flex-col justify-between gap-3.5 lg:col-span-5">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor="user-budget-vnd" className="text-xs font-semibold text-ink">
              Order Budget (VND)
            </label>
            {paperCashVnd !== null ? (
              <span className="font-mono text-[11px] text-muted tabular-nums">
                Cash {formatVnd(paperCashVnd)} ₫
              </span>
            ) : null}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              id="user-budget-vnd"
              type="number"
              min={10_000}
              step={50_000}
              value={budgetVnd}
              onChange={(e) =>
                onChangeBudget(Math.max(10_000, Number(e.target.value) || 500_000))
              }
              className="min-w-0 flex-1 rounded-full border border-hairline bg-[#f5f6f8] px-4 py-2 font-mono text-sm font-bold text-ink tabular-nums"
            />
            {isLiveMode ? (
              paperCashVnd !== null && paperCashVnd >= 10_000 ? (
                <button
                  type="button"
                  onClick={() => onChangeBudget(Math.floor(paperCashVnd))}
                  className="lumin-pill-ghost text-[11px]"
                >
                  Use Cash ({formatCompactVnd(paperCashVnd)})
                </button>
              ) : null
            ) : (
              <button
                type="button"
                onClick={onSyncPaperWallet}
                className="lumin-pill-ghost text-[11px]"
              >
                Reset Paper = {formatCompactVnd(budgetVnd)}
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {BUDGET_PRESETS.map((preset) => {
              const active = Math.abs(budgetVnd - preset.value) < 1_000;
              return (
                <button
                  key={preset.value}
                  type="button"
                  onClick={() => onChangeBudget(preset.value)}
                  className={`rounded-full px-3 py-1 font-mono text-[11px] font-semibold transition-colors ${
                    active
                      ? "bg-[#0d0e10] text-white"
                      : "bg-[#f5f6f8] text-muted hover:text-ink"
                  }`}
                >
                  {preset.label}
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <LuminSelect
              ariaLabel="Risk profile"
              value={riskProfile}
              options={RISK_OPTIONS}
              onChange={(v) => onChangeRiskProfile(v as RiskProfileCode)}
              className="w-40"
            />
            <label className="flex cursor-pointer items-center gap-2 rounded-full border border-hairline bg-white px-3.5 py-2 text-xs font-medium text-ink">
              <input
                type="checkbox"
                checked={allowOddLot}
                onChange={(e) => onToggleOddLot(e.target.checked)}
              />
              <span>Odd lot</span>
            </label>
          </div>
        </div>

        <div className="flex flex-col justify-between gap-4 border-t border-hairline pt-4 lg:col-span-7 lg:border-l lg:border-t-0 lg:pl-6 lg:pt-0">
          {decision ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-sm font-bold text-ink">
                      {decision.symbol}
                    </span>
                    <span className="rounded-full bg-[#f5f6f8] px-2.5 py-0.5 font-mono text-[10px] font-semibold text-muted">
                      #{decision.symbol_rank}/{decision.universe_size} · {decision.exchange}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                        isBuy
                          ? "bg-[#cefa26] text-[#0d0e10]"
                          : isWait
                            ? "bg-amber-100 text-amber-800"
                            : "bg-rose-100 text-rose-700"
                      }`}
                    >
                      {verdictLabelEn(verdictCode)}
                    </span>
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-muted tabular-nums">
                    AI Consensus {decision.ai_votes.consensus_score_pct.toFixed(0)}% · Kelly{" "}
                    {decision.ai_votes.kelly_fraction_pct.toFixed(1)}% · VN-Index{" "}
                    {decision.market_regime.vnindex_last.toFixed(1)}
                  </div>
                </div>

                <DonutRingGauge
                  segments={[
                    {
                      id: "master",
                      label: "Score",
                      value: Math.min(100, Math.max(0, decision.master_score)),
                      color: isBuy ? "#0d0e10" : isWait ? "#d97706" : "#d92d20",
                    },
                  ]}
                  centerValue={decision.master_score.toFixed(0)}
                  centerLabel="Score"
                  size={64}
                  strokeWidth={7}
                  showLegend={false}
                />
              </div>

              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                <div className="rounded-2xl bg-[#f5f6f8] p-3">
                  <div className="text-[11px] text-muted">Quantity</div>
                  <div className="mt-1 font-mono text-sm font-bold text-ink tabular-nums">
                    {decision.should_place_order
                      ? `${formatInt(decision.recommended_shares)} sh`
                      : "0 sh"}
                  </div>
                </div>
                <div className="rounded-2xl bg-[#f5f6f8] p-3">
                  <div className="text-[11px] text-muted">Limit Entry</div>
                  <div className="mt-1 font-mono text-sm font-bold text-ink tabular-nums">
                    {formatVnd(decision.recommended_entry_vnd)} ₫
                  </div>
                </div>
                <div className="rounded-2xl bg-[#f5f6f8] p-3">
                  <div className="text-[11px] text-muted">Stop Loss</div>
                  <div className="mt-1 font-mono text-sm font-bold text-loss tabular-nums">
                    {formatVnd(decision.stop_loss_vnd)} ₫
                  </div>
                </div>
                <div className="rounded-2xl bg-[#0d0e10] p-3 text-white">
                  <div className="text-[11px] text-[#9ca3af]">Take Profit</div>
                  <div className="mt-1 font-mono text-sm font-bold text-[#cefa26] tabular-nums">
                    {formatVnd(decision.take_profit_vnd)} ₫
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-[11px] text-muted tabular-nums">
                  LightGBM {decision.ai_votes.lgbm_prob_pct.toFixed(0)}% · Factor{" "}
                  {decision.ai_votes.linear_factor_prob_pct.toFixed(0)}% · ExtraTrees{" "}
                  {decision.ai_votes.forest_regime_prob_pct.toFixed(0)}%
                </span>

                {decision.should_place_order && decision.recommended_shares > 0 ? (
                  <button
                    type="button"
                    onClick={() => onExecuteRecommendedOrder(decision.recommended_shares)}
                    disabled={loading}
                    className="lumin-pill-lime"
                  >
                    {isLiveMode
                      ? `Buy ${decision.recommended_shares} ${decision.symbol} (Live)`
                      : `Buy ${decision.recommended_shares} ${decision.symbol} (Paper)`}
                  </button>
                ) : decision.preview_shares_if_triggered > 0 ? (
                  <button
                    type="button"
                    onClick={() => onExecuteRecommendedOrder(decision.preview_shares_if_triggered)}
                    disabled={loading}
                    className="lumin-pill-ghost"
                  >
                    Stage {decision.preview_shares_if_triggered} {decision.symbol}
                  </button>
                ) : null}
              </div>
            </>
          ) : (
            <div className="py-8 text-center text-xs text-muted">
              {loading ? "Computing decision…" : "Select a ticker to size an order."}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
