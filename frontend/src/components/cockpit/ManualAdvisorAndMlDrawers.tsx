import { CheckCircle2, Clock, Cpu, RefreshCw, XCircle } from "lucide-react";
import type {
  BeginnerAutopilotPlan,
  DerivativeTournamentSignal,
  FinalOrderDecision,
  InterMarketMacroCompass,
  PanelMLTrainingSummary,
  PositionExitAdvice,
  RiskProfileCode,
  SymbolMeta,
  ThompsonBanditSnapshot,
} from "../../types/terminal";
import { formatCompactVnd, formatInt, formatPct, formatVnd } from "../../utils/format";

const QUICK_BUDGETS: Array<{ label: string; value: number }> = [
  { label: "200K", value: 200_000 },
  { label: "500K", value: 500_000 },
  { label: "1 Triệu", value: 1_000_000 },
  { label: "2 Triệu", value: 2_000_000 },
  { label: "5 Triệu", value: 5_000_000 },
  { label: "10 Triệu", value: 10_000_000 },
  { label: "50 Triệu", value: 50_000_000 },
];

interface ManualAdvisorAndMlDrawersProps {
  plan: BeginnerAutopilotPlan | null;
  best: FinalOrderDecision | null;
  isGreenLight: boolean;
  isYellowLight: boolean;
  isLiveMode: boolean;
  liveCashVnd: number;
  budgetVnd: number;
  riskProfile: RiskProfileCode;
  symbols: SymbolMeta[];
  checkSym: string;
  checkBuyPx: number;
  checkQty: number;
  checkDays: number;
  exitLoading: boolean;
  manualExitAdvice: PositionExitAdvice | null;
  macroCompass: InterMarketMacroCompass | null;
  banditSnap: ThompsonBanditSnapshot | null;
  futuresSignal: DerivativeTournamentSignal | null;
  futuresLoading: boolean;
  panelMlSummary: PanelMLTrainingSummary | null;
  setCheckSym: (val: string) => void;
  setCheckBuyPx: (val: number) => void;
  setCheckQty: (val: number) => void;
  setCheckDays: (val: number) => void;
  onChangeBudget: (val: number) => void;
  onChangeRiskProfile: (profile: RiskProfileCode) => void;
  onSyncPaperWallet: () => void;
  onBuyRecommended: (symbol: string, qty: number, priceVnd: number, sl: number, tp: number) => void;
  onCheckManualSell: (symbol: string, buyPrice: number, qty: number, daysHeld: number) => void;
  loadFuturesSignal: (forceRefresh?: boolean) => Promise<void>;
}

