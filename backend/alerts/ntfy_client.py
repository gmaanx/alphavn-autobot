from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel

from backend.core.database import SQLiteStateStore
from backend.core.vn_rules import ICT_TZ

PRIORITY_MAP: dict[str, int] = {
    "min": 1,
    "low": 2,
    "default": 3,
    "high": 4,
    "urgent": 5,
    "max": 5,
}


class AlertDispatchResult(BaseModel):
    delivered: bool
    dry_run: bool
    target_url: str
    status_code: int | None = None
    title: str
    body: str
    error: str = ""


class NtfyAlertClient:
    def __init__(
        self,
        topic_url: str = "",
        state_store: SQLiteStateStore | None = None,
    ) -> None:
        self.topic_url = topic_url.strip()
        self.state_store = state_store
        self._telegram_mirror: Callable[[str, str, str], Awaitable[None]] | None = None

    def set_telegram_mirror(
        self,
        callback: Callable[[str, str, str], Awaitable[None]] | None,
    ) -> None:
        self._telegram_mirror = callback

    def _resolve_url(self) -> str:
        if not self.topic_url:
            return ""
        if self.topic_url.startswith(("http://", "https://")):
            return self.topic_url.rstrip("/")
        return f"https://ntfy.sh/{self.topic_url.strip('/')}"

    def _split_json_publish_target(self, full_url: str) -> tuple[str, str] | None:
        parsed = urlparse(full_url)
        parts = [seg for seg in parsed.path.split("/") if seg]
        if parsed.scheme in ("http", "https") and parsed.netloc and len(parts) == 1:
            return f"{parsed.scheme}://{parsed.netloc}", parts[0]
        return None

    async def send_raw(
        self,
        title: str,
        body: str,
        priority: str = "default",
        tags: list[str] | None = None,
        category: str = "ALERT",
    ) -> AlertDispatchResult:
        if self._telegram_mirror is not None:
            try:
                await self._telegram_mirror(title, body, category)
            except Exception:
                pass
        url = self._resolve_url()
        if not url:
            if self.state_store is not None:
                self.state_store.log_audit(
                    category=category,
                    severity="INFO",
                    message=f"[DRY-RUN NTFY] {title}: {body}",
                    payload={"priority": priority, "tags": tags or []},
                )
            return AlertDispatchResult(
                delivered=False,
                dry_run=True,
                target_url="",
                title=title,
                body=body,
                error="Chưa cấu hình NTFY_TOPIC_URL",
            )

        json_target = self._split_json_publish_target(url)
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                if json_target is not None:
                    root_url, topic_name = json_target
                    payload: dict[str, Any] = {
                        "topic": topic_name,
                        "title": title,
                        "message": body,
                        "priority": PRIORITY_MAP.get(priority.lower(), 3),
                    }
                    if tags:
                        payload["tags"] = tags
                    resp = await client.post(root_url, json=payload)
                else:
                    headers: dict[str, str] = {
                        "Title": title.encode("ascii", errors="ignore").decode("ascii") or "AlphaVN Alert",
                        "Priority": priority,
                    }
                    if tags:
                        headers["Tags"] = ",".join(tags)
                    resp = await client.post(url, content=body.encode("utf-8"), headers=headers)

                ok = 200 <= resp.status_code < 300
                if self.state_store is not None:
                    self.state_store.log_audit(
                        category=category,
                        severity="INFO" if ok else "WARNING",
                        message=f"[NTFY {resp.status_code}] {title}",
                        payload={"body": body, "status_code": resp.status_code},
                    )
                return AlertDispatchResult(
                    delivered=ok,
                    dry_run=False,
                    target_url=url,
                    status_code=resp.status_code,
                    title=title,
                    body=body,
                    error="" if ok else f"HTTP {resp.status_code}",
                )
        except Exception as exc:
            if self.state_store is not None:
                self.state_store.log_audit(
                    category=category,
                    severity="ERROR",
                    message=f"[NTFY FAILED] {title}: {exc}",
                    payload={"body": body},
                )
            return AlertDispatchResult(
                delivered=False,
                dry_run=False,
                target_url=url,
                title=title,
                body=body,
                error=str(exc),
            )

    async def notify_signal(
        self,
        symbol: str,
        action: str,
        entry_price_vnd: float,
        stop_loss_vnd: float,
        conviction_score: float,
        risk_reward: float,
        ai_verdict: dict[str, Any] | None = None,
        recommended_shares: int | None = None,
        take_profit_vnd: float | None = None,
    ) -> AlertDispatchResult:
        ai_decision = "APPROVE"
        if ai_verdict:
            verdict_inner = ai_verdict.get("verdict", ai_verdict)
            ai_decision = str(verdict_inner.get("decision", "APPROVE"))

        tp_px = take_profit_vnd or round(entry_price_vnd + max(entry_price_vnd - stop_loss_vnd, entry_price_vnd * 0.05) * max(1.8, risk_reward), 0)
        qty_txt = f"{recommended_shares:,} cổ phiếu" if recommended_shares and recommended_shares > 0 else "Theo ngân sách khả dụng"
        cost_txt = f" (~{recommended_shares * entry_price_vnd * 1.0003:,.0f} đ)" if recommended_shares and recommended_shares > 0 else ""

        title = f"Tín hiệu AI: {action} {symbol} ({conviction_score:.0f}/100 điểm)"
        body = (
            f"• Mã CP: {symbol} | Khuyến nghị: {action}\n"
            f"• NÊN MUA: {qty_txt} tại giá {entry_price_vnd:,.0f} đ/cp{cost_txt}\n"
            f"• KHI NÀO BÁN CHỐT LỜI: Bán tại {tp_px:,.0f} đ/cp (Tỷ lệ Lãi/Lỗ {risk_reward:.2f}x)\n"
            f"• KHI NÀO BÁN CẮT LỖ: Bán bảo vệ vốn nếu thủng {stop_loss_vnd:,.0f} đ/cp\n"
            f"• Phán quyết AI đọc tin: {ai_decision}"
        )
        return await self.send_raw(
            title=title,
            body=body,
            priority="high" if conviction_score >= 75 else "default",
            tags=["chart_with_upwards_trend", symbol.lower()],
            category="SIGNAL_ALERT",
        )

    async def notify_order_fill(
        self,
        symbol: str,
        side: str,
        quantity: int,
        fill_price_vnd: float,
        stop_loss_vnd: float | None,
        conviction_score: float | None,
        ai_decision: str | None = None,
        top_red_flag: str | None = None,
        take_profit_vnd: float | None = None,
        order_id: str | None = None,
    ) -> AlertDispatchResult:
        up_side = side.upper()
        is_buy = "BUY" in up_side
        is_live = "LIVE" in up_side
        mode_tag = "TIỀN THẬT ENTRADE X" if is_live else "VÍ TẬP"
        order_tag = f" (#{order_id})" if order_id else ""

        if is_buy:
            total_buy_vnd = quantity * fill_price_vnd * 1.0003
            sl_px = stop_loss_vnd or round(fill_price_vnd * 0.94 / 50.0) * 50.0
            tp_px = take_profit_vnd or round(fill_price_vnd * 1.15 / 50.0) * 50.0
            est_profit = max(0.0, (tp_px * 0.9987 - fill_price_vnd * 1.0003) * quantity)
            est_loss = max(0.0, (fill_price_vnd * 1.0003 - sl_px * 0.9987) * quantity)

            title = f"[{mode_tag}] ĐÃ ĐẶT MUA {quantity} cp {symbol} @ {fill_price_vnd:,.0f}đ"
            body = (
                f"• LỆNH MUA{order_tag}: Mua {quantity:,} cổ phiếu {symbol} giá {fill_price_vnd:,.0f} đ/cp\n"
                f"• TỔNG TIỀN MUA: ~{total_buy_vnd:,.0f} đ (Gói Tiền Mặt 100%)\n"
                f"• BÁN CHỐT LỜI TẠI: {tp_px:,.0f} đ/cp (Thu về ~{quantity * tp_px * 0.9987:,.0f} đ | Lãi +{est_profit:,.0f} đ)\n"
                f"• BÁN CẮT LỖ NẾU THỦNG: {sl_px:,.0f} đ/cp (Rủi ro tối đa -{est_loss:,.0f} đ)\n"
                f"• Robot AI sẽ tự canh T+2.5 hàng về và báo/bán đúng điểm trên!"
            )
            tags = ["white_check_mark", "moneybag", symbol.lower()]
        else:
            net_proceeds = quantity * fill_price_vnd * 0.9987
            title = f"[{mode_tag}] ĐÃ ĐẶT BÁN {quantity} cp {symbol} @ {fill_price_vnd:,.0f}đ"
            body = (
                f"• LỆNH BÁN{order_tag}: Bán {quantity:,} cổ phiếu {symbol} tại giá {fill_price_vnd:,.0f} đ/cp\n"
                f"• TIỀN THU VỀ TÀI KHOẢN (sau phí & thuế 0,1%): ~{net_proceeds:,.0f} đ\n"
                f"• Lý do thực thi: {top_red_flag or ai_decision or 'Chốt lời / Bảo vệ vốn tự động theo 104 Huyền thoại + 108 Toán'}"
            )
            tags = ["money_with_wings", symbol.lower()]

        return await self.send_raw(
            title=title,
            body=body,
            priority="high" if is_live else "default",
            tags=tags,
            category="ORDER_ALERT",
        )

    async def notify_otp_unlock_needed(self, available_cash_vnd: float) -> AlertDispatchResult:
        title = "Sàn mở cửa! Mở khóa OTP 8H để Robot AI tự đánh"
        body = (
            f"• Sàn chứng khoán đang trong giờ khớp lệnh ({datetime.now(tz=ICT_TZ).strftime('%H:%M')}).\n"
            f"• Số dư tiền thật sẵn sàng: {available_cash_vnd:,.0f} đ.\n"
            f"• Hãy mở trang AlphaVN -> Nhập 6 số Smart OTP Entrade X (mất 10 giây, dùng suốt 8 tiếng) để Robot AI tự động mua/bán sinh lời hôm nay!"
        )
        return await self.send_raw(
            title=title,
            body=body,
            priority="high",
            tags=["key", "bell"],
            category="OTP_REMINDER",
        )

    async def notify_kill_switch(self, reason: str, drawdown_pct: float) -> AlertDispatchResult:
        title = "KHẨN CẤP: Đã Kích Hoạt Khóa Bảo Vệ Tài Khoản"
        body = (
            f"• Tạm ngưng mọi lệnh MUA tự động lúc {datetime.now(tz=ICT_TZ).strftime('%H:%M:%S %d/%m/%Y')}\n"
            f"• Mức sụt giảm trong ngày: {drawdown_pct * 100:.2f}%\n"
            f"• Lý do: {reason}"
        )
        return await self.send_raw(
            title=title,
            body=body,
            priority="urgent",
            tags=["rotating_light", "warning"],
            category="KILL_SWITCH_ALERT",
        )
