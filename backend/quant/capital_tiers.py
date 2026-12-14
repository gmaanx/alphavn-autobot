import json
import math
from typing import Literal

from pydantic import BaseModel, Field

from backend.core.database import SQLiteStateStore

CapitalTierCode = Literal[
    "MICRO_STARTER",
    "RETAIL_STANDARD",
    "GROWTH_ACTIVE",
    "CORE_PORTFOLIO",
    "HIGH_NAV",
]

GoalModeType = Literal["PCT_TARGET", "MULTIPLIER", "CUSTOM_VND"]


class CapitalTierProfile(BaseModel):
    tier_code: CapitalTierCode
    tier_label: str
    nav_range_label: str
    min_nav_vnd: float
    max_nav_vnd: float | None = None
    max_concurrent_positions: int
    max_single_position_weight_pct: float
    allow_odd_lot_recommended: bool = False
    min_net_expected_upside_pct: float
    min_adr_pct: float
    min_reward_risk_ratio: float
    min_worthwhile_profit_vnd: float
    min_adtv_billion_vnd: float
    max_cw_allocation_pct: float
    budget_presets_vnd: list[int]
    sizing_guidance: str


class AntiMicroProfitVerdict(BaseModel):
    passed: bool
    expected_net_profit_vnd: float
    min_required_profit_vnd: float
    expected_net_upside_pct: float
    min_required_upside_pct: float
    reward_risk_ratio: float
    adr_pct: float
    rejection_reasons: list[str] = Field(default_factory=list)


class UniversalMilestoneStep(BaseModel):
    step_index: int
    label: str
    progress_ratio_pct: float
    target_nav_vnd: float
    locked_floor_nav_vnd: float
    achieved: bool


class UniversalGoalPlan(BaseModel):
    goal_type: GoalModeType
    goal_label: str
    baseline_principal_vnd: float
    current_nav_vnd: float
    peak_nav_vnd: float
    target_nav_vnd: float
    target_gain_vnd: float
    current_gain_vnd: float
    current_return_pct: float
    progress_pct: float
    locked_floor_nav_vnd: float
    monthly_topup_vnd: float
    estimated_t25_cycles_remaining: int
    estimated_months_to_target: int
    tier: CapitalTierProfile
    milestones: list[UniversalMilestoneStep]


class UniversalGoalConfig(BaseModel):
    goal_type: GoalModeType = "PCT_TARGET"
    goal_target_pct: float = Field(default=50.0, ge=5.0, le=2000.0)
    goal_multiplier: float = Field(default=2.0, ge=1.1, le=20.0)
    goal_target_vnd: float = Field(default=0.0, ge=0.0)
    monthly_topup_vnd: float = Field(default=0.0, ge=0.0)


