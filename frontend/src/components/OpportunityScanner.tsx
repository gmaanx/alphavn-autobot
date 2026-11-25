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
  if (action === "BUY") return "ĐIỂM MUA";
  if (action === "HOLD") return "THEO DÕI";
  return "ĐỨNG NGOÀI";
}

function aiDecisionLabelVi(dec: string): string {
  if (dec === "APPROVE") return "DUYỆT MUA";
  if (dec === "VETO") return "CẤM MUA";
  return "CHỜ THÊM";
}

export function OpportunityScanner({
  opportunities,
  selectedSymbol,
  loading,
  onSelectSymbol,
  onRefresh,
}: OpportunityScannerProps) {
  return (
    <section className="flex flex-col border border-hairline bg-panel">
      <div className="flex items-center justify-between border-b border-hairline px-3 py-2">
        <div>
          <h2 className="text-xs font-semibold uppercase tracking-wider text-ink">
            3. Bảng Quét &amp; Xếp Hạng Cơ Hội Toàn Sàn ({opportunities.length} Mã Thanh Khoản Cao)
          </h2>
          <p className="text-[11px] text-muted">
            Bấm vào bất kỳ mã nào trong bảng để hệ thống tính toán lại số cổ phiếu &amp; phân tích nến cho ngân sách của bạn.
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          aria-label="Quét lại bảng cơ hội cổ phiếu"
          className="flex items-center gap-1.5 border border-hairline bg-elevated px-2.5 py-1 text-xs text-ink hover:border-subtle disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>Quét Lại</span>
        </button>
      </div>

      <div
        tabIndex={0}
        role="region"
        aria-label="Bảng xếp hạng cơ hội cổ phiếu"
        className="table-wrapper max-h-[340px] border-0"
      >
        <table className="text-left text-xs">
          <thead>
            <tr className="border-b border-hairline text-[10px] uppercase tracking-wider text-muted">
              <th scope="col" className="px-3 py-2 font-medium">
                Mã CP
              </th>
              <th scope="col" className="px-2 py-2 font-medium">
                Sàn
              </th>
              <th scope="col" className="px-2.5 py-2 text-right font-medium">
                Giá Hiện Tại
              </th>
              <th scope="col" className="px-2.5 py-2 text-right font-medium">
                1 Lô Chẵn (100cp)
              </th>
              <th scope="col" className="px-2.5 py-2 text-right font-medium">
                Biến Động
              </th>
              <th scope="col" className="px-3 py-2 font-medium">
                Điểm Hội Tụ (0–100)
              </th>
              <th scope="col" className="px-2.5 py-2 text-right font-medium">
                Xác Suất AI
              </th>
              <th scope="col" className="px-2.5 py-2 text-right font-medium">
                Lãi/Rủi Ro
              </th>
              <th scope="col" className="px-2.5 py-2 text-center font-medium">
                Tín Hiệu
              </th>
              <th scope="col" className="px-3 py-2 text-center font-medium">
                Ý Kiến AI Tin Tức
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-hairline">
            {opportunities.map((item) => {
              const isSelected = item.symbol === selectedSymbol;
              const aiDecision = item.ai_analysis?.verdict.decision ?? null;
              const lot100Price = item.entry_price_vnd * 100;
              return (
                <tr
                  key={item.symbol}
                  onClick={() => onSelectSymbol(item.symbol)}
                  className={`cursor-pointer transition-colors ${
                    isSelected ? "bg-elevated" : ""
                  }`}
                >
                  <th
                    scope="row"
                    className={`px-3 py-2 font-mono font-semibold ${
                      isSelected ? "text-gain" : "text-ink"
                    }`}
                  >
                    <div className="flex items-center gap-1.5">
                      <span>{item.symbol}</span>
                      <span className="hidden text-[10px] font-normal text-subtle xl:inline">
                        {item.sector}
                      </span>
                    </div>
                  </th>
                  <td className="px-2 py-2 font-mono text-[11px] text-muted">{item.exchange}</td>
                  <td className="px-2.5 py-2 text-right font-mono text-ink tabular-nums">
                    {formatVnd(item.entry_price_vnd)}đ
                  </td>
                  <td className="px-2.5 py-2 text-right font-mono text-[11px] text-muted tabular-nums">
                    {(lot100Price / 1_000_000).toFixed(2)} tr
                  </td>
                  <td
                    className={`px-2.5 py-2 text-right font-mono tabular-nums ${
                      item.change_pct > 0
                        ? "text-gain"
                        : item.change_pct < 0
                          ? "text-loss"
                          : "text-muted"
                    }`}
                  >
                    {formatPct(item.change_pct, 2, true)}
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex items-center gap-2">
                      <div className="h-1.5 w-16 overflow-hidden bg-canvas">
                        <div
                          className={`h-full ${
                            item.conviction_score >= 70
                              ? "bg-gain"
                              : item.conviction_score >= 55
                                ? "bg-warn"
                                : "bg-subtle"
                          }`}
                          style={{ width: `${Math.min(100, Math.max(0, item.conviction_score))}%` }}
                        />
                      </div>
                      <span className="font-mono text-xs font-medium text-ink tabular-nums">
                        {item.conviction_score.toFixed(1)}
                      </span>
                    </div>
                  </td>
                  <td className="px-2.5 py-2 text-right font-mono text-muted tabular-nums">
                    {(item.ml_probability * 100).toFixed(0)}%
                  </td>
                  <td className="px-2.5 py-2 text-right font-mono text-ink tabular-nums">
                    1 : {item.risk_reward_ratio.toFixed(1)}
                  </td>
                  <td className="px-2.5 py-2 text-center">
                    <span
                      className={`inline-block border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                        item.action === "BUY"
                          ? "border-gain/40 bg-gain/10 text-gain"
                          : item.action === "HOLD"
                            ? "border-hairline bg-elevated text-muted"
                            : "border-loss/40 bg-loss/10 text-loss"
                      }`}
                    >
                      {actionLabelVi(item.action)}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-center">
                    {aiDecision ? (
                      <span
                        className={`inline-block border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                          aiDecision === "APPROVE"
                            ? "border-gain/40 bg-gain/10 text-gain"
                            : aiDecision === "VETO"
                              ? "border-loss/50 bg-loss/15 text-loss"
                              : "border-warn/50 bg-warn/15 text-warn"
                        }`}
                      >
                        {aiDecisionLabelVi(aiDecision)}
                      </span>
                    ) : (
                      <span className="font-mono text-[10px] text-subtle">Chưa quét</span>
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
