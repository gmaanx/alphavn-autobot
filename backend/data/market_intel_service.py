import json
import time
from typing import Any, Literal

import httpx
import numpy as np
from pydantic import BaseModel

from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange
from backend.data.vnstock_service import get_symbol_metadata


def _ema_1d(arr: np.ndarray, span: int) -> np.ndarray:
    if len(arr) == 0:
        return arr
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=float)
    out[0] = float(arr[0])
    for idx in range(1, len(arr)):
        out[idx] = alpha * float(arr[idx]) + (1.0 - alpha) * out[idx - 1]
    return out


class LiveBoardSnapshot(BaseModel):
    symbol: str
    ref_price_vnd: float = 0.0
    ceiling_price_vnd: float = 0.0
    floor_price_vnd: float = 0.0
    match_price_vnd: float = 0.0
    best_ask_1_vnd: float = 0.0
    best_ask_1_vol: float = 0.0
    best_bid_1_vnd: float = 0.0
    best_bid_1_vol: float = 0.0
    accumulated_value_vnd: float = 0.0
    foreign_net_vol: float = 0.0
    foreign_net_value_vnd: float = 0.0
    is_restricted_or_halted: bool = False
    status_note_vi: str = "Giao dịch bình thường"


class Intraday15mPulse(BaseModel):
    symbol: str
    available: bool = False
    bars_count: int = 0
    last_close_15m_vnd: float = 0.0
    vwap_15m_vnd: float = 0.0
    ema9_15m_vnd: float = 0.0
    ema21_15m_vnd: float = 0.0
    rsi14_15m: float = 50.0
    vol_surge_15m: float = 1.0
    intraday_breakout: bool = False
    pulse_score: float = 55.0
    score_adjustment: float = 0.0
    summary_vi: str = "Chưa có dữ liệu nến 15 phút"


class FundamentalShieldAudit(BaseModel):
    symbol: str
    available: bool = False
    pe: float = 0.0
    pb: float = 0.0
    roe_pct: float = 0.0
    roa_pct: float = 0.0
    net_margin_pct: float = 0.0
    debt_to_equity: float = 0.0
    market_cap_billion_vnd: float = 0.0
    tier_code: Literal["CO_BAN_KIM_CUONG", "CO_BAN_ON_DINH", "DAU_CO_HOI_SINH", "CANH_BAO_RAC", "KHONG_RO"] = "KHONG_RO"
    tier_label_vi: str = "Đang cập nhật BCTC"
    hard_blocked: bool = False
    block_reason_vi: str = ""
    score_adjustment: float = 0.0
    summary_vi: str = "Chưa tải chỉ số tài chính TTM"


class SectorWaveSnapshot(BaseModel):
    sector_name: str
    rank: int = 1
    total_sectors: int = 1
    avg_change_pct: float = 0.0
    advancers_pct: float = 50.0
    total_turnover_billion_vnd: float = 0.0
    foreign_net_billion_vnd: float = 0.0
    is_leading_sector: bool = False
    score_adjustment: float = 0.0
    summary_vi: str = "Ngành vận động trung tính"


class SymbolOmniIntel(BaseModel):
    symbol: str
    board: LiveBoardSnapshot
    pulse_15m: Intraday15mPulse
    fundamental: FundamentalShieldAudit
    sector_wave: SectorWaveSnapshot
    total_score_adjustment: float = 0.0
    hard_blocked: bool = False
    hard_block_reason_vi: str = ""


