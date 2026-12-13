import { AlertTriangle, BrainCircuit, Check, ExternalLink, RefreshCw, X } from "lucide-react";
import type { AIAnalysisEnvelope, AlphaSignal, TradeProposal } from "../types/terminal";
import { formatInt, formatVnd } from "../utils/format";
import { CapsuleProgressRow, DonutRingGauge } from "./ui/BotanicalViz";

interface SignalInspectorProps {
  signal: AlphaSignal | null;
  aiAnalysis: AIAnalysisEnvelope | null;
  aiLoading: boolean;
  proposals: TradeProposal[];
  onRunDeepAi: (forceRefresh: boolean) => void;
  onStageProposal: () => void;
  onApproveProposal: (proposalId: string) => void;
  onRejectProposal: (proposalId: string) => void;
}

export function SignalInspector({
  signal,
  aiAnalysis,
  aiLoading,
  proposals,
  onRunDeepAi,
  onStageProposal,
  onApproveProposal,
  onRejectProposal,
}: SignalInspectorProps) {
  const activeProposals = proposals.filter(
    (p) => p.status === "PENDING" || p.status === "VETOED_DOWNGRADED",
  );

  if (!signal) {
    return (
      <aside className="bento-card flex h-full flex-col justify-center p-6 text-center text-xs text-muted">
        Chọn một mã cổ phiếu ở bảng bên trái để soi chi tiết trọng số kỹ thuật và phân tích tin tức AI.
      </aside>
    );
  }

  const verdict = aiAnalysis?.verdict ?? null;
  const scoreVal = Math.min(100, Math.max(0, signal.conviction_score));

  return (
    <aside className="flex flex-col gap-3.5">
      <section className="bento-card p-4">
        <div className="flex items-center justify-between gap-2 border-b border-hairline pb-3">
          <div className="flex items-center gap-2">
            <span className="kpi-divider-icon">
              <BrainCircuit className="h-4 w-4" aria-hidden="true" />
            </span>
            <h3 className="text-sm font-bold text-ink">AI đọc báo &amp; duyệt tin</h3>
          </div>
          <button
            type="button"
            onClick={() => onRunDeepAi(true)}
            disabled={aiLoading}
            className="botanical-pill-lime action-button whitespace-nowrap px-3 py-1 text-[11px] disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3 w-3 ${aiLoading ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>{verdict ? "Quét lại" : "Quét tin AI"}</span>
          </button>
        </div>

        {verdict && aiAnalysis ? (
          <div className="mt-3 space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span
                  className={`rounded-full px-3 py-0.5 font-mono text-[11px] font-bold ${
                    verdict.decision === "APPROVE"
                      ? "bg-[#2f4f35] text-[#c5ed82]"
                      : verdict.decision === "VETO"
                        ? "bg-loss/15 text-loss"
                        : "bg-warn/15 text-warn"
                  }`}
                >
                  {verdict.decision === "APPROVE"
                    ? "Duyệt mua"
                    : verdict.decision === "VETO"
                      ? "Phủ quyết"
                      : "Chờ quan sát"}
                </span>
                <span className="font-mono text-[11px] font-semibold text-ink tabular-nums">
                  Tin cậy {verdict.ai_confidence}%
                </span>
              </div>
              <div className="font-mono text-[10px] text-subtle tabular-nums">
                {aiAnalysis.provider} · {aiAnalysis.latency_ms.toFixed(0)}ms
              </div>
            </div>

            <p className="rounded-xl bg-elevated p-3 text-[11px] leading-relaxed text-ink">
              {verdict.catalyst_summary}
            </p>

            <div className="space-y-1.5">
              <div className="text-[11px] font-bold text-gain">Luận điểm hỗ trợ tăng giá</div>
              <ul className="space-y-1.5 text-[11px] text-muted">
                {verdict.bull_thesis.map((pt, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="mt-1.5 h-1.5 w-1.5 flex-none rounded-full bg-gain" />
                    <span>{pt}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="space-y-1.5">
              <div className="text-[11px] font-bold text-loss">Rủi ro cảnh báo cần tránh</div>
              <ul className="space-y-1.5 text-[11px] text-muted">
                {verdict.risk_red_flags.map((flag, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="mt-1.5 h-1.5 w-1.5 flex-none rounded-full bg-loss" />
                    <span>{flag}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-hairline bg-elevated p-2.5 text-[11px] text-muted">
              <span className="font-semibold text-ink">Hành động: </span>
              {verdict.execution_note}
            </div>

            {aiAnalysis.news_sources.length > 0 ? (
              <div className="border-t border-hairline pt-2.5">
                <div className="mb-1.5 text-[10px] font-semibold text-subtle">
                  Nguồn tin tài chính Việt Nam ({aiAnalysis.news_sources.length})
                </div>
                <ul className="space-y-1.5 text-[11px]">
                  {aiAnalysis.news_sources.slice(0, 3).map((n, idx) => (
                    <li
                      key={idx}
                      className="flex items-start justify-between gap-2 rounded-lg px-2 py-1 text-muted transition-colors hover:bg-elevated hover:text-ink"
                    >
                      <span className="line-clamp-1">
                        [{n.source}] {n.title}
                      </span>
                      {n.url ? (
                        <a
                          href={n.url}
                          target="_blank"
                          rel="noreferrer"
                          aria-label={`Mở bài báo ${n.title}`}
                          className="flex-none text-gain hover:text-ink"
                        >
                          <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                        </a>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        ) : (
          <p className="mt-3 rounded-xl bg-elevated p-3 text-[11px] text-muted">
            Chưa có dữ liệu tin tức cho {signal.symbol}. Bấm &ldquo;Quét tin AI&rdquo; để tổng hợp tin mới nhất.
          </p>
        )}
      </section>

      <section className="bento-card p-4">
        <div className="flex items-center justify-between gap-3 border-b border-hairline pb-3">
          <h3 className="text-sm font-bold text-ink">KPI kỹ thuật ({signal.symbol})</h3>
          <DonutRingGauge
            segments={[
              {
                id: "score",
                label: "Điểm hội tụ",
                value: scoreVal,
                color: scoreVal >= 65 ? "#2f4f35" : scoreVal >= 50 ? "#b4781f" : "#b84a42",
              },
            ]}
            centerValue={`${scoreVal.toFixed(0)}`}
            centerLabel="/100"
            size={68}
            strokeWidth={8}
            showLegend={false}
          />
        </div>

        <div className="mt-3 space-y-2">
          {signal.factor_breakdown.map((f) => {
            const tone =
              f.normalized_score >= 70
                ? "forest"
                : f.normalized_score >= 55
                  ? "matcha"
                  : f.normalized_score >= 45
                    ? "warn"
                    : "loss";
            return (
              <CapsuleProgressRow
                key={f.factor_key}
                label={f.label}
                pct={f.normalized_score}
                valueText={`${f.normalized_score.toFixed(0)}%`}
                sublabel={f.rationale}
                tone={tone}
              />
            );
          })}
        </div>

        <div className="mt-4 border-t border-hairline pt-3">
          <button
            type="button"
            onClick={onStageProposal}
            className="botanical-pill-cta action-button w-full py-2.5 text-xs"
          >
            Tạo đề xuất chờ duyệt (Chuẩn rủi ro 1.5% ví)
          </button>
        </div>
      </section>

      {activeProposals.length > 0 ? (
        <section className="bento-card p-4">
          <h3 className="border-b border-hairline pb-2.5 text-sm font-bold text-ink">
            Đề xuất lệnh chờ duyệt ({activeProposals.length})
          </h3>
          <div className="mt-3 space-y-2.5">
            {activeProposals.map((prop) => (
              <div key={prop.proposal_id} className="bento-inner p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-ink">
                    MUA {formatInt(prop.quantity)} cp {prop.symbol}
                  </span>
                  <span className="font-mono font-semibold text-ink tabular-nums">
                    @ {formatVnd(prop.entry_price_vnd)}đ
                  </span>
                </div>
                {prop.status === "VETOED_DOWNGRADED" ? (
                  <div className="mt-2 flex items-center gap-1.5 rounded-xl border border-warn/45 bg-warn/10 px-2.5 py-1.5 text-[10px] font-medium text-warn">
                    <AlertTriangle className="h-3.5 w-3.5 flex-none" aria-hidden="true" />
                    <span>Cảnh báo AI phủ quyết — Hãy cân nhắc kỹ trước khi duyệt.</span>
                  </div>
                ) : null}
                <div className="mt-2 flex items-center justify-between font-mono text-[10px] text-muted tabular-nums">
                  <span>Cắt lỗ {formatVnd(prop.stop_loss_vnd)}đ</span>
                  <span>Chốt lời {formatVnd(prop.take_profit_vnd)}đ</span>
                </div>
                <div className="mt-2.5 grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => onApproveProposal(prop.proposal_id)}
                    className="botanical-pill-cta action-button py-1.5 text-[11px]"
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Duyệt khớp</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onRejectProposal(prop.proposal_id)}
                    className="flex items-center justify-center gap-1 rounded-full border border-loss/45 bg-loss/10 py-1.5 font-mono text-[11px] font-semibold text-loss hover:bg-loss/20"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Hủy bỏ</span>
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      ) : null}
    </aside>
  );
}
