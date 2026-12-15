from functools import lru_cache
import os
from pathlib import Path
import sys
from typing import Literal
from platformdirs import user_data_dir
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AlphaVN Terminal"
    environment: str = "development"
    host: str = "127.0.0.1"
    port: int = 8000
    allow_lan_access: bool = False
    app_access_password: str = ""
    auth_session_ttl_hours: int = Field(default=24, ge=1, le=720)

    duckdb_path: str = "storage/alphavn_ohlcv.duckdb"
    sqlite_path: str = "storage/alphavn_state.sqlite3"

    initial_cash_vnd: float = Field(default=1_000_000_000.0, gt=0)
    default_risk_per_trade_pct: float = Field(default=0.015, gt=0, le=0.10)
    max_single_position_weight_pct: float = Field(default=0.20, gt=0, le=1.0)
    max_total_exposure_pct: float = Field(default=0.85, gt=0, le=1.0)
    daily_drawdown_kill_pct: float = Field(default=0.03, gt=0, le=0.25)
    auto_scale_risk_by_tier: bool = False

    buy_fee_pct: float = Field(default=0.0003, ge=0)
    sell_fee_pct: float = Field(default=0.0003, ge=0)
    sell_tax_pct: float = Field(default=0.0010, ge=0)
    default_slippage_bps: float = Field(default=5.0, ge=0)

    execution_mode: Literal["SEMI_AUTO", "FULL_AUTO"] = "SEMI_AUTO"
    allow_ato_atc_automation: bool = False
    allow_odd_lot_new_buy: bool = False
    drain_legacy_odd_lots: bool = True
    live_trading_enabled: bool = False

    ai_conviction_threshold: float = Field(default=70.0, ge=0, le=100.0)
    ai_cache_ttl_minutes: int = Field(default=30, ge=1)
    ai_veto_blocks_auto_execution: bool = True

    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_model: str = "openai/gpt-oss-120b"
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    nvidia_api_key: str = ""
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    nvidia_model: str = "meta/llama-3.3-70b-instruct"

    ntfy_topic_url: str = ""
    telegram_bot_token: str = ""
    telegram_allowed_chat_id: str = ""
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""

    dnse_api_base_url: str = "https://openapi.dnse.com.vn"
    dnse_ws_url: str = "wss://openapi.dnse.com.vn/ws"
    dnse_krx_wss_url: str = "wss://datafeed-lts-krx.dnse.com.vn/wss"
    dnse_api_key: str = ""
    dnse_api_secret: str = ""
    dnse_account_no: str = ""

    default_universe: list[str] = Field(
        default_factory=lambda: [
            "FPT",
            "VCB",
            "SSI",
            "HPG",
            "MWG",
            "TCB",
            "ACB",
            "MBB",
            "VPB",
            "STB",
            "CTG",
            "VNM",
            "SHB",
            "TPB",
            "POW",
            "VND",
            "VIX",
            "GEX",
        ]
    )

    def _storage_root(self) -> Path:
        use_appdata = bool(getattr(sys, "frozen", False)) or os.getenv("ALPHAVN_USE_APPDATA", "").strip().lower() in (
            "1",
            "true",
            "yes",
        )
        if use_appdata:
            return Path(user_data_dir("AlphaVN", "AlphaVN"))
        return Path(__file__).resolve().parent.parent

    def resolved_duckdb_path(self) -> Path:
        path = Path(self.duckdb_path)
        if not path.is_absolute():
            root = self._storage_root()
            path = (root / path.name) if root != Path(__file__).resolve().parent.parent else (root / path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def resolved_sqlite_path(self) -> Path:
        path = Path(self.sqlite_path)
        if not path.is_absolute():
            root = self._storage_root()
            path = (root / path.name) if root != Path(__file__).resolve().parent.parent else (root / path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
