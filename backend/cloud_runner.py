import argparse
import asyncio
from datetime import datetime
import json
import os

from backend.api.routes import TerminalContainer
from backend.config import get_settings
from backend.core.vn_rules import ICT_TZ


async def run_serverless_cycle(
    otp_code: str = "",
    otp_type: str = "smart_otp",
    notify_summary: bool = False,
    force_failover: bool = False,
) -> dict[str, object]:
    settings = get_settings()
    container = TerminalContainer(settings)

    if not force_failover:
        raw_hb = container.state_store.get_kv("apex_v21_failover_heartbeat")
        if raw_hb:
            try:
                hb = json.loads(raw_hb)
                now_ep = datetime.now(tz=ICT_TZ).timestamp()
                age_s = now_ep - float(hb.get("epoch_s") or 0.0)
                if 0.0 <= age_s < 90.0:
                    return {
                        "failover_standby": True,
                        "heartbeat_age_s": round(age_s, 1),
                        "autobot": {
                            "last_action_vi": (
                                f"Cloud Standby: Trạm Laptop chính đang trực chiến ({age_s:.0f}s < 90s) — "
                                "Cloud ở chế độ dự phòng nóng chống đặt trùng lệnh."
                            )
                        },
                    }
            except Exception:
                pass

    injected_token = os.getenv("DNSE_TRADING_TOKEN", "").strip()
    if injected_token and not container.dnse_adapter.has_valid_trading_token():
        container.dnse_adapter.set_trading_token(injected_token, ttl_hours=8.0)

    clean_otp = otp_code.strip()
    if clean_otp and not container.dnse_adapter.has_valid_trading_token() and container.dnse_adapter.has_credentials():
        await container.dnse_adapter.verify_otp_for_trading_token(
            passcode=clean_otp,
            otp_type="email_otp" if otp_type == "email_otp" else "smart_otp",
        )

    cycle_res = await container.auto_bot.run_cycle(manual_trigger=True)
    plan = cycle_res.get("plan", {})
    portfolio = cycle_res.get("portfolio", {})
    executed = cycle_res.get("executed_orders", [])

    if isinstance(plan, dict):
        bp = plan.get("best_pick", {})
        has_buy = bool(plan.get("has_actionable_buy"))
        if (has_buy or notify_summary) and isinstance(bp, dict) and not executed:
            sym = str(bp.get("symbol", "VN"))
            verdict_title = str(bp.get("verdict_title_vi", "Báo cáo quét tự động"))
            entry_px = float(bp.get("recommended_entry_vnd", 0.0))
            sl_px = float(bp.get("stop_loss_vnd", 0.0))
            tp_px = float(bp.get("big_wave_target_vnd") or bp.get("take_profit_vnd") or 0.0)
            score = float(bp.get("master_score", 0.0))
            conf_prob = float(bp.get("confluence_win_prob_pct", 50.0))
            rec_qty = int(bp.get("recommended_shares") or bp.get("preview_shares_if_triggered") or 0)
            cash_now = float(portfolio.get("cash_vnd", 0.0)) if isinstance(portfolio, dict) else 0.0
            now_str = datetime.now(tz=ICT_TZ).strftime("%H:%M %d/%m/%Y")

            body = (
                f"• Thời gian quét Cloud Failover ({now_str}): {plan.get('market_status_badge_vi', '')}\n"
                f"• Mã dẫn đầu #1: {sym} ({score:.1f}/100 điểm · Độ hội tụ: {conf_prob:.1f}%)\n"
                f"• Phán quyết: {verdict_title}\n"
                f"• Khối lượng tính sẵn: {rec_qty} cp @ {entry_px:,.0f} đ/cp (Tiền mặt DNSE: {cash_now:,.0f} đ)\n"
                f"• Mốc Bán Chốt Lời Sóng Lớn: {tp_px:,.0f} đ/cp | Bán Cắt Lỗ Bảo Vệ: {sl_px:,.0f} đ/cp"
            )
            await container.alert_client.send_raw(
                title=f"[Cloud Failover v21.0] {sym}: {score:.0f}/100đ ({conf_prob:.0f}% hội tụ)",
                body=body,
                priority="high" if has_buy else "default",
                tags=["robot", sym.lower()],
                category="SERVERLESS_SCAN",
            )

    with container.state_store._connect() as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    return cycle_res


def main() -> None:
    parser = argparse.ArgumentParser(description="AlphaVN Serverless Cloud Auto-Bot")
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
        print(bot_st.get("last_action_vi", "Hoàn tất chu kỳ quét Cloud."))


if __name__ == "__main__":
    main()
