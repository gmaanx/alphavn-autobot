import { useState } from "react";
import {
  Bell,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  SkipForward,
  Square,
  Trash2,
} from "lucide-react";
import type {
  AuditLogEntry,
  BrokerMode,
  DNSEConnectionStatus,
  DNSEStopOrderRecord,
  ExecutionMode,
  OrderRecord,
  PortfolioSummary,
  ReplayStatus,
  RiskConfigState,
} from "../types/terminal";
import { formatInt, formatPct, formatVnd } from "../utils/format";

interface ExecutionRiskWorkspaceProps {
  brokerMode: BrokerMode;
  dnseStatus: DNSEConnectionStatus | null;
  portfolio: PortfolioSummary | null;
  riskConfig: RiskConfigState | null;
  orders: OrderRecord[];
  stopOrders: DNSEStopOrderRecord[];
  auditLogs: AuditLogEntry[];
  replay: ReplayStatus | null;
  ntfyTopicUrl: string;
  onSwitchBrokerMode: (mode: BrokerMode) => void;
  onRefreshLiveAccount: () => void;
  onCancelLiveOrder: (orderId: string) => void;
  onArmServerStopLoss: (symbol: string, quantity: number, stopPriceVnd: number) => void;
  onCancelStopOrder: (orderId: string) => void;
  onUpdateRisk: (patch: Partial<RiskConfigState> & { ntfy_topic_url?: string }) => void;
  onTestNtfy: (topicUrl: string) => void;
  onOpenKillDialog: () => void;
  onOpenResetDialog: () => void;
  onSellHolding: (symbol: string, quantity: number, priceVnd: number, allowOddLot: boolean) => void;
  onReplayControl: (
    action: "start" | "pause" | "resume" | "stop" | "step" | "speed",
    opts?: { symbol?: string; timeframe?: string; speed?: number },
  ) => void;
}

