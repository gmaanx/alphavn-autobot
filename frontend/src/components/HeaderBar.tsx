import { useMemo, type MouseEvent } from "react";
import { Moon, Settings, ShieldAlert, ShieldCheck, Sun } from "lucide-react";
import type {
  BrokerMode,
  DNSEConnectionStatus,
  LiveAutoBotStatus,
  PortfolioSummary,
  ReplayStatus,
  WorkspaceId,
} from "../types/terminal";
import { useThemeMode } from "../utils/theme";
import { LiquidNavTabs, type LiquidNavTabItem } from "./ui/LiquidNavTabs";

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
  displayName?: string;
  onSwitchBrokerMode: (mode: BrokerMode) => void;
  onOpenKillDialog: () => void;
  onOpenSettings: () => void;
}

const WORKSPACE_TABS: Array<{ id: WorkspaceId; label: string }> = [
  { id: "beginner", label: "Dashboard" },
  { id: "terminal", label: "Markets" },
  { id: "quantlab", label: "Backtest" },
  { id: "execution", label: "Orders" },
];

export function HeaderBar({
  activeWorkspace,
  onSelectWorkspace,
  brokerMode,
  dnseStatus,
  portfolio,
  replay,
  wsConnected,
  pendingProposalsCount,
  displayName,
  onSwitchBrokerMode,
  onOpenKillDialog,
  onOpenSettings,
}: HeaderBarProps) {
  const { theme, toggleTheme } = useThemeMode();
  const killActive = portfolio?.kill_switch_active ?? false;
  const inReplay = Boolean(replay && (replay.running || replay.paused));
  const isLiveMode = brokerMode === "DNSE_LIGHTSPEED_V2" && !inReplay;
  const effectiveName = (displayName && displayName !== "Trader" ? displayName : dnseStatus?.investor_name || displayName || "AlphaVN").trim();
  const initials =
    effectiveName
      .split(" ")
      .filter(Boolean)
      .slice(-2)
      .map((w) => w[0]?.toUpperCase() ?? "")
      .join("") || "AV";

  const navTabs = useMemo<LiquidNavTabItem[]>(
    () =>
      WORKSPACE_TABS.map((tab) => ({
        id: tab.id,
        label: tab.label,
        badge: tab.id === "execution" && pendingProposalsCount > 0 ? pendingProposalsCount : undefined,
      })),
    [pendingProposalsCount],
  );

  const handleToggleThemeClick = (ev: MouseEvent<HTMLButtonElement>) => {
    const rect = ev.currentTarget.getBoundingClientRect();
    toggleTheme({
      x: rect.left + rect.width * 0.5,
      y: rect.top + rect.height * 0.5,
    });
  };

  return (
    <header className="lumin-navbar">
      <div className="lumin-frame lumin-nav-inner">
        <a
          href="#top"
          onClick={(ev) => {
            ev.preventDefault();
            onSelectWorkspace("beginner");
          }}
          className="lumin-brand"
        >
          <svg
            width="24"
            height="24"
            viewBox="0 0 24 24"
            fill="none"
            aria-hidden="true"
            className="flex-none"
          >
            <rect
              width="24"
              height="24"
              rx="12"
              fill={theme === "dark" ? "#b8d463" : "#151817"}
            />
            <path
              d="M12 4.5C12.7 9.1 14.9 11.3 19.5 12C14.9 12.7 12.7 14.9 12 19.5C11.3 14.9 9.1 12.7 4.5 12C9.1 11.3 11.3 9.1 12 4.5Z"
              fill={theme === "dark" ? "#0f1509" : "#c8de76"}
            />
          </svg>
          <span>alphavn</span>
        </a>

        <LiquidNavTabs
          tabs={navTabs}
          activeId={activeWorkspace}
          onSelect={onSelectWorkspace}
        />

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onSwitchBrokerMode(isLiveMode ? "PAPER" : "DNSE_LIGHTSPEED_V2")}
            title="Switch between Live Entrade X and Paper Simulator"
            className="lumin-pill-ghost hidden sm:inline-flex"
          >
            <span
              className={`h-2 w-2 rounded-full ${
                !wsConnected
                  ? "bg-amber-400"
                  : isLiveMode
                    ? "bg-emerald-500"
                    : "bg-amber-500"
              }`}
              aria-hidden="true"
            />
            <span>{inReplay ? "Replay" : isLiveMode ? "Live" : "Paper"}</span>
          </button>

          <button
            type="button"
            id="settings-btn"
            onClick={onOpenSettings}
            aria-label="Local setup and settings"
            title="Setup, Capital Goals & API Keys"
            className="lumin-icon-btn"
          >
            <Settings className="h-4 w-4" aria-hidden="true" />
          </button>

          <button
            type="button"
            id="theme-toggle-btn"
            onClick={handleToggleThemeClick}
            aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            title={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
            className="lumin-icon-btn"
          >
            <span key={theme} className="theme-icon-pop inline-flex items-center justify-center">
              {theme === "dark" ? (
                <Sun className="h-4 w-4" aria-hidden="true" />
              ) : (
                <Moon className="h-4 w-4" aria-hidden="true" />
              )}
            </span>
          </button>

          <button
            type="button"
            onClick={onOpenKillDialog}
            aria-label={killActive ? "Unlock trading" : "Emergency stop"}
            title={killActive ? "Emergency stop armed — click to unlock" : "Emergency stop"}
            className="lumin-icon-btn"
            data-danger={killActive ? "true" : "false"}
          >
            {killActive ? (
              <ShieldAlert className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ShieldCheck className="h-4 w-4" aria-hidden="true" />
            )}
          </button>

          <button
            type="button"
            onClick={() => onSelectWorkspace("execution")}
            title={
              dnseStatus?.account_no
                ? `Account ${dnseStatus.account_no} · 0% Margin`
                : "Account & Orders"
            }
            className="inline-grid h-9 w-9 flex-none place-items-center rounded-full bg-[var(--lumin-black)] font-mono text-xs font-bold text-white transition-transform hover:scale-105"
          >
            {initials}
          </button>
        </div>
      </div>
    </header>
  );
}
