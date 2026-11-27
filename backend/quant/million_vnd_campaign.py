import json
import math
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.core.vn_rules import round_price_to_tick
from backend.quant.all_weather_4season_engine import (
    AllWeatherDispatchReport,
    evaluate_all_weather_4season_engine,
)
from backend.quant.cw_black_scholes_sniper import (
    CoveredWarrantSniperReport,
    GLOBAL_CW_SNIPER,
)
from backend.quant.panel_ml_engine import GLOBAL_PANEL_STACKER


HMMRegimeCode = Literal[
    "BULL_ACCELERATION",
    "SELECTIVE_ROTATION",
    "CHOPPY_COMPRESSION",
    "DEFENSIVE_SHIELD",
]


class SectorLeadLagItem(BaseModel):
    sector_name: str
    stock_count: int
    avg_ret_3d_pct: float
    avg_ret_20d_pct: float
    lead_lag_acceleration: float
    avg_rel_volume: float
    rotation_stage_vi: str
    leader_symbol: str


class QullamaggieSetupItem(BaseModel):
    symbol: str
    company_name: str
    exchange: Exchange
    sector: str
    setup_type: Literal["EPISODIC_PIVOT", "HIGH_TIGHT_FLAG_VCP", "POCKET_PIVOT_LAUNCH"]
    setup_title_vi: str
    entry_price_vnd: float
    stop_loss_vnd: float
    target_price_vnd: float
    reward_risk_r: float
    adr_pct: float
    volume_surge_ratio: float
    quant_f_score_9: int
    conviction_score: float
    rationale_vi: str


class CompoundingMilestoneStep(BaseModel):
    step_index: int
    milestone_label_vi: str
    target_nav_vnd: float
    locked_floor_nav_vnd: float
    achieved: bool


class MillionVndCampaignPlan(BaseModel):
    baseline_principal_vnd: float
    current_nav_vnd: float
    available_cash_vnd: float
    cumulative_net_profit_vnd: float
    target_net_profit_vnd: float = 1_000_000.0
    target_nav_vnd: float
    progress_to_1m_pct: float
    remaining_profit_needed_vnd: float
    profit_cushion_vnd: float
    peak_nav_vnd: float
    locked_floor_nav_vnd: float
    current_milestone_vi: str
    progressive_exposure_mode: Literal[
        "PHASE1_PROTECT_BASE_BUILD_CUSHION",
        "PHASE2_PROFIT_FINANCED_CW_BOOST",
        "PHASE3_FULL_VELOCITY_COMPOUNDING",
    ]
    progressive_mode_vi: str
    auto_cw_booster_authorized: bool
    cw_allocation_cap_vnd: float
    estimated_waves_to_1m_profit: int
    blended_wave_return_target_pct: float
    hmm_regime: HMMRegimeCode
    hmm_regime_vi: str
    leading_sectors: list[SectorLeadLagItem]
    qullamaggie_setups: list[QullamaggieSetupItem]
    cw_sniper_report: CoveredWarrantSniperReport
    all_weather_report: AllWeatherDispatchReport
    month1_kpi_days_window: int = 22
    target_profit_per_t25_turn_vnd: float = 0.0
    staggered_conveyor_status_vi: str = ""
    scale_up_roadmap_vi: list[str] = []
    milestones: list[CompoundingMilestoneStep]
    mindset_coaching_vi: str
    action_blueprint_vi: str


def _load_or_update_campaign_state(
    state_store: SQLiteStateStore | None,
    current_nav_vnd: float,
) -> tuple[float, float]:
    default_base = 300_400.0 if 250_000.0 <= current_nav_vnd <= 340_000.0 else max(100_000.0, current_nav_vnd)
    if state_store is None:
        return default_base, max(default_base, current_nav_vnd)

    raw = state_store.get_kv("v16_million_campaign_state")
    base_p = default_base
    peak_n = current_nav_vnd
    if raw:
        try:
            d = json.loads(raw)
            if isinstance(d, dict):
                saved_b = float(d.get("baseline_principal_vnd") or default_base)
                saved_pk = float(d.get("peak_nav_vnd") or current_nav_vnd)
                if current_nav_vnd > saved_pk + 75_000.0 and (current_nav_vnd - saved_pk) > saved_pk * 0.28:
                    deposit_delta = round((current_nav_vnd - saved_pk) / 10_000.0) * 10_000.0
                    base_p = saved_b + max(0.0, deposit_delta)
                else:
                    base_p = saved_b
                peak_n = max(saved_pk, current_nav_vnd)
        except Exception:
            base_p = default_base
            peak_n = max(default_base, current_nav_vnd)
    else:
        peak_n = max(base_p, current_nav_vnd)

    state_store.set_kv(
        "v16_million_campaign_state",
        json.dumps(
            {
                "baseline_principal_vnd": round(base_p, 0),
                "peak_nav_vnd": round(peak_n, 0),
            }
        ),
    )
    return base_p, peak_n


