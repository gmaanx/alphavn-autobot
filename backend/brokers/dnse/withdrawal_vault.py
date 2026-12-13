from datetime import date, datetime, timedelta
import re
from typing import Any

import pandas as pd
from pydantic import BaseModel

from backend.brokers.dnse.odd_lot_exit import split_sellable_quantities
from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.core.vn_rules import ICT_TZ, add_vn_business_days, to_ict


class WithdrawalVaultState(BaseModel):
    active: bool = False
    target_withdraw_vnd: float = 0.0
    deadline_date_iso: str = ""
    buy_cutoff_date_iso: str = ""
    sprint_mode_enabled: bool = False
    sprint_principal_vnd: float = 0.0
    sprint_start_nav_vnd: float = 0.0
    max_campaign_loss_vnd: float = 200_000.0
    cw_allocation_ratio: float = 0.15
    pre_armed_auto_sprint_4m: bool = True
    pre_armed_hard_deadline_iso: str = ""
    ready_notified_for_target: float = 0.0
    created_at_iso: str = ""
    note_vi: str = "Cài sẵn tự động kích hoạt Chiến dịch Đánh Nhanh & Hẹn rút gốc khi nạp >= 3tr"


class VaultLiquidationLeg(BaseModel):
    symbol: str
    exchange: Exchange
    quantity: int
    g1_qty: int
    g4_qty: int
    est_price_vnd: float
    est_proceeds_vnd: float
    priority_score: float
    priority_reason_vi: str


class VaultEvaluationPlan(BaseModel):
    vault: WithdrawalVaultState
    locked_cash_now_vnd: float = 0.0
    deployable_cash_after_vault_vnd: float = 0.0
    shortfall_vnd: float = 0.0
    in_sprint_buy_window: bool = False
    should_liquidate_now: bool = False
    campaign_loss_breached: bool = False
    sprint_cw_cap_vnd: float = 0.0
    sprint_equity_stop_pct: float = 0.035
    liquidation_legs: list[VaultLiquidationLeg] = []
    status_summary_vi: str = ""


def subtract_vn_business_days(end_date: date, num_days: int) -> date:
    removed, cursor = 0, end_date
    while removed < num_days:
        cursor -= timedelta(days=1)
        if cursor.weekday() < 5:
            removed += 1
    return cursor


def load_withdrawal_vault(state_store: SQLiteStateStore | None) -> WithdrawalVaultState:
    if state_store is not None:
        try:
            uni = state_store.load_unified_state_v23()
            if uni.withdrawal_vault_state:
                return WithdrawalVaultState.model_validate(uni.withdrawal_vault_state)
        except Exception:
            pass
    return WithdrawalVaultState()


def save_withdrawal_vault(
    state_store: SQLiteStateStore | None,
    vault: WithdrawalVaultState,
) -> WithdrawalVaultState:
    if state_store is None:
        return vault
    uni = state_store.load_unified_state_v23()
    uni.withdrawal_vault_state = vault.model_dump(mode="json")
    state_store.save_unified_state_v23(uni)
    return vault


def parse_vn_amount_token(raw_token: str) -> float:
    s = raw_token.strip().lower().replace(",", "").replace("_", "")
    m_tr = re.match(r"^(\d+(?:\.\d+)?)\s*(?:tr|trieu|triệu|m)$", s)
    if m_tr:
        return round(float(m_tr.group(1)) * 1_000_000.0, 0)
    m_k = re.match(r"^(\d+(?:\.\d+)?)\s*(?:k|nghin|nghìn|n)$", s)
    if m_k:
        return round(float(m_k.group(1)) * 1_000.0, 0)
    clean_digits = s.replace(".", "")
    if clean_digits.isdigit():
        val = float(clean_digits)
        return val * 1_000.0 if val < 10_000.0 else val
    return 0.0


