from typing import Any

import numpy as np
import pandas as pd

from backend.quant.pillars.legends_models_utils import PositionExitAdvice, _rsi_last


def _sell_step_1(
    buy_price_vnd: float,
    days_held: int,
    df: pd.DataFrame,
    quantity: int,
    sleeve_mode: str,
    symbol: str,
    world: Any,
) -> Any:
    c = df["close"].to_numpy(dtype=float)
    last_px = float(c[-1])
    rsi_now = _rsi_last(c, 14)

    settled = days_held >= 3
    gross_pct = ((last_px - buy_price_vnd) / buy_price_vnd) * 100.0 if buy_price_vnd > 0 else 0.0
    net_pnl = (last_px * 0.9987 - buy_price_vnd * 1.0003) * quantity

    if sleeve_mode == "INCOME_RESERVE":
        hard_stop = round(buy_price_vnd * 0.960 / 50.0) * 50.0
        smart_trailing = round(
            max(
                hard_stop,
                min(world.chandelier_trailing_stop_vnd, last_px * 0.988),
                buy_price_vnd * 1.005 if gross_pct >= 2.2 else hard_stop,
            )
            / 50.0
        ) * 50.0
        next_target = round(max(buy_price_vnd * 1.045, min(buy_price_vnd * 1.065, world.asymmetric_upside_target_vnd)) / 50.0) * 50.0
    elif sleeve_mode == "MOONSHOT_50_PLUS":
        hard_stop = round(buy_price_vnd * 0.925 / 50.0) * 50.0
        if gross_pct >= 38.0:
            smart_trailing = round(
                max(
                    buy_price_vnd * 1.250,
                    min(world.chandelier_trailing_stop_vnd, last_px * 0.965),
                )
                / 50.0
            ) * 50.0
        elif gross_pct >= 22.0:
            smart_trailing = round((buy_price_vnd * 1.120) / 50.0) * 50.0
        elif gross_pct >= 8.0:
            smart_trailing = round((buy_price_vnd * 1.018) / 50.0) * 50.0
        else:
            smart_trailing = hard_stop
        next_target = round(max(buy_price_vnd * 1.520, world.asymmetric_upside_target_vnd) / 50.0) * 50.0
    else:
        hard_stop = round(buy_price_vnd * 0.940 / 50.0) * 50.0
        if gross_pct >= 10.5:
            smart_trailing = round(
                max(
                    buy_price_vnd * 1.065,
                    min(world.chandelier_trailing_stop_vnd, last_px * 0.985),
                )
                / 50.0
            ) * 50.0
        elif gross_pct >= 4.5:
            smart_trailing = round((buy_price_vnd * 1.008) / 50.0) * 50.0
        else:
            smart_trailing = hard_stop
        next_target = round(max(buy_price_vnd * 1.135, world.asymmetric_upside_target_vnd) / 50.0) * 50.0

    reasons: list[str] = []

    if not settled:
        reasons.append(
            f"Bạn mới giữ {days_held} ngày làm việc — theo luật bù trừ VSD Việt Nam (T+2.5), cổ phiếu phải chờ tới 13:00 chiều ngày làm việc thứ 2 sau ngày mua mới bán được."
        )
        reasons.append(
            f"Mốc bảo vệ vốn cần ghi nhớ ngay khi hàng về là {hard_stop:,.0f}đ; mục tiêu gồng lãi là {next_target:,.0f}đ."
        )
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=False,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CHO_HANG_VE_T25",
            headline_vi=f"CHỜ HÀNG VỀ T+2.5 — Hiện đang {gross_pct:+.2f}% ({net_pnl:+,.0f}đ)",
            instruction_vi="Hiện chưa thể đặt lệnh bán do vướng luật T+2.5. Robot sẽ tự động canh bán khi hàng về đủ điều kiện.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        ), None

    if last_px <= hard_stop or (gross_pct <= -3.6 and world.weinstein_stage == 4):
        reasons.append(
            f"Giá hiện tại ({last_px:,.0f}đ) đã xuyên thủng ngưỡng bảo vệ vốn Minervini ({hard_stop:,.0f}đ) hoặc rơi vào Giai đoạn 4 suy thoái."
        )
        reasons.append("Bài học sống còn của Hội đồng Huyền thoại: Cắt lỗ khi còn nhỏ để giữ tiền cho cơ hội thắng lớn kế tiếp.")
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CAT_LO_NGAY",
            exit_rule_code="HARD_STOP_LOSS",
            headline_vi=f"BÁN BẢO VỆ VỐN NGAY — Tránh Để Khoản Lỗ Phình To ({gross_pct:+.2f}%)",
            instruction_vi=f"BÁN toàn bộ {quantity} cp {symbol.upper()} quanh giá {last_px:,.0f}đ trong phiên khớp lệnh liên tục.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        ), None

    v_arr = df["volume"].to_numpy(dtype=float) if "volume" in df.columns else np.ones_like(c)
    vol_3d_avg = float(np.mean(v_arr[-3:])) if len(v_arr) >= 3 else float(v_arr[-1])
    vol_20d_avg = float(np.mean(v_arr[-20:])) if len(v_arr) >= 20 else float(np.mean(v_arr))
    ema20_now = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
    vwap_5d_den = float(np.sum(v_arr[-5:])) if len(v_arr) >= 5 else 0.0
    vwap_week = float(np.sum(c[-5:] * v_arr[-5:]) / vwap_5d_den) if vwap_5d_den > 0 else ema20_now
    net_pnl_pct_after_fee = ((last_px * 0.9984) - (buy_price_vnd * 1.0003)) / max(1.0, buy_price_vnd) * 100.0 if buy_price_vnd > 0 else 0.0
    open_now = float(df["open"].iloc[-1]) if "open" in df.columns and len(df) > 0 else last_px
    high_now = float(df["high"].iloc[-1]) if "high" in df.columns and len(df) > 0 else last_px
    low_now = float(df["low"].iloc[-1]) if "low" in df.columns and len(df) > 0 else last_px
    wick_now = (high_now - last_px) / max(1.0, high_now - low_now) if high_now > low_now else 0.0

    if (
        sleeve_mode != "MOONSHOT_50_PLUS"
        and (
            (4.80 <= net_pnl_pct_after_fee <= 14.5 and (last_px < open_now and wick_now >= 0.58))
            or (0.75 <= net_pnl_pct_after_fee < 2.35 and last_px < open_now and wick_now >= 0.65)
        )
        and world.elder_impulse_color != "GREEN"
    ):
        reasons.append(
            f"T25_EXHAUSTION_WICK_HARVEST (v25.0): Vị thế đang lãi ròng {net_pnl_pct_after_fee:+.2f}% sau phí thuế nhưng xuất hiện nến rút đầu/nến đỏ (râu trên {wick_now * 100.0:.0f}%)."
        )
        reasons.append(
            "Vá lỗ hổng 36,6% lệnh xanh quay đầu lỗ ở T+2.5: Thu hoạch tiền mặt ngay khi gặp áp lực xả rút đầu để bảo vệ tuyệt đối tỷ lệ thắng!"
        )
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="CHOT_LOI_TOAN_BO",
            exit_rule_code="T25_EXHAUSTION_WICK_HARVEST",
            headline_vi=f"CHỐT LÃI CHỐNG RÚT ĐẦU T+2.5 — Khóa Xanh {net_pnl_pct_after_fee:+.2f}% ({net_pnl:+,.0f}đ)",
            instruction_vi=f"BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ trước khi nến rút đầu trả lại lãi.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        ), None

    if (
        days_held >= 5
        and -1.5 <= net_pnl_pct_after_fee <= 1.5
        and vol_20d_avg > 0.0
        and vol_3d_avg < 0.70 * vol_20d_avg
        and (last_px < ema20_now or last_px < vwap_week)
    ):
        reasons.append(
            f"TIME_STOP_DEAD_MONEY: Đã nắm giữ {days_held} ngày làm việc nhưng lãi/lỗ ròng sau phí thuế bị đóng băng ở {net_pnl_pct_after_fee:+.2f}% (trong vùng [-1.5%, +1.5%])."
        )
        reasons.append(
            f"Khối lượng 3 phiên tụt áp ({vol_3d_avg / max(1.0, vol_20d_avg):.2f}x < 0.70x MA20) và giá nằm dưới EMA20 ({ema20_now:,.0f}đ) / VWAP tuần ({vwap_week:,.0f}đ) — SELL_NOW thu hồi sức mua!"
        )
        return PositionExitAdvice(
            symbol=symbol.upper(),
            buy_price_vnd=buy_price_vnd,
            current_price_vnd=last_px,
            quantity=quantity,
            days_held=days_held,
            settled_t25=True,
            gross_pnl_pct=round(gross_pct, 2),
            net_pnl_vnd=round(net_pnl, 0),
            action_code="SELL_NOW",
            exit_rule_code="TIME_STOP_DEAD_MONEY",
            headline_vi=f"TIME-STOP TIỀN CHẾT ({days_held} NGÀY) — BÁN NGAY THU HỒI SỨC MUA ({net_pnl_pct_after_fee:+.2f}%)",
            instruction_vi=f"SELL_NOW: BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để giải phóng vốn chết.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        ), None

    if sleeve_mode == "INCOME_RESERVE":
        if gross_pct >= 3.6:
            reasons.append(
                f"Ngăn Dự Phòng Lắt Nhắt (32% vốn) đã đạt mục tiêu thu hoạch nhanh ({gross_pct:+.2f}% >= +3.6%)."
            )
            reasons.append("Kỷ luật Tạ Đôi v14.0: Đút túi tiền mặt ngay lập tức và xoay vòng sang kèo mới trong 60 giây để lãi kép liên hoàn.")
            return PositionExitAdvice(
                symbol=symbol.upper(),
                buy_price_vnd=buy_price_vnd,
                current_price_vnd=last_px,
                quantity=quantity,
                days_held=days_held,
                settled_t25=True,
                gross_pnl_pct=round(gross_pct, 2),
                net_pnl_vnd=round(net_pnl, 0),
                action_code="CHOT_LOI_TOAN_BO",
                headline_vi=f"CHỐT LỜI NGĂN DỰ PHÒNG — Đút Túi Lắt Nhắt & Đảo Hàng 60s ({gross_pct:+.2f}% / {net_pnl:+,.0f}đ)",
                instruction_vi=f"BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để thu hoạch lãi nhanh và xoay vòng.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            ), None
        if days_held >= 4 and gross_pct < 1.5 and world.elder_impulse_color != "GREEN":
            reasons.append(
                f"Ngăn Dự Phòng đã giữ {days_held} phiên nhưng chỉ nhích {gross_pct:+.2f}% (< +1.5%) — vi phạm tốc độ quay vòng vốn."
            )
            reasons.append("Thu hồi tiền mặt ngay để đảo sang cổ phiếu có xung lực dòng tiền mạnh hơn.")
            return PositionExitAdvice(
                symbol=symbol.upper(),
                buy_price_vnd=buy_price_vnd,
                current_price_vnd=last_px,
                quantity=quantity,
                days_held=days_held,
                settled_t25=True,
                gross_pnl_pct=round(gross_pct, 2),
                net_pnl_vnd=round(net_pnl, 0),
                action_code="CHOT_LOI_TOAN_BO",
                headline_vi=f"ĐẢO VỐN NGĂN DỰ PHÒNG (TIME-STOP 4 PHIÊN) — Xoay Sang Kèo Nhanh Hơn ({gross_pct:+.2f}%)",
                instruction_vi=f"BÁN toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để giải phóng vốn dự phòng.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            ), None

    return None, (gross_pct, hard_stop, last_px, net_pnl, next_target, reasons, rsi_now, smart_trailing)
