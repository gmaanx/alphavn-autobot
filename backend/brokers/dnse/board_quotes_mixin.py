import asyncio
import base64
from datetime import datetime, timedelta, timezone
from email.utils import formatdate
import hashlib
import hmac
import json
from typing import Any, Literal
from urllib.parse import quote
import uuid

import httpx
from pydantic import BaseModel

from backend.alerts.ntfy_client import NtfyAlertClient
from backend.brokers.base import BrokerAdapter
from backend.brokers.dnse.krx_stream import DNSEKRXMarketStream
from backend.brokers.dnse.odd_lot_exit import (
    ClientOddLotExitDecision,
    ClientOddLotExitEngine,
    enforce_g1_new_buy_quantity,
    split_sellable_quantities,
)
from backend.config import Settings
from backend.core.database import SQLiteStateStore
from backend.core.models import (
    Exchange,
    ExecutionMode,
    FrictionConfig,
    OHLCVBar,
    OrderRecord,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    PortfolioSummary,
    SettlementLot,
    TickerHoldingBreakdown,
)
from backend.core.vn_rules import ICT_TZ, SettlementBook, to_ict
from backend.data.vnstock_service import resolve_symbol_exchange
from backend.risk.manager import HardRiskManager

DNSE_DEFAULT_BASE_URL = "https://openapi.dnse.com.vn"
DNSE_DEFAULT_API_VERSION = "2026-07-23"

from backend.brokers.dnse.auth_signing import _normalize_stock_price_vnd