export function ManualAdvisorAndMlDrawers({
  plan,
  best,
  isGreenLight,
  isYellowLight,
  isLiveMode,
  liveCashVnd,
  budgetVnd,
  riskProfile,
  symbols,
  checkSym,
  checkBuyPx,
  checkQty,
  checkDays,
  exitLoading,
  manualExitAdvice,
  macroCompass,
  banditSnap,
  futuresSignal,
  futuresLoading,
  panelMlSummary,
  setCheckSym,
  setCheckBuyPx,
  setCheckQty,
  setCheckDays,
  onChangeBudget,
  onChangeRiskProfile,
  onSyncPaperWallet,
  onBuyRecommended,
  onCheckManualSell,
  loadFuturesSignal,
}: ManualAdvisorAndMlDrawersProps) {
  return (
    <>
        <details>
          <summary className="text-xs font-semibold text-ink">
            <span className="font-bold text-ink">
              Tính ngân sách &amp; Kiểm tra điểm bán ({best?.symbol ?? "—"})
            </span>
            <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
              {plan ? `${plan.market_status_badge_vi} · ${plan.compute_latency_ms.toFixed(0)} ms` : `Ngân sách ${formatCompactVnd(budgetVnd)}`}
            </span>
          </summary>

          <div className="space-y-4 p-4 text-xs">
            <div className="grid grid-cols-1 gap-3 border border-hairline bg-canvas p-3 md:grid-cols-12">
              <div className="md:col-span-7">
                <div className="flex flex-wrap gap-1.5">
                  {QUICK_BUDGETS.map((item) => {
                    const selected = Math.abs(budgetVnd - item.value) < 1_000;
                    return (
                      <button
                        key={item.value}
                        type="button"
                        onClick={() => onChangeBudget(item.value)}
                        className={`border px-3 py-1.5 font-mono text-xs font-semibold tabular-nums ${
                          selected
                            ? "border-gain bg-gain/20 text-gain"
                            : "border-hairline bg-panel text-muted hover:text-ink"
                        }`}
                      >
                        {item.label}
                      </button>
                    );
                  })}
                </div>
                <div className="mt-2.5 flex flex-wrap gap-2">
                  <label htmlFor="beginner-budget-input" className="sr-only">
                    Nhập số tiền vốn VND
                  </label>
                  <input
                    id="beginner-budget-input"
                    type="number"
                    min={10_000}
                    step={50_000}
                    value={budgetVnd}
                    onChange={(e) => onChangeBudget(Math.max(10_000, Number(e.target.value) || 200_000))}
                    className="w-48 border border-hairline bg-panel px-3 py-1.5 font-mono text-sm font-bold text-ink tabular-nums"
                  />
                  {isLiveMode ? (
                    liveCashVnd >= 10_000 ? (
                      <button
                        type="button"
                        onClick={() => onChangeBudget(Math.floor(liveCashVnd))}
                        className="border border-gain/50 bg-gain/15 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/25"
                      >
                        Dùng Tiền Thật ({formatVnd(liveCashVnd)} đ)
                      </button>
                    ) : null
                  ) : (
                    <button
                      type="button"
                      onClick={onSyncPaperWallet}
                      className="border border-gain/50 bg-gain/15 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/25"
                    >
                      Nạp {formatCompactVnd(budgetVnd)} Vào Ví Tập
                    </button>
                  )}
                </div>
              </div>

              <div className="flex flex-col justify-between border border-hairline bg-panel p-3 md:col-span-5">
                <div className="flex items-center justify-between">
                  <span className="text-muted">Khẩu vị định lượng:</span>
                  <select
                    id="beginner-profile"
                    aria-label="Mức phân bổ vốn"
                    value={riskProfile}
                    onChange={(e) => onChangeRiskProfile(e.target.value as RiskProfileCode)}
                    className="border border-hairline bg-canvas px-2 py-1 text-xs text-ink"
                  >
                    <option value="SAN_SONG_MANH_BAO">Săn sóng xung kích 500 Alpha</option>
                    <option value="BAN_TIA_XAC_SUAT_CAO">Bắn tỉa xác suất cao</option>
                    <option value="TAP_TRUNG_VON_NHO">Tối ưu vốn nhỏ</option>
                    <option value="CAN_BANG">Cân bằng</option>
                    <option value="AN_TOAN">An toàn cao</option>
                  </select>
                </div>
                {(macroCompass || banditSnap) ? (
                  <p className="mt-2 text-[11px] text-muted">
                    {banditSnap?.summary_vi ?? macroCompass?.summary_vi ?? ""}
                  </p>
                ) : null}
              </div>
            </div>

            {plan && best ? (
              <div className="border border-hairline bg-canvas p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {isGreenLight ? (
                      <CheckCircle2 className="h-4 w-4 text-gain" aria-hidden="true" />
                    ) : isYellowLight ? (
                      <Clock className="h-4 w-4 text-warn" aria-hidden="true" />
                    ) : (
                      <XCircle className="h-4 w-4 text-loss" aria-hidden="true" />
                    )}
                    <strong className="text-ink">
                      {best.verdict_title_vi} ({best.symbol} · {best.master_score.toFixed(1)}/100đ)
                    </strong>
                  </div>
                  {best.should_place_order && best.recommended_shares > 0 ? (
                    <button
                      type="button"
                      onClick={() =>
                        onBuyRecommended(
                          best.symbol,
                          best.recommended_shares,
                          best.recommended_entry_vnd,
                          best.stop_loss_vnd,
                          best.big_wave_target_vnd ?? best.take_profit_vnd,
                        )
                      }
                      className="border border-gain bg-gain/25 px-3 py-1.5 font-mono text-xs font-bold text-gain hover:bg-gain/35"
                    >
                      Đặt Mua Tay {best.recommended_shares} cp {best.symbol} @ {formatVnd(best.recommended_entry_vnd)}đ
                    </button>
                  ) : null}
                </div>
                <p className="mt-1.5 text-muted">{plan.market_advice_plain_vi}</p>
              </div>
            ) : null}

            <div className="border border-hairline bg-canvas p-3">
              <div className="font-semibold text-ink">Kiểm Tra Điểm Bán Cho Bất Kỳ Mã Cổ Phiếu Nào:</div>
              <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-5">
                <div>
                  <label htmlFor="sell-check-sym" className="block text-[10px] text-subtle">
                    Mã Cổ Phiếu
                  </label>
                  <select
                    id="sell-check-sym"
                    value={checkSym}
                    onChange={(e) => setCheckSym(e.target.value)}
                    className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 font-mono text-xs text-ink"
                  >
                    {symbols.map((s) => (
                      <option key={s.symbol} value={s.symbol}>
                        {s.symbol}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label htmlFor="sell-check-px" className="block text-[10px] text-subtle">
                    Giá Mua (VND)
                  </label>
                  <input
                    id="sell-check-px"
                    type="number"
                    step={100}
                    value={checkBuyPx}
                    onChange={(e) => setCheckBuyPx(Number(e.target.value))}
                    className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
                  />
                </div>
                <div>
                  <label htmlFor="sell-check-qty" className="block text-[10px] text-subtle">
                    Số Lượng
                  </label>
                  <input
                    id="sell-check-qty"
                    type="number"
                    min={1}
                    value={checkQty}
                    onChange={(e) => setCheckQty(Number(e.target.value))}
                    className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
                  />
                </div>
                <div>
                  <label htmlFor="sell-check-days" className="block text-[10px] text-subtle">
                    Số Ngày Giữ
                  </label>
                  <input
                    id="sell-check-days"
                    type="number"
                    min={0}
                    value={checkDays}
                    onChange={(e) => setCheckDays(Number(e.target.value))}
                    className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 font-mono text-xs text-ink tabular-nums"
                  />
                </div>
                <div className="col-span-2 flex items-end sm:col-span-1">
                  <button
                    type="button"
                    disabled={exitLoading}
                    onClick={() => onCheckManualSell(checkSym, checkBuyPx, checkQty, checkDays)}
                    className="w-full border border-gain/50 bg-gain/15 px-3 py-1.5 text-xs font-semibold text-gain hover:bg-gain/25"
                  >
                    {exitLoading ? "Đang tính..." : "Hỏi: Giữ Hay Bán?"}
                  </button>
                </div>
              </div>
              {manualExitAdvice ? (
                <div className="mt-2.5 border border-hairline bg-panel p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-ink">{manualExitAdvice.headline_vi}</strong>
                    <span className="font-mono text-muted tabular-nums">
                      Thị giá: {formatVnd(manualExitAdvice.current_price_vnd)} đ ({formatPct(manualExitAdvice.gross_pnl_pct, 2, true)})
                    </span>
                  </div>
                  <p className="mt-1 text-gain">{manualExitAdvice.instruction_vi}</p>
                </div>
              ) : null}
            </div>
          </div>
        </details>

        {(futuresSignal || (panelMlSummary && panelMlSummary.total_panel_rows > 0)) ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Phái sinh VN30F1M &amp; Hiệu năng mô hình AI ({panelMlSummary ? `${formatInt(panelMlSummary.total_panel_rows)} mẫu` : "OOS"})
              </span>
              <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                {futuresSignal ? `${futuresSignal.action_title_vi} (${futuresSignal.futures_price.toFixed(1)})` : ""}
              </span>
            </summary>

            <div className="space-y-4 p-4 text-xs">
              {futuresSignal ? (
                <div className="border border-hairline bg-canvas p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong className="text-ink">
                      Phái Sinh {futuresSignal.continuous_symbol} ({futuresSignal.krx_order_symbol}) — {futuresSignal.action_title_vi}
                    </strong>
                    <button
                      type="button"
                      disabled={futuresLoading}
                      onClick={() => void loadFuturesSignal(true)}
                      className="flex items-center gap-1 border border-gain/50 bg-gain/15 px-2.5 py-1 font-mono text-[11px] text-gain"
                    >
                      <RefreshCw className="h-3 w-3" aria-hidden="true" />
                      <span>{futuresLoading ? "Đang quét..." : "Làm Mới VN30F1M"}</span>
                    </button>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-muted tabular-nums">
                    Vào {futuresSignal.entry_price.toFixed(1)} · TP1 {futuresSignal.tp1_lock_win_price.toFixed(1)} · TP2 {futuresSignal.tp2_runner_price.toFixed(1)} · SL {futuresSignal.stop_loss_price.toFixed(1)} · Backtest thắng {futuresSignal.backtest_5d.win_rate_pct.toFixed(1)}%
                  </p>
                </div>
              ) : null}

              {panelMlSummary && panelMlSummary.total_panel_rows > 0 ? (
                <div>
                  <div className="mb-2 flex items-center gap-2 font-bold text-ink">
                    <Cpu className="h-4 w-4 text-gain" aria-hidden="true" />
                    <span>
                      Kiểm Thử Độc Lập Out-of-Sample ({formatInt(panelMlSummary.test_rows)} mẫu · Thắng T+2.5: {panelMlSummary.oos_top_decile_t25_win_rate_pct.toFixed(2)}%)
                    </span>
                  </div>
                  <div
                    tabIndex={0}
                    role="region"
                    aria-labelledby="ml-compare-caption"
                    className="table-wrapper"
                  >
                    <table className="ml-compare-table text-left text-xs tabular-nums">
                      <caption id="ml-compare-caption" className="sr-only">
                        Bảng đối chiếu kết quả kiểm thử độc lập giữa 6 mô hình Học máy định lượng
                      </caption>
                      <thead>
                        <tr className="border-b border-hairline text-[11px] uppercase text-subtle">
                          <th scope="col" className="px-3 py-2">Mô Hình Định Lượng</th>
                          <th scope="col" className="px-3 py-2">ROC-AUC</th>
                          <th scope="col" className="px-3 py-2">PR-AUC</th>
                          <th scope="col" className="px-3 py-2">Sai Số Brier</th>
                          <th scope="col" className="px-3 py-2">Tỷ Lệ Thắng T+2.5</th>
                          <th scope="col" className="px-3 py-2">Nổ Sóng Lớn (&ge;+6%..+15%)</th>
                        </tr>
                      </thead>
                      <tbody>
                        {panelMlSummary.model_comparisons.map((mc) => (
                          <tr key={mc.model_name} className="border-b border-hairline/60">
                            <th scope="row" className="px-3 py-2 font-mono font-bold text-ink">
                              {mc.model_name}
                            </th>
                            <td className="px-3 py-2 font-mono text-ink">{mc.roc_auc.toFixed(4)}</td>
                            <td className="px-3 py-2 font-mono text-ink">{mc.pr_auc.toFixed(4)}</td>
                            <td className="px-3 py-2 font-mono text-muted">{mc.brier_score.toFixed(4)}</td>
                            <td className="px-3 py-2 font-mono font-bold text-gain">
                              {mc.top_decile_win_rate_pct.toFixed(2)}%
                            </td>
                            <td className="px-3 py-2 font-mono text-ink">
                              {mc.top_decile_explosive_rate_pct.toFixed(2)}%
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </div>
          </details>
        ) : null}
    </>
  );
}
