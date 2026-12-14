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


class HouseWealthScenario(BaseModel):
    scenario_name_vi: str
    monthly_topup_vnd: float
    assumed_monthly_return_pct: float
    months_to_downpayment_750m: int
    years_to_downpayment_750m: float
    months_to_full_house_2500m: int
    years_to_full_house_2500m: float
    note_vi: str


class HouseFundAutoGearShield(BaseModel):
    active_gear_code: Literal[
        "GEAR1_MICRO_TURBO_200PCT",
        "GEAR2_GROWTH_ACCEL",
        "GEAR3_DOWNPAYMENT_BUILDER",
        "GEAR4_HOUSE_VAULT_SHIELD",
    ]
    active_gear_title_vi: str
    month1_challenge_target_pct: float
    month1_challenge_profit_vnd: float
    month1_challenge_target_nav_vnd: float
    required_compound_per_t25_turn_pct: float
    max_cw_allocation_pct: float
    circuit_breaker_nav_vnd: float
    circuit_breaker_triggered: bool
    reality_warning_vi: str
    house_downpayment_target_vnd: float = 750_000_000.0
    full_house_target_vnd: float = 2_500_000_000.0
    house_scenarios: list[HouseWealthScenario]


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
    house_shield: HouseFundAutoGearShield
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


def _simulate_months_to_house_goal(
    start_nav_vnd: float,
    monthly_topup_vnd: float,
    monthly_rate_pct: float,
    goal_vnd: float,
    tiered_auto_geardown: bool = False,
) -> int:
    bal = max(0.0, start_nav_vnd)
    for m in range(1, 601):
        if bal >= goal_vnd:
            return m - 1
        if tiered_auto_geardown:
            if bal < 50_000_000.0:
                eff_r = monthly_rate_pct / 100.0
            elif bal < 300_000_000.0:
                eff_r = min(monthly_rate_pct, 6.8) / 100.0
            else:
                eff_r = min(monthly_rate_pct, 4.5) / 100.0
        else:
            eff_r = monthly_rate_pct / 100.0
        bal = bal * (1.0 + eff_r) + monthly_topup_vnd
        if bal >= goal_vnd:
            return m
    return 600


