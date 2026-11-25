export function formatVnd(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  return new Intl.NumberFormat("vi-VN", {
    maximumFractionDigits: 0,
  }).format(Math.round(value));
}

export function formatCompactVnd(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  const absVal = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (absVal >= 1_000_000_000) {
    return `${sign}${(absVal / 1_000_000_000).toFixed(2)} tỷ`;
  }
  if (absVal >= 1_000_000) {
    return `${sign}${(absVal / 1_000_000).toFixed(2)} tr`;
  }
  if (absVal >= 1_000) {
    return `${sign}${Math.round(absVal / 1_000)}K`;
  }
  return `${sign}${formatVnd(absVal)}đ`;
}

export function formatPct(value: number | null | undefined, digits = 2, signed = false): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "—";
  }
  const prefix = signed && value > 0 ? "+" : "";
  return `${prefix}${value.toFixed(digits)}%`;
}

export function formatInt(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return "0";
  }
  return new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 }).format(value);
}
