import type { RefObject } from "react";
import type { DNSEConnectionStatus, OrderSide, PortfolioSummary } from "../../types/terminal";
import { formatVnd } from "../../utils/format";
import { WaterButton } from "../ui/WaterButton";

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
      <div className="p-6">
        <h1 id="confirm-dialog-heading" className="text-base font-semibold text-ink">
          {modalKind === "live_order" && stagedLiveOrder
            ? `Confirm Live Order (${stagedLiveOrder.side} ${stagedLiveOrder.symbol})`
            : modalKind === "kill"
              ? portfolio?.kill_switch_active
                ? "Unlock Trading Engine?"
                : "Activate Emergency Kill Switch?"
              : `Reset Paper Balance to ${formatVnd(budgetVnd)} ₫?`}
        </h1>

        {modalKind === "live_order" && stagedLiveOrder ? (
          <div className="mt-4 space-y-2.5 rounded-2xl bg-elevated p-4 text-xs">
            <div className="flex justify-between">
              <span className="text-muted">Broker</span>
              <span className="font-mono font-bold text-ink">
                DNSE ({dnseStatus?.account_no || "Live"})
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted">Order</span>
              <span className="font-mono font-bold text-ink">
                {stagedLiveOrder.side} LO · {stagedLiveOrder.symbol}
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted">Quantity</span>
              <span className="font-mono font-bold text-ink tabular-nums">
                {stagedLiveOrder.quantity} sh ({stagedLiveOrder.quantity < 100 ? "Odd Lot" : "Board G1"})
              </span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted">Limit Price</span>
              <span className="font-mono font-bold text-ink tabular-nums">
                {formatVnd(stagedLiveOrder.priceVnd)} ₫
              </span>
            </div>
            <div className="flex justify-between border-t border-hairline pt-2.5">
              <span className="text-muted">Est. Value</span>
              <span className="font-mono text-sm font-bold text-ink tabular-nums">
                ~{formatVnd(estOrderValueVnd)} ₫ (0% Margin)
              </span>
            </div>
          </div>
        ) : (
          <p className="mt-2.5 text-xs leading-relaxed text-muted">
            {modalKind === "kill"
              ? portfolio?.kill_switch_active
                ? "Resumes proposal staging and live order routing within risk limits."
                : "Immediately halts all new buy orders and pauses replay execution."
              : `Clears paper history and restores balance to ${formatVnd(budgetVnd)} ₫.`}
          </p>
        )}

        <form method="dialog" className="mt-5 flex justify-end gap-2">
          <WaterButton type="submit" value="cancel" tone="ghost" autoFocus className="px-4 py-2 text-xs">
            Cancel
          </WaterButton>
          <WaterButton
            type="submit"
            value="confirm"
            tone={modalKind === "live_order" ? "lime" : "danger"}
            className="px-4 py-2 text-xs"
          >
            {modalKind === "live_order" && stagedLiveOrder
              ? `Submit ${stagedLiveOrder.side}`
              : "Confirm"}
          </WaterButton>
        </form>
      </div>
    </dialog>
  );
}
