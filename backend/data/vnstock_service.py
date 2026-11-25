import html
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import numpy as np
import pandas as pd
import vnstock

from backend.core.database import DuckDBStore
from backend.core.models import Exchange
from backend.core.vn_rules import ICT_TZ

INDEX_SYMBOLS: set[str] = {"VNINDEX", "VN30", "HNXINDEX", "UPCOMINDEX"}

KNOWN_SYMBOL_METADATA: dict[str, tuple[Exchange, str, str]] = {
    "FPT": (Exchange.HOSE, "FPT Corporation", "Technology"),
    "VCB": (Exchange.HOSE, "Vietcombank", "Banking"),
    "SSI": (Exchange.HOSE, "SSI Securities", "Financials"),
    "HPG": (Exchange.HOSE, "Hoa Phat Group", "Materials"),
    "MWG": (Exchange.HOSE, "Mobile World Investment", "Consumer Discretionary"),
    "TCB": (Exchange.HOSE, "Techcombank", "Banking"),
    "ACB": (Exchange.HOSE, "Asia Commercial Bank", "Banking"),
    "MBB": (Exchange.HOSE, "MB Bank", "Banking"),
    "VPB": (Exchange.HOSE, "VPBank", "Banking"),
    "VNM": (Exchange.HOSE, "Vinamilk", "Consumer Staples"),
    "STB": (Exchange.HOSE, "Sacombank", "Banking"),
    "CTG": (Exchange.HOSE, "VietinBank", "Banking"),
    "GAS": (Exchange.HOSE, "PV GAS", "Energy"),
    "VHM": (Exchange.HOSE, "Vinhomes", "Real Estate"),
    "MSN": (Exchange.HOSE, "Masan Group", "Consumer Staples"),
    "VIC": (Exchange.HOSE, "Vingroup", "Real Estate"),
    "BID": (Exchange.HOSE, "BIDV", "Banking"),
    "VJC": (Exchange.HOSE, "Vietjet Air", "Industrials"),
    "DGC": (Exchange.HOSE, "Duc Giang Chemicals", "Materials"),
    "PNJ": (Exchange.HOSE, "Phu Nhuan Jewelry", "Consumer Discretionary"),
    "REE": (Exchange.HOSE, "REE Corporation", "Utilities"),
    "GMD": (Exchange.HOSE, "Gemadept", "Industrials"),
    "SHB": (Exchange.HOSE, "Ngân hàng SHB", "Ngân hàng"),
    "TPB": (Exchange.HOSE, "Ngân hàng Tiên Phong (TPBank)", "Ngân hàng"),
    "POW": (Exchange.HOSE, "PV Power (Điện lực Dầu khí)", "Điện & Năng lượng"),
    "VND": (Exchange.HOSE, "Chứng khoán VNDIRECT", "Chứng khoán"),
    "VIX": (Exchange.HOSE, "Chứng khoán VIX", "Chứng khoán"),
    "GEX": (Exchange.HOSE, "Tập đoàn GELEX", "Công nghiệp & Điện"),
    "PVS": (Exchange.HNX, "PTSC", "Energy"),
    "SHS": (Exchange.HNX, "SHS Securities", "Financials"),
    "IDC": (Exchange.HNX, "IDICO Corporation", "Real Estate"),
    "MBS": (Exchange.HNX, "MB Securities", "Financials"),
    "VCS": (Exchange.HNX, "Vicostone", "Materials"),
    "CEO": (Exchange.HNX, "CEO Group", "Real Estate"),
    "ACV": (Exchange.UPCOM, "Airports Corporation of Vietnam", "Industrials"),
    "BSR": (Exchange.UPCOM, "Binh Son Refining and Petrochemical", "Energy"),
    "QNS": (Exchange.UPCOM, "Quang Ngai Sugar", "Consumer Staples"),
    "MCH": (Exchange.UPCOM, "Masan Consumer", "Consumer Staples"),
    "VGI": (Exchange.UPCOM, "Viettel Global", "Telecommunications"),
    "VNINDEX": (Exchange.HOSE, "VN-Index Benchmark", "Index"),
    "VN30": (Exchange.HOSE, "VN30 Index", "Index"),
}

