import { RefreshCw } from "lucide-react";
import type { ScannerOpportunity } from "../types/terminal";
import { formatPct, formatVnd } from "../utils/format";

interface OpportunityScannerProps {
  opportunities: ScannerOpportunity[];
  selectedSymbol: string;
  loading: boolean;
  onSelectSymbol: (symbol: string) => void;
  onRefresh: () => void;
}

function actionLabelVi(action: "BUY" | "HOLD" | "AVOID"): string {
  if (action === "BUY") return "Điểm mua";
  if (action === "HOLD") return "Theo dõi";
  return "Đứng ngoài";
}

function aiDecisionLabelVi(dec: string): string {
  if (dec === "APPROVE") return "Duyệt mua";
  if (dec === "VETO") return "Cấm mua";
  return "Chờ thêm";
}

export function OpportunityScanner({
  opportunities,
  selectedSymbol,
  loading,
  onSelectSymbol,
  onRefresh,
}: OpportunityScannerProps) {
  return (
    <section className="bento-card flex flex-col overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-hairline px-5 py-4">
        <h2 className="text-base font-bold text-ink">
          Xếp hạng cơ hội ({opportunities.length} mã)
        </h2>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          aria-label="Quét lại bảng cơ hội cổ phiếu"
          className="botanical-pill-lime action-button disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>Quét lại</span>
        </button>
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-label="Bảng xếp hạng cơ hội cổ phiếu"
        className="table-wrapper max-h-[380px] rounded-none border-0"
      >
        <table className="text-left text-xs">
          <thead>
            <tr className="border-b border-hairline text-[11px] font-semibold text-muted">
              <th scope="col" className="px-4 py-3">
                Mã CP
              </th>
              <th scope="col" className="px-2.5 py-3">
                Sàn
              </th>
              <th scope="col" className="px-2.5 py-3 text-right">
                Giá hiện tại
              </th>
              <th scope="col" className="px-2.5 py-3 text-right">
                1 Lô chẵn (100cp)
              </th>
              <th scope="col" className="px-2.5 py-3 text-right">
                Biến động
              </th>
              <th scope="col" className="px-3 py-3">
                Điểm hội tụ (0–100)
              </th>
              <th scope="col" className="px-2.5 py-3 text-right">
                Xác suất AI
              </th>
              <th scope="col" className="px-2.5 py-3 text-right">
                Lãi/Rủi ro
              </th>
              <th scope="col" className="px-2.5 py-3 text-center">
                Tín hiệu
              </th>
              <th scope="col" className="px-4 py-3 text-center">
                AI Tin tức
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-hairline">
            {opportunities.map((item, idx) => {
              const isSelected = item.symbol === selectedSymbol;
              const isTopHighlight = isSelected || (idx === 0 && !opportunities.some((o) => o.symbol === selectedSymbol));
              const aiDecision = item.ai_analysis?.verdict.decision ?? null;
              const lot100Price = item.entry_price_vnd * 100;
              return (
                <tr
                  key={item.symbol}
                  onClick={() => onSelectSymbol(item.symbol)}
                  className={`cursor-pointer transition-colors ${
                    isTopHighlight ? "editorial-table-row-top" : ""
                  }`}
                >
                  <th
                    scope="row"
                    className="px-4 py-2.5 font-mono font-bold text-ink"
                  >
                    <div className="flex items-center gap-2">
                      <span
                        className={`inline-grid h-5 w-5 flex-none place-items-center rounded-md text-[10px] font-bold ${
                          isTopHighlight
                            ? "bg-[#c5ed82] text-[#1b1f1c]"
                            : "bg-elevated text-muted"
                        }`}
                      >
                        {idx + 1}
                      </span>
                      <span>{item.symbol}</span>
                      <span
                        className={`hidden text-[10px] font-normal xl:inline ${
                          isTopHighlight ? "row-top-muted" : "text-subtle"
                        }`}
                      >
                        {item.sector}
                      </span>
                    </div>
                  </th>
                  <td className={`px-2.5 py-2.5 font-mono text-[11px] ${isTopHighlight ? "row-top-muted" : "text-muted"}`}>
                    {item.exchange}
                  </td>
                  <td className="px-2.5 py-2.5 text-right font-mono font-semibold text-ink tabular-nums">
                    {formatVnd(item.entry_price_vnd)}đ
                  </td>
                  <td className={`px-2.5 py-2.5 text-right font-mono text-[11px] tabular-nums ${isTopHighlight ? "row-top-muted" : "text-muted"}`}>
                    {(lot100Price / 1_000_000).toFixed(2)} tr
                  </td>
                  <td
                    className={`px-2.5 py-2.5 text-right font-mono font-semibold tabular-nums ${
                      isTopHighlight
                        ? "row-top-lime"
                        : item.change_pct > 0
                          ? "text-gain"
                          : item.change_pct < 0
                            ? "text-loss"
                            : "text-muted"
                    }`}
                  >
                    {formatPct(item.change_pct, 2, true)}
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex items-center gap-2.5">
                      <div
                        className={`h-2 w-20 overflow-hidden rounded-full ${
                          isTopHighlight ? "bg-white/20" : "bg-[#e6ebe1]"
                        }`}
                      >
                        <div
                          className={`h-full rounded-full ${
                            isTopHighlight
                              ? "bg-[#c5ed82]"
                              : item.conviction_score >= 70
                                ? "bg-[#2f4f35]"
                                : item.conviction_score >= 55
                                  ? "bg-[#b4781f]"
                                  : "bg-subtle"
                          }`}
                          style={{ width: `${Math.min(100, Math.max(0, item.conviction_score))}%` }}
                        />
                      </div>
                      <span className="font-mono text-xs font-bold tabular-nums">
                        {item.conviction_score.toFixed(1)}
                      </span>
                    </div>
                  </td>
                  <td className={`px-2.5 py-2.5 text-right font-mono tabular-nums ${isTopHighlight ? "row-top-muted" : "text-muted"}`}>
                    {(item.ml_probability * 100).toFixed(0)}%
                  </td>
                  <td className="px-2.5 py-2.5 text-right font-mono tabular-nums">
                    1 : {item.risk_reward_ratio.toFixed(1)}
                  </td>
                  <td className="px-2.5 py-2.5 text-center">
                    <span
                      className={`inline-block rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                        isTopHighlight
                          ? "bg-[#c5ed82] text-[#1b1f1c]"
                          : item.action === "BUY"
                            ? "bg-[#eef5e6] text-gain"
                            : item.action === "HOLD"
                              ? "bg-elevated text-muted"
                              : "bg-loss/10 text-loss"
                      }`}
                    >
                      {actionLabelVi(item.action)}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-center">
                    {aiDecision ? (
                      <span
                        className={`inline-block rounded-full px-2.5 py-0.5 font-mono text-[10px] font-bold ${
                          isTopHighlight
                            ? "bg-white/15 text-white"
                            : aiDecision === "APPROVE"
                              ? "bg-[#2f4f35] text-[#c5ed82]"
                              : aiDecision === "VETO"
                                ? "bg-loss/15 text-loss"
                                : "bg-warn/15 text-warn"
                        }`}
                      >
                        {aiDecisionLabelVi(aiDecision)}
                      </span>
                    ) : (
                      <span className={`font-mono text-[10px] ${isTopHighlight ? "row-top-muted" : "text-subtle"}`}>
                        Chưa quét
                      </span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