def _detect_hmm_market_regime(
    bars_by_symbol: dict[str, pd.DataFrame],
    vnindex_df: pd.DataFrame | None,
) -> tuple[HMMRegimeCode, str]:
    above_ema20 = 0
    pos_3d = 0
    total_s = 0
    for sym, df in bars_by_symbol.items():
        if sym == "VNINDEX" or len(df) < 30:
            continue
        c = df["close"].to_numpy(dtype=float)
        ema20 = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
        total_s += 1
        if c[-1] >= ema20:
            above_ema20 += 1
        if len(c) >= 4 and c[-1] > c[-4] * 1.005:
            pos_3d += 1

    breadth_pct = (above_ema20 / max(1, total_s)) * 100.0
    thrust_pct = (pos_3d / max(1, total_s)) * 100.0
    vni_abv20 = True
    if vnindex_df is not None and len(vnindex_df) >= 25:
        vc = vnindex_df["close"].to_numpy(dtype=float)
        v_ema20 = float(pd.Series(vc).ewm(span=20, adjust=False).mean().iloc[-1])
        vni_abv20 = bool(vc[-1] >= v_ema20 * 0.996)

    if vni_abv20 and breadth_pct >= 56.0 and thrust_pct >= 42.0:
        return (
            "BULL_ACCELERATION",
            f"PHA TĂNG TỐC ĐẠI SÓNG ({breadth_pct:.0f}% mã trên EMA20) — Thuận gió mở tối đa Lãi Kép & Đòn bẩy CW",
        )
    if breadth_pct >= 38.0 or thrust_pct >= 32.0:
        return (
            "SELECTIVE_ROTATION",
            f"PHA PHÂN HÓA LUÂN CHUYỂN NGÀNH ({breadth_pct:.0f}% trên EMA20) — Bắn tỉa Điểm nổ EP & Sóng ngành dẫn dắt",
        )
    if breadth_pct >= 24.0:
        return (
            "CHOPPY_COMPRESSION",
            f"PHA NÉN LÒ XO SIDEWAY ({breadth_pct:.0f}% trên EMA20) — Thu hoạch nhanh +4.5% tích lũy đệm lãi",
        )
    return (
        "DEFENSIVE_SHIELD",
        f"PHA PHÒNG THỦ RŨ BỎ ({breadth_pct:.0f}% trên EMA20) — Khóa chặt gốc, cấm dùng đòn bẩy trước khi có đệm lãi",
    )


