import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search } from "lucide-react";

export interface LuminSelectOption {
  value: string;
  label: string;
  badge?: string;
  subtitle?: string;
}

interface LuminSelectProps {
  id?: string;
  ariaLabel: string;
  value: string;
  options: LuminSelectOption[];
  onChange: (value: string) => void;
  searchable?: boolean;
  searchPlaceholder?: string;
  className?: string;
  align?: "left" | "right";
}

export function LuminSelect({
  id,
  ariaLabel,
  value,
  options,
  onChange,
  searchable = false,
  searchPlaceholder = "Search ticker...",
  className = "",
  align = "left",
}: LuminSelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const selected = useMemo(
    () => options.find((o) => o.value === value) ?? options[0] ?? null,
    [options, value],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) {
      return options;
    }
    return options.filter(
      (o) =>
        o.value.toLowerCase().includes(q) ||
        o.label.toLowerCase().includes(q) ||
        (o.badge ?? "").toLowerCase().includes(q) ||
        (o.subtitle ?? "").toLowerCase().includes(q),
    );
  }, [options, query]);

  useEffect(() => {
    if (!open) {
      setQuery("");
      return;
    }
    if (searchable) {
      window.setTimeout(() => inputRef.current?.focus(), 10);
    }
    const handleOutside = (ev: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(ev.target as Node)) {
        setOpen(false);
      }
    };
    const handleKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open, searchable]);

  return (
    <div ref={containerRef} className={`relative inline-block ${className}`}>
      <button
        id={id}
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((prev) => !prev)}
        className="flex w-full items-center justify-between gap-2 rounded-full border border-hairline bg-panel px-3.5 py-2 text-xs font-semibold text-ink transition-colors hover:bg-elevated"
      >
        <span className="flex min-w-0 items-center gap-2 truncate">
          <span className="truncate">{selected?.label ?? value}</span>
          {selected?.badge ? (
            <span className="rounded-full bg-elevated px-2 py-0.5 font-mono text-[10px] font-semibold text-muted">
              {selected.badge}
            </span>
          ) : null}
        </span>
        <ChevronDown
          className={`h-3.5 w-3.5 flex-none text-muted transition-transform ${open ? "rotate-180" : ""}`}
          aria-hidden="true"
        />
      </button>

      {open ? (
        <div
          role="listbox"
          aria-label={ariaLabel}
          className={`absolute top-full z-50 mt-2 w-64 max-w-[85vw] overflow-hidden rounded-2xl border border-hairline bg-panel p-1.5 shadow-[0_18px_42px_-12px_rgba(0,0,0,0.28)] ${
            align === "right" ? "right-0" : "left-0"
          }`}
        >
          {searchable ? (
            <div className="mb-1.5 flex items-center gap-2 rounded-xl bg-elevated px-2.5 py-1.5">
              <Search className="h-3.5 w-3.5 flex-none text-subtle" aria-hidden="true" />
              <input
                ref={inputRef}
                type="text"
                value={query}
                onChange={(ev) => setQuery(ev.target.value)}
                placeholder={searchPlaceholder}
                className="min-w-0 flex-1 bg-transparent text-xs text-ink outline-none placeholder:text-subtle"
              />
            </div>
          ) : null}

          <div className="max-h-64 overflow-y-auto">
            {filtered.length === 0 ? (
              <div className="px-3 py-4 text-center text-xs text-muted">No matches</div>
            ) : (
              filtered.map((opt) => {
                const isSelected = opt.value === value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    onClick={() => {
                      onChange(opt.value);
                      setOpen(false);
                    }}
                    className={`flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-xs transition-colors ${
                      isSelected
                        ? "bg-[var(--lumin-black)] font-semibold text-white"
                        : "text-ink hover:bg-elevated"
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="truncate font-mono font-semibold">{opt.label}</span>
                      {opt.badge ? (
                        <span
                          className={`rounded-full px-1.5 py-0.5 font-mono text-[10px] ${
                            isSelected
                              ? "bg-[var(--lumin-lime)] text-[var(--lumin-lime-ink)]"
                              : "bg-elevated text-muted"
                          }`}
                        >
                          {opt.badge}
                        </span>
                      ) : null}
                    </span>
                    {isSelected ? (
                      <Check
                        className="h-3.5 w-3.5 flex-none text-[var(--lumin-lime)]"
                        aria-hidden="true"
                      />
                    ) : null}
                  </button>
                );
              })
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