def parse_vn_withdrawal_command_args(
    args: list[str],
    now_ict: datetime | None = None,
) -> tuple[float, str, bool]:
    ref_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
    if not args:
        return 0.0, "", False
    amt = parse_vn_amount_token(args[0])
    if amt <= 0.0:
        return 0.0, "", False
    if len(args) == 1:
        return amt, "", False
    raw_d = args[1].strip().lower()
    m_ngay = re.match(r"^(\d+)\s*(?:ngay|ngày|d)$", raw_d)
    if m_ngay:
        n_d = max(1, min(30, int(m_ngay.group(1))))
        b_days = max(2, n_d - 1) if n_d >= 3 else 1
        dl = add_vn_business_days(ref_now.date(), b_days)
        return amt, dl.isoformat(), bool(b_days >= 2)
    m_dm = re.match(r"^(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?$", raw_d)
    if m_dm:
        day_v = int(m_dm.group(1))
        mon_v = int(m_dm.group(2))
        yr_v = int(m_dm.group(3)) if m_dm.group(3) else ref_now.year
        if yr_v < 100:
            yr_v += 2000
        try:
            cand_d = date(yr_v, mon_v, day_v)
            if cand_d < ref_now.date() and not m_dm.group(3):
                cand_d = date(yr_v + 1, mon_v, day_v)
            while cand_d.weekday() >= 5:
                cand_d += timedelta(days=1)
            is_spr = (cand_d - ref_now.date()).days >= 3
            return amt, cand_d.isoformat(), is_spr
        except ValueError:
            return amt, "", False
    if re.match(r"^\d{4}-\d{2}-\d{2}$", raw_d):
        try:
            cand_d = date.fromisoformat(raw_d)
            while cand_d.weekday() >= 5:
                cand_d += timedelta(days=1)
            return amt, cand_d.isoformat(), (cand_d - ref_now.date()).days >= 3
        except ValueError:
            return amt, "", False
    return amt, "", False


def configure_withdrawal_vault(
    state_store: SQLiteStateStore | None,
    target_withdraw_vnd: float,
    deadline_date_iso: str = "",
    sprint_mode: bool = False,
    current_nav_vnd: float = 0.0,
    max_loss_ratio: float = 0.05,
    keep_pre_armed: bool = True,
    now_ict: datetime | None = None,
) -> WithdrawalVaultState:
    ref_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
    cur = load_withdrawal_vault(state_store)
    if target_withdraw_vnd <= 0.0:
        cleared = WithdrawalVaultState(
            active=False,
            pre_armed_auto_sprint_4m=cur.pre_armed_auto_sprint_4m if keep_pre_armed else False,
            pre_armed_hard_deadline_iso=cur.pre_armed_hard_deadline_iso if keep_pre_armed else "",
            note_vi="Đã mở khóa Két Rút Tiền — Toàn bộ vốn quay lại chế độ Bánh Đà Lãi Kép 100%.",
        )
        return save_withdrawal_vault(state_store, cleared)

    cutoff_iso = ""
    if deadline_date_iso:
        try:
            dl_d = date.fromisoformat(deadline_date_iso)
            cutoff_d = subtract_vn_business_days(dl_d, 2)
            cutoff_iso = cutoff_d.isoformat()
        except ValueError:
            deadline_date_iso = ""
    max_loss = round(min(200_000.0, max(60_000.0, target_withdraw_vnd * max_loss_ratio)), 0)
    updated = WithdrawalVaultState(
        active=True,
        target_withdraw_vnd=round(target_withdraw_vnd, 0),
        deadline_date_iso=deadline_date_iso,
        buy_cutoff_date_iso=cutoff_iso,
        sprint_mode_enabled=bool(sprint_mode and deadline_date_iso),
        sprint_principal_vnd=round(target_withdraw_vnd, 0) if sprint_mode else 0.0,
        sprint_start_nav_vnd=round(current_nav_vnd, 0) if sprint_mode else 0.0,
        max_campaign_loss_vnd=max_loss,
        cw_allocation_ratio=0.15,
        pre_armed_auto_sprint_4m=cur.pre_armed_auto_sprint_4m if keep_pre_armed else False,
        pre_armed_hard_deadline_iso=cur.pre_armed_hard_deadline_iso if keep_pre_armed else "",
        ready_notified_for_target=0.0,
        created_at_iso=ref_now.isoformat(),
        note_vi=(
            f"Chiến dịch Một Phát Chí Mạng & Hẹn Rút {target_withdraw_vnd:,.0f}đ ngày {deadline_date_iso} (Khóa mua mới từ 14:30 {cutoff_iso} · Lỗ tối đa <= {max_loss:,.0f}đ)"
            if (sprint_mode and deadline_date_iso)
            else (
                f"Hẹn Khóa & Gom Đủ {target_withdraw_vnd:,.0f}đ vào ngày {deadline_date_iso}"
                if deadline_date_iso
                else f"Khóa Tiền Mặt & Tự Động Bán Gom Đủ {target_withdraw_vnd:,.0f}đ Ngay Lập Tức"
            )
        ),
    )
    return save_withdrawal_vault(state_store, updated)


