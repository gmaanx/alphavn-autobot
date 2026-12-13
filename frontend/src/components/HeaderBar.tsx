import {
  Activity,
  Bot,
  ChartNoAxesCombined,
  Clock,
  KeyRound,
  Layers,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import type {
  BrokerMode,
  DNSEConnectionStatus,
  LiveAutoBotStatus,
  PortfolioSummary,
  ReplayStatus,
  WorkspaceId,
} from "../types/terminal";
import { formatCompactVnd, formatPct, formatVnd } from "../utils/format";
import { CornerArrowBadge, DonutRingGauge } from "./ui/BotanicalViz";

interface HeaderBarProps {
  activeWorkspace: WorkspaceId;
  onSelectWorkspace: (ws: WorkspaceId) => void;
  brokerMode: BrokerMode;
  dnseStatus: DNSEConnectionStatus | null;
  autoBotStatus: LiveAutoBotStatus | null;
  portfolio: PortfolioSummary | null;
  replay: ReplayStatus | null;
  wsConnected: boolean;
  pendingProposalsCount: number;
  onSwitchBrokerMode: (mode: BrokerMode) => void;
  onOpenKillDialog: () => void;
}

const WORKSPACE_TABS: Array<{ id: WorkspaceId; label: string }> = [
  { id: "beginner", label: "Tổng quan" },
  { id: "terminal", label: "Biểu đồ & Săn kèo" },
  { id: "quantlab", label: "Kiểm định" },
  { id: "execution", label: "Tài khoản & lệnh" },
];

export function HeaderBar({
  activeWorkspace,
  onSelectWorkspace,
  brokerMode,
  dnseStatus,
  autoBotStatus,
  portfolio,
  replay,
  wsConnected,
  pendingProposalsCount,
  onSwitchBrokerMode,
  onOpenKillDialog,
}: HeaderBarProps) {
  const killActive = portfolio?.kill_switch_active ?? false;
  const pnlVnd = portfolio?.unrealized_pnl_vnd ?? 0;
  const inReplay = Boolean(replay && (replay.running || replay.paused));
  const isLiveMode = brokerMode === "DNSE_LIGHTSPEED_V2" && !inReplay;
  const otpUnlocked = Boolean(dnseStatus?.trading_token_active);
  const overviewActive = activeWorkspace === "beginner";
  const pnlTone = pnlVnd > 0 ? "text-gain" : pnlVnd < 0 ? "text-loss" : "text-muted";
  const cash = portfolio ? `${formatVnd(portfolio.cash_vnd)} ₫` : "—";
  const nav = portfolio ? `${formatVnd(portfolio.nav_vnd)} ₫` : "—";
  const pnlPctText = portfolio ? formatPct(portfolio.unrealized_pnl_pct, 2, true) : "—";
  const pnlVndText = portfolio
    ? `${pnlVnd >= 0 ? "+" : ""}${formatVnd(pnlVnd)} ₫`
    : "—";

  const exposurePct = Math.min(100, Math.max(0, portfolio?.total_exposure_pct ?? 0));
  const cashPct = Math.max(0, 100 - exposurePct);
  const topHolding = portfolio?.holdings?.[0];
  const allocationSegments = [
    {
      id: "equity",
      label: topHolding ? `Cổ phiếu ${topHolding.symbol}` : "Cổ phiếu nắm giữ",
      value: Math.max(0.5, exposurePct),
      color: "#2f4f35",
      detail: `${exposurePct.toFixed(1)}%`,
    },
    {
      id: "cash",
      label: "Tiền mặt khả dụng",
      value: Math.max(0.5, cashPct),
      color: "#a5d672",
      detail: `${cashPct.toFixed(1)}%`,
    },
  ];

  return (
    <>
      <header className="terminal-header safe-top-bar sticky top-0 z-30">
        <div className="terminal-frame">
          <div className="terminal-masthead">
            <div className="terminal-identity">
              <div className="terminal-wordmark">
                <span className="terminal-mark">
                  <ChartNoAxesCombined aria-hidden="true" />
                </span>
                <span>AlphaVN</span>
              </div>
              <button
                type="button"
                onClick={() =>
                  onSwitchBrokerMode(isLiveMode ? "PAPER" : "DNSE_LIGHTSPEED_V2")
                }
                title="Chuyển giữa tài khoản thật Entrade X và tài khoản mô phỏng"
                className="terminal-mode action-button"
                data-live={isLiveMode}
              >
                {isLiveMode ? "Tiền thật · Entrade X" : "Mô phỏng"}
              </button>
            </div>

            <div className="terminal-statuses">
              {replay && inReplay ? (
                <span className="terminal-status" data-tone="warn">
                  <Activity aria-hidden="true" />
                  {replay.symbol} {replay.timeframe} ({replay.cursor_index}/{replay.total_bars})
                </span>
              ) : null}
              {isLiveMode ? (
                <>
                  <span className="terminal-status" data-tone={autoBotStatus?.enabled ? "gain" : undefined}>
                    <Bot aria-hidden="true" />
                    {autoBotStatus?.enabled ? "Robot đang chạy" : "Robot tạm dừng"}
                  </span>
                  <span className="terminal-status" data-tone={otpUnlocked ? "gain" : "warn"}>
                    <KeyRound aria-hidden="true" />
                    {otpUnlocked ? `OTP còn ${dnseStatus?.trading_token_minutes_left ?? 0} phút` : "OTP đang khóa"}
                  </span>
                </>
              ) : null}
              <span className="terminal-status" title={wsConnected ? "Đã kết nối dữ liệu thời gian thực" : "Đang kết nối lại máy chủ"}>
                <span className="terminal-status-dot" data-connected={wsConnected} aria-hidden="true" />
                {wsConnected ? "Trực tuyến" : "Đang kết nối"}
              </span>
              <button
                type="button"
                onClick={onOpenKillDialog}
                className="terminal-stop action-button"
                data-stopped={killActive}
              >
                {killActive ? <ShieldAlert aria-hidden="true" /> : <ShieldCheck aria-hidden="true" />}
                {killActive ? "Đang khóa · Mở lại" : "Dừng khẩn cấp"}
              </button>
            </div>
          </div>

          <div className="terminal-navigation">
            <div role="tablist" aria-label="Không gian làm việc AlphaVN" className="workspace-tablist">
              {WORKSPACE_TABS.map((tab) => {
                const isSelected = activeWorkspace === tab.id;
                return (
                  <button
                    key={tab.id}
                    id={`tab-${tab.id}`}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    onClick={(e) => {
                      onSelectWorkspace(tab.id);
                      e.currentTarget.scrollIntoView({ block: "nearest", inline: "nearest" });
                    }}
                    className="workspace-tab action-button"
                  >
                    {tab.label}
                    {tab.id === "execution" && pendingProposalsCount > 0 ? (
                      <span className="terminal-tab-count">{pendingProposalsCount}</span>
                    ) : null}
                  </button>
                );
              })}
            </div>
            {overviewActive ? null : (
              <dl className="terminal-quick-balances">
                <div><dt>Tiền mặt</dt><dd>{cash}</dd></div>
                <div><dt>NAV</dt><dd>{portfolio ? formatCompactVnd(portfolio.nav_vnd) : "—"}</dd></div>
                <div><dt>Lãi/lỗ</dt><dd className={pnlTone}>{pnlPctText}</dd></div>
              </dl>
            )}
          </div>
        </div>
      </header>

      {overviewActive ? (
        <section className="portfolio-overview terminal-frame" aria-labelledby="portfolio-overview-title">
          <div className="portfolio-cover">
            <div>
              <h1 id="portfolio-overview-title">
                Tổng quan <span className="hero-lime-accent">danh mục</span>
              </h1>
              <p className="mt-2.5 text-xs text-[#d3e0d0] sm:text-sm">
                {isLiveMode
                  ? `Tiểu khoản ${dnseStatus?.account_no || "Entrade X"} · Tiền mặt 0% Margin`
                  : inReplay
                    ? "Chế độ mô phỏng lịch sử"
                    : "Tài khoản mô phỏng"}
              </p>
            </div>

            <div className="portfolio-cover-pillars">
              <div className="hero-pillar-chip">
                <ShieldCheck aria-hidden="true" />
                <span>0% Margin</span>
              </div>
              <div className="hero-pillar-chip">
                <Layers aria-hidden="true" />
                <span>Lô chẵn G1</span>
              </div>
              <div className="hero-pillar-chip">
                <Clock aria-hidden="true" />
                <span>Luật T+2.5</span>
              </div>
              <div className="hero-pillar-chip">
                <Sparkles aria-hidden="true" />
                <span>STOP 24/7</span>
              </div>
            </div>
          </div>

          <div className="bento-card flex flex-col justify-between gap-4 p-4 sm:p-5">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="bento-kpi-tile">
                <div className="flex items-start justify-between gap-2">
                  <span className="text-xs font-medium text-muted">Tổng tài sản (NAV)</span>
                  <CornerArrowBadge variant="forest" />
                </div>
                <div className="mt-3">
                  <div className="font-mono text-2xl font-bold tracking-tight text-ink tabular-nums sm:text-[1.7rem]">
                    {nav}
                  </div>
                  <p className="mt-1 text-[11px] text-muted">
                    Tiền mặt sẵn: <strong className="font-mono text-ink">{cash}</strong>
                  </p>
                </div>
              </div>

              <div className="bento-forest-tile">
                <div className="flex items-start justify-between gap-2">
                  <span className="tile-muted text-xs font-medium">Lãi / lỗ tạm tính</span>
                  <CornerArrowBadge variant="lime" />
                </div>
                <div className="mt-3">
                  <div className="font-mono text-2xl font-bold tracking-tight text-white tabular-nums sm:text-[1.7rem]">
                    {pnlPctText}
                  </div>
                  <p className="tile-muted mt-1 font-mono text-[11px] tabular-nums">
                    {pnlVndText} · {portfolio?.holdings.length ?? 0} vị thế đang giữ
                  </p>
                </div>
              </div>
            </div>

            <div className="bento-inner p-3.5">
              <DonutRingGauge
                segments={allocationSegments}
                centerValue={`${exposurePct.toFixed(0)}%`}
                centerLabel="Tỷ trọng CP"
                size={96}
                strokeWidth={11}
              />
            </div>
          </div>
        </section>
      ) : null}
    </>
  );
}
