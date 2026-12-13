import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import duckdb
import pandas as pd
from pydantic import BaseModel, Field

from backend.core.models import (
    Exchange,
    OHLCVBar,
    OrderRecord,
    OrderSide,
    OrderStatus,
    OrderType,
    SettlementLot,
    TradeProposal,
)

UNIFIED_STATE_V23_KEY = "alphavn_unified_state_v23"


class AlphaVNUnifiedStateV23(BaseModel):
    schema_version: int = 23
    autonomous_goal_mode: str = "AUTO_MAX_COMPOUND_NEXUS"
    micro_capital_odd_lot_auto: bool = False
    pure_g1_no_cw_mode: bool = True
    holding_sleeve_map: dict[str, str] = Field(default_factory=dict)
    million_campaign_state: dict[str, Any] = Field(default_factory=dict)
    meta_rl_weights: dict[str, float] = Field(default_factory=dict)
    last_meta_rl_batch_week: str = ""
    bandit_v23_weekly_weights: dict[str, float] = Field(default_factory=dict)
    bandit_v23_last_friday_batch: str = ""
    last_bandit_batch_week: str = ""
    t25_1000case_report: dict[str, Any] = Field(default_factory=dict)
    withdrawal_vault_state: dict[str, Any] = Field(default_factory=dict)
    sprint_4d_1000case_report: dict[str, Any] = Field(default_factory=dict)
    ten_thousand_case_report: dict[str, Any] = Field(default_factory=dict)
    migrated_legacy_keys: list[str] = Field(default_factory=list)
    updated_at: str = ""


def is_pure_g1_no_cw_enabled(state_store: "SQLiteStateStore | None") -> bool:
    if state_store is None:
        return True
    try:
        raw_kv = state_store.get_kv("v281_pure_g1_no_cw")
        if raw_kv is not None:
            return raw_kv.strip().lower() not in ("0", "false", "no", "off")
        return bool(state_store.load_unified_state_v23().pure_g1_no_cw_mode)
    except Exception:
        return True


def is_micro_capital_odd_lot_enabled(
    state_store: "SQLiteStateStore | None",
    available_cash_vnd: float,
    nav_vnd: float = 0.0,
) -> bool:
    if state_store is None:
        return False
    if is_pure_g1_no_cw_enabled(state_store):
        return False
    if available_cash_vnd < 50_000.0 or available_cash_vnd >= 1_350_000.0:
        return False
    if nav_vnd >= 1_800_000.0:
        return False
    try:
        raw_odd = state_store.get_kv("micro_capital_odd_lot_auto")
        if raw_odd is not None and raw_odd.strip().lower() in ("0", "false", "no", "off"):
            return False
        return bool(state_store.load_unified_state_v23().micro_capital_odd_lot_auto)
    except Exception:
        return False


