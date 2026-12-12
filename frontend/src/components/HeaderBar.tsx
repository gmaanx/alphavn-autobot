import { Activity, Bot, ChartNoAxesCombined, KeyRound, ShieldAlert, ShieldCheck, Wallet } from "lucide-react";
import type {
  BrokerMode,
  DNSEConnectionStatus,
  LiveAutoBotStatus,
  PortfolioSummary,
  ReplayStatus,
  WorkspaceId,
} from "../types/terminal";
import { formatCompactVnd, formatPct, formatVnd } from "../utils/format";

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
  { id: "terminal", label: "Biểu đồ" },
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
  const pnl = portfolio ? formatPct(portfolio.unrealized_pnl_pct, 2, true) : "—";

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
                <div><dt>Lãi/lỗ</dt><dd className={pnlTone}>{pnl}</dd></div>
              </dl>
            )}
          </div>
        </div>
      </header>

      {overviewActive ? (
        <section className="portfolio-overview terminal-frame" aria-labelledby="portfolio-overview-title">
          <div className="portfolio-cover">
            <h1 id="portfolio-overview-title">Tổng quan<br />danh mục</h1>
            <p>{isLiveMode ? "Tài khoản tiền mặt" : inReplay ? "Phiên mô phỏng lịch sử" : "Tài khoản mô phỏng"}</p>
          </div>
          <dl className="portfolio-balances">
            <div className="portfolio-nav">
              <dt>Tổng tài sản (NAV)</dt>
              <dd>{nav}</dd>
              <Wallet className="portfolio-nav-icon" aria-hidden="true" />
            </div>
            <div className="portfolio-cash">
              <dt>Tiền mặt</dt>
              <dd>{cash}</dd>
            </div>
            <div className="portfolio-pnl">
              <dt>Lãi/lỗ chưa thực hiện</dt>
              <dd className={pnlTone}>{pnl}</dd>
            </div>
          </dl>
        </section>
      ) : null}
    </>
  );
}
