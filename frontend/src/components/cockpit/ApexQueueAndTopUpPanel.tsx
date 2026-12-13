import { Clock, Cpu, Globe, RefreshCw, Zap } from "lucide-react";
import type {
  ApexOmniscientTelemetry,
  LiveAutoBotStatus,
  ThousandCaseAndTopUpBundle,
} from "../../types/terminal";
import { formatInt, formatVnd } from "../../utils/format";
import { CornerArrowBadge, StatDividerStrip } from "../ui/BotanicalViz";

interface ApexQueueAndTopUpPanelProps {
  apexTel: ApexOmniscientTelemetry | null;
  autoBotStatus: LiveAutoBotStatus | null;
  topupBundle: ThousandCaseAndTopUpBundle | null;
  topRlArm: [string, number] | undefined;
  retuning1000: boolean;
  onOpenProChart: (symbol: string) => void;
  handleRetune1000: () => Promise<void>;
}

export function ApexQueueAndTopUpPanel({
  apexTel,
  autoBotStatus,
  topupBundle,
  topRlArm,
  retuning1000,
  onOpenProChart,
  handleRetune1000,
}: ApexQueueAndTopUpPanelProps) {
  const telemetryItems = apexTel
    ? [
        {
          id: "speed",
          icon: <Zap className="h-4 w-4" />,
          value:
            apexTel.board_keepalive_latency_ms > 0
              ? `${apexTel.board_keepalive_latency_ms.toFixed(0)} ms`
              : `${apexTel.computed_in_ms.toFixed(1)} ms`,
          label: "Tốc độ mạng & lõi toán",
          sublabel: `${autoBotStatus?.interval_seconds ?? 15}s/vòng · 8 ngách ${apexTel.computed_in_ms.toFixed(1)}ms`,
        },
        {
          id: "clock",
          icon: <Clock className="h-4 w-4" />,
          value: `x${apexTel.intraday_clock.buy_kelly_boost_mult.toFixed(2)}`,
          label: "Đồng hồ T+2.5 Intraday",
          sublabel: apexTel.intraday_clock.window_title_vi,
        },
        {
          id: "commodity",
          icon: <Globe className="h-4 w-4" />,
          value: `${apexTel.favored_commodity_symbols.length} mã`,
          label: "Hàng hóa dẫn sóng",
          sublabel:
            apexTel.commodity_pulses.length > 0
              ? apexTel.commodity_pulses
                  .slice(0, 2)
                  .map(
                    (cp) =>
                      `${cp.yahoo_code.replace("=F", "")} ${cp.change_1d_pct >= 0 ? "+" : ""}${cp.change_1d_pct.toFixed(1)}%`,
                  )
                  .join(" · ")
              : "Đang đồng bộ Brent, Đồng, Vàng",
        },
        {
          id: "meta-rl",
          icon: <Cpu className="h-4 w-4" />,
          value: topRlArm ? `${topRlArm[1].toFixed(2)}x` : "ONLINE",
          label: "Meta-RL · Cloud 90s",
          sublabel:
            apexTel.odd_lot_arbitrage_opportunities.length > 0
              ? `Lô lẻ: ${apexTel.odd_lot_arbitrage_opportunities.slice(0, 2).join(", ")}`
              : topRlArm
                ? `Ưu tiên ${topRlArm[0]}`
                : "Tự học EXP3 & dự phòng 90s",
        },
      ]
    : [];

  return (
    <div className="mt-4 space-y-4">
      {telemetryItems.length > 0 ? <StatDividerStrip items={telemetryItems} /> : null}

      {autoBotStatus?.autonomous_queue_preview &&
      autoBotStatus.autonomous_queue_preview.length > 0 ? (
        <div className="rounded-2xl border border-hairline bg-panel p-4 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-sm font-bold text-ink">Hàng đợi lệnh ưu tiên</h4>
            <span className="rounded-full border border-hairline bg-elevated px-3 py-1 font-mono text-[10px] font-semibold text-muted tabular-nums">
              {autoBotStatus.autonomous_queue_preview[0]?.synced_at_hms ?? "Tức thời"} · Trần đuổi +
              {topupBundle?.calibration_1000.learned_anti_chase_3d_max_pct.toFixed(1) ?? "3.2"}%
            </span>
          </div>

          <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            {autoBotStatus.autonomous_queue_preview.map((qc, idx) => {
              const isLeader = idx === 0;
              return (
                <article
                  key={qc.symbol}
                  className={`[container-type:inline-size] flex flex-col justify-between p-3.5 font-mono text-[11px] tabular-nums ${
                    isLeader ? "bento-forest-tile" : "bento-kpi-tile"
                  }`}
                >
                  <div>
                    <header className="flex items-start justify-between gap-2">
                      <div>
                        <span
                          className={`text-[10px] font-bold uppercase ${
                            isLeader ? "text-[#c5ed82]" : "text-gain"
                          }`}
                        >
                          Hạng #{qc.rank} · {qc.asset_kind === "COVERED_WARRANT" ? "CW 100" : qc.exchange}
                        </span>
                        <div className={`mt-0.5 text-base font-bold ${isLeader ? "text-white" : "text-ink"}`}>
                          {qc.symbol}
                        </div>
                      </div>
                      <CornerArrowBadge variant={isLeader ? "lime" : "forest"} />
                    </header>

                    <div className="mt-2 flex items-baseline justify-between">
                      <span className={isLeader ? "text-[#c5ed82] font-bold" : "text-gain font-bold"}>
                        g* +{qc.kelly_log_growth_g_star_pct.toFixed(2)}%
                      </span>
                      <span className={isLeader ? "tile-muted text-[10px]" : "text-muted text-[10px]"}>
                        Thắng {(qc.empirical_1000case_t25_win_pct ?? qc.win_prob_pct).toFixed(1)}%
                      </span>
                    </div>

                    <p className={`mt-1.5 font-sans text-[11px] ${isLeader ? "text-white/95" : "text-ink"}`}>
                      {qc.affordable_now
                        ? `Mua ${qc.recommended_qty} đv @ ${formatVnd(qc.entry_price_vnd)}đ`
                        : `Cần ~${formatVnd(qc.estimated_cost_vnd)}đ (${qc.preview_qty} đv)`}
                    </p>
                    <p className={`mt-1 text-[10px] ${isLeader ? "tile-muted" : "text-muted"}`}>
                      {qc.bullish_legends_count ?? 96}/{qc.total_legends ?? 160} HT · {qc.bullish_math_count ?? 88}/{qc.total_math_formulas ?? 148} Toán
                    </p>
                  </div>

                  <footer
                    className={`mt-3 flex items-center justify-between gap-2 border-t pt-2.5 text-[10px] ${
                      isLeader ? "border-white/15 text-[#d6e7d3]" : "border-hairline text-muted"
                    }`}
                  >
                    <span>
                      +{qc.net_upside_pct.toFixed(1)}%
                      {qc.asset_kind === "COVERED_WARRANT" && (qc.cw_iv_edge_pct ?? 0) !== 0
                        ? ` · IV ${(qc.cw_iv_edge_pct ?? 0) >= 0 ? "Rẻ " : ""}${(qc.cw_iv_edge_pct ?? 0).toFixed(0)}%`
                        : (qc.odd_lot_discount_pct ?? 0) >= 1.5
                          ? ` · Lô lẻ -${(qc.odd_lot_discount_pct ?? 0).toFixed(1)}%`
                          : qc.is_pyramid_addon
                            ? " · Nhồi Livermore"
                            : ` · ρ=${(qc.holding_correlation ?? 0).toFixed(2)}`}
                    </span>
                    <button
                      type="button"
                      onClick={() => onOpenProChart(qc.underlying_symbol || qc.symbol)}
                      className={`rounded-full px-2.5 py-0.5 font-sans text-[10px] font-semibold ${
                        isLeader
                          ? "bg-[#c5ed82] text-[#1b1f1c] hover:bg-[#d5f49e]"
                          : "border border-hairline bg-panel text-ink hover:border-gain hover:text-gain"
                      }`}
                    >
                      Soi nến
                    </button>
                  </footer>
                </article>
              );
            })}
          </div>
        </div>
      ) : null}

      {topupBundle ? (
        <article className="topup-advisor-card bento-hover-lift rounded-2xl border border-hairline bg-panel p-4 text-xs">
          <header className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline pb-3">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="text-sm font-bold text-ink">
                Đề xuất nạp vốn ({formatInt(topupBundle.calibration_1000.cases_scanned)} mẫu kiểm chuẩn)
              </h4>
              <span
                className={`rounded-full px-3 py-0.5 font-mono text-[10px] font-bold tabular-nums ${
                  topupBundle.topup_plan.should_topup_now
                    ? "bg-[#2f4f35] text-[#c5ed82]"
                    : "border border-hairline bg-elevated text-muted"
                }`}
              >
                {topupBundle.topup_plan.urgency_code === "DIAMOND_TOPUP_NOW"
                  ? "Nên nạp"
                  : topupBundle.topup_plan.urgency_code === "GOLD_OPTIONAL_TOPUP"
                    ? "Tùy chọn"
                    : "Chưa cần nạp"}
              </span>
            </div>
            <span className="rounded-full bg-[#eef5e6] px-3 py-0.5 font-mono text-[11px] font-semibold text-gain tabular-nums">
              OOS: {topupBundle.calibration_1000.diamond_gate_win_rate_pct.toFixed(1)}% · PF{" "}
              {topupBundle.calibration_1000.diamond_profit_factor.toFixed(2)}
            </span>
          </header>

          <div className="mt-3 space-y-3">
            <div>
              <p className="text-sm font-semibold text-ink">{topupBundle.topup_plan.headline_vi}</p>
              <p className="mt-0.5 text-xs text-muted">{topupBundle.topup_plan.action_guide_vi}</p>
            </div>

            {topupBundle.topup_plan.should_topup_now ? (
              <div className="topup-tier-grid font-mono text-[11px] tabular-nums">
                <div className="bento-kpi-tile">
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-sans text-[11px] font-semibold text-muted">1. Mức tối thiểu</span>
                    <CornerArrowBadge variant="forest" />
                  </div>
                  <div className="mt-2 text-lg font-bold text-ink">
                    +{formatVnd(topupBundle.topup_plan.min_topup_vnd)} đ
                  </div>
                  <div className="mt-1 font-sans text-[11px] text-gain">
                    Mua {topupBundle.topup_plan.min_total_qty} đv {topupBundle.topup_plan.target_symbol} · Kỳ vọng +
                    {formatVnd(topupBundle.topup_plan.expected_t25_profit_min_vnd)} đ
                  </div>
                  <div className="mt-0.5 text-[10px] text-loss">
                    Rủi ro cắt lỗ: -{formatVnd(topupBundle.topup_plan.max_risk_loss_min_vnd)} đ
                  </div>
                </div>

                <div className="bento-forest-tile">
                  <div className="flex items-start justify-between gap-2">
                    <span className="tile-muted font-sans text-[11px] font-semibold">2. Lô chẵn 100 G1 (Khuyên dùng)</span>
                    <CornerArrowBadge variant="lime" />
                  </div>
                  <div className="mt-2 text-lg font-bold text-white">
                    +{formatVnd(topupBundle.topup_plan.optimal_lot100_topup_vnd)} đ
                  </div>
                  <div className="tile-muted mt-1 font-sans text-[11px]">
                    Mở khóa {topupBundle.topup_plan.optimal_lot100_qty} đv bảng chính G1 · Khớp &lt;1 giây
                  </div>
                  <div className="mt-0.5 text-[10px] text-[#c5ed82]">
                    Lãi T+2.5 kỳ vọng: +{formatVnd(topupBundle.topup_plan.expected_t25_profit_lot100_vnd)} đ
                  </div>
                </div>

                <div className="bento-kpi-tile">
                  <div className="flex items-start justify-between gap-2">
                    <span className="font-sans text-[11px] font-semibold text-warn">
                      3. Max Kelly ({topupBundle.topup_plan.kelly_optimal_fraction_pct.toFixed(1)}%)
                    </span>
                    <CornerArrowBadge variant="forest" />
                  </div>
                  <div className="mt-2 text-lg font-bold text-ink">
                    +{formatVnd(topupBundle.topup_plan.max_topup_vnd)} đ
                  </div>
                  <div className="mt-1 font-sans text-[11px] text-gain">
                    Tối đa {topupBundle.topup_plan.max_total_qty} đv · Kỳ vọng +
                    {formatVnd(topupBundle.topup_plan.expected_t25_profit_max_vnd)} đ
                  </div>
                  <div className="mt-0.5 text-[10px] text-loss">
                    Rủi ro cắt lỗ: -{formatVnd(topupBundle.topup_plan.max_risk_loss_max_vnd)} đ
                  </div>
                </div>
              </div>
            ) : null}

            {topupBundle.topup_plan.overbet_warning_vi ? (
              <p className="rounded-xl border border-hairline bg-elevated px-3 py-2 text-[11px] text-muted">
                {topupBundle.topup_plan.overbet_warning_vi}
              </p>
            ) : null}
          </div>

          <footer className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-3 font-mono text-[11px] tabular-nums">
            <span className="text-muted">
              Top T+2.5:{" "}
              {topupBundle.top_t25_picks.length > 0
                ? topupBundle.top_t25_picks
                    .slice(0, 3)
                    .map(
                      (pk) =>
                        `${pk.symbol} (${pk.empirical_t25_win_prob_pct.toFixed(1)}% · +${pk.expected_t25_net_gain_pct.toFixed(1)}%)`,
                    )
                    .join(" · ")
                : "Đang quét tín hiệu T+2.5..."}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {topupBundle.topup_plan.target_symbol && topupBundle.topup_plan.target_symbol !== "NONE" ? (
                <button
                  type="button"
                  onClick={() => onOpenProChart(topupBundle.topup_plan.target_symbol)}
                  className="botanical-pill-ghost action-button py-1 text-[11px]"
                >
                  Soi nến {topupBundle.topup_plan.target_symbol}
                </button>
              ) : null}
              <button
                type="button"
                disabled={retuning1000}
                onClick={() => void handleRetune1000()}
                className="botanical-pill-lime action-button py-1 text-[11px] disabled:opacity-50"
              >
                <RefreshCw className="h-3 w-3" aria-hidden="true" />
                <span>{retuning1000 ? "Đang quét 1.000 case..." : "Quét & chỉnh lại 1.000 case"}</span>
              </button>
            </div>
          </footer>
        </article>
      ) : null}
    </div>
  );
}
