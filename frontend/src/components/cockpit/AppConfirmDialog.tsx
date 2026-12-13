import type { RefObject } from "react";
import type { DNSEConnectionStatus, OrderSide, PortfolioSummary } from "../../types/terminal";
import { formatVnd } from "../../utils/format";

export type ConfirmModalKind = "kill" | "reset" | "live_order" | null;

export interface StagedLiveOrder {
  symbol: string;
  side: OrderSide;
  quantity: number;
  priceVnd: number;
  stopLossVnd?: number;
  takeProfitVnd?: number;
  allowOddLot: boolean;
}

interface AppConfirmDialogProps {
  confirmDialogRef: RefObject<HTMLDialogElement | null>;
  modalKind: ConfirmModalKind;
  stagedLiveOrder: StagedLiveOrder | null;
  portfolio: PortfolioSummary | null;
  dnseStatus: DNSEConnectionStatus | null;
  budgetVnd: number;
  estOrderValueVnd: number;
  onDialogClose: () => Promise<void>;
}

export function AppConfirmDialog({
  confirmDialogRef,
  modalKind,
  stagedLiveOrder,
  portfolio,
  dnseStatus,
  budgetVnd,
  estOrderValueVnd,
  onDialogClose,
}: AppConfirmDialogProps) {
  return (
      <dialog
        ref={confirmDialogRef}
        aria-labelledby="confirm-dialog-heading"
        onClose={() => void onDialogClose()}
      >
        <div className="p-5">
          <h1 id="confirm-dialog-heading" className="text-sm font-bold uppercase tracking-wider text-ink">
            {modalKind === "live_order" && stagedLiveOrder
              ? `XÁC NHẬN ĐẶT LỆNH TIỀN THẬT TRÊN ENTRADE X (${stagedLiveOrder.side === "BUY" ? "MUA" : "BÁN"} ${stagedLiveOrder.symbol})`
              : modalKind === "kill"
                ? portfolio?.kill_switch_active
                  ? "Mở Khóa Lại Hệ Thống Đặt Lệnh?"
                  : "Kích Hoạt Khóa Dừng Khẩn Cấp?"
                : `Làm Mới Ví Tập Về ${formatVnd(budgetVnd)} đ?`}
          </h1>

          {modalKind === "live_order" && stagedLiveOrder ? (
            <div className="mt-3 space-y-2 border border-hairline bg-canvas p-3 text-xs">
              <div className="flex justify-between">
                <span className="text-muted">Tài khoản thực thi:</span>
                <span className="font-mono font-bold text-gain">
                  DNSE Entrade X ({dnseStatus?.account_no || "Tiền thật"})
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Lệnh &amp; Mã cổ phiếu:</span>
                <span className="font-mono font-bold text-ink">
                  {stagedLiveOrder.side === "BUY" ? "MUA (LO)" : "BÁN (LO)"} · {stagedLiveOrder.symbol}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Số lượng đặt:</span>
                <span className="font-mono font-bold text-ink tabular-nums">
                  {stagedLiveOrder.quantity} cổ phiếu ({stagedLiveOrder.quantity < 100 ? "Lô lẻ" : "Lô chẵn"})
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-muted">Giá đặt LO:</span>
                <span className="font-mono font-bold text-ink tabular-nums">
                  {formatVnd(stagedLiveOrder.priceVnd)} đ / cổ phiếu
                </span>
              </div>
              <div className="flex justify-between border-t border-hairline pt-2">
                <span className="text-muted">Ước tính tổng giá trị lệnh:</span>
                <span className="font-mono text-sm font-bold text-warn tabular-nums">
                  ~{formatVnd(estOrderValueVnd)} đ (Gói Tiền Mặt 100% · Không Vay Nợ)
                </span>
              </div>
            </div>
          ) : (
            <p className="mt-2 text-xs leading-relaxed text-muted">
              {modalKind === "kill"
                ? portfolio?.kill_switch_active
                  ? "Sau khi mở khóa, bạn có thể tiếp tục tạo đề xuất và đặt lệnh trong giới hạn an toàn vốn."
                  : "Kích hoạt sẽ lập tức chặn mọi lệnh MUA mới, tạm dừng bộ phát lại và gửi cảnh báo khẩn qua ntfy."
                : `Hệ thống sẽ xóa các lệnh thử nghiệm cũ và nạp lại đúng ${formatVnd(budgetVnd)} đ vào Ví Tập.`}
            </p>
          )}

          <form method="dialog" className="mt-4 flex justify-end gap-2">
            <button
              value="cancel"
              autoFocus
              className="border border-hairline bg-elevated px-3.5 py-1.5 font-mono text-xs text-ink hover:border-subtle"
            >
              Hủy
            </button>
            <button
              value="confirm"
              className={`border px-3.5 py-1.5 font-mono text-xs font-semibold ${
                modalKind === "live_order"
                  ? "border-gain bg-gain/25 text-gain hover:bg-gain/35"
                  : "border-loss bg-loss/20 text-loss hover:bg-loss/30"
              }`}
            >
              {modalKind === "live_order" && stagedLiveOrder
                ? `Gửi Lệnh ${stagedLiveOrder.side === "BUY" ? "MUA" : "BÁN"} Thật (${formatVnd(estOrderValueVnd)} đ)`
                : "Xác Nhận"}
            </button>
          </form>
        </div>
      </dialog>
  );
}