def resolve_capital_tier(nav_or_budget_vnd: float) -> CapitalTierProfile:
    nav = max(0.0, float(nav_or_budget_vnd))

    if nav < 5_000_000.0:
        min_profit = max(60_000.0, round((nav * 0.055) / 10_000.0) * 10_000.0)
        return CapitalTierProfile(
            tier_code="MICRO_STARTER",
            tier_label="Starter (< 5M)",
            nav_range_label="< 5M VND",
            min_nav_vnd=0.0,
            max_nav_vnd=5_000_000.0,
            max_concurrent_positions=1,
            max_single_position_weight_pct=1.0,
            allow_odd_lot_recommended=False,
            min_net_expected_upside_pct=6.0,
            min_adr_pct=2.4,
            min_reward_risk_ratio=2.0,
            min_worthwhile_profit_vnd=min_profit,
            min_adtv_billion_vnd=8.0,
            max_cw_allocation_pct=25.0,
            budget_presets_vnd=[500_000, 1_000_000, 2_000_000, 3_000_000, 5_000_000],
            sizing_guidance="Concentrate 100% into 1 high-momentum standard G1 lot (100 shares) to avoid fee drag and micro-profits.",
        )

    if nav < 30_000_000.0:
        min_profit = max(300_000.0, round((nav * 0.045) / 50_000.0) * 50_000.0)
        return CapitalTierProfile(
            tier_code="RETAIL_STANDARD",
            tier_label="Retail (5M - 30M)",
            nav_range_label="5M - 30M VND",
            min_nav_vnd=5_000_000.0,
            max_nav_vnd=30_000_000.0,
            max_concurrent_positions=2,
            max_single_position_weight_pct=0.55,
            allow_odd_lot_recommended=False,
            min_net_expected_upside_pct=5.5,
            min_adr_pct=2.2,
            min_reward_risk_ratio=2.0,
            min_worthwhile_profit_vnd=min_profit,
            min_adtv_billion_vnd=12.0,
            max_cw_allocation_pct=15.0,
            budget_presets_vnd=[5_000_000, 10_000_000, 15_000_000, 20_000_000, 30_000_000],
            sizing_guidance="Hold 1-2 concentrated G1 lots in distinct sectors; trail winners instead of taking tiny early profits.",
        )

    if nav < 150_000_000.0:
        min_profit = max(1_200_000.0, round((nav * 0.025) / 100_000.0) * 100_000.0)
        return CapitalTierProfile(
            tier_code="GROWTH_ACTIVE",
            tier_label="Growth (30M - 150M)",
            nav_range_label="30M - 150M VND",
            min_nav_vnd=30_000_000.0,
            max_nav_vnd=150_000_000.0,
            max_concurrent_positions=4,
            max_single_position_weight_pct=0.35,
            allow_odd_lot_recommended=False,
            min_net_expected_upside_pct=5.0,
            min_adr_pct=2.0,
            min_reward_risk_ratio=2.0,
            min_worthwhile_profit_vnd=min_profit,
            min_adtv_billion_vnd=20.0,
            max_cw_allocation_pct=10.0,
            budget_presets_vnd=[30_000_000, 50_000_000, 80_000_000, 100_000_000, 150_000_000],
            sizing_guidance="Deploy 2-4 uncorrelated G1 leaders sized by Conformal Quarter-Kelly with asymmetric trailing stops.",
        )

    if nav < 1_000_000_000.0:
        min_profit = max(4_500_000.0, round((nav * 0.015) / 250_000.0) * 250_000.0)
        return CapitalTierProfile(
            tier_code="CORE_PORTFOLIO",
            tier_label="Core (150M - 1B)",
            nav_range_label="150M - 1B VND",
            min_nav_vnd=150_000_000.0,
            max_nav_vnd=1_000_000_000.0,
            max_concurrent_positions=6,
            max_single_position_weight_pct=0.22,
            allow_odd_lot_recommended=False,
            min_net_expected_upside_pct=4.5,
            min_adr_pct=1.8,
            min_reward_risk_ratio=2.0,
            min_worthwhile_profit_vnd=min_profit,
            min_adtv_billion_vnd=40.0,
            max_cw_allocation_pct=5.0,
            budget_presets_vnd=[150_000_000, 300_000_000, 500_000_000, 750_000_000, 1_000_000_000],
            sizing_guidance="Balanced 4-6 liquid HOSE leaders with high ADTV liquidity gate and tight portfolio drawdown control.",
        )

    min_profit = max(15_000_000.0, round((nav * 0.010) / 1_000_000.0) * 1_000_000.0)
    return CapitalTierProfile(
        tier_code="HIGH_NAV",
        tier_label="High-NAV (1B+)",
        nav_range_label="1B+ VND",
        min_nav_vnd=1_000_000_000.0,
        max_nav_vnd=None,
        max_concurrent_positions=10,
        max_single_position_weight_pct=0.15,
        allow_odd_lot_recommended=False,
        min_net_expected_upside_pct=4.0,
        min_adr_pct=1.6,
        min_reward_risk_ratio=1.9,
        min_worthwhile_profit_vnd=min_profit,
        min_adtv_billion_vnd=80.0,
        max_cw_allocation_pct=0.0,
        budget_presets_vnd=[1_000_000_000, 2_000_000_000, 3_000_000_000, 5_000_000_000, 10_000_000_000],
        sizing_guidance="Institutional liquidity filter (ADTV >= 80B/day), zero covered warrants, staggered execution across 6-10 leaders.",
    )