def _scan_sector_lead_lag_and_qullamaggie(
    bars_by_symbol: dict[str, pd.DataFrame],
    meta_by_symbol: dict[str, tuple[Exchange, str, str]],
    vnindex_df: pd.DataFrame | None,
) -> tuple[list[SectorLeadLagItem], list[QullamaggieSetupItem]]:
    exch_map = {k: meta_by_symbol.get(k, (Exchange.HOSE, k, "Cổ phiếu VN"))[0] for k in bars_by_symbol if k != "VNINDEX"}
    preds = GLOBAL_PANEL_STACKER.predict_universe_batch(bars_by_symbol, exch_map, vnindex_df=vnindex_df)

    sec_buckets: dict[str, list[tuple[str, float, float, float]]] = {}
    ep_list: list[QullamaggieSetupItem] = []

    for sym, df in bars_by_symbol.items():
        if sym == "VNINDEX" or len(df) < 45:
            continue
        c = df["close"].to_numpy(dtype=float)
        o = df["open"].to_numpy(dtype=float)
        h = df["high"].to_numpy(dtype=float)
        l = df["low"].to_numpy(dtype=float)
        v = df["volume"].to_numpy(dtype=float)
        last_px = float(c[-1])
        if last_px < 6_000.0:
            continue

        exch, comp_name, sec_name = meta_by_symbol.get(sym, (Exchange.HOSE, sym, "Cổ phiếu VN"))
        clean_sec = sec_name if sec_name and sec_name != "Cổ phiếu Việt Nam" else f"Nhóm {exch.value}"

        r1 = (last_px / max(1.0, c[-2]) - 1.0) * 100.0
        r3 = (last_px / max(1.0, c[-4]) - 1.0) * 100.0
        r20 = (last_px / max(1.0, c[-21]) - 1.0) * 100.0
        vol_ma20 = float(np.mean(v[-20:])) + 1.0
        rel_v = float(v[-1] / vol_ma20)
        sec_buckets.setdefault(clean_sec, []).append((sym, r3, r20, rel_v))

        adr_pct = float(np.mean((h[-14:] - l[-14:]) / np.maximum(1.0, c[-14:])) * 100.0)
        ema20 = float(pd.Series(c).ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(pd.Series(c).ewm(span=50, adjust=False).mean().iloc[-1])
        clv = (last_px - l[-1]) / max(1.0, h[-1] - l[-1])

        rets_20 = np.diff(c[-22:]) / np.maximum(1.0, c[-22:-1])
        up_v = float(np.sum(v[-15:][c[-15:] >= c[-16:-1]]))
        dn_v = float(np.sum(v[-15:][c[-15:] < c[-16:-1]])) + 1.0
        val_20 = float(np.mean(c[-20:] * v[-20:]))

        f_pts = 0
        if last_px >= ema50:
            f_pts += 2
        if last_px >= ema20:
            f_pts += 1
        if up_v > dn_v * 1.15:
            f_pts += 2
        if val_20 >= 2_000_000_000.0 or len(bars_by_symbol) <= 25:
            f_pts += 1
        if float(np.min(rets_20)) > -0.065:
            f_pts += 1
        if r20 > 0.0:
            f_pts += 1
        p_ml = preds.get(sym)
        if p_ml and p_ml.calibrated_win_prob_pct >= 55.0:
            f_pts += 1
        f_score = min(9, max(1, f_pts))

        prior_hi15 = float(np.max(h[-16:-1]))
        prior_lo15 = float(np.min(l[-16:-1]))
        prior_tight_pct = (prior_hi15 - prior_lo15) / max(1.0, prior_lo15) * 100.0

        run_35d = (float(np.max(h[-10:])) / max(1.0, float(np.min(l[-40:-10]))) - 1.0) * 100.0
        tight_5d = (float(np.max(h[-5:])) - float(np.min(l[-5:]))) / max(1.0, last_px) * 100.0
        dry_vol_5d = float(np.mean(v[-5:]) / vol_ma20)

        setup_t: Literal["EPISODIC_PIVOT", "HIGH_TIGHT_FLAG_VCP", "POCKET_PIVOT_LAUNCH"] | None = None
        setup_vi = ""
        if r1 >= 2.8 and rel_v >= 1.85 and clv >= 0.58 and prior_tight_pct <= 16.0 and f_score >= 6:
            setup_t = "EPISODIC_PIVOT"
            setup_vi = "Điểm Nổ Đột Biến Qullamaggie EP (Nén chặt + Nổ Vol lớn)"
        elif run_35d >= 16.0 and tight_5d <= adr_pct * 2.2 and dry_vol_5d <= 0.88 and last_px >= ema20 * 0.98 and f_score >= 6:
            setup_t = "HIGH_TIGHT_FLAG_VCP"
            setup_vi = "Cờ Cao Thắt Chặt High-Tight Flag & Cạn Cung VCP"
        elif rel_v >= 1.45 and last_px > o[-1] and last_px >= prior_hi15 * 0.99 and f_score >= 7:
            setup_t = "POCKET_PIVOT_LAUNCH"
            setup_vi = "Pocket Pivot Gom Ngầm Vượt Nền Phẳng"

        if setup_t is not None:
            sl_raw = max(float(l[-1]) * 0.992, last_px * (1.0 - min(0.062, max(0.035, adr_pct * 1.15 / 100.0))))
            sl_px = round_price_to_tick(sl_raw, exch, direction="down")
            risk_sh = max(50.0, last_px - sl_px)
            tp_mult = 1.32 if exch == Exchange.UPCOM else (1.24 if exch == Exchange.HNX else 1.18)
            tp_px = round_price_to_tick(max(last_px * tp_mult, last_px + risk_sh * 5.2), exch, direction="up")
            rr_r = (tp_px - last_px) / risk_sh
            ml_sup = p_ml.super_surge_10pct_prob_pct if p_ml else 35.0
            conv = min(98.0, 48.0 + f_score * 3.2 + min(14.0, rel_v * 3.5) + ml_sup * 0.22)
            ep_list.append(
                QullamaggieSetupItem(
                    symbol=sym,
                    company_name=comp_name,
                    exchange=exch,
                    sector=clean_sec,
                    setup_type=setup_t,
                    setup_title_vi=setup_vi,
                    entry_price_vnd=round(last_px, 0),
                    stop_loss_vnd=sl_px,
                    target_price_vnd=tp_px,
                    reward_risk_r=round(rr_r, 2),
                    adr_pct=round(adr_pct, 2),
                    volume_surge_ratio=round(rel_v, 2),
                    quant_f_score_9=f_score,
                    conviction_score=round(conv, 1),
                    rationale_vi=(
                        f"{setup_vi} · Khối lượng {rel_v:.2f}x · F-Score định lượng {f_score}/9 · "
                        f"Tỷ lệ Lời/Lỗ {rr_r:.1f}R (ADR {adr_pct:.2f}%/ngày)."
                    ),
                )
            )

    sector_items: list[SectorLeadLagItem] = []
    for sec_n, members in sec_buckets.items():
        if not members:
            continue
        avg_r3 = float(np.mean([m[1] for m in members]))
        avg_r20 = float(np.mean([m[2] for m in members]))
        avg_rv = float(np.mean([m[3] for m in members]))
        accel = avg_r3 - (avg_r20 / 6.5)
        leader = max(members, key=lambda m: m[1] + m[3] * 1.5)[0]
        if accel >= 1.2 and avg_rv >= 1.05:
            st_vi = "TIỀN CÁ MẬP VỪA CHỚM ĐỔ VÀO (Dẫn sóng sớm)"
        elif avg_r20 >= 3.0 and avg_r3 >= 0.0:
            st_vi = "ĐANG GIỮ SÓNG MẠNH"
        else:
            st_vi = "ĐANG TÍCH LŨY / RÚT NHẸ"
        sector_items.append(
            SectorLeadLagItem(
                sector_name=sec_n,
                stock_count=len(members),
                avg_ret_3d_pct=round(avg_r3, 2),
                avg_ret_20d_pct=round(avg_r20, 2),
                lead_lag_acceleration=round(accel, 2),
                avg_rel_volume=round(avg_rv, 2),
                rotation_stage_vi=st_vi,
                leader_symbol=leader,
            )
        )

    sector_items.sort(key=lambda x: x.lead_lag_acceleration + x.avg_rel_volume, reverse=True)
    ep_list.sort(key=lambda x: x.conviction_score, reverse=True)
    return sector_items[:5], ep_list[:5]


def build_million_vnd_campaign_plan(
    current_nav_vnd: float,
    available_cash_vnd: float,
    bars_by_symbol: dict[str, pd.DataFrame],
    meta_by_symbol: dict[str, tuple[Exchange, str, str]],
    vnindex_df: pd.DataFrame | None = None,
    current_holdings: list[TickerHoldingBreakdown] | None = None,
    state_store: SQLiteStateStore | None = None,
    allow_network_cw: bool = True,
) -> MillionVndCampaignPlan:
    eff_nav = max(current_nav_vnd, available_cash_vnd, 200_000.0)
    base_principal, peak_nav = _load_or_update_campaign_state(state_store, eff_nav)
    target_profit = 1_000_000.0
    target_nav = base_principal + target_profit
    cum_profit = eff_nav - base_principal
    profit_cushion = max(0.0, cum_profit)
    rem_needed = max(0.0, target_nav - eff_nav)
    prog_pct = float(np.clip((cum_profit / target_profit) * 100.0, 0.0, 100.0))

    milestones = [
        CompoundingMilestoneStep(
            step_index=1,
            milestone_label_vi="Trạm 1: Đệm Lãi Đầu Tiên (+50K) → Mở Khóa Pháo Chứng Quyền CW",
            target_nav_vnd=round(base_principal + 50_000.0, 0),
            locked_floor_nav_vnd=round(base_principal + 15_000.0, 0),
            achieved=peak_nav >= base_principal + 50_000.0,
        ),
        CompoundingMilestoneStep(
            step_index=2,
            milestone_label_vi="Trạm 2: Tăng Tốc Lãi Kép (+200K) → Đánh 2 Lô Chẵn 100 CW + EP",
            target_nav_vnd=round(base_principal + 200_000.0, 0),
            locked_floor_nav_vnd=round(base_principal + 130_000.0, 0),
            achieved=peak_nav >= base_principal + 200_000.0,
        ),
        CompoundingMilestoneStep(
            step_index=3,
            milestone_label_vi="Trạm 3: Nửa Chặng Đường (+500K) → Khóa Cứng Nửa Triệu Tiền Lời",
            target_nav_vnd=round(base_principal + 500_000.0, 0),
            locked_floor_nav_vnd=round(base_principal + 390_000.0, 0),
            achieved=peak_nav >= base_principal + 500_000.0,
        ),
        CompoundingMilestoneStep(
            step_index=4,
            milestone_label_vi="ĐÍCH CHIẾN DỊCH: LÃI RÒNG +1.000.000 Đ (Nhân ~4.3x Tài Khoản!)",
            target_nav_vnd=round(target_nav, 0),
            locked_floor_nav_vnd=round(base_principal + 900_000.0, 0),
            achieved=eff_nav >= target_nav,
        ),
    ]

    locked_floor = round(base_principal * 0.925, 0)
    curr_ms_vi = "Khởi động: Xây Đệm Lãi Đầu Tiên (+50.000 đ)"
    for ms in milestones:
        if ms.achieved:
            locked_floor = max(locked_floor, ms.locked_floor_nav_vnd)
            curr_ms_vi = f"Đã chinh phục {ms.milestone_label_vi}"

    hmm_code, hmm_vi = _detect_hmm_market_regime(bars_by_symbol, vnindex_df)
    sectors, ep_setups = _scan_sector_lead_lag_and_qullamaggie(bars_by_symbol, meta_by_symbol, vnindex_df)

    held_syms = {h.symbol.upper() for h in (current_holdings or []) if h.total_qty > 0}
    aw_rep = evaluate_all_weather_4season_engine(
        bars_by_symbol=bars_by_symbol,
        meta_by_symbol=meta_by_symbol,
        vnindex_df=vnindex_df,
        budget_vnd=max(available_cash_vnd, 150_000.0),
        excluded_symbols=held_syms,
    )

    cw_budget_probe = max(available_cash_vnd, min(180_000.0, eff_nav * 0.45))
    cw_rep = GLOBAL_CW_SNIPER.scan_optimal_cws(
        cw_budget_vnd=cw_budget_probe,
        bars_by_symbol=bars_by_symbol,
        vnindex_df=vnindex_df,
        allow_network=allow_network_cw,
    )

    has_s_plus_cw = cw_rep.top_pick is not None and cw_rep.top_pick.snipe_grade == "S_PLUS_SNIPE"
    if profit_cushion >= 40_000.0 and has_s_plus_cw:
        prog_mode: Literal[
            "PHASE1_PROTECT_BASE_BUILD_CUSHION",
            "PHASE2_PROFIT_FINANCED_CW_BOOST",
            "PHASE3_FULL_VELOCITY_COMPOUNDING",
        ] = "PHASE3_FULL_VELOCITY_COMPOUNDING"
        prog_vi = "GIAI ĐOẠN 3 — TĂNG TỐC LẠI KÉP TOÀN LỰC (Đã có đệm lãi dày + Pháo CW đa mũi)"
        auto_cw_ok = True
        cw_cap = min(eff_nav * 0.50, base_principal * 0.28 + profit_cushion * 0.85)
        wave_ret_pct = 26.0
    elif has_s_plus_cw:
        prog_mode = "PHASE2_PROFIT_FINANCED_CW_BOOST"
        prog_vi = "GIAI ĐOẠN 2 — BĂNG CHUYỀN ĐA THỜI TIẾT + MỞ KHÓA 1 LÔ CHẴN 100 CW S+ NGAY TUẦN ĐẦU"
        auto_cw_ok = True
        cw_cap = min(eff_nav * 0.42, max(115_000.0, profit_cushion + base_principal * 0.36))
        wave_ret_pct = 22.0
    else:
        prog_mode = "PHASE1_PROTECT_BASE_BUILD_CUSHION"
        prog_vi = "GIAI ĐOẠN 1 — BĂNG CHUYỀN 4 MÙA T+2.5 (Không ủ tiền, quay vòng Lò Xo RSI2 & Cổ Ngược Dòng)"
        auto_cw_ok = False
        cw_cap = 0.0
        wave_ret_pct = 18.0

    growth_mult_needed = max(1.01, target_nav / max(1.0, eff_nav))
    est_waves = max(1, int(math.ceil(math.log(growth_mult_needed) / math.log(1.0 + wave_ret_pct / 100.0))))
    month1_days = 22
    t25_turns_in_month = 7
    target_per_turn = round(rem_needed / float(t25_turns_in_month), 0)

    settled_list = [f"{h.symbol} ({h.sellable_qty} cp sẵn bán)" for h in (current_holdings or []) if h.sellable_qty > 0]
    pending_list = [
        f"{h.symbol} ({h.total_qty - h.sellable_qty} cp đang về T+)"
        for h in (current_holdings or [])
        if (h.total_qty - h.sellable_qty) > 0
    ]
    slot_parts: list[str] = []
    if settled_list:
        slot_parts.append("Khay sẵn thu hoạch: " + ", ".join(settled_list))
    if pending_list:
        slot_parts.append("Khay lệch pha chờ về: " + ", ".join(pending_list))
    slot_parts.append(f"Tiền mặt trực chiến: {available_cash_vnd:,.0f} đ")
    conveyor_status_vi = " · ".join(slot_parts) + " — Hễ hàng về chạm +3.8%..+8% (sàn đỏ) là chốt đảo vòng trong 60 giây!"

    scale_up_roadmap_vi = [
        (
            f"Chặng 1 — Vốn thử lửa hiện tại (~{eff_nav:,.0f} đ): Cấm ủ tiền chờ sóng! Quay băng chuyền lệch pha T+2.5 "
            f"(Lò xo RSI2 + Cổ ngược dòng + 1 Lô 100 CW {cw_cap:,.0f} đ) chốt lãi thật đều đặn mỗi tuần để chứng minh hiệu suất thực chiến."
        ),
        (
            "Chặng 2 — Khi thấy chuỗi lệnh thắng đều & Nạp nâng vốn lên 1.000.000 đ: Với 7 vòng quay T+2.5 trong 22 phiên/tháng, "
            "mỗi vòng chỉ cần lãi trung bình +14,3% (~+143.000 đ/vòng kết hợp Cổ phiếu + 100 CW) là cán mốc KPI +1.000.000 đ ngay Tháng Đầu Tiên!"
        ),
        (
            "Chặng 3 — Khi nâng vốn lên 2.000.000 đ: Áp lực giảm một nửa — mỗi vòng T+2.5 chỉ cần ăn nhịp êm +7,2% (~+143.000 đ/vòng) "
            "là hoàn thành nhẹ nhàng KPI +1.000.000 đ/tháng mà không cần mạo hiểm tất tay!"
        ),
    ]

    aw_pick_hint = (
        f"Mũi nhọn Đa Thời Tiết hôm nay: {aw_rep.top_picks[0].symbol} ({aw_rep.top_picks[0].strategy_title_vi} · đích nhanh +{aw_rep.top_picks[0].expected_quick_gain_pct:.1f}%)"
        if aw_rep.top_picks
        else aw_rep.active_weapon_vi
    )
    if cum_profit < 0:
        coaching_vi = (
            f"Lõi Tư Duy 4 Mùa (Jim Simons & Larry Connors): Tài khoản chỉ đang nhúng nhẹ ({cum_profit:+,.0f} đ) do hàng T+2.5 chưa kịp về. "
            f"TUYỆT ĐỐI KHÔNG Ủ TIỀN ĐỨNG NGOÀI! Khi hàng về chiều Thứ Hai & Thứ Ba, hễ nảy xanh >= +3.8% trong sàn phân hóa là Robot thu hoạch tiền tươi ngay và đảo sang {aw_pick_hint} — "
            f"chứng minh chuỗi lệnh thắng thực tế để bạn tự tin nạp nâng vốn cán KPI +1.000.000 đ Tháng Đầu!"
        )
    else:
        coaching_vi = (
            f"Lõi Tư Duy Băng Chuyền Lãi Kép: Đệm lãi hiện tại +{profit_cushion:,.0f} đ (Khóa sàn {locked_floor:,.0f} đ). "
            f"Mục tiêu mỗi vòng T+2.5 (3 ngày) là mang về trung bình +{target_per_turn:,.0f} đ qua 7 vòng/tháng ({aw_pick_hint}) để hoàn thành KPI +1.000.000 đ!"
        )

    top_cw_txt = (
        f"Top CW chờ bắn: {cw_rep.top_pick.cw_symbol} (100 CW = {cw_rep.top_pick.cw_price_vnd * 100:,.0f}đ · Đòn bẩy {cw_rep.top_pick.effective_gearing:.1f}x · Đích +{cw_rep.top_pick.expected_cw_gain_pct:.1f}%)"
        if cw_rep.top_pick is not None
        else "Chưa có CW đạt chuẩn an toàn hôm nay"
    )
    top_ep_txt = (
        f"Mũi nhọn 4 Mùa: {aw_rep.top_picks[0].symbol} ({aw_rep.top_picks[0].strategy_engine} +{aw_rep.top_picks[0].expected_quick_gain_pct:.1f}%)"
        if aw_rep.top_picks
        else (
            f"Điểm nổ EP số #1: {ep_setups[0].symbol} ({ep_setups[0].setup_title_vi} · {ep_setups[0].reward_risk_r:.1f}R)"
            if ep_setups
            else "Đang quét băng chuyền 4 mùa"
        )
    )
    blueprint_vi = f"{aw_rep.weather_title_vi} | {prog_vi} | {top_cw_txt} | {top_ep_txt}."

    return MillionVndCampaignPlan(
        baseline_principal_vnd=round(base_principal, 0),
        current_nav_vnd=round(eff_nav, 0),
        available_cash_vnd=round(available_cash_vnd, 0),
        cumulative_net_profit_vnd=round(cum_profit, 0),
        target_net_profit_vnd=target_profit,
        target_nav_vnd=round(target_nav, 0),
        progress_to_1m_pct=round(prog_pct, 2),
        remaining_profit_needed_vnd=round(rem_needed, 0),
        profit_cushion_vnd=round(profit_cushion, 0),
        peak_nav_vnd=round(peak_nav, 0),
        locked_floor_nav_vnd=locked_floor,
        current_milestone_vi=curr_ms_vi,
        progressive_exposure_mode=prog_mode,
        progressive_mode_vi=prog_vi,
        auto_cw_booster_authorized=auto_cw_ok,
        cw_allocation_cap_vnd=round(cw_cap, 0),
        estimated_waves_to_1m_profit=est_waves,
        blended_wave_return_target_pct=wave_ret_pct,
        hmm_regime=hmm_code,
        hmm_regime_vi=hmm_vi,
        leading_sectors=sectors,
        qullamaggie_setups=ep_setups,
        cw_sniper_report=cw_rep,
        all_weather_report=aw_rep,
        month1_kpi_days_window=month1_days,
        target_profit_per_t25_turn_vnd=target_per_turn,
        staggered_conveyor_status_vi=conveyor_status_vi,
        scale_up_roadmap_vi=scale_up_roadmap_vi,
        milestones=milestones,
        mindset_coaching_vi=coaching_vi,
        action_blueprint_vi=blueprint_vi,
    )
