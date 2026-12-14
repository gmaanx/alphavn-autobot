import { Search } from "lucide-react";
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
  if (!world && !mathReport) {
    return null;
  }

  return (
    <details>
      <summary className="text-xs font-semibold text-ink">
        <span>Quant Factors &amp; Strategy Filters ({best?.symbol ?? "—"})</span>
        <span className="ml-auto font-mono text-[11px] text-muted tabular-nums">
          {world ? `${world.bullish_masters_count}/${world.total_masters}` : "—"} ·{" "}
          {mathReport ? `${mathReport.bullish_formulas_count}/${mathReport.total_formulas}` : "—"}
        </span>
      </summary>

      <div className="space-y-4 p-4 text-xs">
        {world ? (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-ink">
                Strategy Filters ({world.composite_world_score.toFixed(1)}/100)
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <div className="flex items-center gap-1.5 rounded-full border border-hairline bg-elevated px-3 py-1">
                  <Search className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                  <input
                    type="search"
                    aria-label="Search strategy filter"
                    value={masterQuery}
                    onChange={(e) => setMasterQuery(e.target.value)}
                    placeholder="Filter…"
                    className="w-36 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
                  />
                </div>
                <div className="flex rounded-full bg-elevated p-0.5 text-[11px]">
                  {(["ALL", "BULL", "BEAR"] as const).map((f) => (
                    <button
                      key={f}
                      type="button"
                      onClick={() => setMasterSignalFilter(f)}
                      className={`rounded-full px-2.5 py-1 font-semibold transition-colors ${
                        masterSignalFilter === f
                          ? "bg-[var(--lumin-black)] text-[var(--lumin-black-fg)]"
                          : "text-muted hover:text-ink"
                      }`}
                    >
                      {f}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {world.master_votes
                .filter((mv) => {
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
                  const q = masterQuery.trim().toLowerCase();
                  if (!q) return true;
                  return (
                    mv.master_name.toLowerCase().includes(q) ||
                    mv.origin_book_or_school.toLowerCase().includes(q)
                  );
                })
                .slice(0, 18)
                .map((vote) => (
                  <div
                    key={vote.framework_id}
                    className="flex items-center justify-between rounded-xl border border-hairline bg-elevated px-3 py-2"
                  >
                    <span className="truncate font-medium text-ink">{vote.master_name}</span>
                    <span className="ml-2 font-mono text-[11px] font-bold text-gain tabular-nums">
                      {vote.score.toFixed(0)}
                    </span>
                  </div>
                ))}
            </div>
          </div>
        ) : null}

        {mathReport ? (
          <div className="space-y-3 border-t border-hairline pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold text-ink">
                Quant Formulas (PSR {mathReport.probabilistic_sharpe_pct.toFixed(1)}% · Omega{" "}
                {mathReport.omega_ratio.toFixed(2)}x)
              </span>
              <div className="flex items-center gap-1.5 rounded-full border border-hairline bg-elevated px-3 py-1">
                <Search className="h-3.5 w-3.5 text-muted" aria-hidden="true" />
                <input
                  type="search"
                  aria-label="Search formulas"
                  value={formulaQuery}
                  onChange={(e) => setFormulaQuery(e.target.value)}
                  placeholder="Kalman, VPIN…"
                  className="w-36 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {mathReport.formulas
                .filter((fm) => {
                  const fq = formulaQuery.trim().toLowerCase();
                  if (!fq) return true;
                  return (
                    fm.formula_id.toLowerCase().includes(fq) ||
                    fm.citation.toLowerCase().includes(fq)
                  );
                })
                .slice(0, 18)
                .map((fm) => (
                  <div
                    key={fm.formula_id}
                    className="flex items-center justify-between rounded-xl border border-hairline bg-elevated px-3 py-2 font-mono text-[11px]"
                  >
                    <span className="truncate text-ink">
                      {fm.formula_id} · {fm.citation}
                    </span>
                    <span className="ml-2 font-bold text-gain tabular-nums">
                      {fm.score.toFixed(0)}
                    </span>
                  </div>
                ))}
            </div>
          </div>
        ) : null}
      </div>
    </details>
  );
}
