import type {
  BeginnerAutopilotPlan,
  ThousandCaseAndTopUpBundle,
  UniversalGoalPlan,
} from "../../types/terminal";
import { formatInt, formatPct, formatVnd } from "../../utils/format";

interface CalibrationAndCampaignDrawersProps {
  topupBundle: ThousandCaseAndTopUpBundle | null;
  plan: BeginnerAutopilotPlan | null;
  goalPlan?: UniversalGoalPlan | null;
  onOpenProChart: (symbol: string) => void;
}

export function CalibrationAndCampaignDrawers({
  topupBundle,
  plan,
  goalPlan,
  onOpenProChart,
}: CalibrationAndCampaignDrawersProps) {
  return (
    <>
      {topupBundle ? (
        <details>
          <summary className="text-xs font-semibold text-ink">
            <span>
              Historical Calibration ({formatInt(topupBundle.calibration_1000.cases_scanned)} OOS samples)
            </span>
            <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
              Win {topupBundle.calibration_1000.sniper_gate_win_rate_pct.toFixed(1)}% · PF{" "}
              {topupBundle.calibration_1000.sniper_profit_factor.toFixed(2)}
            </span>
          </summary>

          <div className="space-y-4 p-4 text-xs">
            <div className="grid grid-cols-2 gap-3 font-mono text-[11px] tabular-nums lg:grid-cols-4">
              <div className="rounded-2xl bg-elevated p-3">
                <div className="font-sans text-[11px] text-muted">Random Baseline</div>
                <div className="mt-1 font-bold text-ink">
                  {topupBundle.calibration_1000.random_baseline_win_rate_pct.toFixed(1)}% (
                  {formatPct(topupBundle.calibration_1000.random_baseline_net_ret_pct, 2, true)})
                </div>
              </div>
              <div className="rounded-2xl bg-elevated p-3">
                <div className="font-sans text-[11px] text-muted">Top 8% Gate</div>
                <div className="mt-1 font-bold text-gain">
                  {topupBundle.calibration_1000.sniper_gate_win_rate_pct.toFixed(1)}% · PF{" "}
                  {topupBundle.calibration_1000.sniper_profit_factor.toFixed(2)}
                </div>
              </div>
              <div className="rounded-2xl border border-white/10 bg-[#141917] p-3 text-[#f2f5f3]">
                <div className="font-sans text-[11px] text-[#9aa59f]">Top 3% Gate</div>
                <div className="mt-1 font-bold text-[var(--lumin-lime)]">
                  {topupBundle.calibration_1000.diamond_gate_win_rate_pct.toFixed(1)}% · PF{" "}
                  {topupBundle.calibration_1000.diamond_profit_factor.toFixed(2)}
                </div>
              </div>
              <div className="rounded-2xl bg-elevated p-3">
                <div className="font-sans text-[11px] text-muted">Confusion Matrix</div>
                <div className="mt-1 font-bold text-ink">
                  TP {topupBundle.calibration_1000.confusion_tp} · FP{" "}
                  {topupBundle.calibration_1000.confusion_fp}
                </div>
              </div>
            </div>

            {topupBundle.calibration_1000.verified_case_samples.length > 0 ? (
              <div
                tabIndex={0}
                role="region"
                aria-label="Verified historical cases"
                className="table-wrapper rounded-2xl border border-hairline"
              >
                <table className="w-full text-left font-mono text-[11px] tabular-nums">
                  <thead>
                    <tr className="border-b border-hairline text-[10px] font-sans text-muted">
                      <th scope="col" className="px-3 py-2.5">Ticker</th>
                      <th scope="col" className="px-3 py-2.5">Entry Date</th>
                      <th scope="col" className="px-3 py-2.5 text-right">Entry</th>
                      <th scope="col" className="px-3 py-2.5 text-right">Pred Prob</th>
                      <th scope="col" className="px-3 py-2.5 text-right">Peak T+7</th>
                      <th scope="col" className="px-3 py-2.5 text-right">Net T+2.5</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-hairline">
                    {topupBundle.calibration_1000.verified_case_samples.map((cs, idxCs) => (
                      <tr key={`${cs.symbol}-${cs.trade_date}-${idxCs}`}>
                        <th scope="row" className="px-3 py-2 font-bold text-ink">
                          {cs.symbol} <span className="font-normal text-muted">{cs.exchange}</span>
                        </th>
                        <td className="px-3 py-2 text-muted">{cs.trade_date}</td>
                        <td className="px-3 py-2 text-right text-ink">{formatVnd(cs.entry_price_vnd)}</td>
                        <td className="px-3 py-2 text-right text-gain">
                          {cs.predicted_t25_prob_pct.toFixed(1)}%
                        </td>
                        <td className="px-3 py-2 text-right text-ink">+{cs.peak_t25_pct.toFixed(2)}%</td>
                        <td
                          className={`px-3 py-2 text-right font-bold ${
                            cs.won_t25 ? "text-gain" : "text-loss"
                          }`}
                        >
                          {formatPct(cs.realized_t25_net_pct, 2, true)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        </details>
      ) : null}

      {goalPlan || plan?.campaign_1m ? (
        <details>
          <summary className="text-xs font-semibold text-ink">
            <span>
              {goalPlan
                ? `Compounding Goal · ${goalPlan.goal_label} (${goalPlan.tier.tier_label})`
                : "Growth Plan & Covered Warrants"}
            </span>
            <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
              {goalPlan
                ? `${goalPlan.progress_pct.toFixed(0)}% · Floor ${formatVnd(goalPlan.locked_floor_nav_vnd)} ₫`
                : `${plan?.campaign_1m?.cw_sniper_report.passed_safety_cws ?? 0} CW passed`}
            </span>
          </summary>

          <div className="space-y-4 p-4 text-xs">
            {goalPlan ? (
              <>
                <div className="rounded-2xl bg-elevated p-3 text-[11px] text-muted">
                  <strong className="text-ink">{goalPlan.tier.tier_label}</strong> · Max{" "}
                  <strong className="font-mono text-ink">{goalPlan.tier.max_concurrent_positions}</strong>{" "}
                  G1 positions · Min net edge{" "}
                  <strong className="font-mono text-gain">+{goalPlan.tier.min_net_expected_upside_pct}%</strong>{" "}
                  · Est.{" "}
                  <strong className="font-mono text-ink">{goalPlan.estimated_t25_cycles_remaining}</strong>{" "}
                  T+2.5 waves remaining. {goalPlan.tier.sizing_guidance}
                </div>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {goalPlan.milestones.map((ms) => (
                    <div
                      key={ms.step_index}
                      className={`rounded-2xl p-3 font-mono text-[11px] tabular-nums ${
                        ms.achieved
                          ? "bg-[var(--lumin-lime)] text-[var(--lumin-lime-fg)]"
                          : "bg-elevated text-muted"
                      }`}
                    >
                      <div
                        className={`font-sans font-semibold ${
                          ms.achieved ? "text-[var(--lumin-lime-fg)]" : "text-ink"
                        }`}
                      >
                        {ms.label}
                      </div>
                      <div
                        className={`mt-1 font-bold ${
                          ms.achieved ? "text-[var(--lumin-lime-fg)]" : "text-ink"
                        }`}
                      >
                        {formatVnd(ms.target_nav_vnd)} ₫
                      </div>
                      <div className="mt-0.5 text-[10px] opacity-80">
                        Floor {formatVnd(ms.locked_floor_nav_vnd)} ₫
                      </div>
                    </div>
                  ))}
                </div>
              </>
            ) : plan?.campaign_1m ? (
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {plan.campaign_1m.milestones.map((ms) => (
                  <div
                    key={ms.step_index}
                    className={`rounded-2xl p-3 font-mono text-[11px] tabular-nums ${
                      ms.achieved
                        ? "bg-[var(--lumin-lime)] text-[var(--lumin-lime-fg)]"
                        : "bg-elevated text-muted"
                    }`}
                  >
                    <div
                      className={`font-sans font-semibold ${
                        ms.achieved ? "text-[var(--lumin-lime-fg)]" : "text-ink"
                      }`}
                    >
                      Step {ms.step_index}
                    </div>
                    <div
                      className={`mt-1 font-bold ${
                        ms.achieved ? "text-[var(--lumin-lime-fg)]" : "text-ink"
                      }`}
                    >
                      {formatVnd(ms.target_nav_vnd)} ₫
                    </div>
                  </div>
                ))}
              </div>
            ) : null}

            {plan?.campaign_1m && plan.campaign_1m.cw_sniper_report.watchlist.length > 0 ? (
              <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
                {plan.campaign_1m.cw_sniper_report.watchlist.slice(0, 3).map((cw) => (
                  <article
                    key={cw.cw_symbol}
                    className="flex flex-col justify-between gap-2 rounded-2xl border border-hairline bg-elevated p-3.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="font-mono text-sm font-bold text-ink">{cw.cw_symbol}</div>
                        <div className="text-[11px] text-muted">
                          {cw.underlying_symbol} · {cw.effective_gearing.toFixed(1)}x
                        </div>
                      </div>
                      <span className="font-mono text-xs font-bold text-gain tabular-nums">
                        +{cw.expected_cw_gain_pct.toFixed(1)}%
                      </span>
                    </div>
                    <div className="flex items-center justify-between border-t border-hairline pt-2 font-mono text-[11px] text-muted tabular-nums">
                      <span>100 CW: {formatVnd(cw.cw_price_vnd * 100)} ₫</span>
                      <button
                        type="button"
                        onClick={() => onOpenProChart(cw.underlying_symbol)}
                        className="lumin-pill-ghost py-0.5 text-[10px]"
                      >
                        Chart
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            ) : null}
          </div>
        </details>
      ) : null}
    </>
  );
}
