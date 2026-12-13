import { Award, BookOpen, Search } from "lucide-react";
import type {
  FinalOrderDecision,
  QuantitativeMathReport,
  WorldKnowledgeSynthesis,
} from "../../types/terminal";

interface LegendsAndMathVaultDrawerProps {
  best: FinalOrderDecision | null;
  world: WorldKnowledgeSynthesis | null;
  mathReport: QuantitativeMathReport | null;
  masterQuery: string;
  masterSignalFilter: "ALL" | "BULL" | "BEAR";
  formulaQuery: string;
  setMasterQuery: (val: string) => void;
  setMasterSignalFilter: (val: "ALL" | "BULL" | "BEAR") => void;
  setFormulaQuery: (val: string) => void;
}

export function LegendsAndMathVaultDrawer({
  best,
  world,
  mathReport,
  masterQuery,
  masterSignalFilter,
  formulaQuery,
  setMasterQuery,
  setMasterSignalFilter,
  setFormulaQuery,
}: LegendsAndMathVaultDrawerProps) {
  return (
    <>
        {(world || mathReport) ? (
          <details>
            <summary className="text-xs font-semibold text-ink">
              <span className="font-bold text-ink">
                Bộ lọc chiến lược &amp; Chỉ số định lượng ({best?.symbol ?? "—"})
              </span>
              <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                {world ? `${world.bullish_masters_count}/${world.total_masters} bộ lọc` : ""} · {mathReport ? `${mathReport.bullish_formulas_count}/${mathReport.total_formulas} chỉ số` : ""}
              </span>
            </summary>

            <div className="space-y-4 p-4 text-xs">
              {world ? (
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
                    <div className="flex items-center gap-1.5 font-bold text-ink">
                      <Award className="h-4 w-4 text-gain" aria-hidden="true" />
                      <span>Hội Đồng {world.total_masters} Huyền Thoại Thế Giới ({world.composite_world_score.toFixed(1)}/100đ)</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="flex items-center gap-1.5 border border-hairline bg-canvas px-2.5 py-1">
                        <Search className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                        <label htmlFor="legend-search-input" className="sr-only">
                          Tìm tên huyền thoại
                        </label>
                        <input
                          id="legend-search-input"
                          type="search"
                          value={masterQuery}
                          onChange={(e) => setMasterQuery(e.target.value)}
                          placeholder="Tìm huyền thoại (Simons, Livermore...)"
                          className="w-48 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
                        />
                      </div>
                      <select
                        aria-label="Lọc tín hiệu huyền thoại"
                        value={masterSignalFilter}
                        onChange={(e) => setMasterSignalFilter(e.target.value as "ALL" | "BULL" | "BEAR")}
                        className="border border-hairline bg-canvas px-2.5 py-1 text-xs text-ink"
                      >
                        <option value="ALL">Tất cả ({world.total_masters})</option>
                        <option value="BULL">Ủng hộ mua ({world.bullish_masters_count})</option>
                        <option value="BEAR">Cảnh báo tránh ({world.bearish_masters_count})</option>
                      </select>
                    </div>
                  </div>

                  <div className="quant-accordion">
                    {(world.school_summaries && world.school_summaries.length > 0
                      ? world.school_summaries
                      : [
                          {
                            school_code: "SCH_ALL",
                            school_name_vi: "Hội đồng Huyền thoại Thế giới",
                            master_count: world.master_votes.length,
                            avg_score: world.composite_world_score,
                            bullish_count: world.bullish_masters_count,
                            bearish_count: world.bearish_masters_count,
                          },
                        ]
                    ).map((sch, schIdx) => {
                      const qNorm = masterQuery.trim().toLowerCase();
                      const schoolVotes = world.master_votes.filter((mv) => {
                        const matchSchool =
                          sch.school_code === "SCH_ALL" || (mv.school_vi ?? "") === sch.school_name_vi;
                        if (!matchSchool) return false;
                        if (
                          masterSignalFilter === "BULL" &&
                          mv.signal !== "MUA_MANH" &&
                          mv.signal !== "UNG_HO_MUA"
                        ) {
                          return false;
                        }
                        if (masterSignalFilter === "BEAR" && mv.signal !== "CANH_BAO_BAN") {
                          return false;
                        }
                        if (!qNorm) return true;
                        return (
                          mv.master_name.toLowerCase().includes(qNorm) ||
                          mv.origin_book_or_school.toLowerCase().includes(qNorm) ||
                          mv.finding_vi.toLowerCase().includes(qNorm)
                        );
                      });
                      if (schoolVotes.length === 0) {
                        return null;
                      }
                      return (
                        <details
                          key={sch.school_code}
                          open={schIdx === 0 || qNorm.length > 0 || masterSignalFilter !== "ALL"}
                        >
                          <summary className="text-xs font-semibold text-ink">
                            <span className="font-bold text-ink">{sch.school_name_vi}</span>
                            <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                              {sch.bullish_count}/{sch.master_count} Ủng hộ · TB {sch.avg_score.toFixed(1)}
                            </span>
                          </summary>
                          <div className="grid grid-cols-1 gap-2 border-t border-hairline p-3 md:grid-cols-2 lg:grid-cols-3">
                            {schoolVotes.map((vote) => (
                              <div
                                key={vote.framework_id}
                                className="deferred-quant-card flex flex-col justify-between border border-hairline bg-panel p-2.5 text-xs"
                              >
                                <div>
                                  <div className="flex items-start justify-between gap-2">
                                    <span className="font-bold text-ink">{vote.master_name}</span>
                                    <span className="font-mono text-[10px] font-bold text-gain tabular-nums">
                                      {vote.score.toFixed(0)}đ
                                    </span>
                                  </div>
                                  <p className="mt-1 text-ink">{vote.finding_vi}</p>
                                </div>
                                <div className="mt-2 flex items-start gap-1 border-t border-hairline pt-1.5 text-[11px] text-muted">
                                  <BookOpen className="mt-0.5 h-3 w-3 flex-none text-gain" aria-hidden="true" />
                                  <span>{vote.core_lesson_vi}</span>
                                </div>
                              </div>
                            ))}
                          </div>
                        </details>
                      );
                    })}
                  </div>
                </div>
              ) : null}

              {mathReport ? (
                <div className="border-t border-hairline pt-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 pb-2">
                    <span className="font-bold text-ink">
                      Hệ Thống {mathReport.total_formulas} Công Thức Toán Định Lượng (PSR {mathReport.probabilistic_sharpe_pct.toFixed(1)}% · Omega {mathReport.omega_ratio.toFixed(2)}x)
                    </span>
                    <div className="flex items-center gap-1.5 border border-hairline bg-canvas px-2.5 py-1">
                      <Search className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                      <label htmlFor="formula-search-input" className="sr-only">
                        Tìm công thức toán học
                      </label>
                      <input
                        id="formula-search-input"
                        type="search"
                        value={formulaQuery}
                        onChange={(e) => setFormulaQuery(e.target.value)}
                        placeholder="Tìm công thức (Kalman, VPIN, Hawkes...)"
                        className="w-52 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
                      />
                    </div>
                  </div>

                  <div className="quant-accordion">
                    {mathReport.domain_summaries.map((dom, domIdx) => {
                      const fq = formulaQuery.trim().toLowerCase();
                      const domFormulas = mathReport.formulas.filter((fm) => {
                        if (fm.domain_vi !== dom.domain_name_vi) return false;
                        if (!fq) return true;
                        return (
                          fm.formula_id.toLowerCase().includes(fq) ||
                          fm.name_vi.toLowerCase().includes(fq) ||
                          fm.citation.toLowerCase().includes(fq)
                        );
                      });
                      if (domFormulas.length === 0) {
                        return null;
                      }
                      return (
                        <details key={dom.domain_code} open={domIdx === 0 || fq.length > 0}>
                          <summary className="text-xs font-semibold text-ink">
                            <span className="font-bold text-ink">{dom.domain_name_vi}</span>
                            <span className="ml-auto font-mono text-[11px] text-gain tabular-nums">
                              {dom.bullish_count}/{dom.formula_count} Tích cực · TB {dom.avg_score.toFixed(1)}
                            </span>
                          </summary>
                          <div className="grid grid-cols-1 gap-2 border-t border-hairline p-3 md:grid-cols-2 lg:grid-cols-3">
                            {domFormulas.map((fm) => (
                              <div
                                key={fm.formula_id}
                                className="flex flex-col justify-between border border-hairline bg-panel p-2.5 text-xs"
                              >
                                <div className="flex items-start justify-between gap-2">
                                  <span className="font-semibold text-ink">
                                    <span className="font-mono text-gain">{fm.formula_id}</span> · {fm.name_vi}
                                  </span>
                                  <span className="font-mono text-[10px] font-bold text-gain tabular-nums">
                                    {fm.score.toFixed(1)}/100
                                  </span>
                                </div>
                                <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-subtle tabular-nums">
                                  <span>{fm.citation}</span>
                                  <span className="text-ink">= {fm.raw_value}</span>
                                </div>
                              </div>
                            ))}
                          </div>
                        </details>
                      );
                    })}
                  </div>
                </div>
              ) : null}
            </div>
          </details>
        ) : null}
    </>
  );
}
