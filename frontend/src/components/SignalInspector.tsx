import { AlertTriangle, BrainCircuit, Check, ExternalLink, RefreshCw, X } from "lucide-react";
import type { AIAnalysisEnvelope, AlphaSignal, TradeProposal } from "../types/terminal";
import { formatInt, formatVnd } from "../utils/format";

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
      <aside className="flex h-full flex-col justify-center border border-hairline bg-panel p-6 text-center text-xs text-muted">
        Chọn một mã cổ phiếu ở bảng bên trái để soi chi tiết trọng số kỹ thuật và phân tích tin tức AI.
      </aside>
    );
  }

  const verdict = aiAnalysis?.verdict ?? null;

  return (
    <aside className="flex flex-col gap-3">
      <section className="border border-hairline bg-panel p-3.5">
        <div className="flex items-center justify-between gap-2 border-b border-hairline pb-2.5">
          <div className="flex items-center gap-1.5">
            <BrainCircuit className="h-4 w-4 text-gain" aria-hidden="true" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-ink">
              AI Đọc Báo &amp; Kiểm Duyệt Tin Xấu
            </h3>
          </div>
          <button
            type="button"
            onClick={() => onRunDeepAi(true)}
            disabled={aiLoading}
            className="flex items-center gap-1 border border-gain/40 bg-gain/10 px-2 py-1 text-[11px] font-medium text-gain hover:bg-gain/20 disabled:opacity-50"
          >
            <RefreshCw
              className={`h-3 w-3 ${aiLoading ? "animate-spin" : ""}`}
              aria-hidden="true"
            />
            <span>{verdict ? "Quét Lại Tin AI" : "Bấm Phân Tích Tin AI"}</span>
          </button>
        </div>

        {verdict && aiAnalysis ? (
          <div className="mt-3 space-y-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span
                  className={`border px-2 py-0.5 font-mono text-[11px] font-bold ${
                    verdict.decision === "APPROVE"
                      ? "border-gain/50 bg-gain/15 text-gain"
                      : verdict.decision === "VETO"
                        ? "border-loss/60 bg-loss/20 text-loss"
                        : "border-warn/50 bg-warn/15 text-warn"
                  }`}
                >
                  {verdict.decision === "APPROVE"
                    ? "DUYỆT MUA"
                    : verdict.decision === "VETO"
                      ? "PHỦ QUYẾT (TRÁNH)"
                      : "CHỜ QUAN SÁT"}
                </span>
                <span className="font-mono text-[11px] text-ink tabular-nums">
                  Độ tự tin {verdict.ai_confidence}%
                </span>
              </div>
              <div className="font-mono text-[10px] text-subtle tabular-nums">
                {aiAnalysis.provider} · {aiAnalysis.latency_ms.toFixed(0)}ms{" "}
                {aiAnalysis.cached ? "· ĐỆM" : "· MỚI"}
              </div>
            </div>

            <p className="border-l-2 border-hairline pl-2.5 text-[11px] leading-relaxed text-ink">
              {verdict.catalyst_summary}
            </p>

            <div className="space-y-1">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-gain">
                Luận Điểm Hỗ Trợ Tăng Giá
              </div>
              <ul className="space-y-1 text-[11px] text-muted">
                {verdict.bull_thesis.map((pt, idx) => (
                  <li key={idx} className="flex items-start gap-1.5">
                    <span className="mt-1 h-1.5 w-1.5 flex-none bg-gain" />
                    <span>{pt}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="space-y-1">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-loss">
                Rủi Ro Cảnh Báo Cần Tránh
              </div>
              <ul className="space-y-1 text-[11px] text-muted">
                {verdict.risk_red_flags.map((flag, idx) => (
                  <li key={idx} className="flex items-start gap-1.5">
                    <span className="mt-1 h-1.5 w-1.5 flex-none bg-loss" />
                    <span>{flag}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="border border-hairline bg-canvas p-2 text-[11px] text-muted">
              <span className="font-semibold text-ink">Hướng dẫn hành động: </span>
              {verdict.execution_note}
            </div>

            {aiAnalysis.news_sources.length > 0 ? (
              <div className="border-t border-hairline pt-2">
                <div className="mb-1 text-[10px] uppercase tracking-wider text-subtle">
                  Nguồn Tin Tài Chính Việt Nam ({aiAnalysis.news_sources.length})
                </div>
                <ul className="space-y-1 text-[11px]">
                  {aiAnalysis.news_sources.slice(0, 3).map((n, idx) => (
                    <li key={idx} className="flex items-start justify-between gap-2 text-muted">
                      <span className="line-clamp-1">
                        [{n.source}] {n.title}
                      </span>
                      {n.url ? (
                        <a
                          href={n.url}
                          target="_blank"
                          rel="noreferrer"
                          aria-label={`Mở bài báo ${n.title}`}
                          className="flex-none text-subtle hover:text-ink"
                        >
                          <ExternalLink className="h-3 w-3" aria-hidden="true" />
                        </a>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        ) : (
          <p className="mt-2.5 text-[11px] leading-relaxed text-muted">
            Bấm nút &ldquo;Bấm Phân Tích Tin AI&rdquo; ở góc trên để AI tự động quét tin tức báo chí tài chính Việt Nam (CafeF, VnExpress) xem mã {signal.symbol} có phốt phát hành thêm, pha loãng hay tin xấu gì không.
          </p>
        )}
      </section>

      <section className="border border-hairline bg-panel p-3.5">
        <div className="flex items-center justify-between border-b border-hairline pb-2">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-ink">
            6 Tiêu Chí Chấm Điểm Kỹ Thuật ({signal.symbol})
          </h3>
          <span className="font-mono text-xs font-bold text-ink tabular-nums">
            {signal.conviction_score.toFixed(1)}/100
          </span>
        </div>

        <div className="mt-2.5 space-y-2.5">
          {signal.factor_breakdown.map((f) => (
            <div key={f.factor_key} className="text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-ink">{f.label}</span>
                <span className="font-mono text-[11px] text-muted tabular-nums">
                  {f.normalized_score.toFixed(0)}/100
                </span>
              </div>
              <div className="mt-1 h-1.5 w-full bg-canvas">
                <div
                  className={`h-full ${
                    f.normalized_score >= 62
                      ? "bg-gain"
                      : f.normalized_score >= 45
                        ? "bg-warn"
                        : "bg-loss"
                  }`}
                  style={{ width: `${Math.min(100, Math.max(0, f.normalized_score))}%` }}
                />
              </div>
              <p className="mt-0.5 text-[10px] text-subtle">{f.rationale}</p>
            </div>
          ))}
        </div>

        <div className="mt-3 border-t border-hairline pt-2.5">
          <button
            type="button"
            onClick={onStageProposal}
            className="w-full border border-hairline bg-elevated px-3 py-1.5 text-[11px] font-medium text-ink hover:border-gain/50 hover:text-gain"
          >
            Tạo Đề Xuất Chờ Duyệt (Theo chuẩn rủi ro 1.5% Ví)
          </button>
        </div>
      </section>

      {activeProposals.length > 0 ? (
        <section className="border border-hairline bg-panel p-3.5">
          <h3 className="border-b border-hairline pb-2 text-xs font-semibold uppercase tracking-wider text-ink">
            Đề Xuất Lệnh Đang Chờ Bạn Duyệt ({activeProposals.length})
          </h3>
          <div className="mt-2.5 space-y-2.5">
            {activeProposals.map((prop) => (
              <div key={prop.proposal_id} className="border border-hairline bg-canvas p-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-bold text-ink">
                    MUA {formatInt(prop.quantity)} cp {prop.symbol}
                  </span>
                  <span className="font-mono text-ink tabular-nums">
                    @ {formatVnd(prop.entry_price_vnd)}đ
                  </span>
                </div>
                {prop.status === "VETOED_DOWNGRADED" ? (
                  <div className="mt-1.5 flex items-center gap-1.5 border border-warn/50 bg-warn/15 px-2 py-1 text-[10px] font-medium text-warn">
                    <AlertTriangle className="h-3.5 w-3.5 flex-none" aria-hidden="true" />
                    <span>CẢNH BÁO AI PHỦ QUYẾT — Hãy cân nhắc kỹ trước khi duyệt!</span>
                  </div>
                ) : null}
                <div className="mt-1.5 flex items-center justify-between font-mono text-[10px] text-muted tabular-nums">
                  <span>Cắt lỗ {formatVnd(prop.stop_loss_vnd)}đ</span>
                  <span>Chốt lời {formatVnd(prop.take_profit_vnd)}đ</span>
                </div>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => onApproveProposal(prop.proposal_id)}
                    className="flex items-center justify-center gap-1 border border-gain/50 bg-gain/15 py-1 font-mono text-[11px] font-semibold text-gain hover:bg-gain/25"
                  >
                    <Check className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Duyệt Khớp</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onRejectProposal(prop.proposal_id)}
                    className="flex items-center justify-center gap-1 border border-loss/50 bg-loss/15 py-1 font-mono text-[11px] font-semibold text-loss hover:bg-loss/25"
                  >
                    <X className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Hủy Bỏ</span>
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
