import type { BeginnerAutopilotPlan, ThousandCaseAndTopUpBundle } from "../../types/terminal";
import { formatInt, formatPct, formatVnd } from "../../utils/format";
interface CalibrationAndCampaignDrawersProps {
  topupBundle: ThousandCaseAndTopUpBundle | null;
  plan: BeginnerAutopilotPlan | null;
  onOpenProChart: (symbol: string) => void;
}
export function CalibrationAndCampaignDrawers({
  topupBundle,
  plan,
  onOpenProChart,
}: CalibrationAndCampaignDrawersProps) {
  return (
    <>
        {topupBundle ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Kiểm định lịch sử ({formatInt(topupBundle.calibration_1000.cases_scanned)} mẫu T+2.5)
              </span>
              <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                OOS {topupBundle.calibration_1000.sniper_gate_win_rate_pct.toFixed(1)}% (CI95 {topupBundle.calibration_1000.sniper_ci95_low_pct.toFixed(1)}%–{topupBundle.calibration_1000.sniper_ci95_high_pct.toFixed(1)}%)
              </span>
            </summary>
            <div className="space-y-3 p-4 text-xs">
              <p className="border border-gain/40 bg-canvas p-2.5 text-ink">
                {topupBundle.calibration_1000.summary_vi}
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4 font-mono text-[11px] tabular-nums">
                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-muted">Baseline Ngẫu Nhiên OOS</div>
                  <div className="mt-1 font-bold text-ink">
                    Thắng {topupBundle.calibration_1000.random_baseline_win_rate_pct.toFixed(2)}% ({formatPct(topupBundle.calibration_1000.random_baseline_net_ret_pct, 2, true)})
                  </div>
                  <div className="mt-0.5 text-[10px] text-subtle">
                    {topupBundle.calibration_1000.distinct_symbols} mã · Embargo {topupBundle.calibration_1000.purge_embargo_bars} phiên
                  </div>
                </div>
                <div className="border border-gain/50 bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-gain">Cổng Sniper T+2.5 (Top 8%)</div>
                  <div className="mt-1 font-bold text-gain">
                    Thắng {topupBundle.calibration_1000.sniper_gate_win_rate_pct.toFixed(2)}% · PF {topupBundle.calibration_1000.sniper_profit_factor.toFixed(2)}
                  </div>
                  <div className="mt-0.5 text-[10px] text-ink">
                    Lãi ròng TB: {formatPct(topupBundle.calibration_1000.sniper_avg_net_return_pct, 2, true)}
                  </div>
                </div>
                <div className="border border-gain bg-gain/10 p-2.5">
                  <div className="text-[10px] uppercase text-gain">Cổng Kim Cương S+ (Top 3%)</div>
                  <div className="mt-1 font-bold text-gain">
                    Thắng {topupBundle.calibration_1000.diamond_gate_win_rate_pct.toFixed(2)}% · PF {topupBundle.calibration_1000.diamond_profit_factor.toFixed(2)}
                  </div>
                  <div className="mt-0.5 text-[10px] text-ink">
                    Lãi ròng TB: {formatPct(topupBundle.calibration_1000.diamond_avg_net_return_pct, 2, true)}
                  </div>
                </div>
                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-muted">Ma Trận Nhầm Lẫn &amp; Tự Chỉnh</div>
                  <div className="mt-1 font-bold text-ink">
                    TP {topupBundle.calibration_1000.confusion_tp} · FP {topupBundle.calibration_1000.confusion_fp} · TN {topupBundle.calibration_1000.confusion_tn} · FN {topupBundle.calibration_1000.confusion_fn}
                  </div>
                  <div className="mt-0.5 text-[10px] text-gain">
                    Chặn mua đuổi &gt;+{topupBundle.calibration_1000.learned_anti_chase_3d_max_pct.toFixed(1)}% · TP {topupBundle.calibration_1000.learned_tp_atr_mult.toFixed(1)}x ATR
                  </div>
                </div>
              </div>
              {topupBundle.calibration_1000.slice_metrics.length > 0 ? (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-3 lg:grid-cols-5 font-mono text-[11px] tabular-nums">
                  {topupBundle.calibration_1000.slice_metrics.map((sl) => (
                    <div key={sl.slice_name} className="border border-hairline bg-canvas p-2">
                      <div className="font-bold text-ink">{sl.slice_name} (n={sl.sample_count})</div>
                      <div className="mt-0.5 text-gain">
                        Thắng {sl.sniper_win_rate_pct.toFixed(1)}% · PF {sl.profit_factor.toFixed(2)}
                      </div>
                    </div>
                  ))}
                </div>
              ) : null}
              {topupBundle.calibration_1000.verified_case_samples.length > 0 ? (
                <div
                  tabIndex={0}
                  role="region"
                  aria-labelledby="verified-1000-cases-caption"
                  className="table-wrapper"
                >
                  <table className="w-full border-separate border-spacing-0 text-left font-mono text-[11px] tabular-nums">
                    <caption
                      id="verified-1000-cases-caption"
                      className="border-b border-hairline bg-canvas px-2.5 py-1.5 text-left font-sans text-xs font-bold uppercase tracking-wider text-gain"
                    >
                      Mẫu Case Lịch Sử Độc Lập Điển Hình Đã Kiểm Chứng (Sau Phí &amp; Thuế 0.20% T+2.5)
                    </caption>
                    <thead>
                      <tr className="text-[10px] uppercase text-subtle">
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Mã &amp; Sàn</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Ngày Mua T+0</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Giá Mua</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Xác Suất Dự Báo</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Đỉnh T+2.5..T+7</th>
                        <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Lãi/Lỗ Ròng Thực Tế</th>
                      </tr>
                    </thead>
                    <tbody>
                      {topupBundle.calibration_1000.verified_case_samples.map((cs, idxCs) => (
                        <tr key={`${cs.symbol}-${cs.trade_date}-${idxCs}`} className="odd:bg-panel even:bg-canvas/70">
                          <th scope="row" className="border-b border-hairline px-2.5 py-1.5 font-bold text-ink">
                            {cs.symbol} ({cs.exchange})
                          </th>
                          <td className="border-b border-hairline px-2.5 py-1.5 text-muted">{cs.trade_date}</td>
                          <td className="border-b border-hairline px-2.5 py-1.5 text-ink">{formatVnd(cs.entry_price_vnd)} đ</td>
                          <td className="border-b border-hairline px-2.5 py-1.5 text-gain">{cs.predicted_t25_prob_pct.toFixed(1)}%</td>
                          <td className="border-b border-hairline px-2.5 py-1.5 text-ink">+{cs.peak_t25_pct.toFixed(2)}%</td>
                          <td
                            className={`border-b border-hairline px-2.5 py-1.5 font-bold ${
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
        {plan?.campaign_1m ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Kế hoạch tăng trưởng &amp; Chứng quyền (CW)
              </span>
              <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                Mục tiêu: {formatVnd(plan.campaign_1m.house_shield?.month1_challenge_target_nav_vnd ?? plan.campaign_1m.target_nav_vnd)} đ · {plan.campaign_1m.cw_sniper_report.passed_safety_cws} CW đạt lọc
              </span>
            </summary>
            <div className="space-y-3 p-4 text-xs">
              <div className="border border-hairline bg-canvas p-3">
                <div className="flex flex-wrap items-center justify-between gap-2 font-mono tabular-nums">
                  <span>
                    Vốn gốc: <strong>{formatVnd(plan.campaign_1m.baseline_principal_vnd)} đ</strong> → NAV:{" "}
                    <strong className="text-ink">{formatVnd(plan.campaign_1m.current_nav_vnd)} đ</strong> (
                    <strong className={plan.campaign_1m.cumulative_net_profit_vnd >= 0 ? "text-gain" : "text-loss"}>
                      {plan.campaign_1m.cumulative_net_profit_vnd >= 0 ? "+" : ""}
                      {formatVnd(plan.campaign_1m.cumulative_net_profit_vnd)} đ
                    </strong>
                    )
                  </span>
                  <span className="text-warn">
                    Cầu chì bảo vệ vốn: <strong>{formatVnd(plan.campaign_1m.house_shield?.circuit_breaker_nav_vnd ?? plan.campaign_1m.locked_floor_nav_vnd)} đ</strong>
                  </span>
                </div>
                {plan.campaign_1m.staggered_conveyor_status_vi ? (
                  <div className="mt-2 border border-gain/40 bg-panel p-2 font-mono text-[11px] text-ink tabular-nums">
                    <strong className="text-gain">BĂNG CHUYỀN T+2.5:</strong> {plan.campaign_1m.staggered_conveyor_status_vi}
                  </div>
                ) : null}
                <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  {plan.campaign_1m.milestones.map((ms) => (
                    <div
                      key={ms.step_index}
                      className={`border p-2 font-mono text-[11px] tabular-nums ${
                        ms.achieved ? "border-gain bg-gain/15 text-gain" : "border-hairline bg-panel text-muted"
                      }`}
                    >
                      <div className="font-bold">{ms.milestone_label_vi}</div>
                      <div className="mt-0.5">
                        NAV: {formatVnd(ms.target_nav_vnd)} đ · Sàn {formatVnd(ms.locked_floor_nav_vnd)} đ
                      </div>
                    </div>
                  ))}
                </div>
                {plan.campaign_1m.house_shield ? (
                  <div className="mt-3 space-y-2 border-t border-hairline pt-2.5">
                    <p className="border border-warn/50 bg-warn/10 p-2 text-[11px] text-ink">
                      <strong className="text-warn">HỘP SỐ BẢO VỆ TIỀN MUA NHÀ:</strong>{" "}
                      {plan.campaign_1m.house_shield.reality_warning_vi}
                    </p>
                    <div
                      tabIndex={0}
                      role="region"
                      aria-labelledby="house-roadmap-caption"
                      className="[container-type:inline-size] max-w-full overflow-auto border border-hairline bg-panel"
                    >
                      <table className="w-full border-separate border-spacing-0 text-left font-mono text-[11px] tabular-nums">
                        <caption
                          id="house-roadmap-caption"
                          className="border-b border-hairline bg-canvas px-2.5 py-1.5 text-left font-sans text-xs font-bold uppercase tracking-wider text-gain"
                        >
                          Bản Đồ Thời Gian Mua Nhà (Cọc 30% = 750 Triệu đ · Mua Đứt = 2,5 Tỷ đ)
                        </caption>
                        <thead className="sticky top-0 z-10 bg-canvas text-[10px] uppercase text-subtle">
                          <tr>
                            <th scope="col" className="border-b border-hairline px-2.5 py-1.5">Phương Án Tích Sản &amp; Lãi Kép</th>
                            <th scope="col" className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5">Nạp Đều/Tháng</th>
                            <th scope="col" className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5">Đủ Cọc 750 Triệu</th>
                            <th scope="col" className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5">Mua Đứt 2,5 Tỷ</th>
                          </tr>
                        </thead>
                        <tbody>
                          {plan.campaign_1m.house_shield.house_scenarios.map((sc, idxSc) => (
                            <tr key={idxSc} className="odd:bg-panel even:bg-canvas/70">
                              <th scope="row" className="sticky left-0 border-b border-hairline bg-inherit px-2.5 py-1.5 font-sans font-semibold text-ink">
                                {sc.scenario_name_vi}
                              </th>
                              <td className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5 text-ink">
                                {formatVnd(sc.monthly_topup_vnd)} đ
                              </td>
                              <td className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5 font-bold text-gain">
                                {sc.months_to_downpayment_750m} tháng ({sc.years_to_downpayment_750m.toFixed(1)} năm)
                              </td>
                              <td className="whitespace-nowrap border-b border-hairline px-2.5 py-1.5 text-ink">
                                {sc.months_to_full_house_2500m} tháng ({sc.years_to_full_house_2500m.toFixed(1)} năm)
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                ) : null}
              </div>
              {plan.campaign_1m.cw_sniper_report.watchlist.length > 0 ? (
                <div>
                  <div className="font-bold uppercase tracking-wider text-ink">
                    PHÁO 100 CHỨNG QUYỀN BLACK-SCHOLES + GIẢI NGƯỢC NEWTON-RAPHSON IMPLIED VOLATILITY (IV vs HV):
                  </div>
                  <div className="mt-2 grid grid-cols-1 gap-3 lg:grid-cols-3">
                    {plan.campaign_1m.cw_sniper_report.watchlist.slice(0, 3).map((cw) => (
                      <article
                        key={cw.cw_symbol}
                        className={`[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-2 border p-3 ${
                          cw.snipe_grade === "S_PLUS_SNIPE" ? "border-gain/65 bg-gain/5" : "border-hairline bg-canvas"
                        }`}
                      >
                        <header className="flex items-center justify-between gap-2 border-b border-hairline pb-2">
                          <div>
                            <span className="inline-block border border-gain/50 bg-gain/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-gain">
                              {cw.effective_gearing.toFixed(1)}x · IV {(cw.implied_vol_pct ?? cw.underlying_hv_pct).toFixed(0)}% vs HV {cw.underlying_hv_pct.toFixed(0)}%
                            </span>
                            <h3 className="mt-1 font-mono text-sm font-bold text-ink">
                              {cw.cw_symbol} (Mẹ {cw.underlying_symbol} · {cw.issuer_name})
                            </h3>
                          </div>
                          <div className="text-right font-mono text-xs tabular-nums">
                            <div className="font-bold text-gain">+{cw.expected_cw_gain_pct.toFixed(1)}%</div>
                            <div className="text-[10px] text-muted">100 CW = {formatVnd(cw.cw_price_vnd * 100)} đ</div>
                          </div>
                        </header>
                        <p className="text-[11px] text-muted">{cw.rationale_vi}</p>
                        <footer className="flex items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px]">
                          <span className="text-loss tabular-nums">SL: {formatVnd(cw.stop_loss_vnd)} đ · Còn {cw.days_to_last_trading}ng</span>
                          <button
                            type="button"
                            onClick={() => onOpenProChart(cw.underlying_symbol)}
                            className="border border-hairline bg-panel px-2 py-0.5 font-semibold text-ink hover:border-gain hover:text-gain"
                          >
                            Soi Mẹ {cw.underlying_symbol}
                          </button>
                        </footer>
                      </article>
                    ))}
                  </div>
                </div>
              ) : null}
              {plan.campaign_1m.all_weather_report && plan.campaign_1m.all_weather_report.top_picks.length > 0 ? (
                <div>
                  <div className="font-bold uppercase tracking-wider text-ink">
                    MŨI NHỌN ĐA THỜI TIẾT 4 MÙA ({plan.campaign_1m.all_weather_report.active_weapon_vi}):
                  </div>
                  <div className="mt-2 grid grid-cols-1 gap-3 lg:grid-cols-3">
                    {plan.campaign_1m.all_weather_report.top_picks.slice(0, 3).map((aw) => (
                      <article
                        key={aw.symbol}
                        className="[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-2 border border-gain/45 bg-canvas p-3"
                      >
                        <header className="flex items-center justify-between gap-2 border-b border-hairline pb-2">
                          <div>
                            <span className="inline-block border border-gain/50 bg-gain/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-gain">
                              {aw.strategy_engine} · {aw.all_weather_score.toFixed(1)}đ
                            </span>
                            <h3 className="mt-1 font-mono text-sm font-bold text-ink">
                              {aw.symbol} ({aw.exchange}) — {aw.company_name}
                            </h3>
                          </div>
                          <div className="text-right font-mono text-xs tabular-nums">
                            <div className="font-bold text-gain">+{aw.expected_quick_gain_pct.toFixed(1)}%</div>
                            <div className="text-[10px] text-muted">RSI(2) {aw.rsi_2.toFixed(1)}</div>
                          </div>
                        </header>
                        <p className="text-[11px] text-muted">{aw.rationale_vi}</p>
                        <footer className="flex items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px]">
                          <span className="text-ink tabular-nums">
                            Vào {formatVnd(aw.entry_price_vnd)}đ · TP {formatVnd(aw.quick_harvest_tp_vnd)}đ
                          </span>
                          <button
                            type="button"
                            onClick={() => onOpenProChart(aw.symbol)}
                            className="border border-hairline bg-panel px-2 py-0.5 font-semibold text-ink hover:border-gain hover:text-gain"
                          >
                            Soi Nến
                          </button>
                        </footer>
                      </article>
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          </details>
        ) : null}
        {plan?.barbell_plan ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Phân bổ danh mục 3 tầng &amp; Tối ưu tiền lẻ
              </span>
              <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
                Ưu tiên: {plan.barbell_plan.next_priority_sleeve}
              </span>
            </summary>
            <div className="space-y-3 p-4 text-xs">
              {plan.barbell_plan.ai_residual_cash_plan ? (
                <div className="border border-gain/40 bg-canvas p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-ink">
                      AI Tối Ưu Hạn Mức Tiền Lẻ ({formatVnd(plan.barbell_plan.ai_residual_cash_plan.available_cash_vnd)} đ):
                    </strong>
                    <span className="font-mono text-[11px] text-gain tabular-nums">
                      {plan.barbell_plan.ai_residual_cash_plan.market_regime_mode_vi}
                    </span>
                  </div>
                  <p className="mt-1 text-muted">{plan.barbell_plan.ai_residual_cash_plan.ai_explanation_vi}</p>
                </div>
              ) : null}
              <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
                {[
                  ...(plan.barbell_plan.moonshot_sleeve ? [plan.barbell_plan.moonshot_sleeve] : []),
                  plan.barbell_plan.rocket_sleeve,
                  plan.barbell_plan.reserve_sleeve,
                ].map((slv) => (
                  <article
                    key={slv.sleeve_code}
                    className="[container-type:inline-size] grid grid-rows-[auto_1fr_auto] gap-2.5 border border-hairline bg-canvas p-3"
                  >
                    <header className="flex items-center justify-between gap-2 border-b border-hairline pb-2">
                      <div>
                        <span className="inline-block border border-gain/50 bg-gain/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-gain">
                          {slv.sleeve_code} ({slv.allocation_pct.toFixed(0)}%)
                        </span>
                        <h3 className="mt-1 font-mono text-sm font-bold text-ink">
                          {slv.symbol} ({slv.exchange}) — {slv.company_name}
                        </h3>
                      </div>
                      <span className="font-mono text-xs font-bold text-gain tabular-nums">
                        +{slv.expected_gain_pct.toFixed(1)}%
                      </span>
                    </header>
                    <p className="text-[11px] text-ink">{slv.rationale_vi}</p>
                    <footer className="flex items-center justify-between gap-2 border-t border-hairline pt-2 font-mono text-[11px] tabular-nums">
                      <span>
                        {slv.recommended_shares} cp @ {formatVnd(slv.entry_price_vnd)}đ → {formatVnd(slv.take_profit_target_vnd)}đ
                      </span>
                      <button
                        type="button"
                        onClick={() => onOpenProChart(slv.symbol)}
                        className="border border-hairline bg-panel px-2 py-0.5 font-semibold text-ink hover:border-gain hover:text-gain"
                      >
                        Soi Nến
                      </button>
                    </footer>
                  </article>
                ))}
              </div>
            </div>
          </details>
        ) : null}
    </>
  );
}