class DuckDBStore:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize_schema()

    @contextmanager
    def _connect(self) -> Iterator[duckdb.DuckDBPyConnection]:
        with self._lock:
            conn = duckdb.connect(str(self.db_path))
            try:
                if os.getenv("ALPHAVN_LOW_RAM", "").lower() in ("1", "true", "yes"):
                    conn.execute("SET memory_limit='96MB'")
                    conn.execute("SET threads=1")
                yield conn
            finally:
                conn.close()

    def _initialize_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ohlcv_bars (
                    symbol VARCHAR NOT NULL,
                    exchange VARCHAR NOT NULL,
                    timeframe VARCHAR NOT NULL,
                    ts TIMESTAMP NOT NULL,
                    open DOUBLE NOT NULL,
                    high DOUBLE NOT NULL,
                    low DOUBLE NOT NULL,
                    close DOUBLE NOT NULL,
                    volume DOUBLE NOT NULL,
                    value DOUBLE NOT NULL DEFAULT 0.0,
                    source VARCHAR NOT NULL DEFAULT 'vnstock',
                    PRIMARY KEY (symbol, timeframe, ts)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ticker_metadata (
                    symbol VARCHAR PRIMARY KEY,
                    exchange VARCHAR NOT NULL,
                    company_name VARCHAR NOT NULL DEFAULT '',
                    sector VARCHAR NOT NULL DEFAULT '',
                    updated_at TIMESTAMP NOT NULL
                )
                """
            )

    def upsert_bars(self, bars: list[OHLCVBar]) -> int:
        if not bars:
            return 0
        records = []
        for b in bars:
            raw_ts = b.ts.replace(tzinfo=None) if b.ts.tzinfo else b.ts
            clean_ts = raw_ts.replace(hour=0, minute=0, second=0, microsecond=0) if b.timeframe == "1D" else raw_ts
            records.append(
                {
                    "symbol": b.symbol.upper(),
                    "exchange": b.exchange.value,
                    "timeframe": b.timeframe,
                    "ts": clean_ts,
                    "open": float(b.open),
                    "high": float(b.high),
                    "low": float(b.low),
                    "close": float(b.close),
                    "volume": float(b.volume),
                    "value": float(b.value),
                    "source": b.source,
                }
            )
        df = pd.DataFrame(records).drop_duplicates(subset=["symbol", "timeframe", "ts"], keep="last")
        with self._connect() as conn:
            conn.register("incoming_bars_df", df)
            conn.execute(
                """
                INSERT OR REPLACE INTO ohlcv_bars
                SELECT symbol, exchange, timeframe, ts, open, high, low, close, volume, value, source
                FROM incoming_bars_df
                """
            )
            conn.unregister("incoming_bars_df")
        return len(records)

    def upsert_dataframe(
        self,
        df: pd.DataFrame,
        symbol: str,
        exchange: Exchange = Exchange.HOSE,
        timeframe: str = "1D",
        source: str = "vnstock",
    ) -> int:
        if df.empty:
            return 0
        prepared = df.copy()
        prepared["symbol"] = symbol.upper()
        prepared["exchange"] = exchange.value
        prepared["timeframe"] = timeframe
        ts_col = pd.to_datetime(prepared["ts"]).dt.tz_localize(None)
        prepared["ts"] = ts_col.dt.normalize() if timeframe == "1D" else ts_col
        if "value" not in prepared.columns:
            prepared["value"] = prepared["close"] * prepared["volume"]
        prepared["source"] = source
        ordered = prepared[
            [
                "symbol",
                "exchange",
                "timeframe",
                "ts",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "value",
                "source",
            ]
        ].drop_duplicates(subset=["symbol", "timeframe", "ts"], keep="last")
        with self._connect() as conn:
            conn.register("incoming_ohlcv_df", ordered)
            conn.execute(
                """
                INSERT OR REPLACE INTO ohlcv_bars
                SELECT symbol, exchange, timeframe, ts, open, high, low, close, volume, value, source
                FROM incoming_ohlcv_df
                """
            )
            conn.unregister("incoming_ohlcv_df")
        return int(len(ordered))

    def upsert_many_dataframes(
        self,
        items: list[tuple[str, Exchange, pd.DataFrame, str, str]],
        timeframe: str = "1D",
        source: str = "dnse_chart_v2",
    ) -> int:
        if not items:
            return 0
        frames: list[pd.DataFrame] = []
        meta_rows: list[dict[str, Any]] = []
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        for sym_raw, exch, df, comp_name, sector in items:
            if df.empty:
                continue
            sym = sym_raw.upper().strip()
            meta_rows.append(
                {
                    "symbol": sym,
                    "exchange": exch.value,
                    "company_name": comp_name,
                    "sector": sector,
                    "updated_at": now_utc,
                }
            )
            prepared = df.copy()
            prepared["symbol"] = sym
            prepared["exchange"] = exch.value
            prepared["timeframe"] = timeframe
            ts_col = pd.to_datetime(prepared["ts"]).dt.tz_localize(None)
            prepared["ts"] = ts_col.dt.normalize() if timeframe == "1D" else ts_col
            if "value" not in prepared.columns:
                prepared["value"] = prepared["close"] * prepared["volume"]
            prepared["source"] = source
            frames.append(
                prepared[
                    [
                        "symbol",
                        "exchange",
                        "timeframe",
                        "ts",
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                        "value",
                        "source",
                    ]
                ]
            )
        if not frames:
            return 0
        combined = pd.concat(frames, ignore_index=True).drop_duplicates(
            subset=["symbol", "timeframe", "ts"], keep="last"
        )
        meta_df = pd.DataFrame(meta_rows).drop_duplicates(subset=["symbol"], keep="last")
        with self._connect() as conn:
            if not meta_df.empty:
                conn.register("incoming_meta_df", meta_df)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO ticker_metadata
                    SELECT symbol, exchange, company_name, sector, updated_at
                    FROM incoming_meta_df
                    """
                )
                conn.unregister("incoming_meta_df")
            conn.register("incoming_batch_ohlcv", combined)
            conn.execute(
                """
                INSERT OR REPLACE INTO ohlcv_bars
                SELECT symbol, exchange, timeframe, ts, open, high, low, close, volume, value, source
                FROM incoming_batch_ohlcv
                """
            )
            conn.unregister("incoming_batch_ohlcv")
        return int(len(combined))

    def load_all_bars_by_symbol(
        self,
        timeframe: str = "1D",
        limit_per_symbol: int = 260,
        min_bars: int = 40,
    ) -> dict[str, pd.DataFrame]:
        query = """
            SELECT symbol, exchange, timeframe, ts, open, high, low, close, volume, value, source
            FROM (
                SELECT symbol, exchange, timeframe, ts, open, high, low, close, volume, value, source,
                       ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY ts DESC) AS rn
                FROM ohlcv_bars
                WHERE timeframe = ?
            ) ranked
            WHERE rn <= ?
            ORDER BY symbol ASC, ts ASC
        """
        with self._connect() as conn:
            big_df = conn.execute(query, [timeframe, int(limit_per_symbol)]).df()
        if big_df.empty:
            return {}
        big_df["ts"] = pd.to_datetime(big_df["ts"])
        if timeframe == "1D":
            big_df["ts"] = big_df["ts"].dt.normalize()
            big_df = big_df.drop_duplicates(subset=["symbol", "ts"], keep="last")
        out: dict[str, pd.DataFrame] = {}
        for sym, grp in big_df.groupby("symbol", sort=False):
            if len(grp) >= min_bars:
                out[str(sym)] = grp.reset_index(drop=True)
        return out

    def load_bars_df(
        self,
        symbol: str,
        timeframe: str = "1D",
        start_ts: datetime | None = None,
        end_ts: datetime | None = None,
        limit: int | None = None,
    ) -> pd.DataFrame:
        clauses = ["symbol = ?", "timeframe = ?"]
        params: list[Any] = [symbol.upper(), timeframe]
        if start_ts is not None:
            clauses.append("ts >= ?")
            params.append(start_ts.replace(tzinfo=None) if start_ts.tzinfo else start_ts)
        if end_ts is not None:
            clauses.append("ts <= ?")
            params.append(end_ts.replace(tzinfo=None) if end_ts.tzinfo else end_ts)
        where_sql = " AND ".join(clauses)
        if limit is not None and limit > 0:
            query = f"""
                SELECT * FROM (
                    SELECT symbol, exchange, timeframe, ts, open, high, low, close, volume, value, source
                    FROM ohlcv_bars
                    WHERE {where_sql}
                    ORDER BY ts DESC
                    LIMIT {int(limit)}
                ) sub
                ORDER BY ts ASC
            """
        else:
            query = f"""
                SELECT symbol, exchange, timeframe, ts, open, high, low, close, volume, value, source
                FROM ohlcv_bars
                WHERE {where_sql}
                ORDER BY ts ASC
            """
        with self._connect() as conn:
            df = conn.execute(query, params).df()
        if not df.empty:
            df["ts"] = pd.to_datetime(df["ts"])
            if timeframe == "1D":
                df["ts"] = df["ts"].dt.normalize()
                df = df.drop_duplicates(subset=["ts"], keep="last").reset_index(drop=True)
        return df

    def list_symbols(self, timeframe: str = "1D") -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT symbol FROM ohlcv_bars WHERE timeframe = ? ORDER BY symbol ASC",
                [timeframe],
            ).fetchall()
        return [str(r[0]) for r in rows]

    def upsert_metadata(
        self,
        symbol: str,
        exchange: Exchange,
        company_name: str = "",
        sector: str = "",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO ticker_metadata (symbol, exchange, company_name, sector, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [symbol.upper(), exchange.value, company_name, sector, datetime.now(timezone.utc).replace(tzinfo=None)],
            )

    def get_exchange_for_symbol(self, symbol: str) -> Exchange:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT exchange FROM ticker_metadata WHERE symbol = ?",
                [symbol.upper()],
            ).fetchone()
            if row and row[0] in Exchange._value2member_map_:
                return Exchange(row[0])
            bar_row = conn.execute(
                "SELECT exchange FROM ohlcv_bars WHERE symbol = ? LIMIT 1",
                [symbol.upper()],
            ).fetchone()
            if bar_row and bar_row[0] in Exchange._value2member_map_:
                return Exchange(bar_row[0])
        return Exchange.HOSE

    def delete_symbol_bars(self, symbol: str, timeframe: str | None = None) -> None:
        sym = symbol.upper().strip()
        with self._connect() as conn:
            if timeframe:
                conn.execute("DELETE FROM ohlcv_bars WHERE symbol = ? AND timeframe = ?", [sym, timeframe])
            else:
                conn.execute("DELETE FROM ohlcv_bars WHERE symbol = ?", [sym])


