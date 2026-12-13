import type { ExchangeCode } from "./terminal_core_broker";
import type { FinalOrderDecision } from "./terminal_intel_decision";
import type { PeerComparisonItem, PositionExitAdvice } from "./terminal_portfolio_legends";
import type { MarketRegimeGateResult } from "./terminal_v23_shared";

export interface BarbellSleeveRecommendation {
  sleeve_code: "MOONSHOT_50_PLUS" | "ROCKET_10_25" | "INCOME_RESERVE";
  sleeve_title_vi: string;
  allocation_pct: number;
  allocated_budget_vnd: number;
  symbol: string;
  company_name: string;
  exchange: ExchangeCode;
  sector: string;
  actionable: boolean;
  recommended_shares: number;
  entry_price_vnd: number;
  stop_loss_vnd: number;
  take_profit_target_vnd: number;
  expected_gain_pct: number;
  daily_atr_pct: number;
  super_surge_10pct_prob_pct: number;
  moonshot_50pct_prob_pct?: number;
  calibrated_win_prob_pct: number;
  expected_ev_per_share_vnd?: number;
  exit_rule_vi: string;
  rationale_vi: string;
}

export interface DynamicCashOrderLeg {
  sleeve_code: "MOONSHOT_50_PLUS" | "ROCKET_10_25" | "INCOME_RESERVE";
  sleeve_badge_vi: string;
  symbol: string;
  exchange: ExchangeCode;
  shares: number;
  entry_price_vnd: number;
  estimated_cost_vnd: number;
  share_of_available_cash_pct: number;
  take_profit_target_vnd: number;
  stop_loss_vnd: number;
  target_gain_pct: number;
  expected_profit_at_target_vnd: number;
  risk_adjusted_ev_vnd: number;
}

export interface DynamicResidualCashPlan {
  available_cash_vnd: number;
  market_regime_mode_vi: string;
  ai_moonshot_weight_pct: number;
  ai_rocket_weight_pct: number;
  ai_reserve_weight_pct: number;
  optimal_legs: DynamicCashOrderLeg[];
  total_deployed_from_cash_vnd: number;
  cash_utilization_pct: number;
  unallocated_crumbs_vnd: number;
  total_expected_profit_at_targets_vnd: number;
  total_risk_adjusted_ev_vnd: number;
  min_cash_for_next_share_vnd: number;
  cheapest_viable_symbol: string;
  ai_explanation_vi: string;
}

export interface BarbellDualSleevePlan {
  total_nav_or_budget_vnd: number;
  available_cash_vnd: number;
  moonshot_target_pct?: number;
  rocket_target_pct: number;
  reserve_target_pct: number;
  moonshot_current_deployed_vnd?: number;
  rocket_current_deployed_vnd: number;
  reserve_current_deployed_vnd: number;
  moonshot_remaining_budget_vnd?: number;
  rocket_remaining_budget_vnd: number;
  reserve_remaining_budget_vnd: number;
  next_priority_sleeve: "MOONSHOT_50_PLUS" | "ROCKET_10_25" | "INCOME_RESERVE";
  moonshot_sleeve?: BarbellSleeveRecommendation;
  rocket_sleeve: BarbellSleeveRecommendation;
  reserve_sleeve: BarbellSleeveRecommendation;
  ai_residual_cash_plan?: DynamicResidualCashPlan;
  strategy_summary_vi: string;
}

export interface CoveredWarrantCandidate {
  cw_symbol: string;
  underlying_symbol: string;
  issuer_name: string;
  cw_price_vnd: number;
  ceiling_price_vnd: number;
  floor_price_vnd: number;
  best_bid_vnd: number;
  best_ask_vnd: number;
  spread_pct: number;
  volume_today: number;
  exercise_price_vnd: number;
  conversion_ratio: number;
  days_to_last_trading: number;
  last_trading_date: string;
  underlying_price_vnd: number;
  break_even_underlying_vnd: number;
  premium_pct: number;
  bs_fair_value_vnd: number;
  valuation_edge_pct: number;
  delta: number;
  effective_gearing: number;
  daily_theta_decay_pct: number;
  underlying_hv_pct: number;
  implied_vol_pct?: number;
  iv_vs_hv_edge_pct?: number;
  vega_1pct_vnd?: number;
  mother_win_prob_pct: number;
  mother_super10_prob_pct: number;
  recommended_board_lots: number;
  recommended_cw_qty: number;
  estimated_cost_vnd: number;
  stop_loss_vnd: number;
  take_profit_target_vnd: number;
  expected_cw_gain_pct: number;
  snipe_grade: "S_PLUS_SNIPE" | "WATCH_READY" | "AVOID_THETA_TRAP";
  composite_score: number;
  rationale_vi: string;
}

export interface CoveredWarrantSniperReport {
  scanned_total_cws: number;
  passed_safety_cws: number;
  snipe_ready_count: number;
  budget_for_cw_vnd: number;
  top_pick?: CoveredWarrantCandidate | null;
  watchlist: CoveredWarrantCandidate[];
  anti_trap_rules_vi: string[];
  summary_vi: string;
}

export interface SectorLeadLagItem {
  sector_name: string;
  stock_count: number;
  avg_ret_3d_pct: number;
  avg_ret_20d_pct: number;
  lead_lag_acceleration: number;
  avg_rel_volume: number;
  rotation_stage_vi: string;
  leader_symbol: string;
}

