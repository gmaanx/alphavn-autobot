import { Activity, Bot, KeyRound, Radio, ShieldAlert, ShieldCheck } from "lucide-react";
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
  { id: "beginner", label: "Thực Chiến Dễ Hiểu (3 Bước)" },
  { id: "terminal", label: "Biểu Đồ & Săn Kèo (Chuyên Sâu)" },
  { id: "quantlab", label: "Kiểm Định Chiến Thuật" },
  { id: "execution", label: "Tài Khoản & Sổ Lệnh DNSE" },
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

  return (
    <header className="safe-top-bar sticky top-0 z-30 border-b border-hairline bg-panel">
      <div className="mx-auto flex max-w-[1920px] flex-wrap items-center justify-between gap-3 py-2">
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center border border-gain/40 bg-gain/10 font-mono text-xs font-semibold text-gain">
              AVN
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold tracking-tight text-ink">AlphaVN</span>
                <button
                  type="button"
                  onClick={() =>
                    onSwitchBrokerMode(isLiveMode ? "PAPER" : "DNSE_LIGHTSPEED_V2")
                  }
                  title="Bấm để chuyển giữa Chế độ Tiền Thật Entrade X và Tập Đánh Giả Lập"
                  className={`border px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase tracking-wider ${
                    isLiveMode
                      ? "border-gain bg-gain/20 text-gain"
                      : "border-warn/50 bg-warn/15 text-warn"
                  }`}
                >
                  {isLiveMode ? "TIỀN THẬT · ENTRADE X" : "CHẾ ĐỘ TẬP GIẢ LẬP"}
                </button>
              </div>
            </div>
          </div>

          <div
            role="tablist"
            aria-label="Không gian làm việc AlphaVN"
            className="workspace-tablist border-l border-hairline pl-3"
          >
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
                  className="workspace-tab px-3 py-2 text-xs font-medium tracking-wide"
                >
                  <span className="flex items-center gap-1.5">
                    <span>{tab.label}</span>
                    {tab.id === "execution" && pendingProposalsCount > 0 ? (
                      <span className="border border-warn/50 bg-warn/15 px-1.5 py-0.2 font-mono text-[10px] text-warn tabular-nums">
                        {pendingProposalsCount}
                      </span>
                    ) : null}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs">
          {replay && inReplay ? (
            <div className="flex items-center gap-1.5 border border-warn/40 bg-warn/10 px-2 py-1 font-mono text-[11px] text-warn tabular-nums">
              <Activity className="h-3.5 w-3.5" aria-hidden="true" />
              <span>
                TẬP SÓNG {replay.symbol} {replay.timeframe} ({replay.cursor_index}/{replay.total_bars})
              </span>
            </div>
          ) : null}

          {isLiveMode ? (
            <>
              <div
                className={`flex items-center gap-1.5 border px-2 py-1 font-mono text-[11px] font-semibold ${
                  autoBotStatus?.enabled
                    ? "border-gain bg-gain/20 text-gain"
                    : "border-hairline bg-elevated text-muted"
                }`}
              >
                <Bot className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {autoBotStatus?.enabled ? "ROBOT AI: TỰ ĐỘNG BẬT" : "ROBOT AI: TẠM DỪNG"}
                </span>
              </div>
              <div
                className={`flex items-center gap-1.5 border px-2 py-1 font-mono text-[11px] ${
                  otpUnlocked
                    ? "border-gain/50 bg-gain/15 text-gain"
                    : "border-warn/50 bg-warn/15 text-warn"
                }`}
              >
                <KeyRound className="h-3 w-3" aria-hidden="true" />
                <span>
                  {otpUnlocked
                    ? `OTP 8H: ĐÃ MỞ (${dnseStatus?.trading_token_minutes_left ?? 0}p)`
                    : "CHỜ MỞ KHÓA OTP"}
                </span>
              </div>
            </>
          ) : null}

          <div className="hidden items-center gap-4 border-l border-hairline pl-3 sm:flex">
            <div>
              <div className="text-[10px] uppercase tracking-wider text-subtle">
                {isLiveMode ? "Tiền Mặt Thật DNSE" : "Số Dư Ví Tập"}
              </div>
              <div className="font-mono text-xs font-bold text-ink tabular-nums">
                {portfolio ? `${formatVnd(portfolio.cash_vnd)} đ` : "—"}
              </div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-subtle">
                {isLiveMode ? "Tổng Tài Sản Thật" : "Tổng Tài Sản Ví"}
              </div>
              <div className="font-mono text-xs font-medium text-ink tabular-nums">
                {portfolio ? formatCompactVnd(portfolio.nav_vnd) : "—"}
              </div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-wider text-subtle">Lãi / Lỗ</div>
              <div
                className={`font-mono text-xs font-medium tabular-nums ${
                  pnlVnd > 0 ? "text-gain" : pnlVnd < 0 ? "text-loss" : "text-muted"
                }`}
              >
                {portfolio ? formatPct(portfolio.unrealized_pnl_pct, 2, true) : "—"}
              </div>
            </div>
          </div>

          <div
            className="flex items-center gap-1.5 border border-hairline bg-elevated px-2 py-1 font-mono text-[11px]"
            title={wsConnected ? "Đã kết nối dữ liệu thời gian thực" : "Đang kết nối lại máy chủ"}
          >
            <Radio
              className={`h-3 w-3 ${wsConnected ? "text-gain" : "text-warn"}`}
              aria-hidden="true"
            />
            <span className={wsConnected ? "text-gain" : "text-warn"}>
              {wsConnected ? "TRỰC TUYẾN" : "ĐANG NỐI"}
            </span>
          </div>

          <button
            type="button"
            onClick={onOpenKillDialog}
            className={`flex items-center gap-1.5 border px-2.5 py-1 font-mono text-[11px] font-semibold tracking-wide transition-colors ${
              killActive
                ? "border-loss bg-loss/20 text-loss"
                : "border-loss/50 bg-elevated text-ink hover:border-loss hover:bg-loss/15 hover:text-loss"
            }`}
          >
            {killActive ? (
              <ShieldAlert className="h-3.5 w-3.5 text-loss" aria-hidden="true" />
            ) : (
              <ShieldCheck className="h-3.5 w-3.5 text-gain" aria-hidden="true" />
            )}
            <span>{killActive ? "ĐANG KHÓA · MỞ LẠI" : "DỪNG KHẨN CẤP"}</span>
          </button>
        </div>
      </div>
    </header>
  );
}
