import json
import os
from pathlib import Path
import sys
from typing import Any

from platformdirs import user_data_dir
from pydantic import BaseModel, Field

from backend.config import Settings
from backend.core.database import SQLiteStateStore
from backend.quant.capital_tiers import GoalModeType, UniversalGoalConfig

APP_VERSION = "29.0.0"
GITHUB_REPO_SLUG = "gmaanx/alphavn-autobot"
KEYRING_SERVICE_NAME = "AlphaVN_Terminal_Local"
PROFILE_KV_KEY = "v29_user_profile"

SECRET_FIELD_NAMES: tuple[str, ...] = (
    "dnse_api_key",
    "dnse_api_secret",
    "dnse_account_no",
    "gemini_api_key",
    "groq_api_key",
    "openrouter_api_key",
    "nvidia_api_key",
    "telegram_bot_token",
    "telegram_allowed_chat_id",
    "ntfy_topic_url",
    "app_access_password",
)

SENSITIVE_KEY_TOKENS: tuple[str, ...] = (
    "secret",
    "token",
    "password",
    "api_key",
    "passcode",
    "authorization",
    "cookie",
    "account_no",
)


class UserProfileConfig(BaseModel):
    setup_completed: bool = False
    display_name: str = "Trader"
    default_paper_capital_vnd: float = Field(default=20_000_000.0, ge=100_000.0, le=100_000_000_000.0)
    risk_profile: str = "SAN_SONG_MANH_BAO"
    goal_type: GoalModeType = "PCT_TARGET"
    goal_target_pct: float = Field(default=50.0, ge=5.0, le=2000.0)
    goal_multiplier: float = Field(default=2.0, ge=1.1, le=20.0)
    goal_target_vnd: float = Field(default=0.0, ge=0.0)
    monthly_topup_vnd: float = Field(default=0.0, ge=0.0)
    anti_micro_profit_enabled: bool = True
    auto_scale_risk_by_tier: bool = False
    min_net_upside_pct: float = Field(default=0.0, ge=0.0, le=50.0)
    allow_cw_high_velocity: bool = False
    lan_access_enabled: bool = False
    risk_disclaimer_accepted: bool = False

    def to_goal_config(self) -> UniversalGoalConfig:
        return UniversalGoalConfig(
            goal_type=self.goal_type,
            goal_target_pct=self.goal_target_pct,
            goal_multiplier=self.goal_multiplier,
            goal_target_vnd=self.goal_target_vnd,
            monthly_topup_vnd=self.monthly_topup_vnd,
        )


def is_packaged_runtime() -> bool:
    return bool(getattr(sys, "frozen", False)) or os.getenv("ALPHAVN_USE_APPDATA", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def resolve_local_data_dir() -> Path:
    if is_packaged_runtime():
        p = Path(user_data_dir("AlphaVN", "AlphaVN"))
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = Path(__file__).resolve().parent.parent.parent / "storage"
    p.mkdir(parents=True, exist_ok=True)
    return p


class SecretVault:
    def __init__(self, service_name: str = KEYRING_SERVICE_NAME) -> None:
        self.service_name = service_name

    def _is_enabled(self) -> bool:
        return os.getenv("ALPHAVN_DISABLE_KEYRING", "").strip().lower() not in ("1", "true", "yes")

    def get_secret(self, name: str) -> str:
        if not self._is_enabled():
            return ""
        try:
            import keyring

            val = keyring.get_password(self.service_name, name)
            return str(val).strip() if val else ""
        except Exception:
            return ""

    def set_secret(self, name: str, value: str) -> bool:
        if not self._is_enabled():
            return False
        try:
            import keyring

            cleaned = value.strip()
            if cleaned:
                keyring.set_password(self.service_name, name, cleaned)
            else:
                try:
                    keyring.delete_password(self.service_name, name)
                except Exception:
                    return True
            return True
        except Exception:
            return False


GLOBAL_SECRET_VAULT = SecretVault()


def mask_account_no(account_no: str) -> str:
    clean = account_no.strip()
    if len(clean) <= 4:
        return "****" if clean else ""
    return f"{'*' * (len(clean) - 4)}{clean[-4:]}"


def load_user_profile(
    state_store: SQLiteStateStore | None,
    settings: Settings | None = None,
) -> UserProfileConfig:
    if state_store is not None:
        raw = state_store.get_kv(PROFILE_KV_KEY)
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return UserProfileConfig.model_validate(parsed)
            except Exception:
                pass

    has_existing_env = bool(
        settings is not None
        and settings.dnse_api_key.strip()
        and settings.dnse_api_secret.strip()
    )
    return UserProfileConfig(
        setup_completed=has_existing_env,
        risk_disclaimer_accepted=has_existing_env,
    )


def save_user_profile(
    state_store: SQLiteStateStore | None,
    profile: UserProfileConfig,
) -> UserProfileConfig:
    if state_store is not None:
        state_store.set_kv(PROFILE_KV_KEY, profile.model_dump_json())
    return profile


def hydrate_settings_from_vault(
    settings: Settings,
    state_store: SQLiteStateStore | None = None,
    vault: SecretVault | None = None,
) -> UserProfileConfig:
    active_vault = vault or GLOBAL_SECRET_VAULT
    if "PYTEST_CURRENT_TEST" not in os.environ:
        for field_name in SECRET_FIELD_NAMES:
            current_val = str(getattr(settings, field_name, "") or "").strip()
            if not current_val:
                stored = active_vault.get_secret(field_name)
                if stored:
                    setattr(settings, field_name, stored)

    profile = load_user_profile(state_store, settings=settings)
    if profile.lan_access_enabled:
        settings.allow_lan_access = True
    if profile.auto_scale_risk_by_tier:
        settings.auto_scale_risk_by_tier = True
    return profile


def build_secret_presence_flags(settings: Settings) -> dict[str, Any]:
    return {
        "has_dnse_keys": bool(settings.dnse_api_key.strip() and settings.dnse_api_secret.strip()),
        "dnse_account_masked": mask_account_no(settings.dnse_account_no),
        "has_gemini_key": bool(settings.gemini_api_key.strip()),
        "has_groq_key": bool(settings.groq_api_key.strip()),
        "has_openrouter_key": bool(settings.openrouter_api_key.strip()),
        "has_nvidia_key": bool(settings.nvidia_api_key.strip()),
        "has_telegram": bool(settings.telegram_bot_token.strip() and settings.telegram_allowed_chat_id.strip()),
        "has_ntfy": bool(settings.ntfy_topic_url.strip()),
        "has_access_password": bool(settings.app_access_password.strip()),
    }


def redact_sensitive_fields(payload: Any) -> Any:
    if isinstance(payload, dict):
        sanitized: dict[str, Any] = {}
        for k, v in payload.items():
            low = str(k).lower()
            if any(tok in low for tok in SENSITIVE_KEY_TOKENS):
                sanitized[str(k)] = "[REDACTED]" if v else ""
            else:
                sanitized[str(k)] = redact_sensitive_fields(v)
        return sanitized
    if isinstance(payload, list):
        return [redact_sensitive_fields(item) for item in payload]
    return payload
