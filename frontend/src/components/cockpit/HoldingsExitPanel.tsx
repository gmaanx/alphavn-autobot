import { TrendingUp } from "lucide-react";
import type { BeginnerAutopilotPlan, PortfolioSummary } from "../../types/terminal";
import { formatPct, formatVnd } from "../../utils/format";
import { CapsuleProgressRow, CornerArrowBadge } from "../ui/BotanicalViz";

interface HoldingsExitPanelProps {
  plan: BeginnerAutopilotPlan | null;
  portfolio: PortfolioSummary | null;
  loading: boolean;
  isLiveMode: boolean;
  onSellPosition: (symbol: string, qty: number, priceVnd: number) => void;
}

export function HoldingsExitPanel({
  plan,
  portfolio,
  loading,
  isLiveMode,
  onSellPosition,
}: HoldingsExitPanelProps) {
  const pnlPositive = (portfolio?.unrealized_pnl_vnd ?? 0) >= 0;

  return (
    <section className="bento-card p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline pb-4">
        <div className="flex items-center gap-3">
          <span className="kpi-divider-icon">
            <TrendingUp className="h-4 w-4" aria-hidden="true" />
          </span>
          <h2 className="text-base font-bold text-ink">Danh mục nắm giữ</h2>
        </div>
        {portfolio ? (
          <div className="bento-forest-pill bento-hover-lift">
            <div>
              <div className="tile-muted text-[10px] font-medium">Lãi/lỗ ròng sau phí &amp; thuế</div>
              <div className="font-mono text-sm font-bold text-white tabular-nums">
                {pnlPositive ? "+" : ""}
                {formatVnd(portfolio.unrealized_pnl_vnd)} đ ({formatPct(portfolio.unrealized_pnl_pct, 2, true)})
              </div>
            </div>
            <CornerArrowBadge variant="lime" />
          </div>
        ) : null}
      </div>

      {plan && plan.holding_sell_advices.length > 0 ? (
        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {plan.holding_sell_advices.map((adv) => {
            const mustSell =
              adv.action_code === "CAT_LO_NGAY" ||
              adv.action_code === "CHOT_LOI_TOAN_BO" ||
              adv.action_code === "SELL_NOW";
            const sellHalf = adv.action_code === "CHOT_LOI_MOT_NUA";

            const span = Math.max(1, adv.next_profit_target_vnd - adv.trailing_stop_vnd);
            const progressPct = Math.min(
              100,
              Math.max(4, ((adv.current_price_vnd - adv.trailing_stop_vnd) / span) * 100),
            );

            return (
              <article
                key={adv.symbol}
                className={`bento-hover-lift [container-type:inline-size] flex flex-col justify-between rounded-2xl border bg-panel p-4 text-xs ${
                  mustSell
                    ? "border-loss/55"
                    : sellHalf
                      ? "border-warn/55"
                      : "border-hairline"
                }`}
              >
                <div>
                  <header className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <strong className="font-mono text-lg font-bold text-ink">{adv.symbol}</strong>
                        <span className="rounded-full bg-elevated px-2.5 py-0.5 font-mono text-[11px] font-semibold text-muted">
                          {adv.quantity} cp
                        </span>
                      </div>
                      <div className="mt-1 font-mono text-[11px] text-muted tabular-nums">
                        Vốn {formatVnd(adv.buy_price_vnd)}đ → Nay {formatVnd(adv.current_price_vnd)}đ
                      </div>
                    </div>
                    <span
                      className={`rounded-full px-2.5 py-1 font-mono text-xs font-bold tabular-nums ${
                        adv.gross_pnl_pct >= 0
                          ? "bg-[#eef5e6] text-gain"
                          : "bg-loss/10 text-loss"
                      }`}
                    >
                      {formatPct(adv.gross_pnl_pct, 2, true)}
                    </span>
                  </header>

                  <div className="mt-3">
                    <CapsuleProgressRow
                      label="Hành trình từ STOP đến mục tiêu chốt"
                      pct={progressPct}
                      valueText={`${progressPct.toFixed(0)}%`}
                      tone={mustSell ? "loss" : sellHalf ? "warn" : "forest"}
                      sublabel={`STOP ${formatVnd(adv.trailing_stop_vnd)}đ · Mục tiêu ${formatVnd(adv.next_profit_target_vnd)}đ`}
                    />
                  </div>

                  <p
                    className={`mt-3 text-xs font-bold ${
                      mustSell ? "text-loss" : sellHalf ? "text-warn" : "text-gain"
                    }`}
                  >
                    {adv.headline_vi}
                  </p>
                  <p className="mt-1 text-[11px] leading-relaxed text-muted">{adv.instruction_vi}</p>
                </div>

                <footer className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-hairline pt-3 font-mono text-[11px] tabular-nums">
                  <span className="text-muted">
                    {adv.settled_t25 ? "Sẵn sàng khớp bán" : "Khóa chu kỳ T+2.5"}
                  </span>
                  {adv.settled_t25 ? (
                    <button
                      type="button"
                      onClick={() =>
                        onSellPosition(
                          adv.symbol,
                          sellHalf ? Math.max(1, Math.floor(adv.quantity / 2)) : adv.quantity,
                          adv.current_price_vnd,
                        )
                      }
                      className={
                        mustSell
                          ? "rounded-full border border-loss bg-loss/15 px-3.5 py-1 text-[11px] font-bold text-loss hover:bg-loss/25"
                          : "botanical-pill-cta action-button py-1 text-[11px]"
                      }
                    >
                      {sellHalf
                        ? `Bán 1/2 (${Math.max(1, Math.floor(adv.quantity / 2))})`
                        : `Bán ${adv.quantity} cp`}
                    </button>
                  ) : (
                    <span className="rounded-full border border-warn/45 bg-warn/10 px-3 py-1 text-[10px] font-semibold text-warn">
                      Chờ về T+2.5
                    </span>
                  )}
                </footer>
              </article>
            );
          })}
        </div>
      ) : (
        <div className="bento-inner mt-4 p-4 text-xs text-muted">
          {loading
            ? "Đang đồng bộ danh mục cổ phiếu & tính toán điểm chốt lời T+2.5..."
            : isLiveMode
              ? "Hiện đang giữ 100% tiền mặt, sẵn sàng giải ngân vào ứng viên số #1 trong Hàng đợi Kelly g* ngay khi mở phiên."
              : "Ví Tập hiện chưa giữ cổ phiếu nào."}
        </div>
      )}
    </section>
  );
}
