from datetime import datetime
import json
import math
import time
from typing import Any, Literal
from urllib.parse import quote_plus
import xml.etree.ElementTree as ET

import httpx
import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.database import SQLiteStateStore
from backend.core.models import OrderSide, OrderStatus, TickerHoldingBreakdown
from backend.core.vn_rules import ICT_TZ


COMMODITY_SECTOR_TICKERS: dict[str, tuple[str, set[str]]] = {
    "BZ=F": ("Dầu Brent Thế Giới", {"PVD", "PVS", "BSR", "GAS", "PLX", "OIL", "PVC", "PVB"}),
    "NG=F": ("Khí Tự Nhiên / Phân Đạm & Hóa Chất", {"BFC", "DCM", "DPM", "DGC", "CSV", "LAS", "DDV"}),
    "HG=F": ("Đồng & Chu Kỳ Thép Công Nghiệp", {"HPG", "HSG", "NKG", "GDA", "VGS", "SMC", "TLH"}),
    "GC=F": ("Vàng Thế Giới", {"PNJ"}),
}

INSIDER_BUY_WORDS: tuple[str, ...] = (
    "đăng ký mua",
    "mua vào",
    "chủ tịch mua",
    "nâng sở hữu",
    "mua thêm cổ phiếu",
)

INSIDER_SELL_DUMP_WORDS: tuple[str, ...] = (
    "đăng ký bán toàn bộ",
    "chủ tịch đăng ký bán",
    "thoái sạch vốn",
    "bán giải chấp",
    "bị giải chấp",
)


class CommodityPulseItem(BaseModel):
    yahoo_code: str
    label_vi: str
    last_price: float = 0.0
    change_1d_pct: float = 0.0
    change_5d_pct: float = 0.0
    beneficiary_tickers: list[str] = []


class IntradayClockWindow(BaseModel):
    window_code: Literal[
        "OPENING_FOMO_GUARD",
        "MORNING_PRIME_FLOW",
        "T25_FLUSH_GOLDEN_BUY",
        "POWER_HOUR_MARKUP",
        "OFF_CONTINUOUS",
    ]
    window_title_vi: str
    buy_entry_discount_mult: float = 1.0
    defer_soft_take_profit: bool = False
    buy_kelly_boost_mult: float = 1.0


class LivermorePyramidSignal(BaseModel):
    symbol: str
    held_qty: int
    current_gain_pct: float
    locked_stop_vnd: float
    recommended_addon_qty: int
    addon_entry_vnd: float
    rationale_vi: str


class ApexOmniscientTelemetry(BaseModel):
    computed_in_ms: float = 0.0
    board_keepalive_latency_ms: float = 0.0
    intraday_clock: IntradayClockWindow
    commodity_pulses: list[CommodityPulseItem] = []
    favored_commodity_symbols: list[str] = []
    odd_lot_arbitrage_opportunities: list[str] = []
    hawkes_surge_symbols: list[str] = []
    meta_rl_engine_weights: dict[str, float] = {}
    livermore_pyramid_candidates: list[LivermorePyramidSignal] = []
    failover_heartbeat_iso: str = ""
    failover_ready: bool = True
    summary_vi: str = ""


