import asyncio
import html
import re
import time
import warnings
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


DYNAMIC_SYMBOL_METADATA: dict[str, tuple[Exchange, str, str]] = {}

CURATED_HIGH_BETA_CANDIDATES: tuple[str, ...] = (
    "SHB", "VIX", "VND", "SSI", "HPG", "GEX", "NVL", "DIG", "DXG", "PDR",
    "CEO", "SHS", "MBS", "PVS", "BSR", "POW", "HAG", "CII", "VCG", "HHV",
    "LCG", "FCN", "KBC", "SZC", "IDC", "PVD", "PVC", "OIL", "TNG", "VGT",
    "ANV", "IDI", "VHC", "DBC", "BAF", "HAH", "VOS", "PVT", "FRT", "DGW",
    "PET", "CTS", "BSI", "FTS", "AGR", "ORS", "VDS", "BVS", "LAS", "DDV",
    "CSV", "EVF", "SCR", "KHG", "TCH", "HDC", "NLG", "KDH", "HDG", "PC1",
    "CTR", "VGI", "FOX", "VEA", "ACV", "QNS", "MCH", "LPB", "EIB", "OCB",
    "MSB", "VIB", "HDB", "MBB", "VPB", "TCB", "ACB", "STB", "CTG", "TPB",
    "FPT", "MWG", "DGC", "GMD", "REE", "PNJ", "VNM", "VCB", "BID", "VHM",
    "VIC", "MSN", "HUT", "VFS", "TIG", "AAS", "SBS", "VAB", "ABB", "BVB",
)


def _map_raw_exchange(raw_ex: Any) -> Exchange:
    txt = str(raw_ex or "").strip().upper()
    if "HNX" in txt:
        return Exchange.HNX
    if "UPCOM" in txt:
        return Exchange.UPCOM
    return Exchange.HOSE


def hydrate_dynamic_metadata_from_bars(bars_by_symbol: dict[str, pd.DataFrame] | None) -> None:
    if not bars_by_symbol:
        return
    for raw_sym, df in bars_by_symbol.items():
        sym = str(raw_sym or "").upper().strip()
        if not sym or sym in INDEX_SYMBOLS or df is None or df.empty or "exchange" not in df.columns:
            continue
        raw_ex = df["exchange"].iloc[-1]
        if pd.isna(raw_ex) or not str(raw_ex).strip():
            continue
        mapped_ex = _map_raw_exchange(raw_ex)
        if sym in KNOWN_SYMBOL_METADATA:
            continue
        prev = DYNAMIC_SYMBOL_METADATA.get(sym)
        if prev is not None:
            DYNAMIC_SYMBOL_METADATA[sym] = (mapped_ex, prev[1], prev[2])
        else:
            DYNAMIC_SYMBOL_METADATA[sym] = (mapped_ex, sym, "Cổ phiếu Việt Nam")


def get_symbol_metadata(symbol: str, df: pd.DataFrame | None = None) -> tuple[Exchange, str, str]:
    sym = symbol.upper().strip()
    if df is not None and not df.empty and "exchange" in df.columns and sym not in KNOWN_SYMBOL_METADATA:
        raw_ex = df["exchange"].iloc[-1]
        if not pd.isna(raw_ex) and str(raw_ex).strip():
            mapped_ex = _map_raw_exchange(raw_ex)
            prev = DYNAMIC_SYMBOL_METADATA.get(sym)
            DYNAMIC_SYMBOL_METADATA[sym] = (
                mapped_ex,
                prev[1] if prev else sym,
                prev[2] if prev else "Cổ phiếu Việt Nam",
            )
    if sym in DYNAMIC_SYMBOL_METADATA:
        return DYNAMIC_SYMBOL_METADATA[sym]
    if sym in KNOWN_SYMBOL_METADATA:
        return KNOWN_SYMBOL_METADATA[sym]
    return (Exchange.HOSE, sym, "Cổ phiếu Việt Nam")


