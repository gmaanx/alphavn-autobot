from datetime import datetime
import platform
import sys
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from backend.alerts.ntfy_client import NtfyAlertClient
from backend.api.routers.container import TerminalContainer
from backend.core.local_profile import (
    APP_VERSION,
    GITHUB_REPO_SLUG,
    GLOBAL_SECRET_VAULT,
    SECRET_FIELD_NAMES,
    UserProfileConfig,
    build_secret_presence_flags,
    load_user_profile,
    redact_sensitive_fields,
    resolve_local_data_dir,
    save_user_profile,
)
from backend.core.vn_rules import ICT_TZ
from backend.quant.capital_tiers import (
    GoalModeType,
    build_universal_goal_plan,
    resolve_capital_tier,
)


class ProfileSecretsPatch(BaseModel):
    dnse_api_key: str | None = None
    dnse_api_secret: str | None = None
    dnse_account_no: str | None = None
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    nvidia_api_key: str | None = None
    telegram_bot_token: str | None = None
    telegram_allowed_chat_id: str | None = None
    ntfy_topic_url: str | None = None
    app_access_password: str | None = None


class ProfileUpdatePayload(BaseModel):
    setup_completed: bool | None = None
    display_name: str | None = None
    default_paper_capital_vnd: float | None = Field(default=None, ge=100_000.0, le=100_000_000_000.0)
    risk_profile: str | None = None
    goal_type: GoalModeType | None = None
    goal_target_pct: float | None = Field(default=None, ge=5.0, le=2000.0)
    goal_multiplier: float | None = Field(default=None, ge=1.1, le=20.0)
    goal_target_vnd: float | None = Field(default=None, ge=0.0)
    monthly_topup_vnd: float | None = Field(default=None, ge=0.0)
    anti_micro_profit_enabled: bool | None = None
    auto_scale_risk_by_tier: bool | None = None
    min_net_upside_pct: float | None = Field(default=None, ge=0.0, le=50.0)
    allow_cw_high_velocity: bool | None = None
    lan_access_enabled: bool | None = None
    risk_disclaimer_accepted: bool | None = None
    apply_paper_capital_now: bool = False
    secrets: ProfileSecretsPatch | None = None


class TestConnectionPayload(BaseModel):
    target: Literal["dnse", "ai", "ntfy"]
    dnse_api_key: str | None = None
    dnse_api_secret: str | None = None
    dnse_account_no: str | None = None
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    ntfy_topic_url: str | None = None


def _version_tuple(raw: str) -> tuple[int, ...]:
    cleaned = raw.strip().lstrip("vV")
    parts: list[int] = []
    for tok in cleaned.split("."):
        digits = "".join(ch for ch in tok if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts or [0])