def evaluate_anti_micro_profit_gate(
    order_value_vnd: float,
    nav_vnd: float,
    expected_net_upside_pct: float,
    reward_risk_ratio: float,
    adr_pct: float,
    override_min_upside_pct: float | None = None,
) -> AntiMicroProfitVerdict:
    tier = resolve_capital_tier(max(nav_vnd, order_value_vnd))
    min_upside = (
        max(2.0, float(override_min_upside_pct))
        if override_min_upside_pct is not None and override_min_upside_pct > 0
        else tier.min_net_expected_upside_pct
    )
    expected_profit_vnd = max(0.0, float(order_value_vnd) * (float(expected_net_upside_pct) / 100.0))
    scaled_floor = min(tier.min_worthwhile_profit_vnd, max(45_000.0, float(order_value_vnd) * (min_upside / 100.0)))

    reasons: list[str] = []
    if expected_net_upside_pct < min_upside:
        reasons.append(f"Net upside {expected_net_upside_pct:.1f}% < {min_upside:.1f}% minimum")
    if reward_risk_ratio > 0 and reward_risk_ratio < tier.min_reward_risk_ratio:
        reasons.append(f"Reward/Risk {reward_risk_ratio:.2f}R < {tier.min_reward_risk_ratio:.1f}R minimum")
    if adr_pct > 0 and adr_pct < tier.min_adr_pct:
        reasons.append(f"Low volatility ADR {adr_pct:.2f}% < {tier.min_adr_pct:.1f}% anti-flat filter")
    if order_value_vnd > 0 and expected_profit_vnd < scaled_floor * 0.92:
        reasons.append(f"Expected profit {expected_profit_vnd:,.0f} VND below worthwhile floor {scaled_floor:,.0f} VND")

    return AntiMicroProfitVerdict(
        passed=len(reasons) == 0,
        expected_net_profit_vnd=round(expected_profit_vnd, 0),
        min_required_profit_vnd=round(scaled_floor, 0),
        expected_net_upside_pct=round(float(expected_net_upside_pct), 2),
        min_required_upside_pct=round(min_upside, 2),
        reward_risk_ratio=round(float(reward_risk_ratio), 2),
        adr_pct=round(float(adr_pct), 2),
        rejection_reasons=reasons,
    )


def _load_or_init_goal_baseline(
    state_store: SQLiteStateStore | None,
    current_nav_vnd: float,
) -> tuple[float, float]:
    safe_nav = max(100_000.0, float(current_nav_vnd))
    if state_store is None:
        return safe_nav, safe_nav

    raw = state_store.get_kv("v29_universal_goal_baseline")
    base_p = safe_nav
    peak_n = safe_nav
    if raw:
        try:
            d = json.loads(raw)
            if isinstance(d, dict):
                saved_b = float(d.get("baseline_principal_vnd") or safe_nav)
                saved_pk = float(d.get("peak_nav_vnd") or safe_nav)
                if saved_b > 0:
                    if safe_nav > saved_pk * 1.30 and (safe_nav - saved_pk) >= 500_000.0:
                        deposit_delta = round((safe_nav - saved_pk) / 50_000.0) * 50_000.0
                        base_p = saved_b + max(0.0, deposit_delta)
                    else:
                        base_p = saved_b
                peak_n = max(saved_pk, safe_nav)
        except Exception:
            base_p = safe_nav
            peak_n = safe_nav

    state_store.set_kv(
        "v29_universal_goal_baseline",
        json.dumps(
            {
                "baseline_principal_vnd": round(base_p, 0),
                "peak_nav_vnd": round(peak_n, 0),
            }
        ),
    )
    return base_p, peak_n


