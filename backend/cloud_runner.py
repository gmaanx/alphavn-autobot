import argparse
import asyncio
from datetime import datetime
import os
from typing import Any

from backend.api.routes import TerminalContainer
from backend.brokers.dnse.odd_lot_exit import split_sellable_quantities
from backend.config import Settings, get_settings
from backend.core.distributed_lock import DistributedHeartbeatLock
from backend.core.vn_rules import ICT_TZ, is_covered_warrant_symbol, round_price_to_tick
from backend.data.vnstock_service import resolve_symbol_exchange


async def run_serverless_cycle(
    otp_code: str = "",
    otp_type: str = "smart_otp",
    notify_summary: bool = False,
    force_failover: bool = False,
    settings_override: Settings | None = None,
    lock_override: DistributedHeartbeatLock | None = None,
) -> dict[str, Any]:
    settings = settings_override or get_settings()
    dist_lock = lock_override or DistributedHeartbeatLock(settings)

    if not dist_lock.is_configured:
        return {
            "status": "SPLIT_BRAIN_GUARD_STANDBY",
            "failover_standby": True,
            "orders_blocked": True,
            "new_buy_allowed": False,
            "guardian_only": True,
            "autobot": {
                "last_action_vi": (
                    "SPLIT_BRAIN_GUARD_STANDBY: Chưa cấu hình UPSTASH_REDIS_REST_URL — "
                    "Chặn cứng 100% đặt lệnh tự động trên Cloud và cấm đọc nhịp tim SQLite cục bộ để chống đặt lệnh trùng với Laptop!"
                )
            },
        }

    lock_alive, age_s, lock_meta = await dist_lock.inspect_primary_heartbeat_age()
    effective_age = 0.0 if age_s is None else float(age_s)
    if not force_failover and (lock_alive or effective_age <= 180.0):
        return {
            "status": "PRIMARY_ACTIVE_STANDBY",
            "failover_standby": True,
            "orders_blocked": True,
            "new_buy_allowed": False,
            "guardian_only": True,
            "heartbeat_age_s": round(effective_age, 1),
            "primary_host": str(lock_meta.get("host_id") or "windows-primary"),
            "autobot": {
                "last_action_vi": (
                    f"Cloud Guardian Standby: Trạm Laptop chính còn nhịp tim trên Upstash ({effective_age:.0f}s <= 180s) — "
                    "Cloud giữ chế độ chờ chống Split-Brain."
                )
            },
        }

    container = TerminalContainer(settings)
    synced_tok = await dist_lock.fetch_synced_trading_token()
    if synced_tok is not None and not container.dnse_adapter.has_valid_trading_token():
        tok_str, exp_ep = synced_tok
        rem_hours = max(0.05, (exp_ep - datetime.now(tz=ICT_TZ).timestamp()) / 3600.0)
        container.dnse_adapter.set_trading_token(tok_str, ttl_hours=rem_hours)

    injected_token = os.getenv("DNSE_TRADING_TOKEN", "").strip()
    if injected_token and not container.dnse_adapter.has_valid_trading_token():
        container.dnse_adapter.set_trading_token(injected_token, ttl_hours=8.0)

    clean_otp = otp_code.strip()
    if clean_otp and not container.dnse_adapter.has_valid_trading_token() and container.dnse_adapter.has_credentials():
        await container.dnse_adapter.verify_otp_for_trading_token(
            passcode=clean_otp,
            otp_type="email_otp" if otp_type == "email_otp" else "smart_otp",
        )

    armed_stops: list[str] = []
    verified_stops: list[str] = []
    if container.dnse_adapter.has_credentials():
        portfolio = await container.dnse_adapter.sync_live_state(force=True)
        existing_stops = await container.dnse_adapter.fetch_stop_orders()
        protected_syms = {
            st.symbol.upper()
            for st in existing_stops
            if str(getattr(st.side, "value", st.side)).upper() == "SELL"
            and st.status.lower() not in ("cancelled", "expired", "rejected", "filled")
        }
        for hold in portfolio.holdings:
            g1_qty, _ = split_sellable_quantities(hold.sellable_qty)
            if g1_qty < 100:
                continue
            sym_u = hold.symbol.upper()
            if sym_u in protected_syms:
                verified_stops.append(f"{sym_u} ({g1_qty} cp)")
                continue
            if settings.live_trading_enabled and container.dnse_adapter.has_valid_trading_token():
                exch = resolve_symbol_exchange(sym_u)
                is_cw = is_covered_warrant_symbol(sym_u)
                base_px = hold.avg_cost_vnd if hold.avg_cost_vnd > 0 else hold.market_price_vnd
                stop_px = round_price_to_tick(base_px * (0.885 if is_cw else 0.945), exch, direction="down", is_cw=is_cw)
                lim_px = round_price_to_tick(stop_px * 0.985, exch, direction="down", is_cw=is_cw)
                res_arm = await container.dnse_adapter.arm_protective_stop_with_g1_g4_split(
                    symbol=sym_u,
                    sellable_qty=hold.sellable_qty,
                    stop_price_vnd=stop_px,
                    limit_price_vnd=lim_px,
                    valid_days=20,
                )
                if res_arm.get("server_stop_order") is not None:
                    armed_stops.append(f"{sym_u} ({g1_qty} cp @ STOP {stop_px:,.0f}đ)")

    now_str = datetime.now(tz=ICT_TZ).strftime("%H:%M:%S %d/%m/%Y")
    msg_body = (
        f"• Phát hiện Laptop mất nhịp tim Upstash {effective_age:.0f}s (> 180s) lúc {now_str}.\n"
        f"• Chế độ GUARDIAN-ONLY: CẤM TUYỆT ĐỐI mở lệnh MUA mới từ Cloud/GitHub Actions.\n"
        f"• Lô chẵn G1 đã có STOP bảo vệ: {', '.join(verified_stops) if verified_stops else 'Không có'}\n"
        f"• Lô chẵn G1 vừa gài bổ sung STOP: {', '.join(armed_stops) if armed_stops else 'Không có'}"
    )
    if notify_summary or armed_stops or effective_age > 180.0:
        await container.alert_client.send_raw(
            title="[Cloud Guardian-Only v23.0] Cảnh báo mất nhịp tim Laptop > 180s",
            body=msg_body,
            priority="high",
            tags=["warning", "shield"],
            category="GUARDIAN_FAILOVER",
        )

    return {
        "status": "GUARDIAN_ONLY_EXECUTED",
        "failover_standby": False,
        "orders_blocked": False,
        "new_buy_allowed": False,
        "guardian_only": True,
        "heartbeat_age_s": round(effective_age, 1),
        "verified_g1_stops": verified_stops,
        "newly_armed_g1_stops": armed_stops,
        "executed_orders": [],
        "autobot": {
            "last_action_vi": (
                f"Guardian-Only ({effective_age:.0f}s > 180s): Đã kiểm tra {len(verified_stops)} STOP và gài mới {len(armed_stops)} STOP G1 · "
                "Khóa cứng 0 lệnh mua mới."
            )
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="AlphaVN v23.0 Guardian-Only Cloud Failover")
    parser.add_argument("--otp", type=str, default="", help="Optional 6-digit DNSE Smart/Email OTP")
    parser.add_argument("--otp-type", type=str, default="smart_otp", choices=["smart_otp", "email_otp"])
    parser.add_argument("--notify-summary", action="store_true")
    parser.add_argument("--force-failover", action="store_true")
    args = parser.parse_args()
    res = asyncio.run(
        run_serverless_cycle(
            otp_code=args.otp,
            otp_type=args.otp_type,
            notify_summary=args.notify_summary,
            force_failover=args.force_failover,
        )
    )
    bot_st = res.get("autobot", {})
    if isinstance(bot_st, dict):
        print(bot_st.get("last_action_vi", "Hoàn tất chu kỳ Guardian-Only."))


if __name__ == "__main__":
    main()