def auto_activate_prearmed_sprint_on_deposit(
    state_store: SQLiteStateStore | None, cash_delta_vnd: float, new_nav_vnd: float, now_ict: datetime | None = None,
) -> WithdrawalVaultState | None:
    cur = load_withdrawal_vault(state_store)
    if not cur.pre_armed_auto_sprint_4m or cash_delta_vnd < 2_800_000.0:
        return None
    ref_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
    start_d = ref_now.date()
    while start_d.weekday() >= 5:
        start_d += timedelta(days=1)
    deadline_d = add_vn_business_days(start_d, 3)
    if cur.pre_armed_hard_deadline_iso:
        try:
            hard_dl = date.fromisoformat(cur.pre_armed_hard_deadline_iso)
            if hard_dl >= start_d:
                deadline_d = hard_dl
        except ValueError:
            pass
    return configure_withdrawal_vault(
        state_store=state_store, target_withdraw_vnd=round(cash_delta_vnd, 0),
        deadline_date_iso=deadline_d.isoformat(), sprint_mode=True,
        current_nav_vnd=new_nav_vnd, max_loss_ratio=0.05, keep_pre_armed=False, now_ict=ref_now,
    )


def handle_external_bank_withdrawal(state_store: SQLiteStateStore | None, cash_drop_abs_vnd: float) -> WithdrawalVaultState | None:
    cur = load_withdrawal_vault(state_store)
    if not cur.active or cash_drop_abs_vnd < 50_000.0:
        return None
    rem = max(0.0, cur.target_withdraw_vnd - cash_drop_abs_vnd)
    if rem <= 15_000.0:
        cleared = cur.model_copy(update={
            "active": False, "target_withdraw_vnd": 0.0, "deadline_date_iso": "", "buy_cutoff_date_iso": "",
            "sprint_mode_enabled": False, "ready_notified_for_target": 0.0,
            "note_vi": f"Đã ghi nhận rút {cash_drop_abs_vnd:,.0f}đ ra ngân hàng — Mở khóa phần lãi còn lại chạy Lãi Kép!",
        })
        return save_withdrawal_vault(state_store, cleared)
    partial = cur.model_copy(update={
        "target_withdraw_vnd": round(rem, 0),
        "note_vi": f"Đã rút {cash_drop_abs_vnd:,.0f}đ — Két tiếp tục giữ {rem:,.0f}đ còn lại.",
    })
    return save_withdrawal_vault(state_store, partial)


