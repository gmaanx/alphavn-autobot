export type CapitalTierCode =
  | "MICRO_STARTER"
  | "RETAIL_STANDARD"
  | "GROWTH_ACTIVE"
  | "CORE_PORTFOLIO"
  | "HIGH_NAV";

export type GoalModeType = "PCT_TARGET" | "MULTIPLIER" | "CUSTOM_VND";

export interface CapitalTierProfile {
  tier_code: CapitalTierCode;
  tier_label: string;
  nav_range_label: string;
  min_nav_vnd: number;
  max_nav_vnd: number | null;
  max_concurrent_positions: number;
  max_single_position_weight_pct: number;
  allow_odd_lot_recommended: boolean;
  min_net_expected_upside_pct: number;
  min_adr_pct: number;
  min_reward_risk_ratio: number;
  min_worthwhile_profit_vnd: number;
  min_adtv_billion_vnd: number;
  max_cw_allocation_pct: number;
  budget_presets_vnd: number[];
  sizing_guidance: string;
}

export interface UniversalMilestoneStep {
  step_index: number;
  label: string;
  progress_ratio_pct: number;
  target_nav_vnd: number;
  locked_floor_nav_vnd: number;
  achieved: boolean;
}

export interface UniversalGoalPlan {
  goal_type: GoalModeType;
  goal_label: string;
  baseline_principal_vnd: number;
  current_nav_vnd: number;
  peak_nav_vnd: number;
  target_nav_vnd: number;
  target_gain_vnd: number;
  current_gain_vnd: number;
  current_return_pct: number;
  progress_pct: number;
  locked_floor_nav_vnd: number;
  monthly_topup_vnd: number;
  estimated_t25_cycles_remaining: number;
  estimated_months_to_target: number;
  tier: CapitalTierProfile;
  milestones: UniversalMilestoneStep[];
}

export interface UserProfileConfig {
  setup_completed: boolean;
  display_name: string;
  default_paper_capital_vnd: number;
  risk_profile: string;
  goal_type: GoalModeType;
  goal_target_pct: number;
  goal_multiplier: number;
  goal_target_vnd: number;
  monthly_topup_vnd: number;
  anti_micro_profit_enabled: boolean;
  auto_scale_risk_by_tier?: boolean;
  min_net_upside_pct: number;
  allow_cw_high_velocity: boolean;
  lan_access_enabled: boolean;
  risk_disclaimer_accepted: boolean;
}

export interface SecretPresenceFlags {
  has_dnse_keys: boolean;
  dnse_account_masked: string;
  has_gemini_key: boolean;
  has_groq_key: boolean;
  has_openrouter_key: boolean;
  has_nvidia_key: boolean;
  has_telegram: boolean;
  has_ntfy: boolean;
  has_access_password: boolean;
}

export interface SystemProfileEnvelope {
  app_version: string;
  repo_slug: string;
  data_dir: string;
  broker_mode: "DNSE_LIGHTSPEED_V2" | "PAPER";
  profile: UserProfileConfig;
  secrets: SecretPresenceFlags;
  capital_tier: CapitalTierProfile;
  goal_plan: UniversalGoalPlan;
}

export interface ProfileSecretsPatch {
  dnse_api_key?: string;
  dnse_api_secret?: string;
  dnse_account_no?: string;
  gemini_api_key?: string;
  groq_api_key?: string;
  openrouter_api_key?: string;
  nvidia_api_key?: string;
  telegram_bot_token?: string;
  telegram_allowed_chat_id?: string;
  ntfy_topic_url?: string;
  app_access_password?: string;
}

export interface ProfileUpdatePayload {
  setup_completed?: boolean;
  display_name?: string;
  default_paper_capital_vnd?: number;
  risk_profile?: string;
  goal_type?: GoalModeType;
  goal_target_pct?: number;
  goal_multiplier?: number;
  goal_target_vnd?: number;
  monthly_topup_vnd?: number;
  anti_micro_profit_enabled?: boolean;
  auto_scale_risk_by_tier?: boolean;
  min_net_upside_pct?: number;
  allow_cw_high_velocity?: boolean;
  lan_access_enabled?: boolean;
  risk_disclaimer_accepted?: boolean;
  apply_paper_capital_now?: boolean;
  secrets?: ProfileSecretsPatch;
}

export interface ReleaseUpdateCheck {
  current_version: string;
  latest_version: string;
  update_available: boolean;
  release_url: string;
  published_at?: string;
  status: "update_available" | "up_to_date" | "offline";
}