class DNSEBoardQuotesMixin:
    async def fetch_realtime_board_snapshots(self, symbols: list[str]) -> dict[str, dict[str, float]]:
        clean = [s.upper().strip() for s in dict.fromkeys(symbols) if s and s.strip() and s.upper().strip() != "VNINDEX"]
        if not clean:
            return {}
        if self._trading_token:
            self.krx_stream.configure_auth(self._custody_code or self._resolved_account_no, self._trading_token)
            self.krx_stream.ensure_background_stream(clean)
        out: dict[str, dict[str, float]] = {}
        missing_from_ws: list[str] = []
        for s_item in clean:
            ws_q = self.krx_stream.get_quote(s_item, max_age_s=20.0)
            if ws_q is not None and ws_q.last_price_vnd > 0 and self.krx_stream.is_connected:
                out[s_item] = {
                    "price_vnd": round(ws_q.last_price_vnd, 2),
                    "match_vnd": round(ws_q.last_price_vnd, 2),
                    "vwap_vnd": round(ws_q.vwap_vnd or ws_q.last_price_vnd, 2),
                    "ref_vnd": round(ws_q.ref_price_vnd or ws_q.last_price_vnd, 2),
                    "high_vnd": round(max(ws_q.high_vnd, ws_q.last_price_vnd), 2),
                    "low_vnd": round(min(ws_q.low_vnd if ws_q.low_vnd > 0 else ws_q.last_price_vnd, ws_q.last_price_vnd), 2),
                    "ceiling_vnd": round(ws_q.ceiling_price_vnd, 2),
                    "floor_vnd": round(ws_q.floor_price_vnd, 2),
                    "volume_today": ws_q.volume_today,
                    "odd_lot_vwap_vnd": round(ws_q.g4_bid_1_vnd, 2),
                    "odd_lot_discount_pct": round(((ws_q.last_price_vnd - ws_q.g4_bid_1_vnd) / ws_q.last_price_vnd) * 100.0, 2) if ws_q.g4_bid_1_vnd > 0 else 0.0,
                    "foreign_net_vnd": 0.0,
                    "whale_order_conc": 1.0,
                    "hawkes_intensity": 1.2,
                    "latency_ms": 1.0,
                    "best_ask_1_vnd": round(ws_q.g1_ask_1_vnd, 2),
                    "best_ask_1_vol": ws_q.g1_ask_1_vol,
                    "best_bid_1_vnd": round(ws_q.g1_bid_1_vnd, 2),
                    "best_bid_1_vol": ws_q.g1_bid_1_vol,
                    "g4_bid_1_vnd": round(ws_q.g4_bid_1_vnd, 2),
                    "g4_bid_1_vol": ws_q.g4_bid_1_vol,
                    "g4_ask_1_vnd": round(ws_q.g4_ask_1_vnd, 2),
                    "g4_ask_1_vol": ws_q.g4_ask_1_vol,
                }
                self._latest_prices[s_item] = round(ws_q.last_price_vnd, 2)
            else:
                missing_from_ws.append(s_item)
        if not missing_from_ws:
            setattr(self, "_last_board_latency_ms", 1.0)
            return out

        chunks = [missing_from_ws[i : i + 95] for i in range(0, min(len(missing_from_ws), 285), 95)]
        now_ep = datetime.now(tz=ICT_TZ).timestamp()
        tick_hist: dict[str, tuple[float, float, float, float]] = getattr(self, "_apex_tick_history", {})
        t_req0 = datetime.now(tz=ICT_TZ).timestamp()
        try:
            client = self._get_keepalive_board_client()
            resps = await asyncio.gather(
                *(client.post("https://trading.vietcap.com.vn/api/price/symbols/getList", json={"symbols": ch}) for ch in chunks),
                return_exceptions=True,
            )
            req_ms = max(1.0, (datetime.now(tz=ICT_TZ).timestamp() - t_req0) * 1000.0)
            setattr(self, "_last_board_latency_ms", round(req_ms, 1))
            for resp in resps:
                if isinstance(resp, Exception) or resp.status_code != 200:
                    continue
                rows = resp.json()
                if not isinstance(rows, list):
                    continue
                for item in rows:
                    if not isinstance(item, dict):
                        continue
                    li = item.get("listingInfo") or {}
                    mp = item.get("matchPrice") or {}
                    ba = item.get("bidAsk") or {}
                    sym_code = str(li.get("symbol") or mp.get("symbol") or "").upper().strip()
                    if not sym_code:
                        continue
                    m_px = float(mp.get("matchPrice") or 0.0)
                    ref_px = float(li.get("refPrice") or mp.get("referencePrice") or 0.0)
                    avg_vwap = float(mp.get("avgMatchPrice") or m_px or ref_px)
                    hi_px = float(mp.get("highest") or m_px or ref_px)
                    lo_px = float(mp.get("lowest") or m_px or ref_px)
                    ceil_px = float(li.get("ceiling") or mp.get("ceilingPrice") or 0.0)
                    flr_px = float(li.get("floor") or mp.get("floorPrice") or 0.0)
                    acc_vol = float(mp.get("accumulatedVolume") or 0.0)
                    acc_val = float(mp.get("accumulatedValue") or 0.0)
                    g1_vol = float(mp.get("accumulatedVolumeG1") or 0.0)
                    g1_val = float(mp.get("accumulatedValueG1") or 0.0)
                    odd_vol = max(0.0, acc_vol - g1_vol)
                    odd_val = max(0.0, acc_val - g1_val)
                    odd_vwap = (odd_val / odd_vol) if (odd_vol >= 1.0 and g1_vol > 0.0) else 0.0
                    f_net_vnd = float(mp.get("foreignBuyValue") or 0.0) - float(mp.get("foreignSellValue") or 0.0)
                    buy_ords = max(1.0, float(mp.get("totalBuyOrders") or mp.get("bidCount") or 1.0))
                    sell_ords = max(1.0, float(mp.get("totalSellOrders") or mp.get("askCount") or 1.0))
                    whale_conc = round(sell_ords / buy_ords, 2)
                    asks = ba.get("askPrices") or []
                    bids = ba.get("bidPrices") or []
                    ask1 = float(asks[0].get("price") or 0.0) if asks and isinstance(asks[0], dict) else 0.0
                    ask1_v = float(asks[0].get("volume") or 0.0) if asks and isinstance(asks[0], dict) else 0.0
                    bid1 = float(bids[0].get("price") or 0.0) if bids and isinstance(bids[0], dict) else 0.0
                    bid1_v = float(bids[0].get("volume") or 0.0) if bids and isinstance(bids[0], dict) else 0.0
                    odd_ba = item.get("oddLotBidAsk") or ba.get("oddLot") or {}
                    g4_bids = odd_ba.get("bidPrices") or ba.get("bidPricesG4") or []
                    g4_asks = odd_ba.get("askPrices") or ba.get("askPricesG4") or []
                    ws_cached = self.krx_stream.get_quote(sym_code, max_age_s=300.0)
                    g4_bid1 = (
                        float(g4_bids[0].get("price") or 0.0)
                        if g4_bids and isinstance(g4_bids[0], dict)
                        else (ws_cached.g4_bid_1_vnd if ws_cached and ws_cached.g4_bid_1_vnd > 0 else 0.0)
                    )
                    g4_bid1_v = (
                        float(g4_bids[0].get("volume") or 0.0)
                        if g4_bids and isinstance(g4_bids[0], dict)
                        else (ws_cached.g4_bid_1_vol if ws_cached and ws_cached.g4_bid_1_vol > 0 else 0.0)
                    )
                    g4_ask1 = (
                        float(g4_asks[0].get("price") or 0.0)
                        if g4_asks and isinstance(g4_asks[0], dict)
                        else (ws_cached.g4_ask_1_vnd if ws_cached and ws_cached.g4_ask_1_vnd > 0 else 0.0)
                    )
                    g4_ask1_v = (
                        float(g4_asks[0].get("volume") or 0.0)
                        if g4_asks and isinstance(g4_asks[0], dict)
                        else (ws_cached.g4_ask_1_vol if ws_cached and ws_cached.g4_ask_1_vol > 0 else 0.0)
                    )
                    chosen = m_px if m_px > 0 else (ask1 if ask1 > 0 else ref_px)
                    if chosen <= 0:
                        continue
                    odd_disc_pct = (
                        round(((chosen - odd_vwap) / chosen) * 100.0, 2)
                        if (odd_vwap > 0.0 and 0.85 * chosen <= odd_vwap <= 1.15 * chosen)
                        else 0.0
                    )
                    prev_t = tick_hist.get(sym_code)
                    hawkes_int = 1.0
                    if prev_t is not None:
                        dt_s = max(0.5, now_ep - prev_t[0])
                        d_vol = max(0.0, acc_vol - prev_t[2])
                        d_px_bps = ((chosen - prev_t[1]) / max(1.0, prev_t[1])) * 10_000.0
                        decay = pow(2.7182818, -dt_s / 25.0)
                        jump = (1.8 if d_px_bps >= 18.0 else 0.0) + min(4.5, (d_vol / max(1_000.0, acc_vol * 0.015)))
                        hawkes_int = round(max(0.5, prev_t[3] * decay + jump), 2)
                    tick_hist[sym_code] = (now_ep, chosen, acc_vol, hawkes_int)
                    out[sym_code] = {
                        "price_vnd": round(chosen, 2),
                        "match_vnd": round(m_px, 2),
                        "vwap_vnd": round(avg_vwap, 2),
                        "ref_vnd": round(ref_px, 2),
                        "high_vnd": round(max(hi_px, chosen), 2),
                        "low_vnd": round(min(lo_px if lo_px > 0 else chosen, chosen), 2),
                        "ceiling_vnd": round(ceil_px, 2),
                        "floor_vnd": round(flr_px, 2),
                        "volume_today": acc_vol,
                        "odd_lot_vwap_vnd": round(odd_vwap, 2),
                        "odd_lot_discount_pct": odd_disc_pct,
                        "foreign_net_vnd": round(f_net_vnd, 0),
                        "whale_order_conc": whale_conc,
                        "hawkes_intensity": hawkes_int,
                        "latency_ms": round(req_ms, 1),
                        "best_ask_1_vnd": round(ask1, 2),
                        "best_ask_1_vol": ask1_v,
                        "best_bid_1_vnd": round(bid1, 2),
                        "best_bid_1_vol": bid1_v,
                        "g4_bid_1_vnd": round(g4_bid1, 2),
                        "g4_bid_1_vol": g4_bid1_v,
                        "g4_ask_1_vnd": round(g4_ask1, 2),
                        "g4_ask_1_vol": g4_ask1_v,
                    }
                    self._latest_prices[sym_code] = round(chosen, 2)
            setattr(self, "_apex_tick_history", tick_hist)
        except Exception:
            return out
        return out