def evaluate_withdrawal_vault_plan(
    vault: WithdrawalVaultState, available_cash_vnd: float, nav_vnd: float,
    holdings: list[TickerHoldingBreakdown], bars_by_symbol: dict[str, pd.DataFrame] | None = None,
    pending_sell_proceeds_vnd: float = 0.0, pending_syms: set[str] | None = None, now_ict: datetime | None = None,
) -> VaultEvaluationPlan:
    ref_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
    cash = max(0.0, float(available_cash_vnd))
    if not vault.active or vault.target_withdraw_vnd <= 0.0:
        pre_txt = " (Đang cài sẵn Tự Động Chiến Dịch 4 Ngày & Hẹn Rút Gốc ngay khi nạp >= 3tr)" if vault.pre_armed_auto_sprint_4m else ""
        return VaultEvaluationPlan(
            vault=vault, locked_cash_now_vnd=0.0, deployable_cash_after_vault_vnd=cash, shortfall_vnd=0.0,
            status_summary_vi=f"Két Rút Tiền đang TẮT — Mở 100% tiền mặt cho Robot sinh lời{pre_txt}.",
        )

    target = float(vault.target_withdraw_vnd)
    loss_breached = bool(
        vault.sprint_mode_enabled and vault.sprint_start_nav_vnd > 0.0
        and (vault.sprint_start_nav_vnd - nav_vnd) >= vault.max_campaign_loss_vnd
    )

    in_sprint_buy = False
    liquidate_due = True
    if vault.deadline_date_iso:
        try:
            dl_d = date.fromisoformat(vault.deadline_date_iso)
            co_d = date.fromisoformat(vault.buy_cutoff_date_iso) if vault.buy_cutoff_date_iso else subtract_vn_business_days(dl_d, 2)
            if vault.sprint_mode_enabled and not loss_breached:
                in_sprint_buy = bool(
                    ref_now.date() < co_d
                    or (ref_now.date() == co_d and (ref_now.hour, ref_now.minute) < (14, 30))
                )
            has_t2_unlocking_afternoon = any(h.pending_t2 > 0 and h.sellable_qty == 0 for h in holdings)
            settled_holds = [h for h in holdings if h.sellable_qty > 0]
            g1_holds = [h for h in settled_holds if h.sellable_qty >= 100]
            chk_holds = g1_holds if g1_holds else settled_holds
            strong_settled = bool(chk_holds) and all(h.unrealized_pnl_pct > -0.010 for h in chk_holds)
            wait_flush_window = bool(
                not loss_breached
                and ref_now.date() == dl_d
                and (
                    ((ref_now.hour, ref_now.minute) < (13, 0) and has_t2_unlocking_afternoon)
                    or ((13, 0) <= (ref_now.hour, ref_now.minute) < (13, 38) and strong_settled)
                )
            )
            liquidate_due = bool(loss_breached or (ref_now.date() >= dl_d and not wait_flush_window))
        except ValueError:
            in_sprint_buy = False
            liquidate_due = True

    if in_sprint_buy:
        cw_cap = min(900_000.0, max(0.0, vault.sprint_principal_vnd * vault.cw_allocation_ratio))
        return VaultEvaluationPlan(
            vault=vault,
            locked_cash_now_vnd=0.0,
            deployable_cash_after_vault_vnd=cash,
            shortfall_vnd=0.0,
            in_sprint_buy_window=True,
            should_liquidate_now=False,
            campaign_loss_breached=False,
            sprint_cw_cap_vnd=round(cw_cap, 0),
            sprint_equity_stop_pct=0.035,
            status_summary_vi=(
                f"ĐANG ĐÁNH NHANH 85/15 (Hạn khóa mua mới 14:30 {vault.buy_cutoff_date_iso} · Hẹn rút {target:,.0f}đ ngày {vault.deadline_date_iso} · "
                f"Trần lỗ chiến dịch <= {vault.max_campaign_loss_vnd:,.0f}đ · Hạn mức CW A+ <= {cw_cap:,.0f}đ)."
            ),
        )

    locked_now = min(cash, target)
    deployable_after = max(0.0, cash - target)
    shortfall = max(0.0, target - cash - max(0.0, pending_sell_proceeds_vnd))
    should_liq = bool(liquidate_due and shortfall > 5_000.0)
    legs: list[VaultLiquidationLeg] = []

    if should_liq:
        bars_map = bars_by_symbol or {}
        pend = {s.upper() for s in (pending_syms or set())}
        ranked_holds: list[tuple[float, TickerHoldingBreakdown, str]] = []
        for h in holdings:
            sym_u = h.symbol.upper()
            if h.sellable_qty <= 0 or sym_u in pend or h.market_price_vnd <= 0:
                continue
            pnl_pct = h.unrealized_pnl_pct * 100.0
            df_h = bars_map.get(sym_u)
            abv_ema20 = False
            if df_h is not None and len(df_h) >= 15:
                ema20 = float(df_h["close"].ewm(span=20, adjust=False).mean().iloc[-1])
                abv_ema20 = bool(h.market_price_vnd >= ema20)
            if pnl_pct >= 4.0:
                prio = 95.0 + pnl_pct
                rsn = f"Chốt lời thu tiền vào Két ({pnl_pct:+.2f}%)"
            elif not abv_ema20 or pnl_pct <= 0.8:
                prio = 80.0 - pnl_pct
                rsn = f"Ưu tiên cơ cấu mã yếu/đi ngang ({pnl_pct:+.2f}%) để giữ mã khỏe"
            else:
                prio = 40.0 - pnl_pct
                rsn = f"Bán phần cần thiết mã khỏe ({pnl_pct:+.2f}%) để gom đủ tiền rút"
            ranked_holds.append((prio, h, rsn))

        ranked_holds.sort(key=lambda x: x[0], reverse=True)
        rem_need = shortfall
        for prio_sc, h_item, rsn_vi in ranked_holds:
            if rem_need <= 2_000.0:
                break
            net_unit = h_item.market_price_vnd * 0.996
            if net_unit <= 0:
                continue
            needed_sh = int((rem_need // net_unit) + (1 if (rem_need % net_unit) > 0 else 0))
            sell_sh = min(h_item.sellable_qty, max(1, needed_sh))
            g1_q, g4_q = split_sellable_quantities(sell_sh)
            est_proc = round(sell_sh * net_unit, 0)
            legs.append(
                VaultLiquidationLeg(
                    symbol=h_item.symbol.upper(),
                    exchange=h_item.exchange,
                    quantity=sell_sh,
                    g1_qty=g1_q,
                    g4_qty=g4_q,
                    est_price_vnd=round(h_item.market_price_vnd, 0),
                    est_proceeds_vnd=est_proc,
                    priority_score=round(prio_sc, 1),
                    priority_reason_vi=rsn_vi,
                )
            )
            rem_need = max(0.0, rem_need - est_proc)

    if shortfall <= 5_000.0:
        sum_vi = f"✅ KÉT RÚT TIỀN ĐÃ ĐỦ 100%: Đang khóa cứng {locked_now:,.0f}đ / {target:,.0f}đ sẵn sàng rút (phần dư {deployable_after:,.0f}đ vẫn sinh lời)."
    elif should_liq:
        sum_vi = f"🔄 ĐANG TỰ ĐỘNG BÁN GOM TIỀN RÚT: Đã khóa {locked_now:,.0f}đ, cần gom thêm {shortfall:,.0f}đ cho mục tiêu {target:,.0f}đ."
    else:
        sum_vi = (
            f"⏳ ĐÃ KHÓA SỔ MUA MỚI CHO KHOẢN RÚT {target:,.0f}Đ: Đang giữ {locked_now:,.0f}đ tiền mặt + chờ hàng về 13:00 ngày {vault.deadline_date_iso} "
            f"để tự động tất toán gom đủ {shortfall:,.0f}đ còn thiếu."
        )

    return VaultEvaluationPlan(
        vault=vault,
        locked_cash_now_vnd=round(locked_now, 0),
        deployable_cash_after_vault_vnd=round(deployable_after, 0),
        shortfall_vnd=round(shortfall, 0),
        in_sprint_buy_window=False,
        should_liquidate_now=should_liq,
        campaign_loss_breached=loss_breached,
        liquidation_legs=legs,
        status_summary_vi=sum_vi,
    )
