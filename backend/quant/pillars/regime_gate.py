from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.models import Exchange


MarketRegimeCodeV23 = Literal[
    "BULL_EXPANSION",
    "SIDEWAYS_SELECTIVE",
    "DISTRIBUTION_DEFENSIVE",
    "PANIC_CAPITULATION",
]

CandidateEntryStrategyV23 = Literal[
    "BREAKOUT",
    "PULLBACK_VSA",
    "TREND",
    "CONNORS_PANIC_HAMMER",
    "CW",
]


class MarketRegimeGateResult(BaseModel):
    regime_code: MarketRegimeCodeV23
    regime_title_vi: str
    hose_turnover_vs_ma20: float
    vnindex_last: float
    vnindex_ema20: float
    vnindex_ema50: float
    vnindex_above_ema20: bool
    vnindex_above_ema50: bool
    liquid_breadth_above_ema20_pct: float
    usdvnd_10d_roc_pct: float
    foreign_5d_net_vnd: float
    upcom_morning_turnover_billion_vnd: float = 200.0
    max_equity_exposure_pct: float
    chandelier_atr_mult: float
    max_chase_3d_pct: float
    allowed_top_sectors_count: int
    allow_breakout_entries: bool
    allow_pullback_entries: bool
    allow_trend_entries: bool
    allow_upcom_entries: bool
    allow_cw_entries: bool
    allow_panic_connors_only: bool
    rationale_vi: str


def _ema_last(values: np.ndarray, span: int) -> float:
    if len(values) == 0:
        return 0.0
    alpha = 2.0 / (float(span) + 1.0)
    acc = float(values[0])
    for val in values[1:]:
        acc = alpha * float(val) + (1.0 - alpha) * acc
    return acc