def build_universal_goal_plan(
    current_nav_vnd: float,
    config: UniversalGoalConfig | None = None,
    state_store: SQLiteStateStore | None = None,
    baseline_override_vnd: float | None = None,
) -> UniversalGoalPlan:
    cfg = config or UniversalGoalConfig()
    eff_nav = max(100_000.0, float(current_nav_vnd))
    if baseline_override_vnd is not None and baseline_override_vnd > 0:
        base_p = float(baseline_override_vnd)
        peak_n = max(base_p, eff_nav)
    else:
        base_p, peak_n = _load_or_init_goal_baseline(state_store, eff_nav)

    tier = resolve_capital_tier(eff_nav)

    if cfg.goal_type == "CUSTOM_VND" and cfg.goal_target_vnd > base_p * 1.05:
        target_nav = float(cfg.goal_target_vnd)
        goal_label = f"Target {target_nav:,.0f} VND"
    elif cfg.goal_type == "MULTIPLIER":
        mult = max(1.1, float(cfg.goal_multiplier))
        target_nav = round(base_p * mult, 0)
        goal_label = f"{mult:.1f}x Capital Growth"
    else:
        pct = max(5.0, float(cfg.goal_target_pct))
        target_nav = round(base_p * (1.0 + pct / 100.0), 0)
        goal_label = f"+{pct:.0f}% Net Compounding"

    target_gain = max(1.0, target_nav - base_p)
    current_gain = eff_nav - base_p
    current_ret_pct = (current_gain / max(1.0, base_p)) * 100.0
    progress_pct = max(0.0, min(100.0, (current_gain / target_gain) * 100.0))

    ratios = [0.25, 0.50, 0.75, 1.00]
    floor_ratios = [0.05, 0.30, 0.58, 0.85]
    labels = ["Milestone 1 (25%)", "Milestone 2 (50%)", "Milestone 3 (75%)", "Target (100%)"]

    milestones: list[UniversalMilestoneStep] = []
    locked_floor = round(base_p * 0.93, 0)
    for idx, (r, fr, lbl) in enumerate(zip(ratios, floor_ratios, labels), start=1):
        ms_target = round(base_p + target_gain * r, 0)
        ms_floor = round(base_p + target_gain * fr, 0)
        hit = peak_n >= ms_target
        if hit:
            locked_floor = max(locked_floor, ms_floor)
        milestones.append(
            UniversalMilestoneStep(
                step_index=idx,
                label=lbl,
                progress_ratio_pct=round(r * 100.0, 1),
                target_nav_vnd=ms_target,
                locked_floor_nav_vnd=ms_floor,
                achieved=hit,
            )
        )

    wave_gain = max(0.045, tier.min_net_expected_upside_pct / 100.0)
    if eff_nav >= target_nav:
        est_cycles = 0
        est_months = 0
    else:
        mult_rem = max(1.01, target_nav / eff_nav)
        est_cycles = max(1, int(math.ceil(math.log(mult_rem) / math.log(1.0 + wave_gain))))
        monthly_rate = min(0.12, max(0.04, wave_gain * 1.35))
        sim_nav = eff_nav
        months = 0
        while sim_nav < target_nav and months < 240:
            sim_nav = sim_nav * (1.0 + monthly_rate) + max(0.0, cfg.monthly_topup_vnd)
            months += 1
        est_months = months

    return UniversalGoalPlan(
        goal_type=cfg.goal_type,
        goal_label=goal_label,
        baseline_principal_vnd=round(base_p, 0),
        current_nav_vnd=round(eff_nav, 0),
        peak_nav_vnd=round(peak_n, 0),
        target_nav_vnd=round(target_nav, 0),
        target_gain_vnd=round(target_gain, 0),
        current_gain_vnd=round(current_gain, 0),
        current_return_pct=round(current_ret_pct, 2),
        progress_pct=round(progress_pct, 1),
        locked_floor_nav_vnd=round(locked_floor, 0),
        monthly_topup_vnd=round(cfg.monthly_topup_vnd, 0),
        estimated_t25_cycles_remaining=est_cycles,
        estimated_months_to_target=est_months,
        tier=tier,
        milestones=milestones,
    )
