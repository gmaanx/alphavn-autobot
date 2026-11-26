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

  const toneBorder = isBuyNow
    ? "border-gain/60 bg-gain/10"
    : isProbeBuy
      ? "border-gain/40 bg-gain/5"
      : isWait
        ? "border-warn/50 bg-warn/10"
        : "border-loss/50 bg-loss/10";

  const toneText = isBuyNow || isProbeBuy ? "text-gain" : isWait ? "text-warn" : "text-loss";

  return (
    <section className="border border-hairline bg-panel p-3.5 sm:p-4">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline pb-3">
        <div className="flex items-center gap-2">
          <Wallet className="h-4 w-4 text-gain" aria-hidden="true" />
          <div>
            <h2 className="text-xs font-bold uppercase tracking-wider text-ink sm:text-sm">
              1. Ngân Sách Đầu Tư &amp; Phán Quyết Đặt Lệnh Cuối Cùng
            </h2>
            <p className="text-[11px] text-muted">
              Nhập số tiền bạn muốn thử nghiệm (VD: 500.000đ) — hệ thống tự so sánh toàn sàn, phân tích nến &amp; 3 mô hình AI để tính số cổ phiếu chính xác.
            </p>
          </div>
        </div>

        {decision ? (
          <div className="flex items-center gap-1.5 border border-hairline bg-canvas px-2.5 py-1 font-mono text-[11px] text-muted tabular-nums">
            <Sparkles className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
            <span>
              Đa luồng {decision.parallel_workers_used ?? 4} CPU · {decision.universe_size} mã: {decision.compute_latency_ms.toFixed(0)}ms
            </span>
          </div>
        ) : null}
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-12">
        <div className="space-y-2.5 border border-hairline bg-canvas p-3 lg:col-span-5">
          <div>
            <label
              htmlFor="user-budget-vnd"
              className="block text-[11px] font-semibold uppercase tracking-wider text-muted"
            >
              Số tiền vốn bạn muốn dùng (VND)
            </label>
            <div className="mt-1 flex gap-2">
              <input
                id="user-budget-vnd"
                type="number"
                min={10_000}
                step={50_000}
                value={budgetVnd}
                onChange={(e) => onChangeBudget(Math.max(10_000, Number(e.target.value) || 200_000))}
                className="min-w-0 flex-1 border border-hairline bg-panel px-3 py-1.5 font-mono text-sm font-bold text-ink tabular-nums"
              />
              {isLiveMode ? (
                paperCashVnd !== null && paperCashVnd >= 10_000 ? (
                  <button
                    type="button"
                    onClick={() => onChangeBudget(Math.floor(paperCashVnd))}
                    className="border border-gain/50 bg-gain/15 px-2.5 py-1.5 text-[11px] font-semibold text-gain hover:bg-gain/25"
                  >
                    Dùng Đúng Số Dư Thật ({formatCompactVnd(paperCashVnd)})
                  </button>
                ) : null
              ) : (
                <button
                  type="button"
                  onClick={onSyncPaperWallet}
                  title="Đặt số dư Ví Giả Lập về đúng mức ngân sách này"
                  className="border border-gain/50 bg-gain/15 px-2.5 py-1.5 text-[11px] font-semibold text-gain hover:bg-gain/25"
                >
                  Đặt Ví Tập = {formatCompactVnd(budgetVnd)}
                </button>
              )}
            </div>
            {paperCashVnd !== null ? (
              <div className="mt-1 font-mono text-[10px] text-subtle tabular-nums">
                {isLiveMode
                  ? `Số dư tiền mặt THẬT trên Entrade X: ${formatVnd(paperCashVnd)} đ`
                  : `Số dư tiền mặt Ví Tập hiện tại: ${formatVnd(paperCashVnd)} đ`}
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
                  className={`border px-2.5 py-1 font-mono text-[11px] font-medium tabular-nums ${
                    active
                      ? "border-gain bg-gain/20 text-gain"
                      : "border-hairline bg-panel text-muted hover:text-ink"
                  }`}
                >
                  {preset.label}
                </button>
              );
            })}
          </div>

          <div className="grid grid-cols-1 gap-2 pt-1 sm:grid-cols-2">
            <div>
              <label
                htmlFor="risk-profile-select"
                className="block text-[10px] uppercase tracking-wider text-subtle"
              >
                Phong cách quản trị vốn
              </label>
              <select
                id="risk-profile-select"
                value={riskProfile}
                onChange={(e) => onChangeRiskProfile(e.target.value as RiskProfileCode)}
                className="mt-1 w-full border border-hairline bg-panel px-2.5 py-1.5 text-xs text-ink"
              >
                <option value="SAN_SONG_MANH_BAO">Săn sóng xung kích — Liều ăn nhiều toàn sàn (HOSE/HNX/UPCOM)</option>
                <option value="BAN_TIA_XAC_SUAT_CAO">Bắn tỉa xác suất cao (104 Huyền thoại + 108 Toán)</option>
                <option value="TAP_TRUNG_VON_NHO">Tập trung vốn nhỏ (200K–5Tr)</option>
                <option value="CAN_BANG">Cân bằng tiêu chuẩn</option>
                <option value="AN_TOAN">An toàn (Ưu tiên giữ vốn)</option>
              </select>
            </div>

            <div className="flex items-end">
              <label className="flex w-full cursor-pointer items-center justify-between border border-hairline bg-panel px-2.5 py-1.5 text-xs">
                <span className="text-ink">Cho phép Lô lẻ (1–99 cp)</span>
                <input
                  type="checkbox"
                  checked={allowOddLot}
                  onChange={(e) => onToggleOddLot(e.target.checked)}
                />
              </label>
            </div>
          </div>
        </div>

        <div className={`flex flex-col justify-between border p-3.5 lg:col-span-7 ${toneBorder}`}>
          {decision ? (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex items-start gap-2.5">
                  {isBuyNow || isProbeBuy ? (
                    <CheckCircle2 className="mt-0.5 h-5 w-5 flex-none text-gain" aria-hidden="true" />
                  ) : isWait ? (
                    <Clock className="mt-0.5 h-5 w-5 flex-none text-warn" aria-hidden="true" />
                  ) : (
                    <XCircle className="mt-0.5 h-5 w-5 flex-none text-loss" aria-hidden="true" />
                  )}
                  <div>
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">
                      KẾT LUẬN CUỐI CÙNG CHO MÃ {decision.symbol} ({decision.exchange}) · HẠNG #{decision.symbol_rank}/{decision.universe_size}
                    </div>
                    <h3 className={`text-base font-bold sm:text-lg ${toneText}`}>
                      {decision.verdict_title_vi}
                    </h3>
                  </div>
                </div>

                <div className="border border-hairline bg-canvas px-3 py-1.5 text-right">
                  <div className="text-[10px] uppercase tracking-wider text-subtle">Điểm Tổng Hợp</div>
                  <div className={`font-mono text-lg font-bold tabular-nums ${toneText}`}>
                    {decision.master_score.toFixed(1)} / 100
                  </div>
                </div>
              </div>

              <p className="mt-2 text-xs leading-relaxed text-ink">
                {decision.verdict_summary_vi}
              </p>

              <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-subtle">Số Lượng Nên Đặt</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-ink tabular-nums">
                    {decision.should_place_order
                      ? `${formatInt(decision.recommended_shares)} cp`
                      : "0 cp (Đứng ngoài)"}
                  </div>
                  <div className="mt-0.5 text-[10px] text-muted">
                    {decision.should_place_order
                      ? decision.lot_type === "LO_LE"
                        ? "Bảng Lô lẻ (1–99 cp)"
                        : "Bảng Lô chẵn (Bội số 100)"
                      : decision.preview_shares_if_triggered > 0
                        ? `Nếu vào sẽ khoảng ${decision.preview_shares_if_triggered} cp`
                        : "Chưa đủ điều kiện"}
                  </div>
                </div>

                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-subtle">Giá Đặt LO &amp; Tổng Tiền</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-ink tabular-nums">
                    {formatVnd(decision.recommended_entry_vnd)} đ
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-muted tabular-nums">
                    {decision.should_place_order
                      ? `Tốn ~${formatVnd(decision.estimated_total_cost_vnd)}đ`
                      : `Cần ~${formatVnd(decision.preview_shares_if_triggered * decision.recommended_entry_vnd)}đ`}
                  </div>
                </div>

                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-subtle">Cắt Lỗ (Nếu Sai)</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-loss tabular-nums">
                    {formatVnd(decision.stop_loss_vnd)} đ
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-loss tabular-nums">
                    Lỗ tối đa: -{formatVnd(decision.max_loss_if_stopped_vnd)}đ
                  </div>
                </div>

                <div className="border border-hairline bg-canvas p-2.5">
                  <div className="text-[10px] uppercase text-subtle">Chốt Lời (Nếu Đúng)</div>
                  <div className="mt-0.5 font-mono text-sm font-bold text-gain tabular-nums">
                    {formatVnd(decision.take_profit_vnd)} đ
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-gain tabular-nums">
                    Lãi kỳ vọng: +{formatVnd(decision.expected_profit_at_tp_vnd)}đ
                  </div>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                <span className="text-[11px] text-muted">{decision.lot_explanation_vi}</span>

                {decision.should_place_order && decision.recommended_shares > 0 ? (
                  <button
                    type="button"
                    onClick={() => onExecuteRecommendedOrder(decision.recommended_shares)}
                    disabled={loading}
                    className="border border-gain bg-gain/20 px-3.5 py-1.5 font-mono text-xs font-bold text-gain hover:bg-gain/30"
                  >
                    {isLiveMode
                      ? `ĐẶT LỆNH MUA THẬT ${decision.recommended_shares} cp ${decision.symbol} (ENTRADE X)`
                      : `Đặt Mua Tập ${decision.recommended_shares} cp ${decision.symbol}`}
                  </button>
                ) : decision.preview_shares_if_triggered > 0 ? (
                  <button
                    type="button"
                    onClick={() => onExecuteRecommendedOrder(decision.preview_shares_if_triggered)}
                    disabled={loading}
                    className="border border-hairline bg-canvas px-3 py-1.5 text-[11px] text-muted hover:border-warn hover:text-warn"
                  >
                    {isLiveMode
                      ? `Vẫn tự đặt MUA THẬT ${decision.preview_shares_if_triggered} cp ${decision.symbol} (Bỏ qua khuyến nghị đứng ngoài)`
                      : `Vẫn đặt thử (${decision.preview_shares_if_triggered} cp) để luyện thao tác`}
                  </button>
                ) : null}
              </div>
            </>
          ) : (
            <div className="py-8 text-center text-xs text-muted">
              {loading ? "Đang chạy tổ hợp thuật toán nến, thị trường & AI..." : "Chọn một mã cổ phiếu để xem khuyến nghị ngân sách."}
            </div>
          )}
        </div>
      </div>

      {decision ? (
        <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-3">
          <div className="border border-hairline bg-canvas p-3">
            <div className="flex items-center gap-1.5 border-b border-hairline pb-2">
              <Brain className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
              <h4 className="text-xs font-semibold uppercase tracking-wider text-ink">
                Hội Đồng 3 Thuật Toán AI &amp; Mô Hình Nến
              </h4>
            </div>
            <div className="mt-2.5 space-y-2 text-xs">
              <div className="grid grid-cols-3 gap-1.5 text-center font-mono">
                <div className="border border-hairline bg-panel p-1.5">
                  <div className="text-[10px] text-subtle">LightGBM</div>
                  <div className="font-bold text-ink tabular-nums">{decision.ai_votes.lgbm_prob_pct.toFixed(0)}%</div>
                </div>
                <div className="border border-hairline bg-panel p-1.5">
                  <div className="text-[10px] text-subtle">Factor L2</div>
                  <div className="font-bold text-ink tabular-nums">{decision.ai_votes.linear_factor_prob_pct.toFixed(0)}%</div>
                </div>
                <div className="border border-hairline bg-panel p-1.5">
                  <div className="text-[10px] text-subtle">ExtraTrees</div>
                  <div className="font-bold text-ink tabular-nums">{decision.ai_votes.forest_regime_prob_pct.toFixed(0)}%</div>
                </div>
              </div>
              <div className="flex items-center justify-between text-[11px] text-muted">
                <span>Độ đồng thuận giữa các AI:</span>
                <span className="font-mono font-semibold text-gain tabular-nums">
                  {decision.ai_votes.consensus_score_pct.toFixed(0)}% · Kelly {decision.ai_votes.kelly_fraction_pct.toFixed(1)}%
                </span>
              </div>

              <div className="border-t border-hairline pt-2">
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
            </div>
          </div>

          <div className="border border-hairline bg-canvas p-3">
            <div className="flex items-center gap-1.5 border-b border-hairline pb-2">
              <Compass className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
              <h4 className="text-xs font-semibold uppercase tracking-wider text-ink">
                Thị Trường Chung &amp; Lý Do Chi Tiết
              </h4>
            </div>
            <div className="mt-2 space-y-1.5 text-[11px]">
              <div className="border border-hairline bg-panel p-2">
                <div className="font-semibold text-ink">{decision.market_regime.market_phase_vi}</div>
                <div className="mt-0.5 font-mono text-[10px] text-muted tabular-nums">
                  VN-Index: {decision.market_regime.vnindex_last.toFixed(1)} ({formatPct(decision.market_regime.vnindex_change_5d_pct, 2, true)} 5P) · Trên EMA20: {decision.market_regime.breadth_above_ema20_pct.toFixed(0)}% mã
                </div>
                <div className="mt-0.5 text-[10px] text-subtle">
                  {decision.market_regime.trend_quality_vi} (ER {decision.market_regime.trend_efficiency_ratio.toFixed(2)} · Beta {decision.market_regime.symbol_beta_60d.toFixed(2)})
                </div>
              </div>

              <ul className="space-y-1 text-muted">
                {decision.reasons_vi.slice(0, 3).map((r, i) => (
                  <li key={i} className="flex items-start gap-1.5">
                    <span className="mt-1.5 h-1.5 w-1.5 flex-none bg-gain" />
                    <span>{r}</span>
                  </li>
                ))}
              </ul>

              {decision.warnings_vi.length > 0 ? (
                <div className="space-y-1 border-t border-hairline pt-1.5">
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

          <div className="border border-hairline bg-canvas p-3">
            <div className="flex items-center justify-between border-b border-hairline pb-2">
              <div className="flex items-center gap-1.5">
                <BarChart3 className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
                <h4 className="text-xs font-semibold uppercase tracking-wider text-ink">
                  So Sánh Top Cổ Phiếu Mạnh Nhất Hiện Tại
                </h4>
              </div>
              <span className="text-[10px] text-subtle">Bấm để đổi mã</span>
            </div>

            <div className="mt-2 divide-y divide-hairline text-xs">
              {decision.top_alternatives.slice(0, 5).map((peer) => {
                const isCurrent = peer.symbol === decision.symbol;
                return (
                  <button
                    key={peer.symbol}
                    type="button"
                    onClick={() => onSelectSymbol(peer.symbol)}
                    className={`flex w-full items-center justify-between px-2 py-1.5 text-left transition-colors hover:bg-panel ${
                      isCurrent ? "bg-panel" : ""
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[10px] text-subtle tabular-nums">#{peer.rank}</span>
                      <span className={`font-mono font-bold ${isCurrent ? "text-gain" : "text-ink"}`}>
                        {peer.symbol}
                      </span>
                      <span className="font-mono text-[11px] text-muted tabular-nums">
                        {formatVnd(peer.price_vnd)}đ
                      </span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[10px] text-muted tabular-nums">
                        RS {peer.rs_rating}
                      </span>
                      <span className="font-mono text-xs font-bold text-ink tabular-nums">
                        {peer.master_score.toFixed(1)}đ
                      </span>
                      <span
                        className={`border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                          peer.verdict_short_vi === "NÊN MUA"
                            ? "border-gain/50 bg-gain/15 text-gain"
                            : peer.verdict_short_vi === "THĂM DÒ"
                              ? "border-gain/30 bg-gain/10 text-gain"
                              : peer.verdict_short_vi === "CHỜ THÊM"
                                ? "border-warn/40 bg-warn/10 text-warn"
                                : "border-hairline bg-elevated text-subtle"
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
              <div className="mt-2 flex items-center gap-1.5 border border-warn/40 bg-warn/10 px-2 py-1.5 text-[10px] text-warn">
                <ShieldAlert className="h-3.5 w-3.5 flex-none" aria-hidden="true" />
                <span>
                  Toàn thị trường hiện chưa có mã đạt chuẩn mua an toàn. Giữ tiền mặt hoặc bấm nút &ldquo;Phát Lại (Replay)&rdquo; bên dưới để tập bắt sóng lịch sử!
                </span>
              </div>
            ) : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
