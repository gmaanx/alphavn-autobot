from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.core.local_profile import redact_sensitive_fields
from backend.main import create_app
from backend.quant.capital_tiers import (
    UniversalGoalConfig,
    build_universal_goal_plan,
    evaluate_anti_micro_profit_gate,
    resolve_capital_tier,
)


def test_dynamic_capital_tiers_and_anti_micro_profit_gate() -> None:
    t_micro = resolve_capital_tier(2_000_000.0)
    t_retail = resolve_capital_tier(15_000_000.0)
    t_growth = resolve_capital_tier(80_000_000.0)
    t_core = resolve_capital_tier(400_000_000.0)
    t_high = resolve_capital_tier(2_500_000_000.0)

    assert t_micro.tier_code == "MICRO_STARTER"
    assert t_micro.max_concurrent_positions == 1
    assert t_micro.max_single_position_weight_pct == 1.0
    assert t_retail.tier_code == "RETAIL_STANDARD"
    assert t_retail.max_concurrent_positions == 2
    assert t_growth.tier_code == "GROWTH_ACTIVE"
    assert t_core.tier_code == "CORE_PORTFOLIO"
    assert t_high.tier_code == "HIGH_NAV"
    assert t_high.max_cw_allocation_pct == 0.0

    blocked_thin = evaluate_anti_micro_profit_gate(
        order_value_vnd=2_000_000.0,
        nav_vnd=2_000_000.0,
        expected_net_upside_pct=1.8,
        reward_risk_ratio=1.1,
        adr_pct=1.2,
    )
    assert blocked_thin.passed is False
    assert len(blocked_thin.rejection_reasons) >= 3

    passed_strong = evaluate_anti_micro_profit_gate(
        order_value_vnd=2_000_000.0,
        nav_vnd=2_000_000.0,
        expected_net_upside_pct=9.5,
        reward_risk_ratio=2.6,
        adr_pct=3.4,
    )
    assert passed_strong.passed is True
    assert passed_strong.expected_net_profit_vnd >= 180_000.0


def test_universal_goal_planner_modes() -> None:
    plan_pct = build_universal_goal_plan(
        current_nav_vnd=50_000_000.0,
        config=UniversalGoalConfig(goal_type="PCT_TARGET", goal_target_pct=60.0),
        baseline_override_vnd=50_000_000.0,
    )
    assert plan_pct.target_nav_vnd == 80_000_000.0
    assert len(plan_pct.milestones) == 4
    assert plan_pct.milestones[-1].target_nav_vnd == 80_000_000.0

    plan_custom = build_universal_goal_plan(
        current_nav_vnd=120_000_000.0,
        config=UniversalGoalConfig(
            goal_type="CUSTOM_VND",
            goal_target_vnd=500_000_000.0,
            monthly_topup_vnd=10_000_000.0,
        ),
        baseline_override_vnd=100_000_000.0,
    )
    assert plan_custom.target_nav_vnd == 500_000_000.0
    assert plan_custom.current_return_pct == 20.0
    assert plan_custom.estimated_months_to_target > 0


def test_system_profile_setup_api_and_redacted_diagnostics(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("ALPHAVN_DISABLE_KEYRING", "1")
    settings = Settings(
        duckdb_path=str(tmp_path / "v29.duckdb"),
        sqlite_path=str(tmp_path / "v29.sqlite3"),
        initial_cash_vnd=20_000_000.0,
        live_trading_enabled=False,
        dnse_api_key="",
        dnse_api_secret="",
        dnse_account_no="",
    )
    app = create_app(settings, seed_on_startup=False)

    with TestClient(app) as client:
        r0 = client.get("/api/system/profile")
        assert r0.status_code == 200
        d0 = r0.json()
        assert d0["profile"]["setup_completed"] is False
        assert d0["capital_tier"]["tier_code"] == "RETAIL_STANDARD"
        assert d0["secrets"]["has_dnse_keys"] is False

        r1 = client.post(
            "/api/system/profile",
            json={
                "setup_completed": True,
                "display_name": "Alex Quant",
                "default_paper_capital_vnd": 85_000_000.0,
                "goal_type": "MULTIPLIER",
                "goal_multiplier": 2.0,
                "anti_micro_profit_enabled": True,
                "min_net_upside_pct": 6.5,
                "risk_disclaimer_accepted": True,
                "apply_paper_capital_now": True,
                "secrets": {
                    "gemini_api_key": "test-secret-gemini-123",
                },
            },
        )
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["profile"]["setup_completed"] is True
        assert d1["profile"]["display_name"] == "Alex Quant"
        assert d1["capital_tier"]["tier_code"] == "GROWTH_ACTIVE"
        assert d1["secrets"]["has_gemini_key"] is True
        assert "test-secret-gemini-123" not in r1.text

        r_tier = client.get("/api/system/capital-tier?nav_vnd=500000000")
        assert r_tier.status_code == 200
        assert r_tier.json()["capital_tier"]["tier_code"] == "CORE_PORTFOLIO"

        r_diag = client.get("/api/system/export-diagnostics")
        assert r_diag.status_code == 200
        assert "test-secret-gemini-123" not in r_diag.text

        redacted = redact_sensitive_fields(
            {"dnse_api_secret": "topsecret", "nested": {"token": "abc", "safe": 123}}
        )
        assert redacted["dnse_api_secret"] == "[REDACTED]"
        assert redacted["nested"]["token"] == "[REDACTED]"
        assert redacted["nested"]["safe"] == 123