export function ExecutionRiskWorkspace({
  brokerMode,
  dnseStatus,
  portfolio,
  riskConfig,
  orders,
  stopOrders,
  auditLogs,
  replay,
  ntfyTopicUrl,
  onSwitchBrokerMode,
  onRefreshLiveAccount,
  onCancelLiveOrder,
  onArmServerStopLoss,
  onCancelStopOrder,
  onUpdateRisk,
  onTestNtfy,
  onOpenKillDialog,
  onOpenResetDialog,
  onSellHolding,
  onReplayControl,
}: ExecutionRiskWorkspaceProps) {
  const [topicDraft, setTopicDraft] = useState(ntfyTopicUrl);
  const [replaySym, setReplaySym] = useState(replay?.symbol ?? "HPG");
  const [replayTf, setReplayTf] = useState(replay?.timeframe ?? "1D");

  const holdings = portfolio?.holdings ?? [];
  const killActive = portfolio?.kill_switch_active ?? false;
  const inReplay = Boolean(replay && (replay.running || replay.paused));
  const isLiveMode = brokerMode === "DNSE_LIGHTSPEED_V2" && !inReplay;

  return (
    <div className="space-y-3">
      <section className="flex flex-wrap items-center justify-between gap-2 border border-hairline bg-panel px-4 py-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-semibold uppercase tracking-wider text-ink">Nguồn Tài Khoản Đang Hoạt Động:</span>
          <div className="flex border border-hairline bg-canvas">
            <button
              type="button"
              onClick={() => onSwitchBrokerMode("DNSE_LIGHTSPEED_V2")}
              className={`px-3 py-1 font-mono text-xs font-bold ${
                isLiveMode ? "bg-gain/20 text-gain" : "text-muted hover:text-ink"
              }`}
            >
              THỰC CHIẾN TIỀN THẬT (DNSE)
            </button>
            <button
              type="button"
              onClick={() => onSwitchBrokerMode("PAPER")}
              className={`px-3 py-1 font-mono text-xs font-bold ${
                !isLiveMode ? "bg-warn/20 text-warn" : "text-muted hover:text-ink"
              }`}
            >
              VÍ TẬP GIẢ LẬP
            </button>
          </div>
          {isLiveMode && dnseStatus ? (
            <span className="font-mono text-[11px] text-muted tabular-nums">
              Tiểu khoản: {dnseStatus.account_no || "—"} · Lưu ký: {dnseStatus.custody_code || "—"} · Tiền treo chờ khớp: {formatVnd(dnseStatus.order_secured_vnd)} đ
            </span>
          ) : null}
        </div>

        {isLiveMode ? (
          <button
            type="button"
            onClick={onRefreshLiveAccount}
            className="flex items-center gap-1.5 border border-gain/40 bg-gain/15 px-3 py-1 font-mono text-xs font-semibold text-gain hover:bg-gain/25"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Đồng Bộ Từ Sàn DNSE</span>
          </button>
        ) : null}
      </section>

      <section className="grid grid-cols-2 gap-2 lg:grid-cols-5">
        <div className="border border-hairline bg-panel p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-subtle">
            {isLiveMode ? "Tổng Tài Sản Thật DNSE" : "Tổng Tài Sản Ví Tập"}
          </div>
          <div className="mt-1 font-mono text-base font-bold text-ink tabular-nums">
            {portfolio ? `${formatVnd(portfolio.nav_vnd)} đ` : "—"}
          </div>
        </div>
        <div className="border border-hairline bg-panel p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-subtle">
            {isLiveMode ? "Tiền Mặt Thật Khả Dụng" : "Tiền Mặt Sẵn Có"}
          </div>
          <div className="mt-1 font-mono text-base font-bold text-ink tabular-nums">
            {portfolio ? `${formatVnd(portfolio.cash_vnd)} đ` : "—"}
          </div>
        </div>
        <div className="border border-hairline bg-panel p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-subtle">Lãi / Lỗ Đang Nắm Giữ</div>
          <div
            className={`mt-1 font-mono text-base font-bold tabular-nums ${
              (portfolio?.unrealized_pnl_vnd ?? 0) >= 0 ? "text-gain" : "text-loss"
            }`}
          >
            {portfolio
              ? `${formatVnd(portfolio.unrealized_pnl_vnd)}đ (${formatPct(portfolio.unrealized_pnl_pct, 2, true)})`
              : "—"}
          </div>
        </div>
        <div className="border border-hairline bg-panel p-3.5">
          <div className="text-[10px] uppercase tracking-wider text-subtle">Tỷ Trọng Cổ Phiếu</div>
          <div className="mt-1 font-mono text-base font-bold text-ink tabular-nums">
            {portfolio ? `${portfolio.total_exposure_pct.toFixed(1)}%` : "—"}
            <span className="ml-1.5 text-xs font-normal text-subtle">
              / trần {((riskConfig?.max_total_exposure_pct ?? 0.85) * 100).toFixed(0)}%
            </span>
          </div>
        </div>
        <div className="col-span-2 border border-hairline bg-panel p-3.5 lg:col-span-1">
          <div className="text-[10px] uppercase tracking-wider text-subtle">Sụt Giảm Trong Ngày</div>
          <div
            className={`mt-1 font-mono text-base font-bold tabular-nums ${
              (portfolio?.daily_drawdown_pct ?? 0) > 1.5 ? "text-loss" : "text-ink"
            }`}
          >
            {portfolio ? `-${portfolio.daily_drawdown_pct.toFixed(2)}%` : "—"}
            <span className="ml-1.5 text-xs font-normal text-subtle">
              / ngắt -{((riskConfig?.daily_drawdown_kill_pct ?? 0.03) * 100).toFixed(1)}%
            </span>
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
        <section className="border border-hairline bg-panel lg:col-span-8">
          <div className="border-b border-hairline px-3.5 py-2.5">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-ink">
              {isLiveMode
                ? "Danh Mục Cổ Phiếu Thật Trên Entrade X & Lịch Hàng Về T+2.5"
                : "Danh Mục Ví Tập & Lịch Hàng Về T+2.5"}
            </h2>
            <p className="text-[11px] text-muted">
              Luật chứng khoán Việt Nam: Mua ngày T+0 phải chờ qua T+1, sáng T+2, đến 13:00 chiều T+2 mới chuyển sang cột &ldquo;Được Phép Bán&rdquo;.
            </p>
          </div>

          <div
            tabIndex={0}
            role="region"
            aria-label="Danh mục cổ phiếu và hàng chờ về T+2.5"
            className="table-wrapper max-h-[300px] border-0"
          >
            <table className="text-left text-xs">
              <thead>
                <tr className="border-b border-hairline text-[10px] uppercase tracking-wider text-muted">
                  <th scope="col" className="px-3 py-2">Mã CP</th>
                  <th scope="col" className="px-2 py-2 text-right">Chờ T+0</th>
                  <th scope="col" className="px-2 py-2 text-right">Chờ T+1</th>
                  <th scope="col" className="px-2 py-2 text-right">Chờ T+2</th>
                  <th scope="col" className="px-2.5 py-2 text-right text-gain">Được Phép Bán</th>
                  <th scope="col" className="px-2.5 py-2 text-right">Giá Vốn</th>
                  <th scope="col" className="px-2.5 py-2 text-right">Giá Thị Trường</th>
                  <th scope="col" className="px-2.5 py-2 text-right">Mức Cắt Lỗ</th>
                  <th scope="col" className="px-2.5 py-2 text-right">Lãi / Lỗ</th>
                  <th scope="col" className="px-3 py-2 text-center">Thao Tác</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline font-mono text-[11px]">
                {holdings.map((h) => (
                  <tr key={h.symbol}>
                    <th scope="row" className="px-3 py-2 font-bold text-ink">
                      {h.symbol} <span className="text-[10px] font-normal text-subtle">{h.exchange}</span>
                    </th>
                    <td className="px-2 py-2 text-right text-warn tabular-nums">{formatInt(h.pending_t0)}</td>
                    <td className="px-2 py-2 text-right text-warn tabular-nums">{formatInt(h.pending_t1)}</td>
                    <td className="px-2 py-2 text-right text-warn tabular-nums">{formatInt(h.pending_t2)}</td>
                    <td className="px-2.5 py-2 text-right font-semibold text-gain tabular-nums">
                      {formatInt(h.sellable_qty)}
                    </td>
                    <td className="px-2.5 py-2 text-right text-muted tabular-nums">{formatVnd(h.avg_cost_vnd)}</td>
                    <td className="px-2.5 py-2 text-right text-ink tabular-nums">{formatVnd(h.market_price_vnd)}</td>
                    <td className="px-2.5 py-2 text-right text-loss tabular-nums">
                      {h.active_stop_loss_vnd ? formatVnd(h.active_stop_loss_vnd) : "—"}
                    </td>
                    <td
                      className={`px-2.5 py-2 text-right tabular-nums ${
                        h.unrealized_pnl_pct >= 0 ? "text-gain" : "text-loss"
                      }`}
                    >
                      {formatPct(h.unrealized_pnl_pct * 100, 2, true)}
                    </td>
                    <td className="px-3 py-2 text-center">
                      <div className="flex flex-wrap items-center justify-center gap-1">
                        <button
                          type="button"
                          onClick={() =>
                            onSellHolding(
                              h.symbol,
                              h.sellable_qty > 0 ? h.sellable_qty : Math.max(1, h.total_qty),
                              h.market_price_vnd,
                              h.sellable_qty < 100,
                            )
                          }
                          className={`border px-2 py-0.5 text-[10px] font-semibold ${
                            h.sellable_qty > 0
                              ? "border-loss/50 bg-loss/15 text-loss hover:bg-loss/25"
                              : "border-warn/40 bg-warn/10 text-warn"
                          }`}
                        >
                          {h.sellable_qty > 0
                            ? isLiveMode
                              ? `BÁN THẬT ${h.sellable_qty} cp`
                              : `Bán ${h.sellable_qty} cp`
                            : "Đang khóa T+2.5"}
                        </button>
                        {isLiveMode && h.sellable_qty > 0 && h.active_stop_loss_vnd ? (
                          <button
                            type="button"
                            onClick={() =>
                              onArmServerStopLoss(
                                h.symbol,
                                h.sellable_qty,
                                h.active_stop_loss_vnd ?? Math.round(h.market_price_vnd * 0.94),
                              )
                            }
                            title="Gửi lệnh cắt lỗ điều kiện STOP trực tiếp lên máy chủ DNSE (tắt máy tính vẫn tự chạy)"
                            className="border border-gain/50 bg-gain/15 px-2 py-0.5 text-[10px] font-semibold text-gain hover:bg-gain/25"
                          >
                            Cài STOP Server
                          </button>
                        ) : null}
                      </div>
                    </td>
                  </tr>
                ))}
                {holdings.length === 0 ? (
                  <tr>
                    <td colSpan={10} className="px-3 py-8 text-center font-sans text-xs text-muted">
                      {isLiveMode
                        ? "Tài khoản thật Entrade X hiện đang giữ 100% tiền mặt, chưa có vị thế cổ phiếu nào đang mở."
                        : "Chưa có cổ phiếu nào trong Ví Tập."}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </section>

        <section className="space-y-3 lg:col-span-4">
          <div className="border border-hairline bg-panel p-3.5">
            <h3 className="border-b border-hairline pb-2 text-xs font-semibold uppercase tracking-wider text-ink">
              Cấu Hình Tự Động &amp; Bảo Vệ Rủi Ro
            </h3>

            <div className="mt-3 space-y-3 text-xs">
              <div>
                <div className="mb-1 text-[10px] uppercase tracking-wider text-subtle">
                  Chế Độ Vào Lệnh
                </div>
                <div className="grid grid-cols-2 border border-hairline bg-canvas">
                  {(["SEMI_AUTO", "FULL_AUTO"] as ExecutionMode[]).map((mode) => {
                    const active = riskConfig?.execution_mode === mode;
                    return (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => onUpdateRisk({ execution_mode: mode })}
                        className={`py-1.5 font-mono text-xs font-semibold ${
                          active ? "bg-elevated text-gain" : "text-muted hover:text-ink"
                        }`}
                      >
                        {mode === "SEMI_AUTO" ? "BÁN TỰ ĐỘNG (Duyệt Tay)" : "TỰ ĐỘNG 100%"}
                      </button>
                    );
                  })}
                </div>
              </div>

              <label className="flex cursor-pointer items-center justify-between border border-hairline bg-canvas px-2.5 py-2">
                <span className="text-[11px] text-ink">Cho phép khớp Lô lẻ (1–99 cp cho vốn nhỏ)</span>
                <input
                  type="checkbox"
                  checked={riskConfig?.allow_odd_lot ?? true}
                  onChange={(e) => onUpdateRisk({ allow_odd_lot: e.target.checked })}
                />
              </label>

              <label className="flex cursor-pointer items-center justify-between border border-hairline bg-canvas px-2.5 py-2">
                <span className="text-[11px] text-ink">Chặn mua tự động nếu AI phát hiện tin xấu</span>
                <input
                  type="checkbox"
                  checked={riskConfig?.ai_veto_blocks_auto_execution ?? true}
                  onChange={(e) =>
                    onUpdateRisk({ ai_veto_blocks_auto_execution: e.target.checked })
                  }
                />
              </label>

              <label className="flex cursor-pointer items-center justify-between border border-hairline bg-canvas px-2.5 py-2">
                <span className="text-[11px] text-ink">Cho phép đặt lệnh phiên ATO / ATC</span>
                <input
                  type="checkbox"
                  checked={riskConfig?.allow_ato_atc_automation ?? false}
                  onChange={(e) =>
                    onUpdateRisk({ allow_ato_atc_automation: e.target.checked })
                  }
                />
              </label>

              <div className="border-t border-hairline pt-2.5">
                <div className="mb-1.5 text-[10px] uppercase tracking-wider text-subtle">
                  Bộ Tua Lại Thị Trường (Chỉ Dùng Tiền Ảo Khi Luyện Tập)
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <input
                    aria-label="Mã cổ phiếu phát lại"
                    type="text"
                    value={replaySym}
                    onChange={(e) => setReplaySym(e.target.value.toUpperCase())}
                    className="w-20 border border-hairline bg-canvas px-2 py-1 font-mono text-xs text-ink"
                  />
                  <select
                    aria-label="Khung thời gian phát lại"
                    value={replayTf}
                    onChange={(e) => setReplayTf(e.target.value)}
                    className="border border-hairline bg-canvas px-2 py-1 font-mono text-xs text-ink"
                  >
                    <option value="1D">Ngày (1D)</option>
                    <option value="15m">15 Phút</option>
                  </select>
                  <button
                    type="button"
                    onClick={() =>
                      onReplayControl("start", { symbol: replaySym, timeframe: replayTf })
                    }
                    className="flex items-center gap-1 border border-gain/40 bg-gain/15 px-2.5 py-1 font-mono text-xs text-gain"
                  >
                    <Play className="h-3 w-3" aria-hidden="true" />
                    <span>Chạy</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onReplayControl("pause")}
                    aria-label="Tạm dừng phát lại"
                    className="border border-hairline bg-elevated px-2 py-1 text-muted hover:text-ink"
                  >
                    <Pause className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onReplayControl("step")}
                    aria-label="Nhích 1 nến"
                    className="border border-hairline bg-elevated px-2 py-1 text-muted hover:text-ink"
                  >
                    <SkipForward className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onReplayControl("stop")}
                    aria-label="Dừng phát lại"
                    className="border border-hairline bg-elevated px-2 py-1 text-muted hover:text-loss"
                  >
                    <Square className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>
                </div>
              </div>

              <div className="border-t border-hairline pt-2.5">
                <label htmlFor="ntfy-url-input" className="block text-[10px] uppercase tracking-wider text-subtle">
                  Kênh Báo Kèo &amp; Khớp Lệnh Về Điện Thoại (ntfy)
                </label>
                <div className="mt-1 flex gap-1.5">
                  <input
                    id="ntfy-url-input"
                    type="text"
                    placeholder="https://ntfy.sh/ten-kenh-rieng-cua-ban"
                    value={topicDraft}
                    onChange={(e) => setTopicDraft(e.target.value)}
                    className="min-w-0 flex-1 border border-hairline bg-canvas px-2.5 py-1 font-mono text-xs text-ink"
                  />
                  <button
                    type="button"
                    onClick={() => onTestNtfy(topicDraft)}
                    className="flex items-center gap-1 border border-hairline bg-elevated px-2.5 py-1 font-mono text-xs text-ink hover:border-subtle"
                  >
                    <Bell className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Gửi Thử</span>
                  </button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 border-t border-hairline pt-3">
                <button
                  type="button"
                  onClick={onOpenKillDialog}
                  className={`flex items-center justify-center gap-1.5 border py-2 font-mono text-xs font-bold ${
                    killActive
                      ? "border-gain/50 bg-gain/15 text-gain"
                      : "border-loss bg-loss/20 text-loss hover:bg-loss/30"
                  }`}
                >
                  <ShieldAlert className="h-4 w-4" aria-hidden="true" />
                  <span>{killActive ? "MỞ KHÓA LỆNH" : "NGẮT KHẨN CẤP"}</span>
                </button>

                {!isLiveMode ? (
                  <button
                    type="button"
                    onClick={onOpenResetDialog}
                    className="flex items-center justify-center gap-1.5 border border-hairline bg-elevated py-2 font-mono text-xs text-muted hover:border-subtle hover:text-ink"
                  >
                    <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Làm Mới Ví Tập</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={onRefreshLiveAccount}
                    className="flex items-center justify-center gap-1.5 border border-gain/40 bg-elevated py-2 font-mono text-xs text-gain hover:bg-gain/15"
                  >
                    <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Tải Lại Số Dư</span>
                  </button>
                )}
              </div>
            </div>
          </div>
        </section>
      </div>

      {isLiveMode ? (
        <section className="border border-gain/40 bg-panel">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline px-3.5 py-2.5">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-gain" aria-hidden="true" />
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink">
                  Lệnh Điều Kiện STOP Đang Chạy Trực Tiếp Trên Máy Chủ DNSE ({stopOrders.length})
                </h3>
                <p className="text-[11px] text-muted">
                  Các lệnh này nằm trực tiếp trên server của công ty chứng khoán DNSE — ngay cả khi bạn tắt máy tính, chạm giá kích hoạt sàn vẫn tự động bảo vệ vốn cho bạn!
                </p>
              </div>
            </div>
          </div>
          <div
            tabIndex={0}
            role="region"
            aria-label="Lệnh điều kiện STOP trên máy chủ DNSE"
            className="table-wrapper max-h-[200px] border-0"
          >
            <table className="text-left text-xs">
              <thead>
                <tr className="border-b border-hairline text-[10px] uppercase tracking-wider text-muted">
                  <th scope="col" className="px-3 py-2">Mã CP</th>
                  <th scope="col" className="px-2 py-2">Chiều</th>
                  <th scope="col" className="px-2 py-2 text-right">Khối Lượng</th>
                  <th scope="col" className="px-2.5 py-2 text-right">Điều Kiện Kích Hoạt</th>
                  <th scope="col" className="px-2.5 py-2 text-right">Giá Đặt LO</th>
                  <th scope="col" className="px-2.5 py-2">Hạn Hiệu Lực</th>
                  <th scope="col" className="px-2.5 py-2">Trạng Thái</th>
                  <th scope="col" className="px-2.5 py-2 text-center">Hủy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline font-mono text-[11px]">
                {stopOrders.map((st) => (
                  <tr key={st.order_id}>
                    <th scope="row" className="px-3 py-1.5 font-semibold text-ink">{st.symbol}</th>
                    <td className={`px-2 py-1.5 ${st.side === "BUY" ? "text-gain" : "text-loss"}`}>
                      {st.side === "BUY" ? "MUA" : "BÁN"}
                    </td>
                    <td className="px-2 py-1.5 text-right text-ink tabular-nums">{formatInt(st.quantity)}</td>
                    <td className="px-2.5 py-1.5 text-right text-warn tabular-nums">
                      Giá {st.condition_operator} {formatVnd(st.stop_price_vnd)}đ
                    </td>
                    <td className="px-2.5 py-1.5 text-right text-ink tabular-nums">
                      {formatVnd(st.order_price_vnd)}đ
                    </td>
                    <td className="px-2.5 py-1.5 text-muted tabular-nums">
                      {st.duration_date_time.slice(0, 10) || "GTD"}
                    </td>
                    <td className="px-2.5 py-1.5 text-gain">{st.status}</td>
                    <td className="px-2.5 py-1.5 text-center">
                      {st.status.toLowerCase() === "new" ? (
                        <button
                          type="button"
                          onClick={() => onCancelStopOrder(st.order_id)}
                          className="inline-flex items-center gap-1 border border-loss/50 bg-loss/15 px-2 py-0.5 text-[10px] text-loss hover:bg-loss/25"
                        >
                          <Trash2 className="h-3 w-3" aria-hidden="true" />
                          <span>Hủy</span>
                        </button>
                      ) : (
                        <span className="text-subtle">—</span>
                      )}
                    </td>
                  </tr>
                ))}
                {stopOrders.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="px-3 py-5 text-center font-sans text-xs text-muted">
                      Chưa có lệnh điều kiện STOP nào đang kích hoạt trên server DNSE. Robot sẽ tự động cài đặt ngay khi cổ phiếu của bạn về đủ T+2.5!
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <section className="border border-hairline bg-panel">
          <div className="border-b border-hairline px-3.5 py-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-ink">
              {isLiveMode
                ? `Sổ Lệnh Thực Chiến Trên Entrade X (${orders.length})`
                : `Lịch Sử Đặt Lệnh Ví Tập (${orders.length})`}
            </h3>
          </div>
          <div
            tabIndex={0}
            role="region"
            aria-label="Sổ lệnh giao dịch"
            className="table-wrapper max-h-[260px] border-0"
          >
            <table className="text-left text-xs">
              <thead>
                <tr className="border-b border-hairline text-[10px] uppercase tracking-wider text-muted">
                  <th scope="col" className="px-3 py-2">Mã CP</th>
                  <th scope="col" className="px-2 py-2">Chiều</th>
                  <th scope="col" className="px-2 py-2 text-right">Số Lượng</th>
                  <th scope="col" className="px-2.5 py-2 text-right">Giá Đặt / Khớp</th>
                  <th scope="col" className="px-2.5 py-2">Trạng Thái</th>
                  <th scope="col" className="px-3 py-2">Chi Tiết</th>
                  <th scope="col" className="px-2.5 py-2 text-center">Hủy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline font-mono text-[11px]">
                {orders.map((ord) => (
                  <tr key={ord.order_id}>
                    <th scope="row" className="px-3 py-1.5 font-semibold text-ink">{ord.symbol}</th>
                    <td className={`px-2 py-1.5 ${ord.side === "BUY" ? "text-gain" : "text-loss"}`}>
                      {ord.side === "BUY" ? "MUA" : "BÁN"}
                    </td>
                    <td className="px-2 py-1.5 text-right text-ink tabular-nums">{formatInt(ord.quantity)}</td>
                    <td className="px-2.5 py-1.5 text-right text-ink tabular-nums">
                      {formatVnd(ord.fill_price_vnd ?? ord.requested_price_vnd)}đ
                    </td>
                    <td className="px-2.5 py-1.5">
                      <span
                        className={
                          ord.status === "FILLED"
                            ? "text-gain"
                            : ord.status === "REJECTED"
                              ? "text-loss"
                              : ord.status === "CANCELLED"
                                ? "text-muted"
                                : "text-warn"
                        }
                      >
                        {ord.status === "FILLED"
                          ? "ĐÃ KHỚP"
                          : ord.status === "REJECTED"
                            ? "TỪ CHỐI"
                            : ord.status === "CANCELLED"
                              ? "ĐÃ HỦY"
                              : "CHỜ KHỚP"}
                      </span>
                    </td>
                    <td className="px-3 py-1.5 font-sans text-muted">{ord.reason}</td>
                    <td className="px-2.5 py-1.5 text-center">
                      {isLiveMode && ord.status === "PENDING" && ord.mode === "DNSE_LIGHTSPEED_V2" ? (
                        <button
                          type="button"
                          onClick={() => onCancelLiveOrder(ord.order_id)}
                          aria-label={`Hủy lệnh ${ord.order_id}`}
                          className="inline-flex items-center gap-1 border border-loss/50 bg-loss/15 px-2 py-0.5 text-[10px] text-loss hover:bg-loss/25"
                        >
                          <Trash2 className="h-3 w-3" aria-hidden="true" />
                          <span>Hủy</span>
                        </button>
                      ) : (
                        <span className="text-subtle">—</span>
                      )}
                    </td>
                  </tr>
                ))}
                {orders.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-3 py-6 text-center font-sans text-xs text-muted">
                      Chưa có lệnh giao dịch nào trong phiên hôm nay.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
        </section>

        <section className="border border-hairline bg-panel">
          <div className="border-b border-hairline px-3.5 py-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-ink">
              Nhật Ký Hệ Thống, Cảnh Báo AI &amp; Quản Trị Rủi Ro
            </h3>
          </div>
          <div
            tabIndex={0}
            role="region"
            aria-label="Nhật ký hệ thống"
            className="table-wrapper max-h-[260px] border-0"
          >
            <table className="text-left text-xs">
              <thead>
                <tr className="border-b border-hairline text-[10px] uppercase tracking-wider text-muted">
                  <th scope="col" className="px-3 py-2">Phân Loại</th>
                  <th scope="col" className="px-2.5 py-2">Mức Độ</th>
                  <th scope="col" className="px-3 py-2">Nội Dung Chi Tiết</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline text-[11px]">
                {auditLogs.map((log) => (
                  <tr key={log.log_id}>
                    <th scope="row" className="px-3 py-1.5 font-mono text-[10px] text-muted">
                      {log.category}
                    </th>
                    <td
                      className={`px-2.5 py-1.5 font-mono text-[10px] ${
                        log.severity === "ERROR" || log.severity === "WARNING"
                          ? "text-warn"
                          : "text-gain"
                      }`}
                    >
                      {log.severity}
                    </td>
                    <td className="px-3 py-1.5 text-ink">{log.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