def resolve_symbol_exchange(symbol: str, df: pd.DataFrame | None = None) -> Exchange:
    return get_symbol_metadata(symbol, df=df)[0]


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

    async def _fetch_chart_df_async(
        self,
        client: httpx.AsyncClient,
        sem: asyncio.Semaphore,
        symbol: str,
        from_epoch: int,
        to_epoch: int,
        min_points: int = 45,
    ) -> tuple[str, pd.DataFrame]:
        sym = symbol.upper().strip()
        endpoint_kind = "index" if sym in INDEX_SYMBOLS else "stock"
        url = f"{self.dnse_chart_base_url}/{endpoint_kind}"
        async with sem:
            try:
                resp = await client.get(
                    url,
                    params={
                        "from": from_epoch,
                        "to": to_epoch,
                        "symbol": sym,
                        "resolution": "1D",
                    },
                )
                if resp.status_code != 200:
                    return sym, pd.DataFrame()
                payload = resp.json()
                timestamps = payload.get("t") or []
                if len(timestamps) < min_points:
                    return sym, pd.DataFrame()
                raw_df = pd.DataFrame(
                    {
                        "ts": [
                            datetime.fromtimestamp(int(ep), tz=ICT_TZ).replace(tzinfo=None)
                            for ep in timestamps
                        ],
                        "open": payload.get("o", []),
                        "high": payload.get("h", []),
                        "low": payload.get("l", []),
                        "close": payload.get("c", []),
                        "volume": payload.get("v", []),
                    }
                )
                return sym, normalize_ohlcv_prices(raw_df, sym)
            except Exception:
                return sym, pd.DataFrame()

    def load_all_exchange_directory(self) -> int:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                listing_df = vnstock.Reference(source="dnse").equity.list()
            if not isinstance(listing_df, pd.DataFrame) or listing_df.empty:
                return len(DYNAMIC_SYMBOL_METADATA)
            for row in listing_df.to_dict(orient="records"):
                sym = str(row.get("symbol") or "").strip().upper()
                if len(sym) != 3 or not sym.isalpha():
                    continue
                exch = _map_raw_exchange(row.get("exchange"))
                name = str(row.get("organ_short_name") or row.get("organ_name") or sym).strip()
                sec = str(row.get("icb_name") or "Cổ phiếu Việt Nam").strip()
                DYNAMIC_SYMBOL_METADATA[sym] = (exch, name, sec)
            return len(DYNAMIC_SYMBOL_METADATA)
        except Exception:
            return len(DYNAMIC_SYMBOL_METADATA)

    async def discover_and_seed_all_market_liquid_funnel(
        self,
        min_avg_turnover_vnd: float = 900_000_000.0,
        target_count: int = 220,
        lookback_days: int = 240,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        total_listed = 0
        candidates: list[str] = list(CURATED_HIGH_BETA_CANDIDATES)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                listing_df = await asyncio.to_thread(lambda: vnstock.Reference(source="dnse").equity.list())
            if isinstance(listing_df, pd.DataFrame) and not listing_df.empty:
                stocks_df = listing_df[listing_df["symbol"].astype(str).str.len() == 3].copy()
                total_listed = len(stocks_df)
                for row in stocks_df.to_dict(orient="records"):
                    sym_r = str(row.get("symbol") or "").strip().upper()
                    if len(sym_r) == 3 and sym_r.isalpha():
                        DYNAMIC_SYMBOL_METADATA[sym_r] = (
                            _map_raw_exchange(row.get("exchange")),
                            str(row.get("organ_short_name") or row.get("organ_name") or sym_r).strip(),
                            str(row.get("icb_name") or "Cổ phiếu Việt Nam").strip(),
                        )
                if "listed_shares" in stocks_df.columns:
                    stocks_df["listed_shares"] = pd.to_numeric(stocks_df["listed_shares"], errors="coerce").fillna(0.0)
                    hose_top = stocks_df[stocks_df["exchange"] == "HOSE"].sort_values("listed_shares", ascending=False)["symbol"].head(260).tolist()
                    hnx_top = stocks_df[stocks_df["exchange"] == "HNX"].sort_values("listed_shares", ascending=False)["symbol"].head(150).tolist()
                    upcom_top = stocks_df[stocks_df["exchange"] == "UPCOM"].sort_values("listed_shares", ascending=False)["symbol"].head(170).tolist()
                    candidates.extend([str(x).upper().strip() for x in (hose_top + hnx_top + upcom_top)])
        except Exception:
            total_listed = len(DYNAMIC_SYMBOL_METADATA)

        unique_candidates = [s for s in dict.fromkeys(candidates) if len(s) == 3 and s.isalpha()]
        now_ep = int(time.time()) + 86400
        from_ep = now_ep - max(120, lookback_days) * 86400
        sem = asyncio.Semaphore(36)
        headers = {"Accept": "application/json", "User-Agent": "AlphaVN-MarketWide/2.0"}

        scored_liquid: list[tuple[float, str, pd.DataFrame]] = []
        async with httpx.AsyncClient(timeout=10.0, headers=headers) as client:
            tasks = [self._fetch_chart_df_async(client, sem, sym, from_ep, now_ep) for sym in unique_candidates]
            fetched = await asyncio.gather(*tasks)
            _, vni_df = await self._fetch_chart_df_async(client, sem, "VNINDEX", from_ep, now_ep)
            if not vni_df.empty:
                self.duckdb_store.upsert_dataframe(vni_df, "VNINDEX", Exchange.HOSE, "1D", source="dnse_chart_v2")

        for sym, df in fetched:
            if len(df) < 55:
                continue
            tail10 = df.tail(10)
            avg_val = float(tail10["value"].mean())
            last_vol = float(df["volume"].iloc[-1])
            if avg_val < min_avg_turnover_vnd or last_vol < 15_000.0:
                continue
            ret5 = abs(float(df["close"].iloc[-1]) / max(1.0, float(df["close"].iloc[-6])) - 1.0)
            activity_rank = np.log10(max(1.0, avg_val)) + ret5 * 12.0
            scored_liquid.append((activity_rank, sym, df))

        scored_liquid.sort(key=lambda x: x[0], reverse=True)
        chosen = scored_liquid[:target_count]
        selected_syms: list[str] = []
        exch_counts = {"HOSE": 0, "HNX": 0, "UPCOM": 0}
        batch_items: list[tuple[str, Exchange, pd.DataFrame, str, str]] = []

        for _, sym, df in chosen:
            meta = get_symbol_metadata(sym)
            batch_items.append((sym, meta[0], df, meta[1], meta[2]))
            selected_syms.append(sym)
            exch_counts[meta[0].value] = exch_counts.get(meta[0].value, 0) + 1

        self.duckdb_store.upsert_many_dataframes(batch_items, timeframe="1D", source="dnse_chart_v2")
        elapsed_s = round(time.perf_counter() - t0, 2)
        return {
            "total_exchange_listed": max(total_listed, len(unique_candidates)),
            "candidates_probed": len(unique_candidates),
            "liquid_selected_count": len(selected_syms),
            "exchange_breakdown": exch_counts,
            "selected_symbols": selected_syms,
            "elapsed_seconds": elapsed_s,
        }

    async def refresh_symbols_fast_async(self, symbols: list[str], lookback_days: int = 15) -> int:
        targets = [s.upper().strip() for s in dict.fromkeys(symbols + ["VNINDEX"]) if s.strip()]
        now_ep = int(time.time()) + 86400
        from_ep = now_ep - max(5, lookback_days) * 86400
        sem = asyncio.Semaphore(36)
        headers = {"Accept": "application/json", "User-Agent": "AlphaVN-MarketWide/2.0"}
        async with httpx.AsyncClient(timeout=8.0, headers=headers) as client:
            results = await asyncio.gather(
                *(self._fetch_chart_df_async(client, sem, sym, from_ep, now_ep, min_points=2) for sym in targets)
            )
        batch_items: list[tuple[str, Exchange, pd.DataFrame, str, str]] = []
        for sym, df in results:
            if not df.empty:
                meta = get_symbol_metadata(sym)
                batch_items.append((sym, meta[0], df.tail(12), meta[1], meta[2]))
        if batch_items:
            self.duckdb_store.upsert_many_dataframes(batch_items, timeframe="1D", source="dnse_live_fast")
        return len(batch_items)

    async def backfill_intraday_15m_panel(
        self,
        symbols: list[str],
        trading_sessions: int = 180,
    ) -> int:
        targets = [s.upper().strip() for s in dict.fromkeys(symbols) if s.strip() and s.upper().strip() != "VNINDEX"]
        if not targets:
            return 0
        now_ep = int(time.time()) + 3600
        calendar_days = max(270, int(trading_sessions * 1.55))
        from_ep = now_ep - calendar_days * 86400
        sem = asyncio.Semaphore(24)
        headers = {"Accept": "application/json", "User-Agent": "AlphaVN-MarketWide/2.0"}
        batch_items: list[tuple[str, Exchange, pd.DataFrame, str, str]] = []

        async def _pull_15m(client: httpx.AsyncClient, sym: str) -> tuple[str, pd.DataFrame]:
            url = f"{self.dnse_chart_base_url}/stock"
            async with sem:
                try:
                    resp = await client.get(
                        url,
                        params={
                            "from": from_ep,
                            "to": now_ep,
                            "symbol": sym,
                            "resolution": "15",
                        },
                    )
                    if resp.status_code != 200:
                        return sym, pd.DataFrame()
                    payload = resp.json()
                    ts_arr = payload.get("t") or []
                    if len(ts_arr) < 10:
                        return sym, pd.DataFrame()
                    raw_15 = pd.DataFrame(
                        {
                            "ts": [
                                datetime.fromtimestamp(int(ep), tz=ICT_TZ).replace(tzinfo=None)
                                for ep in ts_arr
                            ],
                            "open": payload.get("o", []),
                            "high": payload.get("h", []),
                            "low": payload.get("l", []),
                            "close": payload.get("c", []),
                            "volume": payload.get("v", []),
                        }
                    )
                    return sym, normalize_ohlcv_prices(raw_15, sym)
                except Exception:
                    return sym, pd.DataFrame()

        async with httpx.AsyncClient(timeout=10.0, headers=headers) as client:
            fetched = await asyncio.gather(*(_pull_15m(client, s) for s in targets))

        for sym, df_15 in fetched:
            if not df_15.empty:
                meta = get_symbol_metadata(sym)
                batch_items.append((sym, meta[0], df_15, meta[1], meta[2]))
        if batch_items:
            self.duckdb_store.upsert_many_dataframes(batch_items, timeframe="15m", source="dnse_chart_15m_v23")
        return len(batch_items)

    async def reconcile_corporate_actions_and_reload_history(
        self,
        symbols: list[str],
        live_ref_prices: dict[str, float] | None = None,
    ) -> list[str]:
        reloaded: list[str] = []
        ref_map = {k.upper(): float(v) for k, v in (live_ref_prices or {}).items() if v and float(v) > 0}
        clean_syms = [s.upper().strip() for s in dict.fromkeys(symbols) if s.strip() and s.upper().strip() != "VNINDEX"]
        for sym in clean_syms:
            needs_reload = False
            existing_1d = self.duckdb_store.load_bars_df(sym, timeframe="1D")
            if not existing_1d.empty:
                last_close = float(existing_1d["close"].iloc[-1])
                live_ref = ref_map.get(sym, 0.0)
                if live_ref > 0.0 and last_close > 0.0:
                    if abs(live_ref - last_close) / last_close > 0.015:
                        needs_reload = True
            if not needs_reload:
                try:
                    from backend.data.macro_event_tape_service import GLOBAL_MACRO_EVENT_TAPE
                    ev_shield, _ = await asyncio.to_thread(
                        GLOBAL_MACRO_EVENT_TAPE.fetch_ticker_news_and_event_shield_sync,
                        sym,
                        sym,
                    )
                    if ev_shield.ex_rights_paper_trap:
                        needs_reload = True
                except Exception:
                    pass
            if needs_reload:
                self.duckdb_store.delete_symbol_bars(sym, timeframe="1D")
                self.duckdb_store.delete_symbol_bars(sym, timeframe="15m")
                await asyncio.to_thread(self.ingest_symbol, sym, "1D", None, None, 480)
                await self.backfill_intraday_15m_panel([sym], trading_sessions=180)
                reloaded.append(sym)
        return reloaded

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

        try:
            from backend.data.macro_event_tape_service import GLOBAL_MACRO_EVENT_TAPE
            _, targeted_news = await asyncio.to_thread(
                GLOBAL_MACRO_EVENT_TAPE.fetch_ticker_news_and_event_shield_sync,
                sym,
                company_info,
            )
            matched_items.extend(targeted_news[:4])
        except Exception:
            pass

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
        span = max(200.0, round((abs(close_px - open_px) + price * abs(float(rng.normal(0.008, 0.004)))) / 100.0) * 100.0)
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