class MarketIntelligenceService:
    def __init__(self, state_store: SQLiteStateStore | None = None) -> None:
        self.state_store = state_store
        self._board_cache: tuple[float, dict[str, LiveBoardSnapshot]] = (0.0, {})
        self._pulse_cache: dict[str, tuple[float, Intraday15mPulse]] = {}
        self._fund_cache: dict[str, tuple[float, FundamentalShieldAudit]] = {}

    def fetch_live_price_board_sync(self, symbols: list[str], force: bool = False) -> dict[str, LiveBoardSnapshot]:
        now_s = time.time()
        cached_ts, cached_map = self._board_cache
        clean_syms = [s.upper().strip() for s in dict.fromkeys(symbols) if s.strip() and s.upper().strip() != "VNINDEX"]
        if not clean_syms:
            return {}
        if not force and (now_s - cached_ts) < 25.0 and all(s in cached_map for s in clean_syms[:15]):
            return cached_map

        out: dict[str, LiveBoardSnapshot] = dict(cached_map)
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Origin": "https://trading.vietcap.com.vn",
            "Referer": "https://trading.vietcap.com.vn/",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(timeout=5.0, headers=headers) as client:
                resp = client.post(
                    "https://trading.vietcap.com.vn/api/price/symbols/getList",
                    json={"symbols": clean_syms[:250]},
                )
                if resp.status_code != 200:
                    return out
                rows = resp.json()
                if not isinstance(rows, list):
                    return out
                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    li = item.get("listingInfo") or {}
                    mp = item.get("matchPrice") or {}
                    ba = item.get("bidAsk") or {}
                    sym = str(li.get("symbol") or mp.get("symbol") or "").upper().strip()
                    if not sym:
                        continue
                    asks = ba.get("askPrices") or []
                    bids = ba.get("bidPrices") or []
                    ask1_px = float(asks[0].get("price") or 0.0) if asks and isinstance(asks[0], dict) else 0.0
                    ask1_vol = float(asks[0].get("volume") or 0.0) if asks and isinstance(asks[0], dict) else 0.0
                    bid1_px = float(bids[0].get("price") or 0.0) if bids and isinstance(bids[0], dict) else 0.0
                    bid1_vol = float(bids[0].get("volume") or 0.0) if bids and isinstance(bids[0], dict) else 0.0

                    f_buy_v = float(mp.get("foreignBuyVolume") or 0.0)
                    f_sell_v = float(mp.get("foreignSellVolume") or 0.0)
                    f_buy_val = float(mp.get("foreignBuyValue") or 0.0)
                    f_sell_val = float(mp.get("foreignSellValue") or 0.0)
                    acc_val_vnd = float(mp.get("accumulatedValue") or 0.0) * 1_000_000.0

                    sec_st = str(li.get("securityStatus") or "N").upper().strip()
                    trd_st = str(li.get("tradingStatus") or "TRADING_ACTIVATED").upper().strip()
                    delisted = int(li.get("isDelisted") or 0) != 0
                    restricted = (
                        delisted
                        or "SUSPEND" in trd_st
                        or "HALT" in trd_st
                        or sec_st in ("S", "H", "D", "SUSPENDED", "DELISTED")
                    )
                    note_vi = (
                        f"Bị hạn chế/đình chỉ ({trd_st}/{sec_st})"
                        if restricted
                        else ("Cảnh báo sàn" if sec_st in ("W", "C") else "Giao dịch bình thường")
                    )
                    out[sym] = LiveBoardSnapshot(
                        symbol=sym,
                        ref_price_vnd=float(li.get("refPrice") or mp.get("referencePrice") or 0.0),
                        ceiling_price_vnd=float(li.get("ceiling") or mp.get("ceilingPrice") or 0.0),
                        floor_price_vnd=float(li.get("floor") or mp.get("floorPrice") or 0.0),
                        match_price_vnd=float(mp.get("matchPrice") or li.get("refPrice") or 0.0),
                        best_ask_1_vnd=ask1_px,
                        best_ask_1_vol=ask1_vol,
                        best_bid_1_vnd=bid1_px,
                        best_bid_1_vol=bid1_vol,
                        accumulated_value_vnd=acc_val_vnd,
                        foreign_net_vol=f_buy_v - f_sell_v,
                        foreign_net_value_vnd=f_buy_val - f_sell_val,
                        is_restricted_or_halted=restricted,
                        status_note_vi=note_vi,
                    )
                self._board_cache = (now_s, out)
        except Exception:
            return out
        return out

    def compute_sector_waves(
        self,
        board_map: dict[str, LiveBoardSnapshot],
        meta_by_symbol: dict[str, tuple[Exchange, str, str]] | None = None,
    ) -> dict[str, SectorWaveSnapshot]:
        buckets: dict[str, list[tuple[float, float, float]]] = {}
        for sym, snap in board_map.items():
            meta = (meta_by_symbol or {}).get(sym) or get_symbol_metadata(sym)
            sec = meta[2] if meta and meta[2] else "Cổ phiếu Việt Nam"
            ref = snap.ref_price_vnd
            px = snap.match_price_vnd if snap.match_price_vnd > 0 else ref
            chg = ((px - ref) / ref * 100.0) if ref > 0 and px > 0 else 0.0
            buckets.setdefault(sec, []).append((chg, snap.accumulated_value_vnd, snap.foreign_net_value_vnd))

        if not buckets:
            return {}

        scored_secs: list[tuple[float, str, float, float, float, float]] = []
        for sec_name, rows in buckets.items():
            chgs = [r[0] for r in rows]
            avg_chg = float(np.mean(chgs))
            adv_pct = sum(1 for x in chgs if x > 0) / max(1, len(chgs)) * 100.0
            tot_turn_b = sum(r[1] for r in rows) / 1e9
            f_net_b = sum(r[2] for r in rows) / 1e9
            composite = avg_chg * 1.8 + (adv_pct - 50.0) * 0.04 + np.clip(f_net_b * 0.08, -1.5, 2.0)
            scored_secs.append((composite, sec_name, avg_chg, adv_pct, tot_turn_b, f_net_b))

        scored_secs.sort(key=lambda x: x[0], reverse=True)
        total_sec = len(scored_secs)
        out: dict[str, SectorWaveSnapshot] = {}
        for idx, (_, sec_name, avg_chg, adv_pct, tot_turn_b, f_net_b) in enumerate(scored_secs, start=1):
            is_leader = idx <= max(2, total_sec // 4) and avg_chg > 0.15 and adv_pct >= 50.0
            if is_leader:
                adj = 3.2 if idx == 1 else 2.2
                sum_vi = f"Ngành dẫn sóng #{idx}/{total_sec} ({avg_chg:+.2f}% · {adv_pct:.0f}% mã xanh)"
            elif idx > max(3, int(total_sec * 0.8)) and avg_chg < -0.5:
                adj = -2.0
                sum_vi = f"Ngành suy yếu #{idx}/{total_sec} ({avg_chg:+.2f}%)"
            else:
                adj = 0.0
                sum_vi = f"Hạng #{idx}/{total_sec} ngành ({avg_chg:+.2f}% · Thanh khoản {tot_turn_b:,.0f} tỷ)"
            out[sec_name] = SectorWaveSnapshot(
                sector_name=sec_name,
                rank=idx,
                total_sectors=total_sec,
                avg_change_pct=round(avg_chg, 2),
                advancers_pct=round(adv_pct, 1),
                total_turnover_billion_vnd=round(tot_turn_b, 1),
                foreign_net_billion_vnd=round(f_net_b, 2),
                is_leading_sector=is_leader,
                score_adjustment=adj,
                summary_vi=sum_vi,
            )
        return out

    def fetch_intraday_15m_pulse_sync(self, symbol: str) -> Intraday15mPulse:
        sym = symbol.upper().strip()
        now_s = time.time()
        cached = self._pulse_cache.get(sym)
        if cached is not None and (now_s - cached[0]) < 45.0:
            return cached[1]

        from_ep = int(now_s) - 6 * 86400
        to_ep = int(now_s) + 3600
        try:
            with httpx.Client(timeout=4.0, headers={"User-Agent": "AlphaVN-15m/2.0"}) as client:
                resp = client.get(
                    "https://services.entrade.com.vn/chart-api/v2/ohlcs/stock",
                    params={"symbol": sym, "resolution": "15", "from": from_ep, "to": to_ep},
                )
                if resp.status_code != 200:
                    return Intraday15mPulse(symbol=sym)
                js = resp.json()
                t_list = js.get("t") or []
                if len(t_list) < 12:
                    return Intraday15mPulse(symbol=sym)
                mult = 1000.0 if float(np.median(js.get("c", [100.0]))) < 500.0 else 1.0
                c = np.asarray(js.get("c", []), dtype=float) * mult
                o = np.asarray(js.get("o", []), dtype=float) * mult
                h = np.asarray(js.get("h", []), dtype=float) * mult
                l = np.asarray(js.get("l", []), dtype=float) * mult
                v = np.maximum(1.0, np.asarray(js.get("v", []), dtype=float))
                n = min(len(c), len(o), len(h), len(l), len(v))
                c, o, h, l, v = c[:n], o[:n], h[:n], l[:n], v[:n]

                tp = (h + l + c) / 3.0
                w_vwap = min(18, n)
                vwap_15m = float(np.sum(tp[-w_vwap:] * v[-w_vwap:]) / (np.sum(v[-w_vwap:]) + 1e-8))
                e9 = float(_ema_1d(c, 9)[-1])
                e21 = float(_ema_1d(c, 21)[-1])

                diff = np.diff(c, prepend=c[0])
                up = _ema_1d(np.maximum(0.0, diff), 14)[-1]
                dn = _ema_1d(np.maximum(0.0, -diff), 14)[-1] + 1e-8
                rsi14 = float(100.0 - (100.0 / (1.0 + up / dn)))

                vol_base = float(np.mean(v[-min(17, n) : -1])) if n >= 5 else float(v[-1])
                vol_surge = float(v[-1] / max(1.0, vol_base))
                last_c = float(c[-1])
                green_15 = last_c >= float(o[-1])
                breakout_15 = (
                    last_c >= vwap_15m
                    and last_c >= e9 >= e21 * 0.997
                    and (vol_surge >= 1.15 or (green_15 and rsi14 >= 54.0))
                    and rsi14 <= 80.0
                )
                if breakout_15:
                    p_score = min(95.0, 72.0 + min(18.0, vol_surge * 6.0))
                    adj = 3.2
                    sum_vi = f"Nổ nến 15m trên VWAP ({vwap_15m:,.0f}đ) · Vol {vol_surge:.2f}x · RSI-15m {rsi14:.0f}"
                elif last_c < vwap_15m * 0.992 and last_c < e21:
                    p_score = 35.0
                    adj = -2.2
                    sum_vi = f"Nến 15m dưới VWAP ({vwap_15m:,.0f}đ) — chờ lực cầu 15m quay lại"
                else:
                    p_score = 60.0
                    adj = 0.8 if last_c >= vwap_15m else 0.0
                    sum_vi = f"Nến 15m tích lũy quanh VWAP {vwap_15m:,.0f}đ (RSI-15m {rsi14:.0f})"

                res = Intraday15mPulse(
                    symbol=sym,
                    available=True,
                    bars_count=n,
                    last_close_15m_vnd=round(last_c, 0),
                    vwap_15m_vnd=round(vwap_15m, 0),
                    ema9_15m_vnd=round(e9, 0),
                    ema21_15m_vnd=round(e21, 0),
                    rsi14_15m=round(rsi14, 1),
                    vol_surge_15m=round(vol_surge, 2),
                    intraday_breakout=breakout_15,
                    pulse_score=round(p_score, 1),
                    score_adjustment=adj,
                    summary_vi=sum_vi,
                )
                self._pulse_cache[sym] = (now_s, res)
                return res
        except Exception:
            return Intraday15mPulse(symbol=sym)

    def fetch_fundamental_shield_sync(self, symbol: str) -> FundamentalShieldAudit:
        sym = symbol.upper().strip()
        now_s = time.time()
        mem = self._fund_cache.get(sym)
        if mem is not None and (now_s - mem[0]) < 43200.0:
            return mem[1]

        kv_key = f"fund_ttm_v1:{sym}"
        if self.state_store is not None:
            raw_kv = self.state_store.get_kv(kv_key)
            if raw_kv:
                try:
                    parsed = json.loads(raw_kv)
                    if (now_s - float(parsed.get("ts", 0.0))) < 86400.0:
                        obj = FundamentalShieldAudit.model_validate(parsed["audit"])
                        self._fund_cache[sym] = (now_s, obj)
                        return obj
                except Exception:
                    pass

        try:
            with httpx.Client(
                timeout=4.0,
                headers={"User-Agent": "Mozilla/5.0", "Origin": "https://trading.vietcap.com.vn"},
            ) as client:
                resp = client.get(f"https://iq.vietcap.com.vn/api/iq-insight-service/v1/company/{sym}/statistics-financial")
                if resp.status_code != 200:
                    return FundamentalShieldAudit(symbol=sym)
                rows = (resp.json() or {}).get("data") or []
                if not isinstance(rows, list) or not rows:
                    return FundamentalShieldAudit(symbol=sym)
                latest = rows[-1]
                pe = float(latest.get("pe") or 0.0)
                pb = float(latest.get("pb") or 0.0)
                roe_pct = float(latest.get("roe") or 0.0) * 100.0
                roa_pct = float(latest.get("roa") or 0.0) * 100.0
                net_m_pct = float(latest.get("afterTaxProfitMargin") or 0.0) * 100.0
                d_to_e = float(latest.get("debtToEquity") or 0.0)
                mcap_b = float(latest.get("marketCap") or 0.0) / 1e9
                owners_eq = float(latest.get("ownersEquity") if latest.get("ownersEquity") is not None else 1.0)

                neg_equity = (owners_eq < 0.0) or (pb < 0.0)
                if neg_equity:
                    audit = FundamentalShieldAudit(
                        symbol=sym,
                        available=True,
                        pe=round(pe, 2),
                        pb=round(pb, 2),
                        roe_pct=round(roe_pct, 1),
                        roa_pct=round(roa_pct, 1),
                        net_margin_pct=round(net_m_pct, 1),
                        debt_to_equity=round(d_to_e, 2),
                        market_cap_billion_vnd=round(mcap_b, 1),
                        tier_code="CANH_BAO_RAC",
                        tier_label_vi="CHẶN CỨNG — Âm vốn chủ sở hữu",
                        hard_blocked=True,
                        block_reason_vi=f"Doanh nghiệp {sym} âm vốn chủ sở hữu (P/B={pb:.2f}) — rủi ro đình chỉ/hủy niêm yết!",
                        score_adjustment=-35.0,
                        summary_vi=f"Âm vốn chủ (P/B {pb:.2f} · ROE {roe_pct:.1f}%) — Đã chặn mua bảo vệ vốn!",
                    )
                elif roe_pct >= 10.0 and net_m_pct > 0 and (0.1 <= pb <= 3.2):
                    audit = FundamentalShieldAudit(
                        symbol=sym,
                        available=True,
                        pe=round(pe, 2),
                        pb=round(pb, 2),
                        roe_pct=round(roe_pct, 1),
                        roa_pct=round(roa_pct, 1),
                        net_margin_pct=round(net_m_pct, 1),
                        debt_to_equity=round(d_to_e, 2),
                        market_cap_billion_vnd=round(mcap_b, 1),
                        tier_code="CO_BAN_KIM_CUONG",
                        tier_label_vi="Cơ bản Kim Cương (Lãi thật + Định giá đẹp)",
                        hard_blocked=False,
                        score_adjustment=3.5,
                        summary_vi=f"Cơ bản mạnh: ROE {roe_pct:.1f}% · P/E {pe:.1f}x · P/B {pb:.2f}x · Biên ròng {net_m_pct:.1f}%",
                    )
                elif roe_pct > 0.0 or (pe > 0 and pb > 0):
                    audit = FundamentalShieldAudit(
                        symbol=sym,
                        available=True,
                        pe=round(pe, 2),
                        pb=round(pb, 2),
                        roe_pct=round(roe_pct, 1),
                        roa_pct=round(roa_pct, 1),
                        net_margin_pct=round(net_m_pct, 1),
                        debt_to_equity=round(d_to_e, 2),
                        market_cap_billion_vnd=round(mcap_b, 1),
                        tier_code="CO_BAN_ON_DINH",
                        tier_label_vi="Cơ bản Lành mạnh (Vốn chủ dương, kinh doanh có lãi)",
                        hard_blocked=False,
                        score_adjustment=1.2,
                        summary_vi=f"Tài chính ổn định: ROE {roe_pct:.1f}% · P/E {pe:.1f}x · P/B {pb:.2f}x",
                    )
                else:
                    audit = FundamentalShieldAudit(
                        symbol=sym,
                        available=True,
                        pe=round(pe, 2),
                        pb=round(pb, 2),
                        roe_pct=round(roe_pct, 1),
                        roa_pct=round(roa_pct, 1),
                        net_margin_pct=round(net_m_pct, 1),
                        debt_to_equity=round(d_to_e, 2),
                        market_cap_billion_vnd=round(mcap_b, 1),
                        tier_code="DAU_CO_HOI_SINH",
                        tier_label_vi="Đầu cơ / Phục hồi từ đáy (Chỉ đánh khi nến 15m + dòng tiền nổ)",
                        hard_blocked=False,
                        score_adjustment=-1.5,
                        summary_vi=f"Nhóm đầu cơ/hồi sinh (ROE {roe_pct:.1f}% · P/B {pb:.2f}x) — yêu cầu dòng tiền nổ mạnh",
                    )

                self._fund_cache[sym] = (now_s, audit)
                if self.state_store is not None:
                    self.state_store.set_kv(kv_key, json.dumps({"ts": now_s, "audit": audit.model_dump(mode="json")}))
                return audit
        except Exception:
            return FundamentalShieldAudit(symbol=sym)

    def inspect_symbol_omni_sync(
        self,
        symbol: str,
        universe_symbols: list[str] | None = None,
        meta_by_symbol: dict[str, tuple[Exchange, str, str]] | None = None,
    ) -> SymbolOmniIntel:
        sym = symbol.upper().strip()
        target_list = list(dict.fromkeys([sym] + (universe_symbols or [])))
        board_map = self.fetch_live_price_board_sync(target_list)
        sector_map = self.compute_sector_waves(board_map, meta_by_symbol=meta_by_symbol)

        board = board_map.get(sym, LiveBoardSnapshot(symbol=sym))
        pulse = self.fetch_intraday_15m_pulse_sync(sym)
        fund = self.fetch_fundamental_shield_sync(sym)

        meta = (meta_by_symbol or {}).get(sym) or get_symbol_metadata(sym)
        sec_name = meta[2] if meta and meta[2] else "Cổ phiếu Việt Nam"
        sec_wave = sector_map.get(sec_name, SectorWaveSnapshot(sector_name=sec_name))

        f_bonus = 1.5 if board.foreign_net_value_vnd >= 500_000_000.0 else (-1.0 if board.foreign_net_value_vnd <= -2_000_000_000.0 else 0.0)
        hard_blk = board.is_restricted_or_halted or fund.hard_blocked
        blk_reason = (
            board.status_note_vi
            if board.is_restricted_or_halted
            else (fund.block_reason_vi if fund.hard_blocked else "")
        )
        if fund.tier_code == "DAU_CO_HOI_SINH" and not pulse.intraday_breakout and not sec_wave.is_leading_sector:
            speculative_pen = -3.0
        else:
            speculative_pen = 0.0

        total_adj = -40.0 if hard_blk else (pulse.score_adjustment + fund.score_adjustment + sec_wave.score_adjustment + f_bonus + speculative_pen)
        return SymbolOmniIntel(
            symbol=sym,
            board=board,
            pulse_15m=pulse,
            fundamental=fund,
            sector_wave=sec_wave,
            total_score_adjustment=round(total_adj, 2),
            hard_blocked=hard_blk,
            hard_block_reason_vi=blk_reason,
        )
