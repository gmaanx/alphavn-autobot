from datetime import date, datetime
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from backend.core.models import Exchange
from backend.core.vn_rules import ICT_TZ, is_covered_warrant_symbol, to_ict
from backend.data.news_radar_v24 import GLOBAL_NEWS_RADAR_V24
from backend.data.vnstock_service import get_symbol_metadata
from backend.quant.apex_omniscient_engine import GLOBAL_APEX_ENGINE

ScenarioCodeV26 = Literal[
    "S1_EX_RIGHTS_DILUTION",
    "S2_FUNDAMENTAL_AUDIT_HEALTH",
    "S3_WYCKOFF_CLIMAX_TOP",
    "S4_FLOOR_LOCK_ILLIQUIDITY",
    "S5_SECTOR_PEER_CONTAGION",
    "S6_INSIDER_FOREIGN_EXODUS",
    "S7_EARNINGS_DERIVATIVE_CALENDAR",
    "S8_SUPER_CYCLE_BREAKOUT",
]

ScenarioRiskLevel = Literal["SAFE_GREEN", "SUPER_BULLISH", "CAUTION_YELLOW", "CRITICAL_VETO_EXIT"]
ScenarioDirective = Literal["ALLOW_HOLD_OR_BUY", "UPGRADE_MOONSHOT_RUNNER", "TIGHTEN_STOP_HALF", "HARD_VETO_OR_EXIT_NOW"]

DILUTION_WORDS: tuple[str, ...] = (
    "cổ tức bằng cổ phiếu",
    "quyền mua cổ phiếu",
    "phát hành thêm",
    "chào bán cho cổ đông hiện hữu",
    "cổ phiếu thưởng",
    "thực hiện quyền mua",
)

AUDIT_DISTRESS_WORDS: tuple[str, ...] = (
    "khởi tố",
    "bắt tạm giam",
    "đình chỉ giao dịch",
    "hủy niêm yết",
    "diện kiểm soát",
    "hạn chế giao dịch",
    "ý kiến ngoại trừ",
    "từ chối đưa ra ý kiến",
    "âm vốn chủ",
    "vỡ nợ trái phiếu",
    "mất khả năng thanh toán",
    "cắt margin",
)

POSITIVE_NEWS_WORDS: tuple[str, ...] = (
    "lãi kỷ lục",
    "lợi nhuận đột biến",
    "lãi đột biến",
    "trúng thầu",
    "ký hợp đồng lớn",
    "vượt kế hoạch năm",
    "nâng sở hữu",
    "đăng ký mua",
)

NEGATION_MARKERS: tuple[str, ...] = (
    "hủy kế hoạch",
    "hủy phương án",
    "dừng kế hoạch",
    "dừng phương án",
    "bác bỏ",
    "phủ nhận",
    "đính chính",
    "tin đồn thất thiệt",
    "không có kế hoạch",
    "không bị hủy niêm yết",
    "không hủy niêm yết",
    "không bị đình chỉ",
    "không phát hành thêm",
    "thoát diện kiểm soát",
    "đưa ra khỏi diện kiểm soát",
    "ra khỏi diện kiểm soát",
    "gỡ bỏ hạn chế",
    "chấm dứt diện cảnh báo",
)


def _title_has_unnegated_keyword(title_lower: str, keywords: tuple[str, ...]) -> bool:
    for kw in keywords:
        idx = title_lower.find(kw)
        if idx < 0:
            continue
        neg_win = title_lower[max(0, idx - 50) : idx + len(kw)]
        if any(neg in neg_win for neg in NEGATION_MARKERS):
            continue
        return True
    return False

VN30_SET: set[str] = {
    "ACB", "BCM", "BID", "BVH", "CTG", "FPT", "GAS", "GVR", "HDB", "HPG",
    "LPB", "MBB", "MSN", "MWG", "PLX", "POW", "SAB", "SHB", "SSB", "SSI",
    "STB", "TCB", "TPB", "VCB", "VHM", "VIB", "VIC", "VJC", "VNM", "VPB", "VRE",
}


def _third_thursday_of_month(yr: int, mon: int) -> date:
    first_d = date(yr, mon, 1)
    offset = (3 - first_d.weekday()) % 7
    return date(yr, mon, 1 + offset + 14)