class SQLiteStateStore:
    def __init__(self, db_path: Path | str, initial_cash_vnd: float = 1_000_000_000.0) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initial_cash_vnd = initial_cash_vnd
        self._initialize_schema()
        self.migrate_to_unified_state_v23()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = sqlite3.connect(str(self.db_path), timeout=30.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _initialize_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS system_kv (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    client_order_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    side TEXT NOT NULL,
                    order_type TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    requested_price_vnd REAL NOT NULL,
                    fill_price_vnd REAL,
                    fee_vnd REAL NOT NULL DEFAULT 0.0,
                    tax_vnd REAL NOT NULL DEFAULT 0.0,
                    slippage_vnd REAL NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'PAPER',
                    conviction_score REAL,
                    stop_loss_vnd REAL,
                    take_profit_vnd REAL,
                    ai_decision TEXT,
                    reason TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS position_lots (
                    lot_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    buy_order_id TEXT NOT NULL,
                    quantity_initial INTEGER NOT NULL,
                    quantity_remaining INTEGER NOT NULL,
                    buy_price_vnd REAL NOT NULL,
                    trade_date TEXT NOT NULL,
                    buy_timestamp TEXT NOT NULL,
                    stop_loss_vnd REAL,
                    trailing_tp_vnd REAL
                );

                CREATE TABLE IF NOT EXISTS cash_ledger (
                    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    entry_type TEXT NOT NULL,
                    amount_vnd REAL NOT NULL,
                    balance_after_vnd REAL NOT NULL,
                    reference_id TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS trade_proposals (
                    proposal_id TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    side TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    entry_price_vnd REAL NOT NULL,
                    stop_loss_vnd REAL NOT NULL,
                    take_profit_vnd REAL NOT NULL,
                    risk_reward REAL NOT NULL,
                    conviction_score REAL NOT NULL,
                    status TEXT NOT NULL,
                    ai_verdict_json TEXT,
                    signal_payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    decided_at TEXT
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    log_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    message TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS ai_analysis_cache (
                    cache_key TEXT PRIMARY KEY,
                    symbol TEXT NOT NULL,
                    regime_hash TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    response_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS equity_snapshots (
                    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    nav_vnd REAL NOT NULL,
                    cash_vnd REAL NOT NULL,
                    market_value_vnd REAL NOT NULL,
                    daily_drawdown_pct REAL NOT NULL,
                    kill_switch_active INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            row = conn.execute("SELECT COUNT(*) AS cnt FROM cash_ledger").fetchone()
            if row and int(row["cnt"]) == 0:
                now_iso = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
                conn.execute(
                    """
                    INSERT INTO cash_ledger (timestamp, entry_type, amount_vnd, balance_after_vnd, reference_id, note)
                    VALUES (?, 'INITIAL_DEPOSIT', ?, ?, 'GENESIS', 'Initial paper trading capital')
                    """,
                    (now_iso, self._initial_cash_vnd, self._initial_cash_vnd),
                )

    def get_cash_balance(self) -> float:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT balance_after_vnd FROM cash_ledger ORDER BY entry_id DESC LIMIT 1"
            ).fetchone()
            return float(row["balance_after_vnd"]) if row else self._initial_cash_vnd

    def append_cash_entry(
        self,
        entry_type: str,
        amount_vnd: float,
        reference_id: str = "",
        note: str = "",
        timestamp: datetime | None = None,
    ) -> float:
        ts_iso = (timestamp or datetime.now(timezone.utc).replace(tzinfo=None)).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT balance_after_vnd FROM cash_ledger ORDER BY entry_id DESC LIMIT 1"
            ).fetchone()
            current_balance = float(row["balance_after_vnd"]) if row else self._initial_cash_vnd
            new_balance = current_balance + amount_vnd
            conn.execute(
                """
                INSERT INTO cash_ledger (timestamp, entry_type, amount_vnd, balance_after_vnd, reference_id, note)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (ts_iso, entry_type, amount_vnd, new_balance, reference_id, note),
            )
            return new_balance

    def save_order(self, order: OrderRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO orders (
                    order_id, client_order_id, symbol, exchange, side, order_type, quantity,
                    requested_price_vnd, fill_price_vnd, fee_vnd, tax_vnd, slippage_vnd,
                    status, mode, conviction_score, stop_loss_vnd, take_profit_vnd,
                    ai_decision, reason, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order.order_id,
                    order.client_order_id,
                    order.symbol.upper(),
                    order.exchange.value,
                    order.side.value,
                    order.order_type.value,
                    order.quantity,
                    order.requested_price_vnd,
                    order.fill_price_vnd,
                    order.fee_vnd,
                    order.tax_vnd,
                    order.slippage_vnd,
                    order.status.value,
                    order.mode,
                    order.conviction_score,
                    order.stop_loss_vnd,
                    order.take_profit_vnd,
                    order.ai_decision,
                    order.reason,
                    order.created_at.isoformat(),
                    order.updated_at.isoformat(),
                ),
            )

    def list_orders(self, limit: int = 100) -> list[OrderRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            OrderRecord(
                order_id=r["order_id"],
                client_order_id=r["client_order_id"],
                symbol=r["symbol"],
                exchange=Exchange(r["exchange"]),
                side=OrderSide(r["side"]),
                order_type=OrderType(r["order_type"]),
                quantity=int(r["quantity"]),
                requested_price_vnd=float(r["requested_price_vnd"]),
                fill_price_vnd=float(r["fill_price_vnd"]) if r["fill_price_vnd"] is not None else None,
                fee_vnd=float(r["fee_vnd"]),
                tax_vnd=float(r["tax_vnd"]),
                slippage_vnd=float(r["slippage_vnd"]),
                status=OrderStatus(r["status"]),
                mode=r["mode"],
                conviction_score=float(r["conviction_score"]) if r["conviction_score"] is not None else None,
                stop_loss_vnd=float(r["stop_loss_vnd"]) if r["stop_loss_vnd"] is not None else None,
                take_profit_vnd=float(r["take_profit_vnd"]) if r["take_profit_vnd"] is not None else None,
                ai_decision=r["ai_decision"],
                reason=r["reason"],
                created_at=datetime.fromisoformat(r["created_at"]),
                updated_at=datetime.fromisoformat(r["updated_at"]),
            )
            for r in rows
        ]

    def upsert_lot(self, lot: SettlementLot) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO position_lots (
                    lot_id, symbol, exchange, buy_order_id, quantity_initial,
                    quantity_remaining, buy_price_vnd, trade_date, buy_timestamp,
                    stop_loss_vnd, trailing_tp_vnd
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lot.lot_id,
                    lot.symbol.upper(),
                    lot.exchange.value,
                    lot.buy_order_id,
                    lot.quantity_initial,
                    lot.quantity_remaining,
                    lot.buy_price_vnd,
                    lot.trade_date.isoformat(),
                    lot.buy_timestamp.isoformat(),
                    lot.stop_loss_vnd,
                    lot.trailing_tp_vnd,
                ),
            )

    def load_open_lots(self) -> list[SettlementLot]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM position_lots WHERE quantity_remaining > 0 ORDER BY trade_date ASC, buy_timestamp ASC"
            ).fetchall()
        return [
            SettlementLot(
                lot_id=r["lot_id"],
                symbol=r["symbol"],
                exchange=Exchange(r["exchange"]),
                buy_order_id=r["buy_order_id"],
                quantity_initial=int(r["quantity_initial"]),
                quantity_remaining=int(r["quantity_remaining"]),
                buy_price_vnd=float(r["buy_price_vnd"]),
                trade_date=date.fromisoformat(r["trade_date"]),
                buy_timestamp=datetime.fromisoformat(r["buy_timestamp"]),
                stop_loss_vnd=float(r["stop_loss_vnd"]) if r["stop_loss_vnd"] is not None else None,
                trailing_tp_vnd=float(r["trailing_tp_vnd"]) if r["trailing_tp_vnd"] is not None else None,
            )
            for r in rows
        ]

    def save_proposal(self, proposal: TradeProposal) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO trade_proposals (
                    proposal_id, symbol, exchange, side, quantity, entry_price_vnd,
                    stop_loss_vnd, take_profit_vnd, risk_reward, conviction_score,
                    status, ai_verdict_json, signal_payload_json, created_at, decided_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal.proposal_id,
                    proposal.symbol.upper(),
                    proposal.exchange.value,
                    proposal.side.value,
                    proposal.quantity,
                    proposal.entry_price_vnd,
                    proposal.stop_loss_vnd,
                    proposal.take_profit_vnd,
                    proposal.risk_reward,
                    proposal.conviction_score,
                    proposal.status,
                    json.dumps(proposal.ai_verdict, ensure_ascii=False) if proposal.ai_verdict else None,
                    json.dumps(proposal.signal_payload, ensure_ascii=False),
                    proposal.created_at.isoformat(),
                    proposal.decided_at.isoformat() if proposal.decided_at else None,
                ),
            )

    def get_proposal(self, proposal_id: str) -> TradeProposal | None:
        with self._connect() as conn:
            r = conn.execute(
                "SELECT * FROM trade_proposals WHERE proposal_id = ?",
                (proposal_id,),
            ).fetchone()
        if not r:
            return None
        return TradeProposal(
            proposal_id=r["proposal_id"],
            symbol=r["symbol"],
            exchange=Exchange(r["exchange"]),
            side=OrderSide(r["side"]),
            quantity=int(r["quantity"]),
            entry_price_vnd=float(r["entry_price_vnd"]),
            stop_loss_vnd=float(r["stop_loss_vnd"]),
            take_profit_vnd=float(r["take_profit_vnd"]),
            risk_reward=float(r["risk_reward"]),
            conviction_score=float(r["conviction_score"]),
            status=r["status"],
            ai_verdict=json.loads(r["ai_verdict_json"]) if r["ai_verdict_json"] else None,
            signal_payload=json.loads(r["signal_payload_json"]),
            created_at=datetime.fromisoformat(r["created_at"]),
            decided_at=datetime.fromisoformat(r["decided_at"]) if r["decided_at"] else None,
        )

    def list_proposals(self, status: str | None = None, limit: int = 50) -> list[TradeProposal]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM trade_proposals WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM trade_proposals ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            TradeProposal(
                proposal_id=r["proposal_id"],
                symbol=r["symbol"],
                exchange=Exchange(r["exchange"]),
                side=OrderSide(r["side"]),
                quantity=int(r["quantity"]),
                entry_price_vnd=float(r["entry_price_vnd"]),
                stop_loss_vnd=float(r["stop_loss_vnd"]),
                take_profit_vnd=float(r["take_profit_vnd"]),
                risk_reward=float(r["risk_reward"]),
                conviction_score=float(r["conviction_score"]),
                status=r["status"],
                ai_verdict=json.loads(r["ai_verdict_json"]) if r["ai_verdict_json"] else None,
                signal_payload=json.loads(r["signal_payload_json"]),
                created_at=datetime.fromisoformat(r["created_at"]),
                decided_at=datetime.fromisoformat(r["decided_at"]) if r["decided_at"] else None,
            )
            for r in rows
        ]

    def log_audit(
        self,
        category: str,
        severity: str,
        message: str,
        payload: dict[str, Any] | None = None,
        timestamp: datetime | None = None,
    ) -> None:
        ts_iso = (timestamp or datetime.now(timezone.utc).replace(tzinfo=None)).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (timestamp, category, severity, message, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    ts_iso,
                    category,
                    severity,
                    message,
                    json.dumps(payload or {}, ensure_ascii=False, default=str),
                ),
            )

    def list_audit_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY log_id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "log_id": int(r["log_id"]),
                "timestamp": r["timestamp"],
                "category": r["category"],
                "severity": r["severity"],
                "message": r["message"],
                "payload": json.loads(r["payload_json"]),
            }
            for r in rows
        ]

    def _raw_set_kv(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO system_kv (key, value, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, value, datetime.now(timezone.utc).replace(tzinfo=None).isoformat()),
            )

    def _raw_get_kv(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM system_kv WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def load_unified_state_v23(self) -> AlphaVNUnifiedStateV23:
        raw = self._raw_get_kv(UNIFIED_STATE_V23_KEY)
        if raw:
            try:
                return AlphaVNUnifiedStateV23.model_validate_json(raw)
            except Exception:
                pass
        return AlphaVNUnifiedStateV23(updated_at=datetime.now(timezone.utc).replace(tzinfo=None).isoformat())

    def save_unified_state_v23(self, state: AlphaVNUnifiedStateV23) -> None:
        state.updated_at = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
        self._raw_set_kv(UNIFIED_STATE_V23_KEY, state.model_dump_json())

    def migrate_to_unified_state_v23(self) -> AlphaVNUnifiedStateV23:
        state = self.load_unified_state_v23()
        changed = self._raw_get_kv(UNIFIED_STATE_V23_KEY) is None
        legacy_map = {
            "alphavn_autonomous_goal_mode": "str_goal",
            "v14_holding_sleeve_map": "dict_sleeve",
            "v16_million_campaign_state": "dict_camp",
            "apex_v21_meta_rl_weights": "dict_rl",
            "alphavn_v22_1000case_report": "dict_t25",
        }
        for leg_key, kind in legacy_map.items():
            raw_v = self._raw_get_kv(leg_key)
            if not raw_v:
                continue
            if leg_key not in state.migrated_legacy_keys:
                state.migrated_legacy_keys.append(leg_key)
                changed = True
            try:
                if kind == "str_goal" and raw_v.strip():
                    if state.autonomous_goal_mode == "AUTO_MAX_COMPOUND_NEXUS":
                        state.autonomous_goal_mode = raw_v.strip()
                        changed = True
                elif kind == "dict_sleeve" and not state.holding_sleeve_map:
                    parsed = json.loads(raw_v)
                    if isinstance(parsed, dict):
                        state.holding_sleeve_map = {str(k): str(v) for k, v in parsed.items()}
                        changed = True
                elif kind == "dict_camp" and not state.million_campaign_state:
                    parsed = json.loads(raw_v)
                    if isinstance(parsed, dict):
                        state.million_campaign_state = parsed
                        changed = True
                elif kind == "dict_rl" and not state.meta_rl_weights:
                    parsed = json.loads(raw_v)
                    if isinstance(parsed, dict):
                        state.meta_rl_weights = {str(k): float(v) for k, v in parsed.items()}
                        changed = True
                elif kind == "dict_t25" and not state.t25_1000case_report:
                    parsed = json.loads(raw_v)
                    if isinstance(parsed, dict):
                        state.t25_1000case_report = parsed
                        changed = True
            except Exception:
                continue
        if changed:
            self.save_unified_state_v23(state)
        return state

    def set_kv(self, key: str, value: str) -> None:
        self._raw_set_kv(key, value)
        if key in (
            "alphavn_autonomous_goal_mode",
            "v14_holding_sleeve_map",
            "v16_million_campaign_state",
            "apex_v21_meta_rl_weights",
            "alphavn_v22_1000case_report",
        ):
            st = self.load_unified_state_v23()
            try:
                if key == "alphavn_autonomous_goal_mode":
                    st.autonomous_goal_mode = value.strip()
                elif key == "v14_holding_sleeve_map":
                    parsed = json.loads(value)
                    if isinstance(parsed, dict):
                        st.holding_sleeve_map = {str(k): str(v) for k, v in parsed.items()}
                elif key == "v16_million_campaign_state":
                    parsed = json.loads(value)
                    if isinstance(parsed, dict):
                        st.million_campaign_state = parsed
                elif key == "apex_v21_meta_rl_weights":
                    parsed = json.loads(value)
                    if isinstance(parsed, dict):
                        st.meta_rl_weights = {str(k): float(v) for k, v in parsed.items()}
                elif key == "alphavn_v22_1000case_report":
                    parsed = json.loads(value)
                    if isinstance(parsed, dict):
                        st.t25_1000case_report = parsed
                if key not in st.migrated_legacy_keys:
                    st.migrated_legacy_keys.append(key)
                self.save_unified_state_v23(st)
            except Exception:
                pass

    def get_kv(self, key: str, default: str | None = None) -> str | None:
        direct = self._raw_get_kv(key, None)
        if direct is not None:
            return direct
        if key in (
            "alphavn_autonomous_goal_mode",
            "v14_holding_sleeve_map",
            "v16_million_campaign_state",
            "apex_v21_meta_rl_weights",
            "alphavn_v22_1000case_report",
        ):
            st = self.load_unified_state_v23()
            if key == "alphavn_autonomous_goal_mode" and st.autonomous_goal_mode:
                return st.autonomous_goal_mode
            if key == "v14_holding_sleeve_map" and st.holding_sleeve_map:
                return json.dumps(st.holding_sleeve_map, ensure_ascii=False)
            if key == "v16_million_campaign_state" and st.million_campaign_state:
                return json.dumps(st.million_campaign_state, ensure_ascii=False)
            if key == "apex_v21_meta_rl_weights" and st.meta_rl_weights:
                return json.dumps(st.meta_rl_weights, ensure_ascii=False)
            if key == "alphavn_v22_1000case_report" and st.t25_1000case_report:
                return json.dumps(st.t25_1000case_report, ensure_ascii=False)
        return default

    def reset_paper_account(self, initial_cash_vnd: float | None = None) -> None:
        target_cash = initial_cash_vnd if initial_cash_vnd is not None else self._initial_cash_vnd
        now_iso = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
        with self._connect() as conn:
            conn.execute("DELETE FROM orders")
            conn.execute("DELETE FROM position_lots")
            conn.execute("DELETE FROM cash_ledger")
            conn.execute("DELETE FROM trade_proposals")
            conn.execute("DELETE FROM equity_snapshots")
            conn.execute(
                """
                INSERT INTO cash_ledger (timestamp, entry_type, amount_vnd, balance_after_vnd, reference_id, note)
                VALUES (?, 'INITIAL_DEPOSIT', ?, ?, 'RESET', 'Paper account reset')
                """,
                (now_iso, target_cash, target_cash),
            )