def _build_house_fund_shield(
    eff_nav: float,
    base_principal: float,
) -> HouseFundAutoGearShield:
    downpayment_goal = 750_000_000.0
    full_house_goal = 2_500_000_000.0
    cb_floor = round(base_principal * 0.82, 0)
    cb_triggered = bool(eff_nav < cb_floor)

    if eff_nav < 5_000_000.0:
        g_code: Literal[
            "GEAR1_MICRO_TURBO_200PCT",
            "GEAR2_GROWTH_ACCEL",
            "GEAR3_DOWNPAYMENT_BUILDER",
            "GEAR4_HOUSE_VAULT_SHIELD",
        ] = "GEAR1_MICRO_TURBO_200PCT"
        g_title = "HỘP SỐ 1 (VỐN NHỎ <5 TRIỆU) — XUNG KÍCH THỬ THÁCH +200% THÁNG ĐẦU (X3 TÀI KHOẢN CÓ CẦU CHÌ)"
        m1_pct = 200.0
        max_cw_pct = 0.0 if cb_triggered else 58.0
    elif eff_nav < 50_000_000.0:
        g_code = "GEAR2_GROWTH_ACCEL"
        g_title = "HỘP SỐ 2 (VỐN VỪA 5–50 TRIỆU) — TĂNG TỐC KIỂM SOÁT (+20%..+35%/THÁNG KHI CÓ SÓNG)"
        m1_pct = 30.0
        max_cw_pct = 0.0 if cb_triggered else 28.0
    elif eff_nav < 300_000_000.0:
        g_code = "GEAR3_DOWNPAYMENT_BUILDER"
        g_title = "HỘP SỐ 3 (QUỸ TÍCH CỌC 50–300 TRIỆU) — XÂY TIỀN CỌC MUA NHÀ (+8%..+15%/THÁNG)"
        m1_pct = 12.0
        max_cw_pct = 0.0 if cb_triggered else 12.0
    else:
        g_code = "GEAR4_HOUSE_VAULT_SHIELD"
        g_title = "HỘP SỐ 4 (KÉT SẮT MUA NHÀ >=300 TRIỆU) — BẢO VỆ TUYỆT ĐỐI VỐN MUA NHÀ (KHÓA CỨNG CW 0%)"
        m1_pct = 6.0
        max_cw_pct = 0.0

    m1_profit = round(base_principal * (m1_pct / 100.0), 0)
    m1_nav = round(base_principal + m1_profit, 0)
    req_turn_pct = round(((1.0 + m1_pct / 100.0) ** (1.0 / 7.0) - 1.0) * 100.0, 2)

    raw_specs = [
        (
            "Chỉ gửi Tiết kiệm Ngân hàng (6%/năm) + Tiết kiệm 5 Triệu/tháng",
            5_000_000.0,
            0.5,
            False,
            "Lạm phát giá nhà nuốt gần hết tốc độ tích lũy",
        ),
        (
            "AlphaVN Định Lượng Bền Vững (+5.5%/tháng) + Nạp đều 5 Triệu/tháng",
            5_000_000.0,
            5.5,
            False,
            "Nhịp chuẩn thực tế dài hạn cả tháng thắng lẫn tháng phòng thủ",
        ),
        (
            "AlphaVN Định Lượng Bền Vững (+5.5%/tháng) + Nạp đều 10 Triệu/tháng",
            10_000_000.0,
            5.5,
            False,
            "Rút ngắn hơn 3 lần thời gian so với gửi tiết kiệm ngân hàng",
        ),
        (
            "AlphaVN Hộp Số Tự Động (+8.5% vốn nhỏ → hạ 4.5% khi >300Tr) + Nạp 10 Triệu/tháng",
            10_000_000.0,
            8.5,
            True,
            "Tối ưu nhất: Tấn công khi vốn nhỏ, khóa két sắt khi gần đủ tiền cọc nhà!",
        ),
    ]
    scenarios: list[HouseWealthScenario] = []
    for s_name, topup_v, m_ret, is_tiered, note_txt in raw_specs:
        m_dp = _simulate_months_to_house_goal(eff_nav, topup_v, m_ret, downpayment_goal, tiered_auto_geardown=is_tiered)
        m_fh = _simulate_months_to_house_goal(eff_nav, topup_v, m_ret, full_house_goal, tiered_auto_geardown=is_tiered)
        scenarios.append(
            HouseWealthScenario(
                scenario_name_vi=s_name,
                monthly_topup_vnd=topup_v,
                assumed_monthly_return_pct=m_ret,
                months_to_downpayment_750m=m_dp,
                years_to_downpayment_750m=round(m_dp / 12.0, 1),
                months_to_full_house_2500m=m_fh,
                years_to_full_house_2500m=round(m_fh / 12.0, 1),
                note_vi=note_txt,
            )
        )

    warning_vi = (
        f"Sự thật Toán học Quản trị Rủi ro: Mục tiêu +200%/tháng (nhân 3x trong 22 phiên = +{req_turn_pct:.1f}% kép mỗi vòng T+2.5) "
        f"là mức XUNG KÍCH CỰC HẠN chỉ khả thi trên VỐN NHỎ (<5 Triệu đ) nhờ đòn bẩy Lô chẵn 100 CW (5x–8x) & cổ phiếu UPCOM (±15%), "
        f"đi kèm Cầu chì bảo vệ gốc tại {cb_floor:,.0f} đ (-18% tự ngắt đòn bẩy CW để cấm cháy tài khoản). "
        "Khi bạn tích lũy tiền mua nhà lên >50 Triệu – 300 Triệu+, Robot TỰ ĐỘNG GIẢM HỘP SỐ về +5%..+12%/tháng và khóa CW để không bao giờ đánh cược tiền mua nhà!"
    )
    return HouseFundAutoGearShield(
        active_gear_code=g_code,
        active_gear_title_vi=g_title,
        month1_challenge_target_pct=m1_pct,
        month1_challenge_profit_vnd=m1_profit,
        month1_challenge_target_nav_vnd=m1_nav,
        required_compound_per_t25_turn_pct=req_turn_pct,
        max_cw_allocation_pct=max_cw_pct,
        circuit_breaker_nav_vnd=cb_floor,
        circuit_breaker_triggered=cb_triggered,
        reality_warning_vi=warning_vi,
        house_downpayment_target_vnd=downpayment_goal,
        full_house_target_vnd=full_house_goal,
        house_scenarios=scenarios,
    )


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
    house_shield = _build_house_fund_shield(eff_nav, base_principal)
    target_profit = 1_000_000.0
    target_nav = base_principal + target_profit
    cum_profit = eff_nav - base_principal
    profit_cushion = max(0.0, cum_profit)
    rem_needed = max(0.0, target_nav - eff_nav)
    prog_pct = float(np.clip((cum_profit / target_profit) * 100.0, 0.0, 100.0))

    p200_nav = house_shield.month1_challenge_target_nav_vnd
    p200_profit = house_shield.month1_challenge_profit_vnd
    milestones = [
        CompoundingMilestoneStep(
            step_index=1,
            milestone_label_vi="Trạm 1: Đệm Lãi +20% (+60K) → Mở Tối Đa 2 Lô Chẵn 100 CW",
            target_nav_vnd=round(base_principal * 1.20, 0),
            locked_floor_nav_vnd=round(base_principal * 1.05, 0),
            achieved=peak_nav >= base_principal * 1.20,
        ),
        CompoundingMilestoneStep(
            step_index=2,
            milestone_label_vi="Trạm 2: Nhân Đôi Tài Khoản +100% (X2 Vốn) → Khóa Cứng 100% Gốc",
            target_nav_vnd=round(base_principal * 2.00, 0),
            locked_floor_nav_vnd=round(base_principal * 1.65, 0),
            achieved=peak_nav >= base_principal * 2.00,
        ),
        CompoundingMilestoneStep(
            step_index=3,
            milestone_label_vi=f"ĐÍCH KPI THÁNG 1: +200% LỢI NHUẬN (+{p200_profit:,.0f}Đ · X3 TÀI KHOẢN!)",
            target_nav_vnd=p200_nav,
            locked_floor_nav_vnd=round(base_principal + p200_profit * 0.80, 0),
            achieved=peak_nav >= p200_nav,
        ),
        CompoundingMilestoneStep(
            step_index=4,
            milestone_label_vi="ĐÍCH MỞ RỘNG: LÃI RÒNG +1.000.000 Đ (+333% · Nhân ~4.3x Vốn Nhỏ!)",
            target_nav_vnd=round(target_nav, 0),
            locked_floor_nav_vnd=round(base_principal + 900_000.0, 0),
            achieved=eff_nav >= target_nav,
        ),
    ]

    locked_floor = round(base_principal * 0.925, 0)
    curr_ms_vi = "Khởi động Thử thách +200% Tháng Đầu: Chinh phục Trạm 1 (+20%)"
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

    cw_cap_ratio = house_shield.max_cw_allocation_pct / 100.0
    cw_budget_probe = max(available_cash_vnd, min(220_000.0, eff_nav * max(0.35, cw_cap_ratio)))
    cw_rep = GLOBAL_CW_SNIPER.scan_optimal_cws(
        cw_budget_vnd=cw_budget_probe,
        bars_by_symbol=bars_by_symbol,
        vnindex_df=vnindex_df,
        allow_network=allow_network_cw,
    )

    has_s_plus_cw = cw_rep.top_pick is not None and cw_rep.top_pick.snipe_grade == "S_PLUS_SNIPE"
    if house_shield.circuit_breaker_triggered or cw_cap_ratio <= 0.0:
        prog_mode: Literal[
            "PHASE1_PROTECT_BASE_BUILD_CUSHION",
            "PHASE2_PROFIT_FINANCED_CW_BOOST",
            "PHASE3_FULL_VELOCITY_COMPOUNDING",
        ] = "PHASE1_PROTECT_BASE_BUILD_CUSHION"
        prog_vi = (
            "KHIÊN BẢO VỆ QUỸ MUA NHÀ / CẦU CHÌ AN TOÀN — Tạm khóa đòn bẩy CW, 100% đánh Cổ phiếu Cơ sở an toàn"
        )
        auto_cw_ok = False
        cw_cap = 0.0
        wave_ret_pct = 15.0
    elif profit_cushion >= 40_000.0 and has_s_plus_cw:
        prog_mode = "PHASE3_FULL_VELOCITY_COMPOUNDING"
        prog_vi = f"GIAI ĐOẠN 3 — TURBO LÃI CHỒNG LÃI HƯỚNG ĐÍCH +200% (Mở tối đa {house_shield.max_cw_allocation_pct:.0f}% Pháo CW)"
        auto_cw_ok = True
        cw_cap = min(eff_nav * cw_cap_ratio, base_principal * cw_cap_ratio + profit_cushion * 0.90)
        wave_ret_pct = 28.0
    elif has_s_plus_cw:
        prog_mode = "PHASE2_PROFIT_FINANCED_CW_BOOST"
        prog_vi = (
            f"GIAI ĐOẠN 2 — CHẾ ĐỘ XUNG KÍCH +200% THÁNG ĐẦU (Mở tối đa {house_shield.max_cw_allocation_pct:.0f}% vốn cho Lô 100 CW 5x–8x + UPCOM ±15%)"
        )
        auto_cw_ok = True
        cw_cap = min(eff_nav * cw_cap_ratio, max(115_000.0, profit_cushion + base_principal * cw_cap_ratio))
        wave_ret_pct = 24.0
    else:
        prog_mode = "PHASE1_PROTECT_BASE_BUILD_CUSHION"
        prog_vi = "GIAI ĐOẠN 1 — BĂNG CHUYỀN 4 MÙA T+2.5 (Săn Lò Xo RSI2 & UPCOM ±15% Quay Vòng Cấp Tốc)"
        auto_cw_ok = False
        cw_cap = 0.0
        wave_ret_pct = 18.0

    growth_mult_needed = max(1.01, target_nav / max(1.0, eff_nav))
    est_waves = max(1, int(math.ceil(math.log(growth_mult_needed) / math.log(1.0 + wave_ret_pct / 100.0))))
    month1_days = 22
    t25_turns_in_month = 7
    rem_to_200pct = max(0.0, p200_nav - eff_nav)
    target_per_turn = round((rem_to_200pct if eff_nav < p200_nav else rem_needed) / float(t25_turns_in_month), 0)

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
    conveyor_status_vi = " · ".join(slot_parts) + " — Thu hoạch nhanh đảo sang CW 5x–8x & UPCOM ±15% trong 60 giây!"

    best_sc = house_shield.house_scenarios[-1]
    scale_up_roadmap_vi = [
        (
            f"Bước 1 — Thử thách Xung Kích +200% trên Vốn Nhỏ (~{base_principal:,.0f} đ → {p200_nav:,.0f} đ): Cần tốc độ kép +{house_shield.required_compound_per_t25_turn_pct:.1f}%/vòng qua 7 vòng T+2.5 "
            f"(hoặc bắt trúng 3 nhịp CW đòn bẩy 5x–6x / UPCOM ±15% ăn +44%/nhịp), có Cầu chì khóa đòn bẩy tại {house_shield.circuit_breaker_nav_vnd:,.0f} đ."
        ),
        (
            "Bước 2 — Quy tắc Sống Còn Để Mua Được Nhà: KHÔNG BAO GIỜ áp mức liều +200%/tháng lên tiền tiết kiệm lớn! "
            "Khi vốn vượt 50 Triệu → 300 Triệu+, Hộp Số Tự Động sẽ hạ CW về 12% → 0% để giữ chặt thành quả."
        ),
        (
            f"Bước 3 — Lộ Trình Cầm Chìa Khóa Nhà Thực Tế (Cọc 30% = 750 Triệu đ cho căn nhà 2,5 Tỷ đ): "
            f"Kết hợp nạp đều 10 Triệu/tháng + Hộp số Lãi kép AlphaVN → Chỉ mất ~{best_sc.months_to_downpayment_750m} tháng ({best_sc.years_to_downpayment_750m:.1f} năm) đủ cọc nhận nhà, "
            f"và ~{best_sc.months_to_full_house_2500m} tháng ({best_sc.years_to_full_house_2500m:.1f} năm) mua đứt 2,5 Tỷ đ!"
        ),
    ]

    aw_pick_hint = (
        f"Mũi nhọn Đa Thời Tiết: {aw_rep.top_picks[0].symbol} ({aw_rep.top_picks[0].exchange.value} · +{aw_rep.top_picks[0].expected_quick_gain_pct:.1f}%)"
        if aw_rep.top_picks
        else aw_rep.active_weapon_vi
    )
    held_syms_list = [h.symbol.upper() for h in (current_holdings or []) if h.total_qty > 0]
    held_label = "/".join(held_syms_list[:3]) if held_syms_list else "các vị thế đang giữ"
    coaching_vi = (
        f"{house_shield.active_gear_title_vi}: Hướng mốc {base_principal:,.0f} đ → {p200_nav:,.0f} đ, "
        f"khi {held_label} về ví T+2.5 nảy xanh, hệ thống tự thu hoạch theo trailing peak và tái phân bổ tối đa {cw_cap:,.0f} đ theo quy tắc quản trị rủi ro + {aw_pick_hint}. "
        f"Sàn bảo vệ gốc được khóa tại {house_shield.circuit_breaker_nav_vnd:,.0f} đ."
    )

    top_cw_txt = (
        f"Top CW Turbo: {cw_rep.top_pick.cw_symbol} (100 CW = {cw_rep.top_pick.cw_price_vnd * 100:,.0f}đ · {cw_rep.top_pick.effective_gearing:.1f}x · +{cw_rep.top_pick.expected_cw_gain_pct:.1f}%)"
        if cw_rep.top_pick is not None
        else "Chưa có CW đạt chuẩn an toàn hôm nay"
    )
    top_ep_txt = (
        f"Mũi nhọn 4 Mùa: {aw_rep.top_picks[0].symbol} ({aw_rep.top_picks[0].strategy_engine} +{aw_rep.top_picks[0].expected_quick_gain_pct:.1f}%)"
        if aw_rep.top_picks
        else "Đang quét băng chuyền 4 mùa"
    )
    blueprint_vi = f"{house_shield.active_gear_title_vi} | {top_cw_txt} | {top_ep_txt}."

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
        house_shield=house_shield,
        month1_kpi_days_window=month1_days,
        target_profit_per_t25_turn_vnd=target_per_turn,
        staggered_conveyor_status_vi=conveyor_status_vi,
        scale_up_roadmap_vi=scale_up_roadmap_vi,
        milestones=milestones,
        mindset_coaching_vi=coaching_vi,
        action_blueprint_vi=blueprint_vi,
    )