class StockScenarioBranch(BaseModel):
    scenario_code: ScenarioCodeV26
    scenario_title_vi: str
    risk_level: ScenarioRiskLevel
    probability_pct: float
    action_directive: ScenarioDirective
    detail_vi: str


class OmniScenario360Report(BaseModel):
    symbol: str
    exchange: str
    sector_name: str
    evaluated_at_iso: str
    composite_360_score: float
    kelly_scenario_multiplier: float
    recommended_sleeve: Literal["MOONSHOT_50_PLUS", "ROCKET_10_25", "INCOME_RESERVE"]
    entry_hard_veto: bool = False
    held_emergency_exit: bool = False
    held_tighten_stop: bool = False
    primary_verdict_vi: str = ""
    scenarios: list[StockScenarioBranch] = Field(default_factory=list)


class OmniScenario360Engine:
    def evaluate_symbol_360(
        self,
        symbol: str,
        bars_by_symbol: dict[str, pd.DataFrame] | None = None,
        vnindex_df: pd.DataFrame | None = None,
        rt_snapshot: dict[str, float] | None = None,
        admin_status_code: str = "NRM",
        held_pnl_pct: float = 0.0,
        now_ict: datetime | None = None,
    ) -> OmniScenario360Report:
        ref_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
        sym = symbol.upper().strip()
        bars_map = bars_by_symbol or {}
        df = bars_map.get(sym)
        exch, _, sector_nm = get_symbol_metadata(sym, df=df)
        snap = rt_snapshot or {}
        is_cw = is_covered_warrant_symbol(sym)

        matched_titles: list[str] = []
        news_snap = GLOBAL_NEWS_RADAR_V24.latest_snapshot()
        if news_snap is not None:
            for item in (news_snap.held_ticker_news + news_snap.macro_and_market_news):
                if sym in [m.upper() for m in item.matched_symbols] or f" {sym} " in f" {item.title.upper()} ":
                    matched_titles.append(item.title.lower())

        has_bars = bool(df is not None and len(df) >= 25)
        has_snap = bool(snap and float(snap.get("price_vnd") or 0.0) > 0.0)
        has_dilution = any(_title_has_unnegated_keyword(t, DILUTION_WORDS) for t in matched_titles)
        bad_admin = admin_status_code.upper() in ("SUS", "DEL", "RES", "HALT", "CTRL", "WARN")
        bad_audit_news = any(_title_has_unnegated_keyword(t, AUDIT_DISTRESS_WORDS) for t in matched_titles)

        if not has_bars and not has_snap:
            miss_branches: list[StockScenarioBranch] = []
            entry_veto_m = True
            emerg_exit_m = bool(has_dilution or bad_admin or bad_audit_news)
            if has_dilution:
                miss_branches.append(
                    StockScenarioBranch(
                        scenario_code="S1_EX_RIGHTS_DILUTION",
                        scenario_title_vi="Bẫy Chia Cổ Tức Giấy / Phát Hành Thêm",
                        risk_level="CRITICAL_VETO_EXIT",
                        probability_pct=92.0,
                        action_directive="HARD_VETO_OR_EXIT_NOW",
                        detail_vi="Phát hiện tin xác nhận phát hành thêm/chia cổ phiếu thưởng chưa bị phủ nhận -> Cấm mua & thoát trước ngày GDKHQ.",
                    )
                )
            else:
                miss_branches.append(
                    StockScenarioBranch(
                        scenario_code="S1_EX_RIGHTS_DILUTION",
                        scenario_title_vi="Rủi Ro Pha Loãng & Chôn Vốn Quyền Mua",
                        risk_level="CAUTION_YELLOW",
                        probability_pct=0.0,
                        action_directive="TIGHTEN_STOP_HALF",
                        detail_vi="Chưa có dữ liệu nến/giá thực tế để hoàn tất thẩm định; không phát hiện tin phát hành thêm xác thực.",
                    )
                )
            if bad_admin or bad_audit_news:
                miss_branches.append(
                    StockScenarioBranch(
                        scenario_code="S2_FUNDAMENTAL_AUDIT_HEALTH",
                        scenario_title_vi="Sức Khỏe BCTC, Kiểm Toán & Cấu Trúc Xu Hướng",
                        risk_level="CRITICAL_VETO_EXIT",
                        probability_pct=90.0,
                        action_directive="HARD_VETO_OR_EXIT_NOW",
                        detail_vi="Phát hiện cảnh báo kiểm toán/diện kiểm soát/hủy niêm yết xác thực -> Khóa cứng mua & thoát vị thế.",
                    )
                )
            else:
                miss_branches.append(
                    StockScenarioBranch(
                        scenario_code="S2_FUNDAMENTAL_AUDIT_HEALTH",
                        scenario_title_vi="Sức Khỏe BCTC, Kiểm Toán & Cấu Trúc Xu Hướng",
                        risk_level="CAUTION_YELLOW",
                        probability_pct=0.0,
                        action_directive="TIGHTEN_STOP_HALF",
                        detail_vi="Thiếu dữ liệu nến lịch sử (<25 phiên) và giá bảng điện — chưa đủ bằng chứng đánh giá xu hướng.",
                    )
                )
            verdict_m = (
                "⛔ BÁO ĐỘNG ĐỎ 360° (0/100): Phát hiện rủi ro sự kiện/kiểm toán nghiêm trọng dù thiếu bảng giá!"
                if emerg_exit_m
                else "⚠️ THIẾU DỮ LIỆU 360° (INSUFFICIENT_DATA · 0/100): Không có nến lịch sử (>=25 phiên) và không có giá bảng điện — chặn mua mới cho tới khi có dữ liệu thực."
            )
            return OmniScenario360Report(
                symbol=sym,
                exchange=exch.value,
                sector_name=sector_nm,
                evaluated_at_iso=ref_now.isoformat(),
                composite_360_score=0.0,
                kelly_scenario_multiplier=0.0,
                recommended_sleeve="INCOME_RESERVE",
                entry_hard_veto=entry_veto_m,
                held_emergency_exit=emerg_exit_m,
                held_tighten_stop=True,
                primary_verdict_vi=verdict_m,
                scenarios=miss_branches,
            )

        c = df["close"].to_numpy(dtype=float) if has_bars else np.full(30, float(snap.get("price_vnd") or 20_000.0), dtype=float)
        o = df["open"].to_numpy(dtype=float) if has_bars else c.copy()
        h = df["high"].to_numpy(dtype=float) if has_bars else c * 1.01
        l = df["low"].to_numpy(dtype=float) if has_bars else c * 0.99
        v = np.maximum(df["volume"].to_numpy(dtype=float), 1.0) if has_bars else np.full(30, max(1.0, float(snap.get("volume_today") or 100_000.0)))

        px = float(snap.get("price_vnd") or c[-1])
        op = float(snap.get("open_vnd") or snap.get("ref_vnd") or o[-1])
        hi = max(px, float(snap.get("high_vnd") or h[-1]))
        lo_r = float(snap.get("low_vnd") or l[-1])
        lo = min(px, lo_r if lo_r > 0 else px)
        vol_now = float(snap.get("volume_today") or v[-1])
        v20 = max(1.0, float(np.mean(v[-20:])))
        rvol = vol_now / v20
        adtv20 = float(np.mean(c[-20:] * v[-20:]))
        ema20 = float(pd.Series(c[-45:]).ewm(span=20, adjust=False).mean().iloc[-1])
        ema50 = float(pd.Series(c[-90:]).ewm(span=50, adjust=False).mean().iloc[-1])
        ema200 = float(pd.Series(c[-min(220, len(c)) :]).ewm(span=200, adjust=False).mean().iloc[-1])
        low_60 = float(np.min(l[-min(60, len(l)) :]))
        high_120 = float(np.max(h[-min(120, len(h)) :]))
        high_250 = float(np.max(h[-min(250, len(h)) :]))
        ret_15d = (px / max(1.0, float(c[-min(16, len(c))]))) - 1.0
        ret_20d = (px / max(1.0, float(c[-min(21, len(c))]))) - 1.0
        vni_r20 = 0.0
        if vnindex_df is not None and len(vnindex_df) >= 21:
            vc = vnindex_df["close"].to_numpy(dtype=float)
            vni_r20 = (float(vc[-1]) / max(1.0, float(vc[-21]))) - 1.0
        rs_20d = (ret_20d - vni_r20) * 100.0
        rng5 = float(np.mean((h[-5:] - l[-5:]) / np.maximum(c[-5:], 1.0)))
        rng25 = max(1e-5, float(np.mean((h[-25:] - l[-25:]) / np.maximum(c[-25:], 1.0))))
        sqz_ratio = rng5 / rng25

        branches: list[StockScenarioBranch] = []
        score = 68.0 + float(np.clip(rs_20d * 0.45, -5.0, 6.5)) + (3.0 if px >= ema20 else -2.5) + (2.0 if adtv20 >= 80_000_000_000.0 else 0.0)
        k_mult = 1.0
        entry_veto = False
        emerg_exit = False
        tighten_sl = False

        if has_dilution:
            entry_veto, emerg_exit, score, k_mult = True, True, score - 40.0, 0.0
            branches.append(StockScenarioBranch(scenario_code="S1_EX_RIGHTS_DILUTION", scenario_title_vi="Bẫy Chia Cổ Tức Giấy / Phát Hành Thêm", risk_level="CRITICAL_VETO_EXIT", probability_pct=92.0, action_directive="HARD_VETO_OR_EXIT_NOW", detail_vi="Phát hiện tin chốt quyền cổ phiếu thưởng/phát hành thêm gây chôn vốn nhiều tháng -> Cấm mua & thoát trước ngày GDKHQ."))
        else:
            branches.append(StockScenarioBranch(scenario_code="S1_EX_RIGHTS_DILUTION", scenario_title_vi="Rủi Ro Pha Loãng & Chôn Vốn Quyền Mua", risk_level="SAFE_GREEN", probability_pct=5.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi="Không có lịch phát hành thêm hay chia giấy chôn vốn."))

        severe_collapse = (not is_cw) and len(c) >= 120 and px < high_250 * 0.40 and px < low_60 * 0.985
        stage4_downtrend = (not is_cw) and len(c) >= 120 and (px < high_250 * 0.65 or (px < ema50 * 0.93 and px < ema200 * 0.95))
        if bad_admin or bad_audit_news or severe_collapse:
            entry_veto, emerg_exit, score, k_mult = True, True, score - 45.0, 0.0
            branches.append(StockScenarioBranch(scenario_code="S2_FUNDAMENTAL_AUDIT_HEALTH", scenario_title_vi="Sức Khỏe BCTC, Kiểm Toán & Cấu Trúc Xu Hướng", risk_level="CRITICAL_VETO_EXIT", probability_pct=90.0, action_directive="HARD_VETO_OR_EXIT_NOW", detail_vi="Cảnh báo BCTC/kiểm toán/diện kiểm soát hoặc gãy đáy cấu trúc nghiêm trọng -> Khóa cứng mua & thoát vị thế."))
        elif stage4_downtrend:
            dd_pct = (px / max(1.0, high_250) - 1.0) * 100.0
            entry_veto, tighten_sl, score, k_mult = True, True, score - 34.0, 0.0
            if px < low_60 * 0.985:
                emerg_exit = True
            branches.append(StockScenarioBranch(scenario_code="S2_FUNDAMENTAL_AUDIT_HEALTH", scenario_title_vi="Sức Khỏe BCTC & Chốt Chặn Kênh Suy Thoái Stage-4", risk_level="CRITICAL_VETO_EXIT", probability_pct=86.0, action_directive="HARD_VETO_OR_EXIT_NOW", detail_vi=f"Đang ở Kênh Suy Thoái Stage-4 ({dd_pct:.1f}% từ đỉnh năm / dưới EMA50 & EMA200) -> CẤM MUA MỚI, siết chặt đáy bảo vệ {low_60:,.0f}đ!"))
        else:
            pos_cat = any(_title_has_unnegated_keyword(t, POSITIVE_NEWS_WORDS) for t in matched_titles)
            if pos_cat:
                score, k_mult = score + 8.0, k_mult * 1.08
            branches.append(StockScenarioBranch(scenario_code="S2_FUNDAMENTAL_AUDIT_HEALTH", scenario_title_vi="Sức Khỏe BCTC & Chuẩn Xu Hướng Tăng Stage-2", risk_level="SUPER_BULLISH" if pos_cat else "SAFE_GREEN", probability_pct=85.0 if pos_cat else 12.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi="Có tin xúc tác lợi nhuận/trúng thầu tích cực & giữ vững cấu trúc." if pos_cat else "Niêm yết chuẩn NRM, giữ vững cấu trúc trên ngưỡng Stage-4 (> -35% từ đỉnh năm)."))

        clv_now = ((2.0 * px - hi - lo) / max(1.0, hi - lo)) if hi > lo else 0.0
        wick_up = ((hi - px) / max(1.0, hi - lo)) if hi > lo else 0.0
        wick_up_pct = (hi - max(px, op)) / max(1.0, px)
        vwap_s3 = float(snap.get("vwap_vnd") or px)
        ref_s3 = float(snap.get("ref_vnd") or (c[-2] if len(c) >= 2 else px))
        ret_1d_s3 = (px / max(1.0, ref_s3)) - 1.0
        ask1_v = float(snap.get("best_ask_1_vol") or 0.0)
        bid1_v = float(snap.get("best_bid_1_vol") or 0.0)
        is_climax_dump = bool(
            (ret_15d >= 0.16 and rvol >= 2.15 and (clv_now <= -0.28 or (wick_up >= 0.58 and px < op)))
            or (not is_cw and len(bars_map) > 25 and ret_1d_s3 <= -0.042 and rvol >= 2.10 and clv_now <= -0.42)
            or (not is_cw and len(bars_map) > 25 and wick_up_pct >= 0.045 and clv_now <= -0.45)
        )
        is_spoof_bulltrap = bool(
            (px > ref_s3 * 1.006 and vwap_s3 > 0 and px < vwap_s3 * 0.992 and wick_up >= 0.48)
            or (ask1_v >= 25_000.0 and bid1_v > 0 and ask1_v >= 4.2 * bid1_v and px < vwap_s3 * 0.997)
            or (px > ref_s3 * 1.028 and 0.0 < rvol < 0.35 and ref_now.hour >= 10)
        )
        if is_climax_dump:
            entry_veto = True
            if held_pnl_pct >= 2.5:
                emerg_exit = True
            else:
                tighten_sl = True
            score, k_mult = score - 30.0, k_mult * 0.25
            branches.append(StockScenarioBranch(scenario_code="S3_WYCKOFF_CLIMAX_TOP", scenario_title_vi="Chống Kéo Xả Đỉnh & Dắt Mũi Bảng Điện", risk_level="CRITICAL_VETO_EXIT", probability_pct=84.0, action_directive="HARD_VETO_OR_EXIT_NOW", detail_vi=f"Giá đã chạy +{ret_15d * 100:.1f}% kèm nổ Vol {rvol:.1f}x rút đầu xả hàng -> Cấm mua đu đỉnh, gặt lãi ngay nếu đang cầm."))
        elif is_spoof_bulltrap:
            entry_veto, tighten_sl, score, k_mult = True, True, score - 26.0, 0.0
            branches.append(StockScenarioBranch(scenario_code="S3_WYCKOFF_CLIMAX_TOP", scenario_title_vi="Chống Cá Mập Dắt Mũi (Kéo Xanh Giả / Tường Bán Đè)", risk_level="CRITICAL_VETO_EXIT", probability_pct=82.0, action_directive="HARD_VETO_OR_EXIT_NOW", detail_vi="Phát hiện kéo xanh giả tuột dưới VWAP, tường bán đè gấp >4x dư mua hoặc kéo rỗng cầu -> Cấm mua đuổi chống úp bô!"))
        else:
            branches.append(StockScenarioBranch(scenario_code="S3_WYCKOFF_CLIMAX_TOP", scenario_title_vi="Chống Kéo Xả Đỉnh & Dắt Mũi Bảng Điện", risk_level="SAFE_GREEN", probability_pct=10.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi="Cung cầu thật, không có dấu hiệu kê lệnh ảo hay nến phân phối khối lượng cực đại."))

        n_chk = min(55, len(c) - 1)
        rets_hist = (c[-n_chk:] / np.maximum(1.0, c[-n_chk - 1 : -1])) - 1.0 if n_chk >= 10 else np.zeros(10)
        vols_hist = v[-n_chk:] if n_chk >= 10 else np.ones(10)
        floor_locks = int(np.sum((rets_hist <= -0.066) & (vols_hist < 0.50 * v20)))
        min5_val = float(np.min(c[-5:] * v[-5:])) if len(c) >= 5 else adtv20
        ask1, bid1 = float(snap.get("best_ask_1_vnd") or 0.0), float(snap.get("best_bid_1_vnd") or 0.0)
        spread_bad = bool(ask1 > 0 and bid1 > 0 and ((ask1 - bid1) / ask1) > 0.045)
        illiq_trap = bool((not is_cw and adtv20 < 10_000_000_000.0 and len(bars_map) > 25) or floor_locks >= 2 or min5_val < 0.14 * adtv20 or spread_bad)
        if illiq_trap:
            entry_veto, tighten_sl, score, k_mult = True, True, score - 32.0, 0.0
            branches.append(StockScenarioBranch(scenario_code="S4_FLOOR_LOCK_ILLIQUIDITY", scenario_title_vi="Nguy Cơ Mất Thanh Khoản / Tắc Cống Nhốt Sàn", risk_level="CRITICAL_VETO_EXIT", probability_pct=86.0, action_directive="HARD_VETO_OR_EXIT_NOW", detail_vi=f"Thanh khoản mỏng/hụt áp hoặc lịch sử có {floor_locks} phiên nằm sàn tắt thanh khoản -> Loại khỏi danh sách cầm dài."))
        else:
            branches.append(StockScenarioBranch(scenario_code="S4_FLOOR_LOCK_ILLIQUIDITY", scenario_title_vi="Nguy Cơ Mất Thanh Khoản / Tắc Cống Nhốt Sàn", risk_level="SAFE_GREEN", probability_pct=6.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi=f"Thanh khoản 20 phiên đạt {adtv20 / 1e9:.1f} tỷ/ngày, ra vào mượt mọi quy mô vốn."))

        peer_tot, peer_abv20 = 0, 0
        peer_rets: list[float] = []
        for p_sym, p_df in bars_map.items():
            if p_sym in ("VNINDEX", sym) or len(p_df) < 22:
                continue
            if get_symbol_metadata(p_sym)[2] != sector_nm:
                continue
            pc = p_df["close"].to_numpy(dtype=float)
            peer_tot += 1
            if float(pc[-1]) >= float(pd.Series(pc[-35:]).ewm(span=20, adjust=False).mean().iloc[-1]):
                peer_abv20 += 1
            peer_rets.append((float(pc[-1]) / max(1.0, float(pc[-2])) - 1.0) * 100.0)
        peer_brd = (peer_abv20 / float(peer_tot)) * 100.0 if peer_tot >= 2 else 55.0
        peer_r1 = float(np.mean(peer_rets)) if peer_rets else 0.0
        if peer_tot >= 2 and peer_brd < 25.0 and peer_r1 <= -2.0:
            tighten_sl, score, k_mult = True, score - 12.0, k_mult * 0.72
            branches.append(StockScenarioBranch(scenario_code="S5_SECTOR_PEER_CONTAGION", scenario_title_vi=f"Đồng Điệu & Lây Lan Ngành ({sector_nm})", risk_level="CAUTION_YELLOW", probability_pct=72.0, action_directive="TIGHTEN_STOP_HALF", detail_vi=f"Ngành {sector_nm} suy yếu đồng loạt ({peer_brd:.0f}% trên EMA20, TB {peer_r1:+.2f}%) -> Siết chặt chặn lãi/lỗ."))
        elif peer_tot >= 2 and peer_brd >= 65.0:
            score, k_mult = score + 7.0, k_mult * 1.10
            branches.append(StockScenarioBranch(scenario_code="S5_SECTOR_PEER_CONTAGION", scenario_title_vi=f"Đồng Điệu & Dẫn Dắt Ngành ({sector_nm})", risk_level="SUPER_BULLISH", probability_pct=78.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi=f"Sóng ngành {sector_nm} đồng thuận mạnh ({peer_brd:.0f}% mã giữ trên EMA20) -> Hậu thuẫn cầm dài."))
        else:
            branches.append(StockScenarioBranch(scenario_code="S5_SECTOR_PEER_CONTAGION", scenario_title_vi=f"Đồng Điệu & Lây Lan Ngành ({sector_nm})", risk_level="SAFE_GREEN", probability_pct=35.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi=f"Ngành {sector_nm} phân hóa trung tính ({peer_brd:.0f}% trên EMA20)."))

        ins_adj = GLOBAL_APEX_ENGINE.check_insider_filing_adjustment(sym, allow_network=False)
        f_net = float(snap.get("foreign_net_vnd") or 0.0)
        vwap_rt = float(snap.get("vwap_vnd") or px)
        if ins_adj < -0.5:
            entry_veto, emerg_exit, score, k_mult = True, True, score - 38.0, 0.0
            branches.append(StockScenarioBranch(scenario_code="S6_INSIDER_FOREIGN_EXODUS", scenario_title_vi="Giao Dịch Nội Bộ & Dòng Vốn Khối Ngoại", risk_level="CRITICAL_VETO_EXIT", probability_pct=90.0, action_directive="HARD_VETO_OR_EXIT_NOW", detail_vi="Lãnh đạo nội bộ đăng ký thoái vốn lớn / bị giải chấp -> Rút quân ngay lập tức."))
        elif f_net <= -max(8_000_000_000.0, 0.14 * adtv20) and px < vwap_rt:
            tighten_sl, score, k_mult = True, score - 10.0, k_mult * 0.80
            branches.append(StockScenarioBranch(scenario_code="S6_INSIDER_FOREIGN_EXODUS", scenario_title_vi="Giao Dịch Nội Bộ & Dòng Vốn Khối Ngoại", risk_level="CAUTION_YELLOW", probability_pct=68.0, action_directive="TIGHTEN_STOP_HALF", detail_vi=f"Khối ngoại đang xả ròng {f_net / 1e9:+.1f} tỷ dưới VWAP -> Thận trọng siết điểm dừng."))
        elif ins_adj > 0.01 or f_net >= 6_000_000_000.0:
            score, k_mult = score + 7.0, k_mult * 1.08
            branches.append(StockScenarioBranch(scenario_code="S6_INSIDER_FOREIGN_EXODUS", scenario_title_vi="Giao Dịch Nội Bộ & Dòng Vốn Khối Ngoại", risk_level="SUPER_BULLISH", probability_pct=76.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi="Nội bộ đăng ký mua vào hoặc Khối ngoại gom ròng mạnh trợ lực xu hướng."))
        else:
            branches.append(StockScenarioBranch(scenario_code="S6_INSIDER_FOREIGN_EXODUS", scenario_title_vi="Giao Dịch Nội Bộ & Dòng Vốn Khối Ngoại", risk_level="SAFE_GREEN", probability_pct=20.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi="Không có áp lực thoái vốn nội bộ hay xả ròng đột biến."))

        exp_d = _third_thursday_of_month(ref_now.year, ref_now.month)
        is_exp_pm = bool(ref_now.date() == exp_d and ref_now.hour >= 13 and sym in VN30_SET)
        in_bctc_win = bool(ref_now.month in (1, 4, 7, 10) and 16 <= ref_now.day <= 30)
        if is_exp_pm:
            score, k_mult = score - 8.0, k_mult * 0.85
            branches.append(StockScenarioBranch(scenario_code="S7_EARNINGS_DERIVATIVE_CALENDAR", scenario_title_vi="Lịch Mùa BCTC Quý & Đáo Hạn Phái Sinh", risk_level="CAUTION_YELLOW", probability_pct=70.0, action_directive="TIGHTEN_STOP_HALF", detail_vi="Chiều đáo hạn Phái sinh VN30F1M dễ nhiễu giá ATC trên rổ VN30 -> Hạn chế mua đuổi cuối phiên."))
        elif in_bctc_win and rs_20d < -4.0:
            tighten_sl, score, k_mult = True, score - 9.0, k_mult * 0.82
            branches.append(StockScenarioBranch(scenario_code="S7_EARNINGS_DERIVATIVE_CALENDAR", scenario_title_vi="Lịch Mùa BCTC Quý & Đáo Hạn Phái Sinh", risk_level="CAUTION_YELLOW", probability_pct=65.0, action_directive="TIGHTEN_STOP_HALF", detail_vi="Đang mùa công bố BCTC quý nhưng sức mạnh giá yếu hơn VNI -> Đề phòng rò rỉ KQKD kém."))
        else:
            branches.append(StockScenarioBranch(scenario_code="S7_EARNINGS_DERIVATIVE_CALENDAR", scenario_title_vi="Lịch Mùa BCTC Quý & Đáo Hạn Phái Sinh", risk_level="SAFE_GREEN", probability_pct=15.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi="Ngoài vùng nhiễu đáo hạn Phái sinh / KQKD vận động thuận lợi."))

        is_super_cycle = bool((not entry_veto) and (not tighten_sl) and px >= ema20 >= ema50 * 0.99 and px >= high_120 * 0.92 and rs_20d >= 3.0 and sqz_ratio <= 1.05)
        if is_super_cycle:
            score = min(99.0, score + 14.0)
            k_mult = min(1.30, k_mult * 1.16)
            rec_sleeve: Literal["MOONSHOT_50_PLUS", "ROCKET_10_25", "INCOME_RESERVE"] = "MOONSHOT_50_PLUS"
            branches.append(StockScenarioBranch(scenario_code="S8_SUPER_CYCLE_BREAKOUT", scenario_title_vi="Siêu Chu Kỳ Dài Hạn (VCP / Tiệm Cận Đỉnh 6 Tháng)", risk_level="SUPER_BULLISH", probability_pct=83.0, action_directive="UPGRADE_MOONSHOT_RUNNER", detail_vi=f"RS vượt VNI {rs_20d:+.1f}%, nền nén {sqz_ratio:.2f}x sát đỉnh 120 phiên -> Tự nâng lên chế độ Nuôi Đại Sóng MOONSHOT +25%..+60%!"))
        else:
            rec_sleeve = "ROCKET_10_25"
            branches.append(StockScenarioBranch(scenario_code="S8_SUPER_CYCLE_BREAKOUT", scenario_title_vi="Siêu Chu Kỳ Dài Hạn (VCP / Tiệm Cận Đỉnh 6 Tháng)", risk_level="SAFE_GREEN", probability_pct=45.0, action_directive="ALLOW_HOLD_OR_BUY", detail_vi=f"Đang vận hành ở kênh Sóng Ngắn–Trung Hạn ROCKET (RS 20D {rs_20d:+.1f}%)."))

        final_sc = float(np.clip(score, 0.0, 99.0))
        final_k = 0.0 if entry_veto else float(np.clip(k_mult, 0.35, 1.30))
        if emerg_exit:
            verdict_vi = f"⛔ BÁO ĐỘNG ĐỎ 360° ({final_sc:.0f}/100): Cấm mua mới & thoát vị thế để né rủi ro cấu trúc/pha loãng/phân phối đỉnh!"
        elif entry_veto:
            verdict_vi = f"🚫 CHẶN MUA 360° ({final_sc:.0f}/100): Cổ phiếu vi phạm tiêu chuẩn an toàn dài hạn."
        elif is_super_cycle:
            verdict_vi = f"💎 SIÊU CHU KỲ 360° ĐẠT CHUẨN CẦM DÀI ({final_sc:.0f}/100): Sạch 7 rủi ro, tự kích hoạt gồng đại sóng MOONSHOT!"
        elif tighten_sl:
            verdict_vi = f"⚠️ THẬN TRỌNG 360° ({final_sc:.0f}/100): Có cảnh báo ngành/ngoại/lịch BCTC — tự động siết chặt điểm dừng bảo vệ lãi."
        else:
            verdict_vi = f"✅ AN TOÀN TOÀN DIỆN 360° ({final_sc:.0f}/100): Đạt chuẩn 8 kịch bản để nắm giữ theo xu hướng."

        return OmniScenario360Report(
            symbol=sym,
            exchange=exch.value,
            sector_name=sector_nm,
            evaluated_at_iso=ref_now.isoformat(),
            composite_360_score=round(final_sc, 1),
            kelly_scenario_multiplier=round(final_k, 3),
            recommended_sleeve=rec_sleeve,
            entry_hard_veto=entry_veto,
            held_emergency_exit=emerg_exit,
            held_tighten_stop=tighten_sl,
            primary_verdict_vi=verdict_vi,
            scenarios=branches,
        )


GLOBAL_OMNI_SCENARIO_360 = OmniScenario360Engine()