def register_setup_and_profile_routes(router: APIRouter, container: TerminalContainer) -> None:
    async def _build_profile_envelope(nav_override: float | None = None) -> dict[str, Any]:
        prof = load_user_profile(container.state_store, settings=container.settings)
        port = await container.get_active_portfolio(force_sync=False)
        ref_nav = nav_override if (nav_override is not None and nav_override > 0) else max(
            port.nav_vnd,
            prof.default_paper_capital_vnd if container.active_broker_mode == "PAPER" else port.nav_vnd,
        )
        tier = resolve_capital_tier(ref_nav)
        goal_plan = build_universal_goal_plan(
            current_nav_vnd=ref_nav,
            config=prof.to_goal_config(),
            state_store=container.state_store,
        )
        return {
            "app_version": APP_VERSION,
            "repo_slug": GITHUB_REPO_SLUG,
            "data_dir": str(resolve_local_data_dir()),
            "broker_mode": container.active_broker_mode,
            "profile": prof.model_dump(mode="json"),
            "secrets": build_secret_presence_flags(container.settings),
            "capital_tier": tier.model_dump(mode="json"),
            "goal_plan": goal_plan.model_dump(mode="json"),
        }

    @router.get("/api/system/profile")
    async def get_system_profile(nav_vnd: float | None = Query(default=None, ge=0)) -> dict[str, Any]:
        return await _build_profile_envelope(nav_override=nav_vnd)

    @router.post("/api/system/profile")
    async def update_system_profile(payload: ProfileUpdatePayload) -> dict[str, Any]:
        cur = load_user_profile(container.state_store, settings=container.settings)
        patch = payload.model_dump(
            exclude_none=True,
            exclude={"secrets", "apply_paper_capital_now"},
        )
        if "display_name" in patch:
            clean_name = str(patch["display_name"]).strip()[:40]
            patch["display_name"] = clean_name or "Trader"

        updated = cur.model_copy(update=patch)
        save_user_profile(container.state_store, updated)
        container.user_profile = updated

        container.state_store.set_kv(
            "v281_pure_g1_no_cw",
            "0" if updated.allow_cw_high_velocity else "1",
        )
        container.settings.allow_lan_access = updated.lan_access_enabled

        if payload.secrets is not None:
            sec_data = payload.secrets.model_dump(exclude_none=True)
            for field_name, raw_val in sec_data.items():
                if field_name not in SECRET_FIELD_NAMES:
                    continue
                clean_val = str(raw_val).strip()
                setattr(container.settings, field_name, clean_val)
                GLOBAL_SECRET_VAULT.set_secret(field_name, clean_val)

            if "ntfy_topic_url" in sec_data:
                container.alert_client.topic_url = container.settings.ntfy_topic_url.strip()
            if any(k in sec_data for k in ("dnse_api_key", "dnse_api_secret", "dnse_account_no")):
                container.settings.live_trading_enabled = bool(
                    container.settings.dnse_api_key.strip() and container.settings.dnse_api_secret.strip()
                )
                container.dnse_adapter.settings = container.settings
                container.dnse_adapter._resolved_account_no = container.settings.dnse_account_no.strip()

        tier = resolve_capital_tier(updated.default_paper_capital_vnd)
        container.settings.auto_scale_risk_by_tier = updated.auto_scale_risk_by_tier
        container.risk_manager.config.auto_scale_risk_by_tier = updated.auto_scale_risk_by_tier
        if updated.auto_scale_risk_by_tier:
            container.risk_manager.config.max_single_position_weight_pct = tier.max_single_position_weight_pct

        if payload.apply_paper_capital_now and container.active_broker_mode == "PAPER":
            container.paper_broker.reset_account(
                initial_cash_vnd=updated.default_paper_capital_vnd,
            )

        container.state_store.log_audit(
            category="PROFILE",
            severity="INFO",
            message=f"Updated local profile ({updated.display_name} · tier {tier.tier_code} · anti-micro-profit={updated.anti_micro_profit_enabled})",
        )
        return await _build_profile_envelope()

    @router.get("/api/system/capital-tier")
    async def get_capital_tier_for_nav(nav_vnd: float = Query(default=20_000_000.0, ge=0)) -> dict[str, Any]:
        prof = load_user_profile(container.state_store, settings=container.settings)
        tier = resolve_capital_tier(nav_vnd)
        goal_plan = build_universal_goal_plan(
            current_nav_vnd=nav_vnd,
            config=prof.to_goal_config(),
            state_store=None,
            baseline_override_vnd=max(100_000.0, nav_vnd),
        )
        return {
            "capital_tier": tier.model_dump(mode="json"),
            "goal_plan": goal_plan.model_dump(mode="json"),
        }

    @router.post("/api/system/test-connection")
    async def test_service_connection(payload: TestConnectionPayload) -> dict[str, Any]:
        if payload.target == "dnse":
            api_key = (payload.dnse_api_key if payload.dnse_api_key is not None else container.settings.dnse_api_key).strip()
            api_sec = (payload.dnse_api_secret if payload.dnse_api_secret is not None else container.settings.dnse_api_secret).strip()
            if not api_key or not api_sec:
                return {"ok": False, "target": "dnse", "message": "Enter both DNSE API Key and API Secret first."}
            if payload.dnse_api_key is not None or payload.dnse_api_secret is not None:
                return {
                    "ok": True,
                    "target": "dnse",
                    "message": "Credentials format valid. Click Save to connect and sync Entrade X balances.",
                }
            try:
                await container.dnse_adapter.sync_live_state(force=True)
                st = container.dnse_adapter.get_connection_status()
                return {
                    "ok": bool(st.connected),
                    "target": "dnse",
                    "message": f"Connected to DNSE account {st.account_no or 'Live'} (0% Margin)." if st.connected else (st.last_error or "Unable to reach DNSE OpenAPI."),
                }
            except Exception as exc:
                return {"ok": False, "target": "dnse", "message": f"DNSE check failed: {exc}"}

        if payload.target == "ai":
            gem = (payload.gemini_api_key if payload.gemini_api_key is not None else container.settings.gemini_api_key).strip()
            grq = (payload.groq_api_key if payload.groq_api_key is not None else container.settings.groq_api_key).strip()
            opr = container.settings.openrouter_api_key.strip()
            if not (gem or grq or opr):
                return {"ok": False, "target": "ai", "message": "No AI provider key entered. Quant engine works 100% locally without AI."}
            providers = [p for p, ok in (("Gemini", bool(gem)), ("Groq", bool(grq)), ("OpenRouter", bool(opr))) if ok]
            return {"ok": True, "target": "ai", "message": f"AI keys ready: {', '.join(providers)}."}

        topic = (payload.ntfy_topic_url if payload.ntfy_topic_url is not None else container.settings.ntfy_topic_url).strip()
        if not topic:
            return {"ok": False, "target": "ntfy", "message": "Enter an ntfy topic URL (e.g. https://ntfy.sh/your-topic)."}
        probe_client = NtfyAlertClient(topic_url=topic, state_store=container.state_store)
        res = await probe_client.send_raw(
            title="AlphaVN Local Setup Test",
            body="Notification channel connected cleanly.",
            category="SETUP_TEST",
        )
        return {
            "ok": bool(res.delivered),
            "target": "ntfy",
            "message": "Test notification delivered." if res.delivered else f"Delivery failed: {res.error or 'unreachable'}",
        }

    @router.get("/api/system/check-update")
    async def check_github_release_update() -> dict[str, Any]:
        url = f"https://api.github.com/repos/{GITHUB_REPO_SLUG}/releases/latest"
        try:
            async with httpx.AsyncClient(timeout=3.5, follow_redirects=True) as client:
                resp = await client.get(url, headers={"Accept": "application/vnd.github+json"})
            if resp.status_code == 404:
                return {
                    "current_version": APP_VERSION,
                    "latest_version": APP_VERSION,
                    "update_available": False,
                    "release_url": f"https://github.com/{GITHUB_REPO_SLUG}/releases",
                    "status": "up_to_date",
                }
            resp.raise_for_status()
            data = resp.json()
            latest_tag = str(data.get("tag_name") or APP_VERSION)
            is_newer = _version_tuple(latest_tag) > _version_tuple(APP_VERSION)
            return {
                "current_version": APP_VERSION,
                "latest_version": latest_tag.lstrip("vV"),
                "update_available": is_newer,
                "release_url": str(data.get("html_url") or f"https://github.com/{GITHUB_REPO_SLUG}/releases"),
                "published_at": str(data.get("published_at") or ""),
                "status": "update_available" if is_newer else "up_to_date",
            }
        except Exception:
            return {
                "current_version": APP_VERSION,
                "latest_version": APP_VERSION,
                "update_available": False,
                "release_url": f"https://github.com/{GITHUB_REPO_SLUG}/releases",
                "status": "offline",
            }

    @router.get("/api/system/export-diagnostics")
    async def export_sanitized_diagnostics() -> dict[str, Any]:
        prof = load_user_profile(container.state_store, settings=container.settings)
        port = await container.get_active_portfolio(force_sync=False)
        logs = container.state_store.list_audit_logs(limit=40)
        raw_bundle = {
            "generated_at_ict": datetime.now(ICT_TZ).isoformat(),
            "app_version": APP_VERSION,
            "python_version": sys.version.split()[0],
            "os_platform": f"{platform.system()} {platform.release()}",
            "broker_mode": container.active_broker_mode,
            "symbols_cached_1d": len(container.duckdb_store.list_symbols("1D")),
            "profile": prof.model_dump(mode="json"),
            "secrets_configured": build_secret_presence_flags(container.settings),
            "portfolio_summary": {
                "nav_vnd": round(port.nav_vnd, 0),
                "cash_vnd": round(port.cash_vnd, 0),
                "holdings_count": len(port.holdings),
                "kill_switch_active": port.kill_switch_active,
            },
            "recent_audit_logs": logs,
        }
        return redact_sensitive_fields(raw_bundle)