TIMEFRAME_TO_DNSE_RESOLUTION: dict[str, str] = {
    "1D": "1D",
    "1H": "60",
    "60m": "60",
    "30m": "30",
    "15m": "15",
    "5m": "5",
    "1m": "1",
}

VN_FINANCIAL_RSS_FEEDS: list[tuple[str, str]] = [
    ("VnExpress Kinh Doanh", "https://vnexpress.net/rss/kinh-doanh.rss"),
    ("CafeF Chung Khoan", "https://cafef.vn/thi-truong-chung-khoan.rss"),
]


def resolve_symbol_exchange(symbol: str) -> Exchange:
    sym = symbol.upper()
    if sym in KNOWN_SYMBOL_METADATA:
        return KNOWN_SYMBOL_METADATA[sym][0]
    return Exchange.HOSE


def normalize_ohlcv_prices(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    is_index = symbol.upper() in INDEX_SYMBOLS
    price_cols = ["open", "high", "low", "close"]
    for col in price_cols:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out["volume"] = pd.to_numeric(out["volume"], errors="coerce").fillna(0.0)
    out = out.dropna(subset=price_cols)
    out = out[(out["open"] > 0) & (out["high"] > 0) & (out["low"] > 0) & (out["close"] > 0)]
    if out.empty:
        return out
    median_close = float(out["close"].median())
    if not is_index and median_close < 1_000.0:
        for col in price_cols:
            out[col] = out[col] * 1_000.0
    out["high"] = out[["open", "high", "low", "close"]].max(axis=1)
    out["low"] = out[["open", "high", "low", "close"]].min(axis=1)
    out["value"] = out["close"] * out["volume"]
    out["ts"] = pd.to_datetime(out["ts"]).dt.tz_localize(None)
    out = out.sort_values("ts").drop_duplicates(subset=["ts"], keep="last").reset_index(drop=True)
    return out[["ts", "open", "high", "low", "close", "volume", "value"]]


class VNStockDataService:
    def __init__(
        self,
        duckdb_store: DuckDBStore,
        dnse_chart_base_url: str = "https://services.entrade.com.vn/chart-api/v2/ohlcs",
        preferred_vnstock_sources: tuple[str, ...] = ("dnse", "tcbs", "ssi"),
    ) -> None:
        self.duckdb_store = duckdb_store
        self.dnse_chart_base_url = dnse_chart_base_url.rstrip("/")
        self.preferred_vnstock_sources = preferred_vnstock_sources

    def _try_fetch_via_vnstock_sdk(
        self,
        symbol: str,
        timeframe: str,
        start_dt: datetime,
        end_dt: datetime,
    ) -> tuple[pd.DataFrame, str] | None:
        sym = symbol.upper()
        start_str = start_dt.strftime("%Y-%m-%d")
        end_str = end_dt.strftime("%Y-%m-%d")
        interval_map = {"1D": "1d", "1H": "1h", "60m": "1h", "15m": "15m", "5m": "5m", "1m": "1m"}
        interval = interval_map.get(timeframe, "1d")

        for src in self.preferred_vnstock_sources:
            try:
                market = vnstock.Market(source=src)
                if sym in INDEX_SYMBOLS:
                    raw_df = market.index(sym).ohlcv(start=start_str, end=end_str, interval=interval)
                else:
                    raw_df = market.equity(sym).ohlcv(start=start_str, end=end_str, interval=interval)
                if isinstance(raw_df, pd.DataFrame) and not raw_df.empty:
                    col_map: dict[str, str] = {}
                    for col in raw_df.columns:
                        low_col = str(col).lower()
                        if low_col in ("time", "date", "timestamp", "trading_date", "ts"):
                            col_map[col] = "ts"
                        elif low_col in ("open", "o"):
                            col_map[col] = "open"
                        elif low_col in ("high", "h"):
                            col_map[col] = "high"
                        elif low_col in ("low", "l"):
                            col_map[col] = "low"
                        elif low_col in ("close", "c"):
                            col_map[col] = "close"
                        elif low_col in ("volume", "vol", "v"):
                            col_map[col] = "volume"
                    renamed = raw_df.rename(columns=col_map)
                    if "ts" not in renamed.columns and isinstance(renamed.index, pd.DatetimeIndex):
                        renamed = renamed.reset_index().rename(columns={renamed.index.name or "index": "ts"})
                    required = {"ts", "open", "high", "low", "close", "volume"}
                    if required.issubset(set(renamed.columns)):
                        normalized = normalize_ohlcv_prices(renamed, sym)
                        if not normalized.empty:
                            return normalized, f"vnstock:{src}"
            except Exception:
                continue
        return None

    def _fetch_via_dnse_chart_api(
        self,
        symbol: str,
        timeframe: str,
        start_dt: datetime,
        end_dt: datetime,
    ) -> tuple[pd.DataFrame, str]:
        sym = symbol.upper()
        resolution = TIMEFRAME_TO_DNSE_RESOLUTION.get(timeframe, "1D")
        endpoint_kind = "index" if sym in INDEX_SYMBOLS else "stock"
        url = f"{self.dnse_chart_base_url}/{endpoint_kind}"
        from_epoch = int(start_dt.replace(tzinfo=timezone.utc).timestamp())
        to_epoch = int((end_dt + timedelta(days=1)).replace(tzinfo=timezone.utc).timestamp())

        headers = {
            "Accept": "application/json",
            "User-Agent": "AlphaVN-Terminal/1.0",
        }
        with httpx.Client(timeout=15.0, headers=headers) as client:
            resp = client.get(
                url,
                params={
                    "from": from_epoch,
                    "to": to_epoch,
                    "symbol": sym,
                    "resolution": resolution,
                },
            )
            resp.raise_for_status()
            payload = resp.json()

        timestamps = payload.get("t") or []
        if not timestamps:
            return pd.DataFrame(), "dnse_chart_v2"

        raw_df = pd.DataFrame(
            {
                "ts": [
                    datetime.fromtimestamp(int(epoch_val), tz=ICT_TZ).replace(tzinfo=None)
                    for epoch_val in timestamps
                ],
                "open": payload.get("o", []),
                "high": payload.get("h", []),
                "low": payload.get("l", []),
                "close": payload.get("c", []),
                "volume": payload.get("v", []),
            }
        )
        normalized = normalize_ohlcv_prices(raw_df, sym)
        return normalized, "dnse_chart_v2"

    def ingest_symbol(
        self,
        symbol: str,
        timeframe: str = "1D",
        start_dt: datetime | None = None,
        end_dt: datetime | None = None,
        lookback_days: int = 750,
    ) -> int:
        sym = symbol.upper().strip()
        resolved_end = end_dt or datetime.now(tz=ICT_TZ).replace(tzinfo=None)
        resolved_start = start_dt or (resolved_end - timedelta(days=lookback_days))

        exchange = resolve_symbol_exchange(sym)
        meta = KNOWN_SYMBOL_METADATA.get(sym, (exchange, sym, "Vietnam Equities"))
        self.duckdb_store.upsert_metadata(sym, meta[0], company_name=meta[1], sector=meta[2])

        sdk_result = self._try_fetch_via_vnstock_sdk(sym, timeframe, resolved_start, resolved_end)
        if sdk_result is not None:
            df, src_label = sdk_result
        else:
            df, src_label = self._fetch_via_dnse_chart_api(sym, timeframe, resolved_start, resolved_end)

        if df.empty:
            return 0
        return self.duckdb_store.upsert_dataframe(
            df=df,
            symbol=sym,
            exchange=meta[0],
            timeframe=timeframe,
            source=src_label,
        )

    def ingest_universe(
        self,
        symbols: list[str],
        timeframe: str = "1D",
        lookback_days: int = 750,
        include_benchmark: bool = True,
    ) -> dict[str, int]:
        targets = list(dict.fromkeys([s.upper().strip() for s in symbols if s.strip()]))
        if include_benchmark and "VNINDEX" not in targets and timeframe == "1D":
            targets.append("VNINDEX")
        counts: dict[str, int] = {}
        for sym in targets:
            try:
                counts[sym] = self.ingest_symbol(sym, timeframe=timeframe, lookback_days=lookback_days)
            except Exception:
                counts[sym] = 0
        return counts

    def ensure_symbol_history(
        self,
        symbol: str,
        timeframe: str = "1D",
        min_bars: int = 80,
        lookback_days: int = 750,
    ) -> pd.DataFrame:
        sym = symbol.upper().strip()
        existing = self.duckdb_store.load_bars_df(sym, timeframe=timeframe)
        if len(existing) < min_bars:
            try:
                self.ingest_symbol(sym, timeframe=timeframe, lookback_days=lookback_days)
                existing = self.duckdb_store.load_bars_df(sym, timeframe=timeframe)
            except Exception:
                pass
        return existing

    async def fetch_company_and_market_news(
        self,
        symbol: str,
        limit: int = 6,
    ) -> list[dict[str, str]]:
        sym = symbol.upper().strip()
        company_info = KNOWN_SYMBOL_METADATA.get(sym, (Exchange.HOSE, sym, ""))[1]
        keywords = {sym.lower()}
        for token in company_info.lower().split():
            if len(token) >= 4 and token not in {"corp", "corporation", "group", "bank"}:
                keywords.add(token)

        matched_items: list[dict[str, str]] = []
        general_items: list[dict[str, str]] = []

        async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
            for source_name, rss_url in VN_FINANCIAL_RSS_FEEDS:
                try:
                    resp = await client.get(rss_url, headers={"User-Agent": "AlphaVN-Terminal/1.0"})
                    if resp.status_code != 200:
                        continue
                    root = ET.fromstring(resp.text)
                    for item in root.findall(".//item")[:25]:
                        raw_title = (item.findtext("title") or "").strip()
                        raw_desc = (item.findtext("description") or "").strip()
                        pub_date = (item.findtext("pubDate") or "").strip()
                        link = (item.findtext("link") or "").strip()
                        clean_desc = re.sub(r"<[^>]+>", " ", html.unescape(raw_desc))
                        clean_desc = re.sub(r"\s+", " ", clean_desc).strip()[:240]
                        clean_title = html.unescape(raw_title).strip()
                        if not clean_title:
                            continue
                        entry = {
                            "source": source_name,
                            "title": clean_title,
                            "summary": clean_desc,
                            "published_at": pub_date,
                            "url": link,
                        }
                        combined_lower = f"{clean_title} {clean_desc}".lower()
                        if re.search(rf"\b{re.escape(sym.lower())}\b", combined_lower) or any(
                            kw in combined_lower for kw in keywords
                        ):
                            matched_items.append(entry)
                        elif any(
                            mkt_kw in combined_lower
                            for mkt_kw in ("vn-index", "vnindex", "cổ phiếu", "chứng khoán", "lãi suất", "khối ngoại")
                        ):
                            general_items.append(entry)
                except Exception:
                    continue

        combined = matched_items + [g for g in general_items if g not in matched_items]
        return combined[:limit]


def generate_deterministic_test_ohlcv(
    symbol: str = "FPT",
    bars: int = 320,
    start_price_vnd: float = 85_000.0,
    seed: int = 42,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(end=datetime(2026, 11, 20), periods=bars)
    closes = np.empty(bars, dtype=float)
    opens = np.empty(bars, dtype=float)
    highs = np.empty(bars, dtype=float)
    lows = np.empty(bars, dtype=float)
    volumes = np.empty(bars, dtype=float)

    price = start_price_vnd
    for idx in range(bars):
        regime_drift = 0.0018 if (idx // 45) % 2 == 0 else -0.0006
        ret = regime_drift + rng.normal(0.0, 0.016)
        ret = float(np.clip(ret, -0.065, 0.065))
        open_px = round(price * (1.0 + float(rng.normal(0.0, 0.004))) / 100.0) * 100.0
        close_px = round(price * (1.0 + ret) / 100.0) * 100.0
        span = max(200.0, round(abs(close_px - open_px) + price * abs(float(rng.normal(0.008, 0.004))) / 100.0) * 100.0)
        high_px = max(open_px, close_px) + round((span * 0.5) / 100.0) * 100.0
        low_px = max(1_000.0, min(open_px, close_px) - round((span * 0.5) / 100.0) * 100.0)
        vol_spike = 2.2 if ret > 0.022 else 1.0
        vol = float(int(rng.integers(1_200_000, 4_500_000) * vol_spike / 100) * 100)
        opens[idx] = open_px
        closes[idx] = close_px
        highs[idx] = high_px
        lows[idx] = low_px
        volumes[idx] = vol
        price = close_px

    df = pd.DataFrame(
        {
            "ts": dates,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
            "value": closes * volumes,
        }
    )
    return normalize_ohlcv_prices(df, symbol=symbol)
