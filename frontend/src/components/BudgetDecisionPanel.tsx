import {
  AlertTriangle,
  BarChart3,
  Brain,
  CandlestickChart as CandleIcon,
  CheckCircle2,
  Clock,
  Compass,
  ShieldAlert,
  Sparkles,
  Wallet,
  XCircle,
} from "lucide-react";
import type { FinalOrderDecision, RiskProfileCode } from "../types/terminal";
import { formatCompactVnd, formatInt, formatPct, formatVnd } from "../utils/format";
import { CapsuleProgressRow, CornerArrowBadge, DonutRingGauge } from "./ui/BotanicalViz";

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
  { label: "200K", value: 200_000 },
  { label: "500K", value: 500_000 },
  { label: "1 Triệu", value: 1_000_000 },
  { label: "2 Triệu", value: 2_000_000 },
  { label: "5 Triệu", value: 5_000_000 },
  { label: "10 Triệu", value: 10_000_000 },
  { label: "50 Triệu", value: 50_000_000 },
];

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
  onSelectSymbol,
  onExecuteRecommendedOrder,
}: BudgetDecisionPanelProps) {
  const verdictCode = decision?.verdict_code ?? "CHO_THEM";
  const isBuyNow = verdictCode === "MUA_NGAY";
  const isProbeBuy = verdictCode === "MUA_THAM_DO";
  const isWait = verdictCode === "CHO_THEM";
  const toneText = isBuyNow || isProbeBuy ? "text-gain" : isWait ? "text-warn" : "text-loss";

  return (
    <section className="bento-card p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline pb-4">
        <div className="flex items-center gap-3">
          <span className="kpi-divider-icon">
            <Wallet className="h-4 w-4" aria-hidden="true" />
          </span>
          <h2 className="text-base font-bold text-ink">Ngân sách &amp; đề xuất lệnh</h2>
        </div>

        {decision ? (
          <div className="flex items-center gap-1.5 rounded-full border border-[#b7d69e] bg-[#eef5e6] px-3 py-1 font-mono text-[11px] font-semibold text-gain tabular-nums">
            <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
            <span>
              Đa luồng {decision.parallel_workers_used ?? 4} CPU · {decision.universe_size} mã ({decision.compute_latency_ms.toFixed(0)}ms)
            </span>
          </div>
        ) : null}
      </div>

      <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="bento-inner space-y-3.5 p-4 lg:col-span-5">
          <div>
            <label
              htmlFor="user-budget-vnd"
              className="block text-xs font-semibold text-ink"
            >
              Số tiền vốn bạn muốn phân bổ (VND)
            </label>
            <div className="mt-1.5 flex flex-wrap gap-2">
              <input
                id="user-budget-vnd"
                type="number"
                min={10_000}
                step={50_000}
                value={budgetVnd}
                onChange={(e) => onChangeBudget(Math.max(10_000, Number(e.target.value) || 200_000))}
                className="min-w-0 flex-1 border border-hairline bg-panel px-3.5 py-2 font-mono text-sm font-bold text-ink tabular-nums"
              />
              {isLiveMode ? (
                paperCashVnd !== null && paperCashVnd >= 10_000 ? (
                  <button
                    type="button"
                    onClick={() => onChangeBudget(Math.floor(paperCashVnd))}
                    className="botanical-pill-lime action-button text-[11px]"
                  >
                    Dùng số dư thật ({formatCompactVnd(paperCashVnd)})
                  </button>
                ) : null
              ) : (
                <button
                  type="button"
                  onClick={onSyncPaperWallet}
                  title="Đặt số dư Ví Giả Lập về đúng mức ngân sách này"
                  className="botanical-pill-lime action-button text-[11px]"
                >
                  Đặt ví tập = {formatCompactVnd(budgetVnd)}
                </button>
              )}
            </div>
            {paperCashVnd !== null ? (
              <div className="mt-1.5 font-mono text-[11px] text-muted tabular-nums">
                {isLiveMode
                  ? `Tiền mặt khả dụng trên Entrade X: ${formatVnd(paperCashVnd)} đ`
                  : `Tiền mặt Ví Tập hiện tại: ${formatVnd(paperCashVnd)} đ`}
              </div>
            ) : null}
          </div>

          <div className="flex flex-wrap gap-1.5">
            {BUDGET_PRESETS.map((preset) => {
              const active = Math.abs(budgetVnd - preset.value) < 1_000;
              return (
                <button
                  key={preset.value}
                  type="button"
                  onClick={() => onChangeBudget(preset.value)}
                  className={`rounded-full px-3 py-1 font-mono text-[11px] font-semibold tabular-nums transition-colors ${
                    active
                      ? "bg-[#2f4f35] text-[#c5ed82]"
                      : "border border-hairline bg-panel text-muted hover:border-[#9dc27e] hover:text-ink"
                  }`}
                >
                  {preset.label}
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 gap-2.5 pt-1 sm:grid-cols-2">
            <div>
              <label
                htmlFor="risk-profile-select"
                className="block text-[11px] font-semibold text-muted"
              >
                Phong cách quản trị vốn
              </label>
              <select
                id="risk-profile-select"
                value={riskProfile}
                onChange={(e) => onChangeRiskProfile(e.target.value as RiskProfileCode)}
                className="mt-1 w-full border border-hairline bg-panel px-2.5 py-2 text-xs text-ink"
              >
                <option value="SAN_SONG_MANH_BAO">Săn sóng xung kích — Toàn sàn</option>
                <option value="BAN_TIA_XAC_SUAT_CAO">Bắn tỉa xác suất cao</option>
                <option value="TAP_TRUNG_VON_NHO">Tập trung vốn nhỏ (200K–5Tr)</option>
                <option value="CAN_BANG">Cân bằng tiêu chuẩn</option>
                <option value="AN_TOAN">An toàn (Ưu tiên giữ vốn)</option>
              </select>
            </div>

            <div className="flex items-end">
              <label className="flex w-full cursor-pointer items-center justify-between rounded-xl border border-hairline bg-panel px-3 py-2 text-xs">
                <span className="font-medium text-ink">Cho phép lô lẻ (1–99)</span>
                <input
                  type="checkbox"
                  checked={allowOddLot}
                  onChange={(e) => onToggleOddLot(e.target.checked)}
                />
              </label>
            </div>
          </div>
        </div>

        <div className="flex flex-col justify-between rounded-2xl border border-hairline bg-panel p-4 lg:col-span-7">
          {decision ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-start gap-2.5">
                  {isBuyNow || isProbeBuy ? (
                    <CheckCircle2 className="mt-0.5 h-5 w-5 flex-none text-gain" aria-hidden="true" />
                  ) : isWait ? (
                    <Clock className="mt-0.5 h-5 w-5 flex-none text-warn" aria-hidden="true" />
                  ) : (
                    <XCircle className="mt-0.5 h-5 w-5 flex-none text-loss" aria-hidden="true" />
                  )}
                  <div>
                    <div className="font-mono text-[11px] font-semibold text-muted">
                      {decision.symbol} ({decision.exchange}) · Hạng #{decision.symbol_rank}/{decision.universe_size}
                    </div>
                    <h3 className={`text-base font-bold sm:text-lg ${toneText}`}>
                      {decision.verdict_title_vi}
                    </h3>
                  </div>
                </div>

                <DonutRingGauge
                  segments={[
                    {
                      id: "master",
                      label: "Điểm tổng hợp",
                      value: Math.min(100, Math.max(0, decision.master_score)),
                      color: isBuyNow || isProbeBuy ? "#2f4f35" : isWait ? "#b4781f" : "#b84a42",
                    },
                  ]}
                  centerValue={decision.master_score.toFixed(0)}
                  centerLabel="Điểm"
                  size={74}
                  strokeWidth={8}
                  showLegend={false}
                />
              </div>

              <p className="mt-2.5 text-xs leading-relaxed text-ink">
                {decision.verdict_summary_vi}
              </p>

              <div className="mt-3.5 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                <div className="bento-kpi-tile p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] font-semibold text-muted">Khối lượng</span>
                    <CornerArrowBadge variant="forest" />
                  </div>
                  <div className="mt-2 font-mono text-sm font-bold text-ink tabular-nums">
                    {decision.should_place_order
                      ? `${formatInt(decision.recommended_shares)} cp`
                      : "0 cp"}
                  </div>
                  <div className="mt-0.5 text-[10px] text-muted">
                    {decision.should_place_order
                      ? decision.lot_type === "LO_LE"
                        ? "Lô lẻ G4"
                        : "Lô chẵn G1"
                      : decision.preview_shares_if_triggered > 0
                        ? `Dự kiến ${decision.preview_shares_if_triggered} cp`
                        : "Đứng ngoài"}
                  </div>
                </div>

                <div className="bento-kpi-tile p-3">
                  <div className="text-[10px] font-semibold text-muted">Giá đặt LO</div>
                  <div className="mt-2 font-mono text-sm font-bold text-ink tabular-nums">
                    {formatVnd(decision.recommended_entry_vnd)} đ
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-muted tabular-nums">
                    {decision.should_place_order
                      ? `~${formatVnd(decision.estimated_total_cost_vnd)}đ`
                      : `~${formatVnd(decision.preview_shares_if_triggered * decision.recommended_entry_vnd)}đ`}
                  </div>
                </div>

                <div className="bento-kpi-tile p-3">
                  <div className="text-[10px] font-semibold text-loss">Cắt lỗ (SL)</div>
                  <div className="mt-2 font-mono text-sm font-bold text-loss tabular-nums">
                    {formatVnd(decision.stop_loss_vnd)} đ
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-loss tabular-nums">
                    -{formatVnd(decision.max_loss_if_stopped_vnd)}đ
                  </div>
                </div>

                <div className="bento-forest-tile p-3">
                  <div className="flex items-center justify-between">
                    <span className="tile-muted text-[10px] font-semibold">Chốt lời (TP)</span>
                    <CornerArrowBadge variant="lime" />
                  </div>
                  <div className="mt-2 font-mono text-sm font-bold text-white tabular-nums">
                    {formatVnd(decision.take_profit_vnd)} đ
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-[#c5ed82] tabular-nums">
                    +{formatVnd(decision.expected_profit_at_tp_vnd)}đ
                  </div>
                </div>
              </div>

              <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-3">
                <span className="text-[11px] text-muted">{decision.lot_explanation_vi}</span>

                {decision.should_place_order && decision.recommended_shares > 0 ? (
                  <button
                    type="button"
                    onClick={() => onExecuteRecommendedOrder(decision.recommended_shares)}
                    disabled={loading}
                    className="botanical-pill-cta action-button"
                  >
                    {isLiveMode
                      ? `Đặt mua thật ${decision.recommended_shares} cp ${decision.symbol}`
                      : `Đặt mua tập ${decision.recommended_shares} cp ${decision.symbol}`}
                  </button>
                ) : decision.preview_shares_if_triggered > 0 ? (
                  <button
                    type="button"
                    onClick={() => onExecuteRecommendedOrder(decision.preview_shares_if_triggered)}
                    disabled={loading}
                    className="botanical-pill-ghost action-button text-[11px]"
                  >
                    {isLiveMode
                      ? `Vẫn đặt mua thật ${decision.preview_shares_if_triggered} cp ${decision.symbol}`
                      : `Đặt thử ${decision.preview_shares_if_triggered} cp`}
                  </button>
                ) : null}
              </div>
            </>
          ) : (
            <div className="py-10 text-center text-xs text-muted">
              {loading ? "Đang chạy tổ hợp thuật toán nến, thị trường & AI..." : "Chọn một mã cổ phiếu để xem khuyến nghị ngân sách."}
            </div>
          )}
        </div>
      </div>

      {decision ? (
        <div className="mt-4 grid grid-cols-1 gap-3.5 lg:grid-cols-3">
          <div className="bento-inner p-4">
            <div className="flex items-center justify-between border-b border-hairline pb-2.5">
              <div className="flex items-center gap-2">
                <Brain className="h-4 w-4 text-gain" aria-hidden="true" />
                <h4 className="text-xs font-bold text-ink">Hội đồng 3 thuật toán AI</h4>
              </div>
              <span className="rounded-full bg-[#eef5e6] px-2.5 py-0.5 font-mono text-[10px] font-bold text-gain tabular-nums">
                Đồng thuận {decision.ai_votes.consensus_score_pct.toFixed(0)}%
              </span>
            </div>
            <div className="mt-3 space-y-2">
              <CapsuleProgressRow
                label="LightGBM"
                pct={decision.ai_votes.lgbm_prob_pct}
                tone="forest"
              />
              <CapsuleProgressRow
                label="Factor L2"
                pct={decision.ai_votes.linear_factor_prob_pct}
                tone="matcha"
              />
              <CapsuleProgressRow
                label="ExtraTrees"
                pct={decision.ai_votes.forest_regime_prob_pct}
                tone="forest"
              />
            </div>

            {decision.candle_patterns.length > 0 ? (
              <div className="mt-3 border-t border-hairline pt-2.5">
                {decision.candle_patterns.map((pat) => (
                  <div key={pat.pattern_code} className="mb-1.5 last:mb-0">
                    <div className="flex items-center gap-1.5">
                      <CandleIcon className="h-3.5 w-3.5 text-warn" aria-hidden="true" />
                      <span
                        className={`text-[11px] font-semibold ${
                          pat.bias === "BULLISH"
                            ? "text-gain"
                            : pat.bias === "BEARISH"
                              ? "text-loss"
                              : "text-warn"
                        }`}
                      >
                        {pat.pattern_name_vi}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-muted">{pat.explanation_vi}</p>
                  </div>
                ))}
              </div>
            ) : null}
          </div>

          <div className="bento-inner p-4">
            <div className="flex items-center gap-2 border-b border-hairline pb-2.5">
              <Compass className="h-4 w-4 text-gain" aria-hidden="true" />
              <h4 className="text-xs font-bold text-ink">Chế độ thị trường &amp; lý do</h4>
            </div>
            <div className="mt-3 space-y-2 text-[11px]">
              <div className="rounded-xl border border-hairline bg-panel p-3">
                <div className="font-bold text-ink">{decision.market_regime.market_phase_vi}</div>
                <div className="mt-1 font-mono text-[10px] text-muted tabular-nums">
                  VN-Index: {decision.market_regime.vnindex_last.toFixed(1)} ({formatPct(decision.market_regime.vnindex_change_5d_pct, 2, true)} 5P) · Trên EMA20: {decision.market_regime.breadth_above_ema20_pct.toFixed(0)}%
                </div>
                <div className="mt-0.5 text-[10px] text-subtle">
                  {decision.market_regime.trend_quality_vi} · ER {decision.market_regime.trend_efficiency_ratio.toFixed(2)} · Beta {decision.market_regime.symbol_beta_60d.toFixed(2)}
                </div>
              </div>

              <ul className="space-y-1.5 text-muted">
                {decision.reasons_vi.slice(0, 3).map((r, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <span className="mt-1.5 h-1.5 w-1.5 flex-none rounded-full bg-gain" />
                    <span>{r}</span>
                  </li>
                ))}
              </ul>

              {decision.warnings_vi.length > 0 ? (
                <div className="space-y-1 border-t border-hairline pt-2">
                  {decision.warnings_vi.slice(0, 2).map((w, i) => (
                    <div key={i} className="flex items-start gap-1.5 text-warn">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 flex-none" aria-hidden="true" />
                      <span>{w}</span>
                    </div>
                  ))}
                </div>
              ) : null}
            </div>
          </div>

          <div className="bento-inner p-4">
            <div className="flex items-center justify-between border-b border-hairline pb-2.5">
              <div className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4 text-gain" aria-hidden="true" />
                <h4 className="text-xs font-bold text-ink">Top mã mạnh nhất hiện tại</h4>
              </div>
              <span className="text-[10px] text-subtle">Bấm để đổi mã</span>
            </div>

            <div className="mt-2.5 space-y-1.5 text-xs">
              {decision.top_alternatives.slice(0, 5).map((peer, idx) => {
                const isCurrent = peer.symbol === decision.symbol;
                const isForestRow = isCurrent || (idx === 0 && !decision.top_alternatives.some((p) => p.symbol === decision.symbol));
                return (
                  <button
                    key={peer.symbol}
                    type="button"
                    onClick={() => onSelectSymbol(peer.symbol)}
                    className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-left transition-colors ${
                      isForestRow
                        ? "bg-[#35593b] text-white"
                        : "bg-panel text-ink hover:bg-[#eef5e7]"
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <span
                        className={`font-mono text-[10px] font-bold tabular-nums ${
                          isForestRow ? "text-[#c5ed82]" : "text-subtle"
                        }`}
                      >
                        #{peer.rank}
                      </span>
                      <span className="font-mono font-bold">{peer.symbol}</span>
                      <span
                        className={`font-mono text-[11px] tabular-nums ${
                          isForestRow ? "text-[#d3e4d0]" : "text-muted"
                        }`}
                      >
                        {formatVnd(peer.price_vnd)}đ
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`font-mono text-[10px] tabular-nums ${
                          isForestRow ? "text-[#d3e4d0]" : "text-muted"
                        }`}
                      >
                        RS {peer.rs_rating}
                      </span>
                      <span className="font-mono text-xs font-bold tabular-nums">
                        {peer.master_score.toFixed(1)}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-bold ${
                          isForestRow
                            ? "bg-[#c5ed82] text-[#1b1f1c]"
                            : peer.verdict_short_vi === "NÊN MUA" || peer.verdict_short_vi === "THĂM DÒ"
                              ? "bg-[#eef5e6] text-gain"
                              : peer.verdict_short_vi === "CHỜ THÊM"
                                ? "bg-warn/15 text-warn"
                                : "bg-elevated text-subtle"
                        }`}
                      >
                        {peer.verdict_short_vi}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>
            {decision.top_alternatives.every((p) => p.verdict_short_vi === "BỎ QUA" || p.verdict_short_vi === "CHỜ THÊM") ? (
              <div className="mt-2.5 flex items-center gap-1.5 rounded-xl border border-warn/40 bg-warn/10 px-2.5 py-2 text-[10px] text-warn">
                <ShieldAlert className="h-3.5 w-3.5 flex-none" aria-hidden="true" />
                <span>
                  Toàn thị trường chưa có mã đạt chuẩn mua an toàn. Giữ tiền mặt hoặc tập luyện bằng chế độ Phát lại!
                </span>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