class ApexOmniscientEngine:
    def __init__(self) -> None:
        self._comm_cache: tuple[float, list[CommodityPulseItem], set[str]] = (0.0, [], set())
        self._insider_cache: dict[str, tuple[float, float]] = {}
        self._http = httpx.Client(
            timeout=3.2,
            headers={"User-Agent": "Mozilla/5.0"},
            limits=httpx.Limits(max_keepalive_connections=10, max_connections=16, keepalive_expiry=60.0),
        )

    def evaluate_intraday_clock(
        self,
        now_ict: datetime | None = None,
        market_regime: str = "SIDEWAYS_SELECTIVE",
        hose_morning_value_vnd: float = 0.0,
        hose_morning_ma20_vnd: float = 7_000_000_000_000.0,
        vnindex_above_vwap: bool = False,
    ) -> IntradayClockWindow:
        ts = to_ict_ts = now_ict or datetime.now(tz=ICT_TZ)
        hm = to_ict_ts.hour * 60 + to_ict_ts.minute
        if ts.weekday() >= 5:
            return IntradayClockWindow(
                window_code="OFF_CONTINUOUS",
                window_title_vi="Cuối tuần — Đang trực chiến tính sẵn Hàng Đợi sáng Thứ Hai 09:15",
                buy_entry_discount_mult=1.0,
                defer_soft_take_profit=False,
                buy_kelly_boost_mult=1.0,
            )
        if 9 * 60 + 15 <= hm <= 9 * 60 + 32:
            return IntradayClockWindow(
                window_code="OPENING_FOMO_GUARD",
                window_title_vi="09:15–09:32 Chống FOMO Đầu Sáng (Ưu tiên xả chốt lời giá cao, chỉ mua cướp tàu khi nổ Hawkes)",
                buy_entry_discount_mult=0.996,
                defer_soft_take_profit=False,
                buy_kelly_boost_mult=0.95,
            )
        if 9 * 60 + 33 <= hm <= 11 * 60 + 29:
            return IntradayClockWindow(
                window_code="MORNING_PRIME_FLOW",
                window_title_vi="09:33–11:30 Khung Khớp Lệnh Chuẩn Phiên Sáng",
                buy_entry_discount_mult=1.0,
                defer_soft_take_profit=False,
                buy_kelly_boost_mult=1.02,
            )
        if 13 * 60 + 0 <= hm <= 13 * 60 + 38:
            liq_ok = hose_morning_value_vnd >= 6_000_000_000_000.0 or (
                hose_morning_ma20_vnd > 0.0
                and hose_morning_value_vnd > 0.0
                and hose_morning_value_vnd >= 0.85 * hose_morning_ma20_vnd
            )
            allow_defer = bool(market_regime == "BULL_EXPANSION" and liq_ok and vnindex_above_vwap)
            past_130005 = (ts.hour > 13) or (ts.minute > 0) or (ts.second >= 5)
            if allow_defer:
                return IntradayClockWindow(
                    window_code="T25_FLUSH_GOLDEN_BUY",
                    window_title_vi="13:00–13:38 KHUNG VÀNG RŨ HÀNG T+2.5 (BULL_EXPANSION + Thanh khoản >6.000 tỷ & VNI > VWAP — Hoãn bán non!)",
                    buy_entry_discount_mult=0.994,
                    defer_soft_take_profit=True,
                    buy_kelly_boost_mult=1.10,
                )
            return IntradayClockWindow(
                window_code="T25_FLUSH_GOLDEN_BUY",
                window_title_vi=(
                    "13:00:05 MỞ KHÓA BÁN ĐẦU CHIỀU NGAY (Thanh khoản yếu / Ngoài BULL_EXPANSION — Không hoãn bán non)"
                    if past_130005
                    else "13:00:00 Chuẩn bị mở khóa bán đầu chiều lúc 13:00:05"
                ),
                buy_entry_discount_mult=0.996,
                defer_soft_take_profit=False,
                buy_kelly_boost_mult=0.96,
            )
        if 13 * 60 + 39 <= hm <= 14 * 60 + 29:
            return IntradayClockWindow(
                window_code="POWER_HOUR_MARKUP",
                window_title_vi="13:39–14:30 KHUNG CÁ MẬP KÉO ĐÓNG NẾN CHIỀU (Xác nhận điểm nổ thật & thu hoạch giá đỉnh)",
                buy_entry_discount_mult=1.0,
                defer_soft_take_profit=False,
                buy_kelly_boost_mult=1.08,
            )
        return IntradayClockWindow(
            window_code="OFF_CONTINUOUS",
            window_title_vi="Ngoài giờ khớp liên tục — Đang rà soát Vĩ mô & Sổ lệnh chuẩn bị phiên tới",
            buy_entry_discount_mult=1.0,
            defer_soft_take_profit=False,
            buy_kelly_boost_mult=1.0,
        )

    def fetch_commodity_lead_lag(self, allow_network: bool = True) -> tuple[list[CommodityPulseItem], set[str]]:
        now_s = time.time()
        c_ts, c_items, c_fav = self._comm_cache
        if (now_s - c_ts) < 600.0 and c_items:
            return c_items, c_fav
        if not allow_network:
            return c_items, c_fav

        pulses: list[CommodityPulseItem] = []
        favored: set[str] = set()
        for y_code, (label_vi, tickers) in COMMODITY_SECTOR_TICKERS.items():
            try:
                r = self._http.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{y_code}?interval=1d&range=10d")
                if r.status_code != 200:
                    continue
                res_list = ((r.json() or {}).get("chart") or {}).get("result") or []
                if not res_list:
                    continue
                closes = [float(x) for x in (((res_list[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []) if x is not None]
                if len(closes) < 2:
                    continue
                c_1d = (closes[-1] / max(1e-6, closes[-2]) - 1.0) * 100.0
                c_5d = (closes[-1] / max(1e-6, closes[max(0, len(closes) - 6)]) - 1.0) * 100.0
                if c_1d >= 1.2 or c_5d >= 2.8:
                    favored.update(tickers)
                pulses.append(
                    CommodityPulseItem(
                        yahoo_code=y_code,
                        label_vi=label_vi,
                        last_price=round(closes[-1], 2),
                        change_1d_pct=round(c_1d, 2),
                        change_5d_pct=round(c_5d, 2),
                        beneficiary_tickers=sorted(tickers),
                    )
                )
            except Exception:
                continue

        if pulses:
            self._comm_cache = (now_s, pulses, favored)
        return pulses, favored

    def check_insider_filing_adjustment(self, symbol: str, allow_network: bool = True) -> float:
        sym = symbol.upper().strip()
        now_s = time.time()
        cached = self._insider_cache.get(sym)
        if cached is not None and (now_s - cached[0]) < 1800.0:
            return cached[1]
        if not allow_network:
            return 0.0
        adj = 0.0
        try:
            q = quote_plus(f"{sym} cổ phiếu đăng ký mua bán")
            r = self._http.get(f"https://news.google.com/rss/search?q={q}&hl=vi&gl=VN&ceid=VN:vi")
            if r.status_code == 200 and r.text:
                root = ET.fromstring(r.text)
                titles = [str(it.findtext("title") or "").lower() for it in root.findall(".//item")[:5]]
                joined = " | ".join(titles)
                if any(w in joined for w in INSIDER_SELL_DUMP_WORDS):
                    adj = -1.0
                elif any(w in joined for w in INSIDER_BUY_WORDS):
                    adj = 0.055
        except Exception:
            adj = 0.0
        self._insider_cache[sym] = (now_s, adj)
        return adj

    def update_and_get_meta_rl_weights(
        self,
        state_store: SQLiteStateStore | None,
        holdings: list[TickerHoldingBreakdown] | None = None,
        now_ict: datetime | None = None,
        force_friday_batch: bool = False,
    ) -> dict[str, float]:
        from backend.core.vn_rules import count_vn_business_days, to_ict

        arms = ("CW_BLACK_SCHOLES", "PYRAMID_MOONSHOT", "QULLAMAGGIE", "ALL_WEATHER", "DEEP_BRAIN")
        weights: dict[str, float] = {a: 0.20 for a in arms}
        if state_store is None:
            return weights
        st_v23 = state_store.load_unified_state_v23()
        raw = state_store.get_kv("apex_v21_meta_rl_weights")
        loaded_map: dict[str, Any] = st_v23.meta_rl_weights if st_v23.meta_rl_weights else {}
        if not loaded_map and raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    loaded_map = parsed
            except Exception:
                loaded_map = {}
        if loaded_map:
            raw_vals = {a: max(0.05, float(loaded_map.get(a, 0.20))) for a in arms}
            s_tot = sum(raw_vals.values()) or 1.0
            for a in arms:
                weights[a] = float(np.clip(raw_vals[a] / s_tot, 0.05, 0.35))
            s_clip = sum(weights.values()) or 1.0
            for a in arms:
                weights[a] = round(float(np.clip(weights[a] / s_clip, 0.05, 0.35)), 4)

        eval_now = to_ict(now_ict or datetime.now(tz=ICT_TZ))
        iso_y, iso_w, _ = eval_now.isocalendar()
        week_key = f"{iso_y}-W{iso_w:02d}"
        is_friday_batch_window = eval_now.weekday() == 4 and (eval_now.hour, eval_now.minute) >= (15, 15)
        if not force_friday_batch and (not is_friday_batch_window or st_v23.last_meta_rl_batch_week == week_key):
            return weights

        orders = state_store.list_orders(limit=80)
        hold_pnl = {h.symbol.upper(): h.unrealized_pnl_pct for h in (holdings or []) if h.total_qty > 0}
        eta = 0.08
        for o in orders:
            if o.side != OrderSide.BUY or o.status != OrderStatus.FILLED:
                continue
            b_days = count_vn_business_days(to_ict(o.created_at).date(), eval_now.date())
            if b_days < 3:
                continue
            r_pct = hold_pnl.get(o.symbol.upper(), 0.0)
            reward = float(np.clip(r_pct / 10.0, -0.6, 0.8))
            rsn = (o.reason or "").upper()
            matched_arm = "DEEP_BRAIN"
            for a in arms:
                if a in rsn:
                    matched_arm = a
                    break
            weights[matched_arm] = float(weights[matched_arm] * math.exp(eta * reward))

        tot_w = sum(weights.values()) or 1.0
        for a in arms:
            weights[a] = float(np.clip(weights[a] / tot_w, 0.05, 0.35))
        tot_w2 = sum(weights.values()) or 1.0
        for a in arms:
            weights[a] = round(float(np.clip(weights[a] / tot_w2, 0.05, 0.35)), 4)

        st_v23.meta_rl_weights = dict(weights)
        st_v23.last_meta_rl_batch_week = week_key
        state_store.save_unified_state_v23(st_v23)
        state_store.set_kv("apex_v21_meta_rl_weights", json.dumps(weights))
        return weights

    def compute_max_holding_correlation(
        self,
        candidate_sym: str,
        held_symbols: set[str],
        bars_by_symbol: dict[str, pd.DataFrame],
    ) -> float:
        c_sym = candidate_sym.upper()
        if not held_symbols or c_sym not in bars_by_symbol:
            return 0.0
        df_c = bars_by_symbol[c_sym]
        if len(df_c) < 35:
            return 0.0
        rc = np.diff(np.log(np.maximum(1.0, df_c["close"].to_numpy(dtype=float)[-36:])))
        if len(rc) < 20 or float(np.std(rc)) < 1e-8:
            return 0.0
        max_corr = 0.0
        for h_sym in held_symbols:
            if h_sym == c_sym or h_sym not in bars_by_symbol:
                continue
            df_h = bars_by_symbol[h_sym]
            if len(df_h) < 35:
                continue
            rh = np.diff(np.log(np.maximum(1.0, df_h["close"].to_numpy(dtype=float)[-36:])))
            m_len = min(len(rc), len(rh))
            if m_len < 20 or float(np.std(rh[-m_len:])) < 1e-8:
                continue
            corr = float(np.corrcoef(rc[-m_len:], rh[-m_len:])[0, 1])
            if not math.isnan(corr):
                max_corr = max(max_corr, corr)
        return round(max_corr, 3)

    def scan_livermore_pyramiding(
        self,
        holdings: list[TickerHoldingBreakdown] | None,
        bars_by_symbol: dict[str, pd.DataFrame],
        deployable_cash_vnd: float,
        allow_odd_lot_new_buy: bool = False,
    ) -> list[LivermorePyramidSignal]:
        out: list[LivermorePyramidSignal] = []
        if not holdings:
            return out
        for h in holdings:
            if h.sellable_qty <= 0 or h.avg_cost_vnd <= 0 or h.market_price_vnd <= 0:
                continue
            gain_pct = ((h.market_price_vnd - h.avg_cost_vnd) / h.avg_cost_vnd) * 100.0
            if gain_pct < 8.5:
                continue
            df = bars_by_symbol.get(h.symbol.upper())
            if df is None or len(df) < 25:
                continue
            v = df["volume"].to_numpy(dtype=float)
            c = df["close"].to_numpy(dtype=float)
            vol_ratio = float(v[-1] / (np.mean(v[-20:]) + 1.0))
            if vol_ratio >= 1.25 and c[-1] >= float(np.max(c[-10:])) * 0.99:
                locked_sl = round(h.avg_cost_vnd * 1.025, 0)
                raw_addon = int((max(deployable_cash_vnd, 0.0) * 0.50) // (h.market_price_vnd * 1.004))
                addon_q = raw_addon if allow_odd_lot_new_buy else (raw_addon // 100) * 100
                if addon_q < (1 if allow_odd_lot_new_buy else 100):
                    continue
                out.append(
                    LivermorePyramidSignal(
                        symbol=h.symbol.upper(),
                        held_qty=h.total_qty,
                        current_gain_pct=round(gain_pct, 2),
                        locked_stop_vnd=locked_sl,
                        recommended_addon_qty=addon_q,
                        addon_entry_vnd=round(h.market_price_vnd, 0),
                        rationale_vi=(
                            f"Jesse Livermore Pyramiding (Lô chẵn G1): {h.symbol} đã lãi +{gain_pct:.1f}% (gốc khóa lãi tại {locked_sl:,.0f}đ) "
                            f"& nổ Vol {vol_ratio:.2f}x vượt đỉnh — cho phép nhồi thêm {addon_q} cp!"
                        ),
                    )
                )
        return out

    def record_heartbeat_and_summarize(
        self,
        state_store: SQLiteStateStore | None,
        board_snapshots: dict[str, dict[str, float]] | None,
        holdings: list[TickerHoldingBreakdown] | None,
        bars_by_symbol: dict[str, pd.DataFrame],
        deployable_cash_vnd: float,
        board_latency_ms: float = 0.0,
        allow_network: bool = True,
        market_regime: str = "SIDEWAYS_SELECTIVE",
        hose_morning_value_vnd: float = 0.0,
        hose_morning_ma20_vnd: float = 7_000_000_000_000.0,
        vnindex_above_vwap: bool = False,
        allow_odd_lot_new_buy: bool = False,
    ) -> ApexOmniscientTelemetry:
        t0 = time.perf_counter()
        now_ict = datetime.now(tz=ICT_TZ)
        clock = self.evaluate_intraday_clock(
            now_ict=now_ict,
            market_regime=market_regime,
            hose_morning_value_vnd=hose_morning_value_vnd,
            hose_morning_ma20_vnd=hose_morning_ma20_vnd,
            vnindex_above_vwap=vnindex_above_vwap,
        )
        pulses, fav_syms = self.fetch_commodity_lead_lag(allow_network=allow_network)
        rl_weights = self.update_and_get_meta_rl_weights(state_store, holdings, now_ict=now_ict)
        pyramids = self.scan_livermore_pyramiding(
            holdings,
            bars_by_symbol,
            deployable_cash_vnd,
            allow_odd_lot_new_buy=allow_odd_lot_new_buy,
        )

        odd_arb: list[str] = []
        hawkes_list: list[str] = []
        if board_snapshots:
            for sym_k, sn in board_snapshots.items():
                disc = float(sn.get("odd_lot_discount_pct") or 0.0)
                if disc >= 1.5:
                    odd_arb.append(f"{sym_k} (-{disc:.1f}%)")
                hw = float(sn.get("hawkes_intensity") or 0.0)
                if hw >= 2.8:
                    hawkes_list.append(f"{sym_k} ({hw:.1f}x)")

        hb_iso = now_ict.isoformat()
        if state_store is not None:
            state_store.set_kv(
                "apex_v21_failover_heartbeat",
                json.dumps(
                    {
                        "last_alive_iso": hb_iso,
                        "epoch_s": round(now_ict.timestamp(), 2),
                        "window": clock.window_code,
                    }
                ),
            )

        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        comm_txt = (
            " · ".join(f"{p.label_vi} {p.change_1d_pct:+.1f}%" for p in pulses[:3])
            if pulses
            else "Đang đồng bộ Hàng hóa Thế giới"
        )
        odd_txt = f" | Săn Lô lẻ giá hời: {', '.join(odd_arb[:3])}" if odd_arb else ""
        summary_vi = (
            f"Tốc độ tính toán {dt_ms:.1f}ms (Mạng Keep-Alive {board_latency_ms:.0f}ms) · {clock.window_title_vi} · "
            f"Vĩ mô Hàng hóa: {comm_txt}{odd_txt} · Nhịp tim Failover Cloud: ONLINE."
        )
        return ApexOmniscientTelemetry(
            computed_in_ms=dt_ms,
            board_keepalive_latency_ms=round(board_latency_ms, 1),
            intraday_clock=clock,
            commodity_pulses=pulses,
            favored_commodity_symbols=sorted(fav_syms),
            odd_lot_arbitrage_opportunities=odd_arb[:6],
            hawkes_surge_symbols=hawkes_list[:6],
            meta_rl_engine_weights=rl_weights,
            livermore_pyramid_candidates=pyramids,
            failover_heartbeat_iso=hb_iso,
            failover_ready=True,
            summary_vi=summary_vi,
        )


GLOBAL_APEX_ENGINE = ApexOmniscientEngine()