class MarketRegimeGate:
    def evaluate(
        self,
        bars_by_symbol: dict[str, pd.DataFrame] | None = None,
        vnindex_df: pd.DataFrame | None = None,
        exchange_by_symbol: dict[str, Exchange] | None = None,
        hose_turnover_vs_ma20_override: float | None = None,
        usdvnd_10d_roc_pct: float = 0.0,
        foreign_5d_net_vnd: float = 0.0,
        upcom_morning_turnover_billion_vnd: float = 200.0,
    ) -> MarketRegimeGateResult:
        bars_map = bars_by_symbol or {}
        exch_map = exchange_by_symbol or {}

        vni_last = 1250.0
        vni_ema20 = 1240.0
        vni_ema50 = 1225.0
        vni_5d_chg_pct = 0.0
        if vnindex_df is not None and len(vnindex_df) >= 5:
            vc = vnindex_df["close"].to_numpy(dtype=float)
            vni_last = float(vc[-1])
            vni_ema20 = _ema_last(vc, 20)
            vni_ema50 = _ema_last(vc, 50)
            if len(vc) >= 6:
                vni_5d_chg_pct = (vni_last / max(1.0, float(vc[-6])) - 1.0) * 100.0

        vni_abv_20 = bool(vni_last >= vni_ema20)
        vni_abv_50 = bool(vni_last >= vni_ema50)

        liquid_total = 0
        liquid_abv20 = 0
        hose_today_val = 0.0
        hose_ma20_val = 0.0

        for sym, df in bars_map.items():
            if sym == "VNINDEX" or len(df) < 22:
                continue
            c = df["close"].to_numpy(dtype=float)
            v = df["volume"].to_numpy(dtype=float)
            adtv20 = float(np.mean(c[-20:] * v[-20:]))
            if adtv20 < 1_000_000_000.0 and len(bars_map) > 25:
                continue
            liquid_total += 1
            if float(c[-1]) >= _ema_last(c, 20):
                liquid_abv20 += 1
            exch = exch_map.get(sym, Exchange.HOSE)
            if exch == Exchange.HOSE:
                hose_today_val += float(c[-1] * v[-1])
                hose_ma20_val += adtv20

        if liquid_total == 0:
            breadth_pct = 55.0 if vni_abv_20 else 28.0
        else:
            breadth_pct = (liquid_abv20 / float(liquid_total)) * 100.0

        if hose_turnover_vs_ma20_override is not None:
            hose_ratio = float(hose_turnover_vs_ma20_override)
        elif hose_ma20_val > 0.0:
            hose_ratio = float(hose_today_val / hose_ma20_val)
        elif vnindex_df is not None and "volume" in vnindex_df.columns and len(vnindex_df) >= 20:
            vv = vnindex_df["volume"].to_numpy(dtype=float)
            vc = vnindex_df["close"].to_numpy(dtype=float)
            ma20_v = float(np.mean(vv[-20:] * vc[-20:]))
            hose_ratio = float((vv[-1] * vc[-1]) / max(1.0, ma20_v))
        else:
            hose_ratio = 1.0

        is_panic = bool(
            breadth_pct < 18.0
            or (vni_5d_chg_pct <= -4.5 and not vni_abv_50)
            or (usdvnd_10d_roc_pct >= 1.8 and breadth_pct < 25.0)
        )
        is_distribution = bool(
            not is_panic
            and (
                (not vni_abv_50 and breadth_pct < 32.0)
                or (foreign_5d_net_vnd <= -3_500_000_000_000.0 and not vni_abv_20)
                or (usdvnd_10d_roc_pct >= 1.25 and not vni_abv_20 and hose_ratio >= 1.15)
            )
        )
        is_sideways = bool(
            not is_panic
            and not is_distribution
            and (hose_ratio < 0.85 or not vni_abv_20 or breadth_pct < 42.0)
        )

        if is_panic:
            return MarketRegimeGateResult(
                regime_code="PANIC_CAPITULATION",
                regime_title_vi="HOẢNG LOẠN Tột ĐỘ (Đóng băng Xu hướng · Chỉ bắt đáy Connors RSI(2)<=10 rổ VN30 ADTV>=80 tỷ)",
                hose_turnover_vs_ma20=round(hose_ratio, 3),
                vnindex_last=round(vni_last, 2),
                vnindex_ema20=round(vni_ema20, 2),
                vnindex_ema50=round(vni_ema50, 2),
                vnindex_above_ema20=vni_abv_20,
                vnindex_above_ema50=vni_abv_50,
                liquid_breadth_above_ema20_pct=round(breadth_pct, 1),
                usdvnd_10d_roc_pct=round(usdvnd_10d_roc_pct, 3),
                foreign_5d_net_vnd=round(foreign_5d_net_vnd, 0),
                upcom_morning_turnover_billion_vnd=round(upcom_morning_turnover_billion_vnd, 2),
                max_equity_exposure_pct=30.0,
                chandelier_atr_mult=1.20,
                max_chase_3d_pct=-1.0,
                allowed_top_sectors_count=2,
                allow_breakout_entries=False,
                allow_pullback_entries=False,
                allow_trend_entries=False,
                allow_upcom_entries=False,
                allow_cw_entries=False,
                allow_panic_connors_only=True,
                rationale_vi=(
                    f"Cổng Tầng 1 PANIC_CAPITULATION: Độ rộng {breadth_pct:.1f}% · VNI {vni_last:.1f} vs EMA50 {vni_ema50:.1f} · "
                    f"Tỷ giá 10D {usdvnd_10d_roc_pct:+.2f}%. Đóng băng toàn bộ Breakout/Trend; chỉ mở RSI(2)<=10 rút chân Vol lớn trên Top-30 vốn hóa ADTV>=80 tỷ."
                ),
            )

        if is_distribution:
            return MarketRegimeGateResult(
                regime_code="DISTRIBUTION_DEFENSIVE",
                regime_title_vi="PHÂN PHỐI PHÒNG THỦ (Trần cổ phiếu <= 25% NAV · Siết Chandelier 1.20x ATR · Ngừng mua xu hướng)",
                hose_turnover_vs_ma20=round(hose_ratio, 3),
                vnindex_last=round(vni_last, 2),
                vnindex_ema20=round(vni_ema20, 2),
                vnindex_ema50=round(vni_ema50, 2),
                vnindex_above_ema20=vni_abv_20,
                vnindex_above_ema50=vni_abv_50,
                liquid_breadth_above_ema20_pct=round(breadth_pct, 1),
                usdvnd_10d_roc_pct=round(usdvnd_10d_roc_pct, 3),
                foreign_5d_net_vnd=round(foreign_5d_net_vnd, 0),
                upcom_morning_turnover_billion_vnd=round(upcom_morning_turnover_billion_vnd, 2),
                max_equity_exposure_pct=25.0,
                chandelier_atr_mult=1.20,
                max_chase_3d_pct=0.0,
                allowed_top_sectors_count=1,
                allow_breakout_entries=False,
                allow_pullback_entries=False,
                allow_trend_entries=False,
                allow_upcom_entries=False,
                allow_cw_entries=False,
                allow_panic_connors_only=False,
                rationale_vi=(
                    f"Cổng Tầng 1 DISTRIBUTION_DEFENSIVE: Độ rộng {breadth_pct:.1f}% · Khối ngoại 5D {foreign_5d_net_vnd / 1e9:+,.0f} tỷ · "
                    f"Hạ trần cổ phiếu tối đa 25% NAV, siết Chandelier 1.20x ATR và khóa toàn bộ lệnh mua xu hướng."
                ),
            )

        if is_sideways:
            upcom_ok = bool(upcom_morning_turnover_billion_vnd >= 150.0)
            return MarketRegimeGateResult(
                regime_code="SIDEWAYS_SELECTIVE",
                regime_title_vi="PHÂN HÓA CHỌN LỌC (Cấm mua đuổi >+1.5%/3D · Cấm Breakout & CW · Trần 50% NAV · Top 2 ngành)",
                hose_turnover_vs_ma20=round(hose_ratio, 3),
                vnindex_last=round(vni_last, 2),
                vnindex_ema20=round(vni_ema20, 2),
                vnindex_ema50=round(vni_ema50, 2),
                vnindex_above_ema20=vni_abv_20,
                vnindex_above_ema50=vni_abv_50,
                liquid_breadth_above_ema20_pct=round(breadth_pct, 1),
                usdvnd_10d_roc_pct=round(usdvnd_10d_roc_pct, 3),
                foreign_5d_net_vnd=round(foreign_5d_net_vnd, 0),
                upcom_morning_turnover_billion_vnd=round(upcom_morning_turnover_billion_vnd, 2),
                max_equity_exposure_pct=50.0,
                chandelier_atr_mult=1.60,
                max_chase_3d_pct=1.5,
                allowed_top_sectors_count=2,
                allow_breakout_entries=False,
                allow_pullback_entries=True,
                allow_trend_entries=False,
                allow_upcom_entries=upcom_ok,
                allow_cw_entries=False,
                allow_panic_connors_only=False,
                rationale_vi=(
                    f"Cổng Tầng 1 SIDEWAYS_SELECTIVE: Thanh khoản HOSE {hose_ratio:.2f}x MA20 · VNI>EMA20={vni_abv_20} · "
                    f"Khóa cứng Breakout, CW và mua đuổi >+1.5% 3D; chỉ mở Pullback EMA20/VSA No Supply ở 2 ngành dẫn đầu (tối đa 50% NAV)."
                ),
            )

        return MarketRegimeGateResult(
            regime_code="BULL_EXPANSION",
            regime_title_vi="BÙNG NỔ ĐẠI SÓNG (Mở 100% hạn mức giải ngân · Cho phép Breakout, Pullback & CW <=12% NAV)",
            hose_turnover_vs_ma20=round(hose_ratio, 3),
            vnindex_last=round(vni_last, 2),
            vnindex_ema20=round(vni_ema20, 2),
            vnindex_ema50=round(vni_ema50, 2),
            vnindex_above_ema20=vni_abv_20,
            vnindex_above_ema50=vni_abv_50,
            liquid_breadth_above_ema20_pct=round(breadth_pct, 1),
            usdvnd_10d_roc_pct=round(usdvnd_10d_roc_pct, 3),
            foreign_5d_net_vnd=round(foreign_5d_net_vnd, 0),
            upcom_morning_turnover_billion_vnd=round(upcom_morning_turnover_billion_vnd, 2),
            max_equity_exposure_pct=100.0,
            chandelier_atr_mult=1.75,
            max_chase_3d_pct=6.5,
            allowed_top_sectors_count=10,
            allow_breakout_entries=True,
            allow_pullback_entries=True,
            allow_trend_entries=True,
            allow_upcom_entries=True,
            allow_cw_entries=True,
            allow_panic_connors_only=False,
            rationale_vi=(
                f"Cổng Tầng 1 BULL_EXPANSION: Thanh khoản HOSE {hose_ratio:.2f}x MA20 · Độ rộng {breadth_pct:.1f}% · "
                f"VNI nằm trên EMA20 & EMA50. Mở 100% hạn mức giải ngân cho cả Breakout lẫn Pullback."
            ),
        )

    def validate_candidate_entry(
        self,
        gate: MarketRegimeGateResult,
        strategy_type: CandidateEntryStrategyV23,
        exchange: Exchange = Exchange.HOSE,
        chase_3d_pct: float = 0.0,
        sector_rank: int = 1,
        rsi_2: float = 50.0,
        is_hammer_high_vol: bool = False,
        adtv20_vnd: float = 50_000_000_000.0,
        is_top30_largecap: bool = False,
    ) -> tuple[bool, str]:
        if strategy_type == "CW" and not gate.allow_cw_entries:
            return False, f"Cổng {gate.regime_code} khóa mua mới Chứng quyền CW."
        if exchange == Exchange.UPCOM and not gate.allow_upcom_entries:
            return False, f"Cổng {gate.regime_code} khóa mua mới UPCOM do thanh khoản sáng < 150 tỷ."

        if gate.regime_code == "PANIC_CAPITULATION":
            if (
                strategy_type == "CONNORS_PANIC_HAMMER"
                and rsi_2 <= 10.0
                and is_hammer_high_vol
                and adtv20_vnd >= 80_000_000_000.0
                and is_top30_largecap
            ):
                return True, "Đạt chuẩn bắt đáy hoảng loạn Connors RSI(2)<=10 rổ vốn hóa lớn ADTV>=80 tỷ."
            return False, "PANIC_CAPITULATION đóng băng mô hình xu hướng; chỉ cho phép Connors RSI(2)<=10 rút chân Vol lớn trên Top-30 ADTV>=80 tỷ."

        if gate.regime_code == "DISTRIBUTION_DEFENSIVE":
            if (
                strategy_type == "CONNORS_PANIC_HAMMER"
                and rsi_2 <= 8.5
                and is_hammer_high_vol
                and adtv20_vnd >= 80_000_000_000.0
                and is_top30_largecap
            ):
                return True, "Đạt chuẩn bắt đáy Connors RSI(2)<=8.5 rổ vốn hóa lớn ADTV>=80 tỷ trong pha phòng thủ."
            return False, "DISTRIBUTION_DEFENSIVE ngừng giải ngân toàn bộ chiến thuật xu hướng."

        if gate.regime_code == "SIDEWAYS_SELECTIVE":
            if strategy_type in ("BREAKOUT", "TREND"):
                return False, "SIDEWAYS_SELECTIVE khóa cứng mọi lệnh mua Breakout/Trend khi thanh khoản HOSE suy yếu."
            if chase_3d_pct > gate.max_chase_3d_pct:
                return False, f"SIDEWAYS_SELECTIVE cấm mua đuổi cổ phiếu đã tăng {chase_3d_pct:+.2f}% > +1.5% trong 3 phiên."
            if sector_rank > gate.allowed_top_sectors_count:
                return False, f"SIDEWAYS_SELECTIVE chỉ giải ngân ở {gate.allowed_top_sectors_count} nhóm ngành dẫn đầu dòng tiền."
            return True, "Đạt chuẩn Pullback EMA20 / VSA No Supply trong Top 2 ngành dẫn sóng."

        if chase_3d_pct > gate.max_chase_3d_pct + 2.5:
            return False, f"Vượt trần chống mua đuổi 3 phiên ({chase_3d_pct:+.2f}%)."
        return True, "Đạt cổng BULL_EXPANSION."


GLOBAL_MARKET_REGIME_GATE = MarketRegimeGate()
