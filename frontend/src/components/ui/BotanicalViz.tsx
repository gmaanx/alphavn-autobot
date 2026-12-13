import { useState, type ReactNode } from "react";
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
  size = 112,
  strokeWidth = 13,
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
            stroke="#e4e9df"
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
                    strokeWidth={isActive ? strokeWidth + 3 : strokeWidth}
                    strokeDasharray={`${arcLen} ${circumference}`}
                    strokeDashoffset={dashOffset}
                    strokeLinecap={safeSegments.length === 1 ? "round" : "butt"}
                    className="donut-segment cursor-pointer"
                    style={{ opacity: isDimmed ? 0.38 : 1 }}
                    onMouseEnter={() => setHoveredId(seg.id)}
                  />
                );
              })
            : null}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-2 text-center">
          <span className="font-mono text-base font-bold leading-none text-ink tabular-nums">
            {displayValue}
          </span>
          <span className="mt-1 line-clamp-1 text-[10px] font-medium text-muted">
            {displayLabel}
          </span>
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
                className={`flex cursor-pointer items-center justify-between gap-2 rounded-lg px-2 py-1 transition-colors ${
                  isActive ? "bg-[#ebf2e4]" : "hover:bg-[#f4f6f2]"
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
        <span className="text-xs font-semibold text-ink">{label}</span>
        <span className="font-mono text-sm font-bold text-ink tabular-nums">
          {valueText ?? `${Math.round(clamped)}%`}
        </span>
      </div>
      <div className="flex items-center gap-2.5">
        <div className="capsule-progress-track">
          <div
            className="capsule-progress-fill"
            data-tone={tone}
            style={{ width: `${clamped}%` }}
          />
        </div>
      </div>
      {sublabel ? <p className="text-[11px] leading-snug text-muted">{sublabel}</p> : null}
    </div>
  );
}

export function CornerArrowBadge({
  variant = "lime",
}: {
  variant?: "lime" | "forest";
}) {
  return (
    <span className="corner-arrow-badge" data-variant={variant} aria-hidden="true">
      <ArrowUpRight />
    </span>
  );
}

export interface RoadmapStepItem {
  id: string;
  tag: string;
  title: string;
  subtitle: string;
  icon: ReactNode;
  active?: boolean;
}

export function BotanicalRoadmap({ steps }: { steps: RoadmapStepItem[] }) {
  return (
    <div className="roadmap-pipeline" role="list" aria-label="Quy trình giao dịch tự động 4 bước">
      {steps.map((step) => (
        <div key={step.id} role="listitem" className="roadmap-step">
          <span className="roadmap-node" data-active={step.active ? "true" : "false"} aria-hidden="true">
            {step.icon}
          </span>
          <span className="font-mono text-[10px] font-bold uppercase tracking-wider text-gain">
            {step.tag}
          </span>
          <strong className="text-xs font-semibold text-ink">{step.title}</strong>
          <span className="text-[11px] leading-snug text-muted">{step.subtitle}</span>
        </div>
      ))}
    </div>
  );
}

export interface StatDividerItem {
  id: string;
  icon: ReactNode;
  value: string;
  label: string;
  sublabel?: string;
}

export function StatDividerStrip({ items }: { items: StatDividerItem[] }) {
  return (
    <div className="kpi-divider-strip">
      {items.map((item) => (
        <div key={item.id} className="kpi-divider-cell">
          <span className="kpi-divider-icon" aria-hidden="true">
            {item.icon}
          </span>
          <div className="mt-0.5 font-mono text-base font-bold tracking-tight text-ink tabular-nums">
            {item.value}
          </div>
          <div className="text-xs font-semibold text-ink">{item.label}</div>
          {item.sublabel ? <div className="text-[11px] text-muted">{item.sublabel}</div> : null}
        </div>
      ))}
    </div>
  );
}
