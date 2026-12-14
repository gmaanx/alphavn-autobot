import { useState } from "react";
import { ArrowUpRight } from "lucide-react";

export interface DonutSegment {
  id: string;
  label: string;
  value: number;
  color: string;
  detail?: string;
}

interface DonutRingGaugeProps {
  segments: DonutSegment[];
  centerValue: string;
  centerLabel: string;
  size?: number;
  strokeWidth?: number;
  showLegend?: boolean;
}

export function DonutRingGauge({
  segments,
  centerValue,
  centerLabel,
  size = 96,
  strokeWidth = 10,
  showLegend = true,
}: DonutRingGaugeProps) {
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const safeSegments = segments.filter((s) => Number.isFinite(s.value) && s.value > 0);
  const total = safeSegments.reduce((acc, s) => acc + s.value, 0);
  const radius = (size - strokeWidth - 6) / 2;
  const circumference = 2 * Math.PI * radius;
  const center = size / 2;

  const activeSeg = hoveredId ? safeSegments.find((s) => s.id === hoveredId) ?? null : null;
  const displayValue = activeSeg
    ? `${total > 0 ? Math.round((activeSeg.value / total) * 100) : 0}%`
    : centerValue;
  const displayLabel = activeSeg ? activeSeg.label : centerLabel;

  let cumulativeOffset = 0;

  return (
    <div className="flex flex-wrap items-center gap-4">
      <div
        className="relative flex-none"
        style={{ width: size, height: size }}
        onMouseLeave={() => setHoveredId(null)}
      >
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          className="-rotate-90 overflow-visible"
          role="img"
          aria-label={`${centerLabel}: ${centerValue}`}
        >
          <circle
            cx={center}
            cy={center}
            r={radius}
            fill="none"
            stroke="rgb(var(--hairline))"
            strokeWidth={strokeWidth}
          />
          {total > 0
            ? safeSegments.map((seg) => {
                const frac = seg.value / total;
                const arcLen = Math.max(2, frac * circumference);
                const dashOffset = -cumulativeOffset;
                cumulativeOffset += frac * circumference;
                const isActive = hoveredId === seg.id;
                const isDimmed = hoveredId !== null && hoveredId !== seg.id;
                return (
                  <circle
                    key={seg.id}
                    cx={center}
                    cy={center}
                    r={radius}
                    fill="none"
                    stroke={seg.color}
                    strokeWidth={isActive ? strokeWidth + 2.5 : strokeWidth}
                    strokeDasharray={`${arcLen} ${circumference}`}
                    strokeDashoffset={dashOffset}
                    strokeLinecap={safeSegments.length === 1 ? "round" : "butt"}
                    className="donut-segment cursor-pointer"
                    style={{ opacity: isDimmed ? 0.35 : 1 }}
                    onMouseEnter={() => setHoveredId(seg.id)}
                  />
                );
              })
            : null}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-2 text-center">
          <span className="font-mono text-sm font-bold leading-none text-ink tabular-nums">
            {displayValue}
          </span>
          <span className="mt-0.5 line-clamp-1 text-[10px] text-muted">{displayLabel}</span>
        </div>
      </div>

      {showLegend && safeSegments.length > 0 ? (
        <ul className="min-w-0 flex-1 space-y-1.5 text-xs">
          {safeSegments.map((seg) => {
            const pct = total > 0 ? (seg.value / total) * 100 : 0;
            const isActive = hoveredId === seg.id;
            return (
              <li
                key={seg.id}
                onMouseEnter={() => setHoveredId(seg.id)}
                onMouseLeave={() => setHoveredId(null)}
                className={`flex cursor-pointer items-center justify-between gap-2 rounded-xl px-2 py-1 transition-colors ${
                  isActive ? "bg-elevated" : "hover:bg-elevated"
                }`}
              >
                <span className="flex min-w-0 items-center gap-2">
                  <span
                    className="h-2.5 w-2.5 flex-none rounded-full"
                    style={{ backgroundColor: seg.color }}
                    aria-hidden="true"
                  />
                  <span className="truncate font-medium text-ink">{seg.label}</span>
                </span>
                <span className="flex-none font-mono text-[11px] font-semibold text-muted tabular-nums">
                  {seg.detail ?? `${pct.toFixed(0)}%`}
                </span>
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}

interface CapsuleProgressRowProps {
  label: string;
  pct: number;
  valueText?: string;
  sublabel?: string;
  tone?: "forest" | "matcha" | "warn" | "loss";
}

export function CapsuleProgressRow({
  label,
  pct,
  valueText,
  sublabel,
  tone = "forest",
}: CapsuleProgressRowProps) {
  const clamped = Math.min(100, Math.max(0, Number.isFinite(pct) ? pct : 0));
  return (
    <div className="capsule-progress-item">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-xs font-medium text-ink">{label}</span>
        <span className="font-mono text-xs font-bold text-ink tabular-nums">
          {valueText ?? `${Math.round(clamped)}%`}
        </span>
      </div>
      <div className="capsule-progress-track">
        <div
          className="capsule-progress-fill"
          data-tone={tone}
          style={{ width: `${clamped}%` }}
        />
      </div>
      {sublabel ? <p className="text-[11px] leading-snug text-muted">{sublabel}</p> : null}
    </div>
  );
}

export function CornerArrowButton({
  dark = false,
  onClick,
  ariaLabel,
}: {
  dark?: boolean;
  onClick?: () => void;
  ariaLabel?: string;
}) {
  if (onClick) {
    return (
      <button
        type="button"
        onClick={onClick}
        aria-label={ariaLabel ?? "Open"}
        className="lumin-corner-btn"
        data-dark={dark ? "true" : "false"}
      >
        <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
    );
  }
  return (
    <span className="lumin-corner-btn" data-dark={dark ? "true" : "false"} aria-hidden="true">
      <ArrowUpRight className="h-3.5 w-3.5" />
    </span>
  );
}