export interface QullamaggieSetupItem {
  symbol: string;
  company_name: string;
  exchange: ExchangeCode;
  sector: string;
  setup_type: "EPISODIC_PIVOT" | "HIGH_TIGHT_FLAG_VCP" | "POCKET_PIVOT_LAUNCH";
  setup_title_vi: string;
  entry_price_vnd: number;
  stop_loss_vnd: number;
  target_price_vnd: number;
  reward_risk_r: number;
  adr_pct: number;
  volume_surge_ratio: number;
  quant_f_score_9: number;
  conviction_score: number;
  rationale_vi: string;
}

export interface CompoundingMilestoneStep {
  step_index: number;
  milestone_label_vi: string;
  target_nav_vnd: number;
  locked_floor_nav_vnd: number;
  achieved: boolean;
}

export interface AllWeatherSignalPick {
  symbol: string;
  company_name: string;
  exchange: ExchangeCode;
  sector: string;
  strategy_engine:
    | "CONNORS_RSI2_SPRING"
    | "COUNTER_TREND_LEADER"
    | "RANGE_POCKET_SWING"
    | "MOMENTUM_IGNITION";
  strategy_title_vi: string;
  entry_price_vnd: number;
  stop_loss_vnd: number;
  quick_harvest_tp_vnd: number;
  runner_tp_vnd: number;
  expected_quick_gain_pct: number;
  rsi_2: number;
  rsi_14: number;
  rel_volume: number;
  all_weather_score: number;
  rationale_vi: string;
}

export interface AllWeatherDispatchReport {
  weather_code:
    | "SEASON_1_BULL_BREAKOUT"
    | "SEASON_2_SIDEWAYS_ROTATION"
    | "SEASON_3_RED_MEAN_REVERSION"
    | "SEASON_4_PANIC_V_BOUNCE";
  weather_title_vi: string;
  active_weapon_vi: string;
  breadth_above_ema20_pct: number;
  never_idle_mandate_vi: string;
  regime_gate?: MarketRegimeGateResult | null;
  top_picks: AllWeatherSignalPick[];
}

export interface HouseWealthScenario {
  scenario_name_vi: string;
  monthly_topup_vnd: number;
  assumed_monthly_return_pct: number;
  months_to_downpayment_750m: number;
  years_to_downpayment_750m: number;
  months_to_full_house_2500m: number;
  years_to_full_house_2500m: number;
  note_vi: string;
}

export interface HouseFundAutoGearShield {
  active_gear_code:
    | "GEAR1_MICRO_TURBO_200PCT"
    | "GEAR2_GROWTH_ACCEL"
    | "GEAR3_DOWNPAYMENT_BUILDER"
    | "GEAR4_HOUSE_VAULT_SHIELD";
  active_gear_title_vi: string;
  month1_challenge_target_pct: number;
  month1_challenge_profit_vnd: number;
  month1_challenge_target_nav_vnd: number;
  required_compound_per_t25_turn_pct: number;
  max_cw_allocation_pct: number;
  circuit_breaker_nav_vnd: number;
  circuit_breaker_triggered: boolean;
  reality_warning_vi: string;
  house_downpayment_target_vnd: number;
  full_house_target_vnd: number;
  house_scenarios: HouseWealthScenario[];
}

export interface MillionVndCampaignPlan {
  baseline_principal_vnd: number;
  current_nav_vnd: number;
  available_cash_vnd: number;
  cumulative_net_profit_vnd: number;
  target_net_profit_vnd: number;
  target_nav_vnd: number;
  progress_to_1m_pct: number;
  remaining_profit_needed_vnd: number;
  profit_cushion_vnd: number;
  peak_nav_vnd: number;
  locked_floor_nav_vnd: number;
  current_milestone_vi: string;
  progressive_exposure_mode:
    | "PHASE1_PROTECT_BASE_BUILD_CUSHION"
    | "PHASE2_PROFIT_FINANCED_CW_BOOST"
    | "PHASE3_FULL_VELOCITY_COMPOUNDING";
  progressive_mode_vi: string;
  auto_cw_booster_authorized: boolean;
  cw_allocation_cap_vnd: number;
  estimated_waves_to_1m_profit: number;
  blended_wave_return_target_pct: number;
  hmm_regime: "BULL_ACCELERATION" | "SELECTIVE_ROTATION" | "CHOPPY_COMPRESSION" | "DEFENSIVE_SHIELD";
  hmm_regime_vi: string;
  leading_sectors: SectorLeadLagItem[];
  qullamaggie_setups: QullamaggieSetupItem[];
  cw_sniper_report: CoveredWarrantSniperReport;
  all_weather_report?: AllWeatherDispatchReport;
  house_shield?: HouseFundAutoGearShield;
  month1_kpi_days_window?: number;
  target_profit_per_t25_turn_vnd?: number;
  staggered_conveyor_status_vi?: string;
  scale_up_roadmap_vi?: string[];
  milestones: CompoundingMilestoneStep[];
  mindset_coaching_vi: string;
  action_blueprint_vi: string;
}

export interface BeginnerAutopilotPlan {
  budget_vnd: number;
  capital_pacing_mode_vi?: string;
  market_status_badge_vi: string;
  market_advice_plain_vi: string;
  has_actionable_buy: boolean;
  best_pick: FinalOrderDecision;
  watchlist_candidates: PeerComparisonItem[];
  holding_sell_advices: PositionExitAdvice[];
  barbell_plan?: BarbellDualSleevePlan | null;
  campaign_1m?: MillionVndCampaignPlan | null;
  compute_latency_ms: number;
}
