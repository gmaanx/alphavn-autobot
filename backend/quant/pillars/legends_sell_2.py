from typing import Any, Literal
import numpy as np
import pandas as pd
from backend.quant.pillars.legends_models_utils import (
    LegendSchoolSummary, PositionExitAdvice, SignalLiteral, WorldKnowledgeSynthesis, WorldMasterVote,
    _clamp_sc, _ema_arr, _estimate_hurst_np, _rsi_last, _score_to_sig, _wilder_ema, _wma_tail,
)

def _sell_step_2(buy_price_vnd, days_held, gross_pct, hard_stop, last_px, market_breadth_pct, net_pnl, next_target, quantity, reasons, rsi_now, sleeve_mode, smart_trailing, symbol, world) -> Any:
    if sleeve_mode == "MOONSHOT_50_PLUS":
        if gross_pct >= 45.0 and (last_px <= smart_trailing or world.weinstein_stage in (3, 4)):
            reasons.append(
                f"Nấc 3 Siêu Đột Biến (>50%) đã bùng nổ lớn ({gross_pct:+.2f}%) và vừa chạm sàn khóa siêu lãi ({smart_trailing:,.0f}đ) hoặc sang Giai đoạn 3."
            )
            reasons.append("Thu hoạch toàn bộ siêu cổ nhân tài khoản về ví an toàn.")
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
                headline_vi=f"CHỐT SIÊU SÓNG ĐỘT BIẾN >50% — Khóa Trọn Đại Thắng ({gross_pct:+.2f}% / {net_pnl:+,.0f}đ)",
                instruction_vi=f"BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để thu hoạch siêu sóng.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            )
        if gross_pct >= 52.0 and rsi_now >= 83.0:
            half_qty = max(1, quantity // 2)
            reasons.append(
                f"Nấc 3 Siêu Đột Biến đã vượt mốc +50% ({gross_pct:+.2f}%) và RSI chạm {rsi_now:.1f}."
            )
            reasons.append(
                f"Luật O'Neil & Livermore: Đút túi 1/2 ({half_qty} cp) khóa chắc thành quả >50%, giữ 1/2 còn lại gồng tới +80%..+100% với sàn {smart_trailing:,.0f}đ!"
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
                action_code="CHOT_LOI_MOT_NUA",
                headline_vi=f"KHÓA 1/2 SIÊU SÓNG >50% ({half_qty} CP) — Nửa Còn Lại Gồng Tới +100%!",
                instruction_vi=f"Bán {half_qty} cp {symbol.upper()} quanh {last_px:,.0f}đ; phần còn lại giữ chặt trên {smart_trailing:,.0f}đ.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            )
        if days_held >= 8 and -3.5 <= gross_pct < 3.0 and world.elder_impulse_color != "GREEN":
            reasons.append(
                f"Nấc 3 Siêu Đột Biến đã giữ {days_held} phiên nhưng vẫn dậm chân ({gross_pct:+.2f}% < +3.0%) và thiếu xung lực xanh."
            )
            reasons.append("Giải phóng vốn khỏi mã chậm để đảo sang hạt giống siêu sóng >50% mới.")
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
                headline_vi=f"TIME-STOP 8 PHIÊN NẤC SIÊU SÓNG — Đảo Vốn Sang Hạt Giống >50% Mới ({gross_pct:+.2f}%)",
                instruction_vi=f"BÁN toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để xoay vốn.",
                trailing_stop_vnd=smart_trailing,
                hard_stop_vnd=hard_stop,
                next_profit_target_vnd=next_target,
                reasons_vi=reasons,
            )

    if (
        sleeve_mode == "ROCKET_10_25"
        and market_breadth_pct < 34.0
        and gross_pct >= 3.8
        and world.elder_impulse_color != "GREEN"
        and (world.weinstein_stage != 2 or last_px <= world.chandelier_trailing_stop_vnd * 1.010 or rsi_now >= 74.0)
    ):
        reasons.append(
            f"Chế độ Đa Thời Tiết All-Weather: Thị trường chung đang yếu/phân hóa ({market_breadth_pct:.0f}% trên EMA20) và đà tăng ngắn hạn chững lại ở mức lãi {gross_pct:+.2f}%."
        )
        reasons.append(
            "Kỷ luật Tích Tiểu Thành Đại: Đút túi tiền thật ngay lúc này thay vì để cổ phiếu trả lại hết lãi, sau đó đảo sang kèo Lò Xo RSI(2) mới trong 60 giây!"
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
            headline_vi=f"CHỐT LỜI LINH HOẠT MÙA SÀN ĐỎ — Tích Tiểu Thành Đại ({gross_pct:+.2f}% / {net_pnl:+,.0f}đ)",
            instruction_vi=f"BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để khóa lãi vào ví và xoay vòng mới.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if sleeve_mode != "MOONSHOT_50_PLUS" and gross_pct >= 10.5 and (last_px <= world.chandelier_trailing_stop_vnd or world.weinstein_stage in (3, 4)):
        reasons.append(
            f"Ngăn Tên Lửa đã vượt ngưỡng đại sóng >+10% ({gross_pct:+.2f}%) và vừa chạm mốc khóa lãi Chandelier ({world.chandelier_trailing_stop_vnd:,.0f}đ) hoặc sang Giai đoạn 3."
        )
        reasons.append("Khóa trọn thành quả đại sóng >10% vào túi trước khi thị trường điều chỉnh.")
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
            headline_vi=f"BÁN KHÓA ĐẠI SÓNG >10% — Thu Trọn Lãi Lớn Vào Túi ({gross_pct:+.2f}% / {net_pnl:+,.0f}đ)",
            instruction_vi=f"Đặt lệnh BÁN LO toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để khóa đại sóng.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if gross_pct >= 14.0 and rsi_now >= 78.0:
        half_qty = max(1, quantity // 2)
        reasons.append(
            f"Ngăn Tên Lửa đang lãi cực đậm ({gross_pct:+.2f}%) và chỉ báo RSI đạt {rsi_now:.1f} (hưng phấn cao độ)."
        )
        reasons.append(
            f"Chiến thuật Mark Minervini & Dan Zanger: Chốt lời 1/2 ({half_qty} cp) đút túi đại sóng, giữ 1/2 còn lại gồng tiếp hướng tới +20%..+25% với chặn lãi {smart_trailing:,.0f}đ!"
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
            action_code="CHOT_LOI_MOT_NUA",
            headline_vi=f"CHỐT LỜI 1/2 ĐẠI SÓNG ({half_qty} CP) — Nửa Còn Lại Gồng Tới +20%..+25%!",
            instruction_vi=f"Bán {half_qty} cp {symbol.upper()} quanh {last_px:,.0f}đ khóa lãi; phần còn lại gồng tiếp với chặn lãi {smart_trailing:,.0f}đ.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if days_held >= 5 and -2.8 <= gross_pct < 3.0 and world.elder_impulse_color != "GREEN":
        reasons.append(
            f"Luật Time-Stop 5 Phiên của Dan Zanger: Đã giữ {days_held} ngày làm việc nhưng cổ phiếu chỉ bò ngang ({gross_pct:+.2f}% < +3.0%) và thiếu xung lực xanh."
        )
        reasons.append(
            "Siêu cổ phiếu thật sự phải nổ ngay sau điểm mua — kiên quyết trảm mã rùa bò để lấy tiền múc siêu cổ Tên Lửa mới!"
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
            headline_vi=f"TIME-STOP 5 PHIÊN TRẢM RÙA BÒ — Đảo Vốn Sang Tên Lửa Mới ({gross_pct:+.2f}%)",
            instruction_vi=f"BÁN toàn bộ {quantity} cp {symbol.upper()} quanh {last_px:,.0f}đ để thu hồi vốn xoay sang siêu cổ bùng nổ.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    if world.weinstein_stage == 2 and world.elder_impulse_color != "RED":
        reasons.append(
            f"Cổ phiếu vẫn đang ở Giai đoạn 2 Tăng tốc ({world.bullish_masters_count}/{world.total_masters} huyền thoại thế giới ủng hộ) — ĐỪNG BÁN NON!"
        )
        reasons.append(
            f"Bí quyết thắng to: Kiên nhẫn ngồi yên gồng lãi, nâng mức chặn lãi động lên {smart_trailing:,.0f}đ và hướng tới mục tiêu {next_target:,.0f}đ."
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
            action_code="GONG_LAI_THEO_SONG",
            headline_vi=f"GIỮ TIẾP ĐỂ THẮNG LỚN — Sóng Tăng Còn Khỏe ({gross_pct:+.2f}%)",
            instruction_vi=f"Hôm nay KHÔNG BÁN. Chỉ bán khi giá đóng cửa rơi xuống dưới mốc chặn lãi động {smart_trailing:,.0f}đ.",
            trailing_stop_vnd=smart_trailing,
            hard_stop_vnd=hard_stop,
            next_profit_target_vnd=next_target,
            reasons_vi=reasons,
        )

    reasons.append(
        f"Giá đang đi ngang tích lũy ({gross_pct:+.2f}%), chưa chạm điểm cắt lỗ ({hard_stop:,.0f}đ) và cũng chưa bứt phá hết sóng."
    )
    reasons.append(
        f"Nếu giá thủng {smart_trailing:,.0f}đ thì bán ra bảo vệ vốn; nếu vượt {world.darvas_box_top_vnd:,.0f}đ sẽ bước vào nhịp tăng mới."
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
        action_code="GIU_QUAN_SAT",
        headline_vi=f"GIỮ QUAN SÁT THÊM — Tuân Thủ Mốc Bảo Vệ {smart_trailing:,.0f}đ",
        instruction_vi=f"Tiếp tục nắm giữ có kỷ luật, đặt cảnh báo nếu giá lùi về {smart_trailing:,.0f}đ.",
        trailing_stop_vnd=smart_trailing,
        hard_stop_vnd=hard_stop,
        next_profit_target_vnd=next_target,
        reasons_vi=reasons,
    )
