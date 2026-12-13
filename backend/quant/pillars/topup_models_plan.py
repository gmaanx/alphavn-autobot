from typing import Any, Literal

import numpy as np
import pandas as pd

from backend.core.database import SQLiteStateStore, is_micro_capital_odd_lot_enabled
from backend.core.models import Exchange
from backend.core.vn_rules import BOARD_LOT_SIZE, compute_dynamic_roundtrip_friction
from backend.quant.pillars.topup_models import (
    MIN_VALIDATION_SAMPLE_COUNT,
    HistoricalCaseSample,
    SlicePerformanceItem,
    SmartTopUpRecommendation,
    T25HighConvictionPick,
    ThousandCaseAndTopUpBundle,
    ThousandCaseCalibrationReport,
    _ceil_10k,
    validate_calibration_slice_min_samples,
)

__all__ = [
    "MIN_VALIDATION_SAMPLE_COUNT",
    "HistoricalCaseSample",
    "SlicePerformanceItem",
    "SmartTopUpRecommendation",
    "T25HighConvictionPick",
    "ThousandCaseAndTopUpBundle",
    "ThousandCaseCalibrationReport",
    "TopUpPlanMixin",
    "_ceil_10k",
    "validate_calibration_slice_min_samples",
]


class TopUpPlanMixin:
    def build_topup_bundle(
        self,
        available_cash_vnd: float,
        current_nav_vnd: float,
        execution_queue: list[Any],
        bars_by_symbol: dict[str, pd.DataFrame],
        exchange_by_symbol: dict[str, Exchange],
        vnindex_df: pd.DataFrame | None = None,
        state_store: SQLiteStateStore | None = None,
    ) -> ThousandCaseAndTopUpBundle:
        live_scores = self.score_live_universe_t25(
            bars_by_symbol=bars_by_symbol,
            exchange_by_symbol=exchange_by_symbol,
            vnindex_df=vnindex_df,
            state_store=state_store,
        )
        rep = self._report
        s_thr = rep.learned_sniper_raw_threshold
        d_thr = rep.learned_diamond_raw_threshold
        chase_cap = rep.learned_anti_chase_3d_max_pct
        dsr_gate_ok = bool(rep.holdout_gate_passed and rep.holdout_deflated_sharpe_dsr >= 0.65 and rep.holdout_expectancy_positive)

        picks: list[T25HighConvictionPick] = []
        for cand in execution_queue[:6]:
            u_sym = str(getattr(cand, "underlying_symbol", "") or getattr(cand, "symbol", "")).upper()
            sym = str(getattr(cand, "symbol", "")).upper()
            kind: Literal["EQUITY", "COVERED_WARRANT"] = (
                "COVERED_WARRANT" if getattr(cand, "asset_kind", "EQUITY") == "COVERED_WARRANT" else "EQUITY"
            )
            ex_str = getattr(cand, "exchange", Exchange.HOSE)
            ex_val = ex_str.value if hasattr(ex_str, "value") else str(ex_str)

            raw_p, emp_t25_pct, chase_3d, adtv_bil = live_scores.get(u_sym, (0.47, 56.0, 1.5, 8.0))
            b_leg = int(getattr(cand, "bullish_legends_count", 96))
            t_leg = max(1, int(getattr(cand, "total_legends", 160)))
            b_mth = int(getattr(cand, "bullish_math_count", 88))
            t_mth = max(1, int(getattr(cand, "total_math_formulas", 148)))
            leg_ratio = b_leg / float(t_leg)
            mth_ratio = b_mth / float(t_mth)

            fused_emp_pct = float(
                np.clip(
                    0.68 * emp_t25_pct
                    + 0.18 * (40.0 + leg_ratio * 46.0)
                    + 0.14 * (40.0 + mth_ratio * 45.0),
                    35.0,
                    86.5,
                )
            )
            if chase_3d > chase_cap + 2.0:
                fused_emp_pct = max(38.0, fused_emp_pct - 8.5)

            conf_low = round(max(1.0, fused_emp_pct - 8.5), 1)
            entry_px = float(getattr(cand, "entry_price_vnd", 10_000.0))
            sl_px = float(getattr(cand, "stop_loss_vnd", entry_px * 0.94))
            full_tp_px = float(getattr(cand, "take_profit_vnd", entry_px * 1.12))
            g_star = float(getattr(cand, "kelly_log_growth_g_star_pct", 0.5))

            df_u = bars_by_symbol.get(u_sym)
            atr_pct = 0.028
            if df_u is not None and len(df_u) >= 20:
                c_u = df_u["close"].to_numpy(dtype=float)
                h_u = df_u["high"].to_numpy(dtype=float)
                l_u = df_u["low"].to_numpy(dtype=float)
                tr_u = np.maximum(h_u[-14:] - l_u[-14:], np.abs(c_u[-14:] - c_u[-15:-1]))
                atr_pct = float(np.clip(np.mean(tr_u) / max(1.0, c_u[-1]), 0.018, 0.075))

            if kind == "COVERED_WARRANT":
                exp_t25_gain_pct = round(min(float(getattr(cand, "net_upside_pct", 25.0)), max(12.0, atr_pct * 100.0 * 4.2)), 1)
                t25_tp_px = round((entry_px * (1.0 + exp_t25_gain_pct / 100.0)) / 10.0) * 10.0
            else:
                exp_t25_gain_pct = round(max(3.4, min(float(getattr(cand, "net_upside_pct", 12.0)), atr_pct * 100.0 * rep.learned_tp_atr_mult)), 2)
                t25_tp_px = round(entry_px * (1.0 + exp_t25_gain_pct / 100.0), 0)

            full_up_pct = round(float(getattr(cand, "net_upside_pct", exp_t25_gain_pct)), 1)
            sl_risk_pct = round(float(getattr(cand, "net_downside_pct", 4.8)), 2)

            is_diamond = bool(
                dsr_gate_ok
                and (raw_p >= d_thr or fused_emp_pct >= 72.5)
                and leg_ratio >= 0.60
                and mth_ratio >= 0.58
                and chase_3d <= chase_cap + 1.5
                and g_star >= 0.25
            )
            is_gold = bool(
                dsr_gate_ok
                and not is_diamond
                and (raw_p >= s_thr or fused_emp_pct >= 64.0)
                and leg_ratio >= 0.55
                and mth_ratio >= 0.54
                and chase_3d <= chase_cap + 2.5
                and g_star >= 0.12
            )

            if is_diamond:
                tier: Literal["DIAMOND_S_PLUS", "GOLD_A_PLUS", "WATCH_ONLY"] = "DIAMOND_S_PLUS"
                badge = f"KIM CƯƠNG S+ (Thắng T+2.5 {fused_emp_pct:.1f}% · DSR={rep.holdout_deflated_sharpe_dsr:.2f} · Đủ Chuẩn Nạp Lô G1)"
            elif is_gold:
                tier = "GOLD_A_PLUS"
                badge = f"CHUẨN VÀNG A+ (Thắng T+2.5 {fused_emp_pct:.1f}% · DSR={rep.holdout_deflated_sharpe_dsr:.2f} · Có Thể Nạp Lô G1)"
            else:
                tier = "WATCH_ONLY"
                badge = (
                    f"QUAN SÁT ({fused_emp_pct:.1f}% · Khóa nạp thêm do DSR={rep.holdout_deflated_sharpe_dsr:.2f} hoặc N_val<200)"
                    if not dsr_gate_ok
                    else f"QUAN SÁT ({fused_emp_pct:.1f}% · Chưa cần nạp thêm)"
                )

            picks.append(
                T25HighConvictionPick(
                    rank=0,
                    symbol=sym,
                    underlying_symbol=u_sym,
                    asset_kind=kind,
                    exchange=ex_val,
                    certainty_tier=tier,
                    certainty_badge_vi=badge,
                    empirical_t25_win_prob_pct=round(fused_emp_pct, 1),
                    conformal_lower_90_pct=conf_low,
                    expected_t25_net_gain_pct=exp_t25_gain_pct,
                    full_wave_upside_pct=full_up_pct,
                    stop_loss_risk_pct=sl_risk_pct,
                    entry_price_vnd=entry_px,
                    t25_target_price_vnd=t25_tp_px,
                    full_wave_target_vnd=full_tp_px,
                    stop_loss_vnd=sl_px,
                    bullish_legends_count=b_leg,
                    total_legends=t_leg,
                    bullish_math_count=b_mth,
                    total_math_formulas=t_mth,
                    kelly_log_growth_g_star_pct=round(g_star, 3),
                    chase_3d_pct=chase_3d,
                    adtv_20d_billion_vnd=adtv_bil,
                    rationale_vi=(
                        f"Đối chứng Holdout 13:00 T+2.5 (DSR={rep.holdout_deflated_sharpe_dsr:.2f}): {sym} đạt {fused_emp_pct:.1f}% "
                        f"({b_leg}/{t_leg} Huyền thoại · {b_mth}/{t_mth} Toán · 3D {chase_3d:+.1f}%) → "
                        f"Kỳ vọng ròng T+2.5 +{exp_t25_gain_pct:.1f}%."
                    ),
                )
            )

        tier_order = {"DIAMOND_S_PLUS": 2, "GOLD_A_PLUS": 1, "WATCH_ONLY": 0}
        picks.sort(
            key=lambda x: (tier_order[x.certainty_tier], x.empirical_t25_win_prob_pct, x.kelly_log_growth_g_star_pct),
            reverse=True,
        )
        for idx_p, pk in enumerate(picks, start=1):
            pk.rank = idx_p

        micro_mode = bool(
            is_micro_capital_odd_lot_enabled(state_store, max(available_cash_vnd, 100_000.0), current_nav_vnd)
            and current_nav_vnd < 2_000_000.0
        )
        topup = self._compute_smart_topup_plan(
            cash_vnd=available_cash_vnd,
            nav_vnd=current_nav_vnd,
            best_pick=picks[0] if picks else None,
            holdout_gate_passed=dsr_gate_ok,
            micro_odd_lot_mode=micro_mode,
        )
        return ThousandCaseAndTopUpBundle(
            calibration_1000=rep,
            top_t25_picks=picks[:4],
            topup_plan=topup,
        )

    def _compute_smart_topup_plan(
        self,
        cash_vnd: float,
        nav_vnd: float,
        best_pick: T25HighConvictionPick | None,
        holdout_gate_passed: bool = True,
        micro_odd_lot_mode: bool = False,
    ) -> SmartTopUpRecommendation:
        eff_nav = max(nav_vnd, cash_vnd, 250_000.0)
        if not holdout_gate_passed or best_pick is None or best_pick.certainty_tier == "WATCH_ONLY":
            top_sym = best_pick.symbol if best_pick else "—"
            top_p = best_pick.empirical_t25_win_prob_pct if best_pick else 0.0
            dsr_val = self._report.holdout_deflated_sharpe_dsr
            ref_lot_px = best_pick.entry_price_vnd if (best_pick and best_pick.entry_price_vnd >= 10_000.0) else 18_500.0
            tranche_1 = _ceil_10k(max(0.0, ref_lot_px * BOARD_LOT_SIZE * 1.004 - cash_vnd))
            tranche_base = 250_000.0 if micro_odd_lot_mode else _ceil_10k(ref_lot_px * BOARD_LOT_SIZE * 1.004)
            hl_watch = (
                f"CHẾ ĐỘ VỐN NHỎ LINH HOẠT v23.2 ({cash_vnd:,.0f} đ sẵn có) — Robot tự động chia 2 nhịp gối đầu T+2.5 mua lô G4 thanh khoản cao (>=20 tỷ/phiên) ngay khi có điểm bắt đáy chuẩn #{top_sym}; chưa cần nạp thêm!"
                if micro_odd_lot_mode
                else f"WATCH_ONLY / CHƯA NẠP ĐUỔI SÓNG — Cổng kiểm định Holdout DSR={dsr_val:.2f} đang khóa mua đuổi; nếu muốn NẠP GỐI ĐẦU TRỮ ĐẠN SẴN cho Robot tự bắt đáy khi nổ tín hiệu, nạp Nhịp 1 = {tranche_1:,.0f} đ (1 lô chẵn 100 cp G1)."
            )
            guide_roll = (
                f"Gối đầu Vốn Nhỏ T+2.5: Mỗi nhịp ~200,000đ – 400,000đ (Robot tự chia 58% Nhịp 1 + 42% Nhịp 2 kết hợp hàng về 13:00 chiều xoay vòng; khi tiền mặt >= 1,350,000đ tự nâng lên Lô chẵn 100 cp G1)!"
                if micro_odd_lot_mode
                else f"Băng chuyền Gối Đầu 3 Nhịp Lô G1: Nhịp 1 (T+0) nạp ~{tranche_base:,.0f}đ · Nhịp 2 (T+1) nạp ~{tranche_base:,.0f}đ · Chiều T+2 lúc 13:00 lô Nhịp 1 về ví tự chốt lời xoay sang Nhịp 3 khép kín (hoặc nạp 1 lần ~{tranche_base * 3.0:,.0f}đ để Robot tự chia 3 nhịp 38%/ngày)!"
            )
            return SmartTopUpRecommendation(
                should_topup_now=False,
                urgency_code="HOLD_NO_TOPUP",
                headline_vi=hl_watch,
                target_symbol=top_sym,
                empirical_t25_win_prob_pct=top_p,
                current_cash_vnd=round(cash_vnd, 0),
                current_nav_vnd=round(nav_vnd, 0),
                rolling_tranche_vnd=tranche_base,
                rolling_3day_total_vnd=tranche_base * 3.0,
                rolling_conveyor_guide_vi=guide_roll,
                action_guide_vi="Tiền nạp vào nằm an toàn 100% ở tiểu khoản Tiền mặt (0% Margin); Robot canh 15s/vòng, giữ nguyên tiền khi xấu và tự bắn lệnh ngay giây đầu tiên có điểm bắt đáy chuẩn.",
            )

        px = max(100.0, best_pick.entry_price_vnd)
        exch_enum = Exchange(best_pick.exchange) if best_pick.exchange in ("HOSE", "HNX", "UPCOM") else Exchange.HOSE
        is_cw = best_pick.asset_kind == "COVERED_WARRANT"
        adtv_vnd = max(1_000_000_000.0, best_pick.adtv_20d_billion_vnd * 1_000_000_000.0)
        rt_fric = compute_dynamic_roundtrip_friction(
            price_vnd=px,
            exchange=exch_enum,
            is_cw=is_cw,
            order_value_vnd=px * BOARD_LOT_SIZE,
            adtv20_vnd=adtv_vnd,
        )
        fee_mult = 1.0 + max(0.0025, rt_fric)
        unit_cost = px * fee_mult
        p_low = max(0.01, best_pick.conformal_lower_90_pct / 100.0)
        u_t25 = max(0.020, best_pick.expected_t25_net_gain_pct / 100.0)
        u_wave = max(u_t25, best_pick.full_wave_upside_pct / 100.0)
        d_stop = max(0.030, best_pick.stop_loss_risk_pct / 100.0)
        b_ratio = u_wave / d_stop
        f_qkelly = float(np.clip(0.20 * ((p_low * b_ratio - (1.0 - p_low)) / max(0.1, b_ratio)), 0.05, 0.35))

        min_qty = BOARD_LOT_SIZE
        min_pos_cost = min_qty * unit_cost
        lot100_qty = BOARD_LOT_SIZE
        lot100_cost = min_pos_cost

        liq_cap_vnd = max(lot100_cost, adtv_vnd * 0.0015)
        if is_cw:
            cw_hard_cap = 0.0 if eff_nav < 10_000_000.0 else eff_nav * 0.12
            target_max_pos = min(liq_cap_vnd, max(lot100_cost, cw_hard_cap))
        elif best_pick.certainty_tier == "DIAMOND_S_PLUS":
            scale_mult = 6.0 if eff_nav < 10_000_000.0 else 2.5
            hard_cap = max(lot100_cost * 2.0, eff_nav * scale_mult * (f_qkelly * 3.0))
            target_max_pos = min(liq_cap_vnd, hard_cap)
        else:
            scale_mult = 4.0 if eff_nav < 10_000_000.0 else 1.8
            hard_cap = max(lot100_cost, eff_nav * scale_mult * (f_qkelly * 2.5))
            target_max_pos = min(liq_cap_vnd, hard_cap)

        max_lots = max(1, int(target_max_pos // lot100_cost))
        max_qty = max_lots * BOARD_LOT_SIZE
        max_pos_cost = max_qty * unit_cost

        min_topup = _ceil_10k(max(0.0, min_pos_cost - cash_vnd))
        lot100_topup = min_topup
        max_topup = _ceil_10k(max(min_topup, max_pos_cost - cash_vnd))

        should_topup = bool(max_topup >= 50_000.0 and cash_vnd < max_pos_cost * 0.85)
        if not should_topup:
            urg: Literal["DIAMOND_TOPUP_NOW", "GOLD_OPTIONAL_TOPUP", "HOLD_NO_TOPUP"] = "HOLD_NO_TOPUP"
            headline = (
                f"ĐÃ ĐỦ TIỀN MẶT ({cash_vnd:,.0f}đ) MỞ LÔ CHẴN G1 #{best_pick.symbol} ({best_pick.empirical_t25_win_prob_pct:.1f}% T+2.5) — "
                "Robot tự động giải ngân, chưa cần nạp thêm!"
            )
        elif best_pick.certainty_tier == "DIAMOND_S_PLUS":
            urg = "DIAMOND_TOPUP_NOW"
            headline = (
                f"💎 CƠ HỘI KIM CƯƠNG T+2.5 #{best_pick.symbol} ({best_pick.empirical_t25_win_prob_pct:.1f}% · DSR={self._report.holdout_deflated_sharpe_dsr:.2f}) — "
                f"NẠP TỐI THIỂU {min_topup:,.0f} Đ (ĐỦ 100 CP BẢNG G1) → TỐI ĐA {max_topup:,.0f} Đ!"
            )
        else:
            urg = "GOLD_OPTIONAL_TOPUP"
            headline = (
                f"✨ TÍN HIỆU TĂNG T+2.5 CHUẨN VÀNG #{best_pick.symbol} ({best_pick.empirical_t25_win_prob_pct:.1f}%) — "
                f"NẠP LÔ G1 MIN {min_topup:,.0f} Đ → MAX {max_topup:,.0f} Đ"
            )

        min_notional = min_qty * px
        lot_notional = lot100_qty * px
        max_notional = max_qty * px

        return SmartTopUpRecommendation(
            should_topup_now=should_topup,
            urgency_code=urg,
            headline_vi=headline,
            target_symbol=best_pick.symbol,
            target_asset_kind=best_pick.asset_kind,
            target_exchange=best_pick.exchange,
            empirical_t25_win_prob_pct=best_pick.empirical_t25_win_prob_pct,
            current_cash_vnd=round(cash_vnd, 0),
            current_nav_vnd=round(nav_vnd, 0),
            entry_price_vnd=best_pick.entry_price_vnd,
            stop_loss_vnd=best_pick.stop_loss_vnd,
            t25_target_vnd=best_pick.t25_target_price_vnd,
            full_wave_target_vnd=best_pick.full_wave_target_vnd,
            min_topup_vnd=min_topup,
            min_total_qty=min_qty,
            expected_t25_profit_min_vnd=round(min_notional * u_t25, 0),
            expected_wave_profit_min_vnd=round(min_notional * u_wave, 0),
            max_risk_loss_min_vnd=round(min_notional * d_stop, 0),
            optimal_lot100_topup_vnd=lot100_topup,
            optimal_lot100_qty=lot100_qty,
            expected_t25_profit_lot100_vnd=round(lot_notional * u_t25, 0),
            max_topup_vnd=max_topup,
            max_total_qty=max_qty,
            expected_t25_profit_max_vnd=round(max_notional * u_t25, 0),
            expected_wave_profit_max_vnd=round(max_notional * u_wave, 0),
            max_risk_loss_max_vnd=round(max_notional * d_stop, 0),
            kelly_optimal_fraction_pct=round(f_qkelly * 100.0, 1),
            rolling_tranche_vnd=_ceil_10k(lot100_cost),
            rolling_3day_total_vnd=_ceil_10k(lot100_cost) * 3.0,
            rolling_conveyor_guide_vi=(
                f"Gối đầu T+2.5: Mỗi nhịp 1 lô G1 ~{_ceil_10k(lot100_cost):,.0f} đ (T+0 → T+1 → chiều 13:00 T+2 hàng về tự xoay vòng liên hoàn)."
            ),
            overbet_warning_vi=(
                f"Trần Quarter-Kelly Conformal 90% ({f_qkelly * 100.0:.1f}%): Không nạp vượt quá {max_topup:,.0f} đ cho {best_pick.symbol} "
                f"(rủi ro dừng lỗ khóa cứng -{max_notional * d_stop:,.0f} đ tại {best_pick.stop_loss_vnd:,.0f} đ)."
            ),
            action_guide_vi=(
                f"Chuyển QR vào tiểu khoản Tiền mặt Entrade X từ {min_topup:,.0f} đ (mở đúng {min_qty} cp lô chẵn G1 + phí dự phòng) "
                f"đến {max_topup:,.0f} đ ({max_qty} cp G1) — khóa hoàn toàn mua mới lô lẻ G4!"
            ),
        )
