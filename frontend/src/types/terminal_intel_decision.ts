import type { ExchangeCode, RiskProfileCode } from "./terminal_core_broker";
import type {
  AIModelVotes,
  CandlePatternReading,
  MarketRegimeSnapshot,
  PeerComparisonItem,
  QuantitativeMathReport,
  WorldKnowledgeSynthesis,
} from "./terminal_portfolio_legends";
import type { FiveOrthogonalPillarsReport, MarketRegimeGateResult } from "./terminal_v23_shared";
export interface SymbolOmniIntel {
  symbol: string;
  board: {
    symbol: string;
    ref_price_vnd: number;
    ceiling_price_vnd: number;
    floor_price_vnd: number;
    match_price_vnd: number;
    avg_match_price_vnd?: number;
    best_ask_1_vnd: number;
    best_ask_1_vol: number;
    best_bid_1_vnd: number;
    best_bid_1_vol: number;
    g4_bid_1_vnd?: number;
    g4_bid_1_vol?: number;
    g4_ask_1_vnd?: number;
    g4_ask_1_vol?: number;
    total_bid_3lvl_vol?: number;
    total_ask_3lvl_vol?: number;
    bid_order_count?: number;
    ask_order_count?: number;
    avg_bid_lot_size?: number;
    avg_ask_lot_size?: number;
    whale_lot_asymmetry_ratio?: number;
    order_book_imbalance_3lvl?: number;
    put_through_value_vnd?: number;
    ceiling_proximity_pct?: number;
    whale_signal_vi?: string;
    accumulated_value_vnd: number;
    foreign_net_vol: number;
    foreign_net_value_vnd: number;
    is_restricted_or_halted: boolean;
    status_note_vi: string;
  };
  pulse_15m: {
    symbol: string;
    available: boolean;
    bars_count: number;
    last_close_15m_vnd: number;
    vwap_15m_vnd: number;
    ema9_15m_vnd: number;
    ema21_15m_vnd: number;
    rsi14_15m: number;
    vol_surge_15m: number;
    intraday_breakout: boolean;
    pulse_score: number;
    score_adjustment: number;
    summary_vi: string;
  };
  fundamental: {
    symbol: string;
    available: boolean;
    pe: number;
    pb: number;
    roe_pct: number;
    roa_pct: number;
    net_margin_pct: number;
    debt_to_equity: number;
    market_cap_billion_vnd: number;
    tier_code: string;
    tier_label_vi: string;
    hard_blocked: boolean;
    block_reason_vi: string;
    score_adjustment: number;
    summary_vi: string;
  };
  sector_wave: {
    sector_name: string;
    rank: number;
    total_sectors: number;
    avg_change_pct: number;
    advancers_pct: number;
    total_turnover_billion_vnd: number;
    foreign_net_billion_vnd: number;
    is_leading_sector: boolean;
    score_adjustment: number;
    summary_vi: string;
  };
  active_tape?: {
    symbol: string;
    tape_available: boolean;
    matched_trades_count: number;
    total_matched_vol: number;
    active_buy_vol: number;
    active_sell_vol: number;
    active_buy_pct: number;
    shark_buy_prints: number;
    shark_sell_prints: number;
    poc_price_vnd: number;
    spoofing_trap_detected: boolean;
    ceiling_ignition_tape: boolean;
    score_adjustment: number;
    summary_vi: string;
  } | null;
  event_shield?: {
    symbol: string;
    headlines_checked: number;
    latest_headline_vi: string;
    ex_rights_paper_trap: boolean;
    toxic_news_veto: boolean;
    positive_catalyst_detected: boolean;
    hard_blocked: boolean;
    block_reason_vi: string;
    score_adjustment: number;
    summary_vi: string;
  } | null;
  macro_compass?: InterMarketMacroCompass | null;
  total_score_adjustment: number;
  hard_blocked: boolean;
  hard_block_reason_vi: string;
}
export interface MacroAssetTick {
  code: string;
  label_vi: string;
  last_value: number;
  change_1d_pct: number;
  change_5d_pct: number;
}
export interface InterMarketMacroCompass {
  as_of: string;
  sp500: MacroAssetTick;
  dxy: MacroAssetTick;
  brent_oil: MacroAssetTick;
  usdvnd: MacroAssetTick;
  vn30f_price: number;
  vn30f_basis_pts: number;
  vn30f_change_pct: number;
  morning_bull_trap_warning: boolean;
  global_regime_code: "RISK_ON" | "NEUTRAL" | "RISK_OFF_DEFENSIVE";
  favored_sectors_vi: string[];
  cautioned_sectors_vi: string[];
  summary_vi: string;
}
export interface BanditArmStatus {
  arm_code: string;
  arm_label_vi: string;
  alpha_wins: number;
  beta_losses: number;
  posterior_win_rate_pct: number;
  thompson_multiplier: number;
  bounded_arm_weight?: number;
}
export interface ThompsonBanditSnapshot {
  evaluated_samples: number;
  leading_arm_code: string;
  leading_arm_vi: string;
  leading_win_rate_pct: number;
  coldest_arm_code: string;
  coldest_arm_vi: string;
  arm_multipliers: Record<string, number>;
  arm_weights_bounded?: Record<string, number>;
  weekly_batch_frozen?: boolean;
  weekly_batch_key?: string;
  arms: BanditArmStatus[];
  summary_vi: string;
}
export interface BlockBootstrapMonteCarloReport {
  symbol: string;
  paths_simulated: number;
  horizon_days: number;
  prob_profit_post_t25_pct: number;
  prob_hit_big_wave_pct: number;
  prob_hit_stop_pct: number;
  expected_return_pct: number;
  p90_bull_case_pct: number;
  p10_bear_case_pct: number;
  payoff_asymmetry_ratio: number;
  stress_passed: boolean;
  score_adjustment: number;
  summary_vi: string;
}
export interface WinRateCalibrationReport {
  symbol: string;
  sample_trades: number;
  winning_trades: number;
  raw_win_rate_pct: number;
  bayesian_win_rate_pct: number;
  conditional_regime_win_rate_pct: number;
  avg_win_pct: number;
  avg_loss_pct: number;
  expectancy_pct_per_trade: number;
  profit_factor: number;
  optimal_tp_pct: number;
  optimal_sl_pct: number;
  meta_label_approved: boolean;
  score_adjustment: number;
  tier_vi: string;
  summary_vi: string;
}
export interface DerivativeBacktestStats {
  total_trades: number;
  winning_trades: number;
  win_rate_pct: number;
  total_net_points: number;
  estimated_net_profit_vnd_1_contract: number;
  profit_factor: number;
  max_drawdown_points: number;
  beats_rookie_top1_target: boolean;
}
export interface DerivativeTournamentSignal {
  as_of: string;
  continuous_symbol: string;
  krx_order_symbol: string;
  futures_price: number;
  vn30_spot_price: number;
  basis_points: number;
  action: "LONG" | "SHORT" | "WAIT";
  action_title_vi: string;
  confidence_win_prob_pct: number;
  entry_price: number;
  stop_loss_price: number;
  tp1_lock_win_price: number;
  tp2_runner_price: number;
  expected_gain_points: number;
  max_risk_points: number;
  min_margin_1_contract_vnd: number;
  dnse_loan_package_id: number;
  dnse_initial_margin_rate_pct: number;
  trend_1m: string;
  trend_5m: string;
  trend_15m: string;
  vwap_5m: number;
  cvd_pressure_vi: string;
  tournament_playbook_vi: string[];
  backtest_5d: DerivativeBacktestStats;
}
export interface AlphaFamilySummary {
  family_code: string;
  family_vi: string;
  total_count: number;
  active_count: number;
  bullish_count: number;
  avg_active_score: number;
  mean_abs_ic: number;
}
export interface InstitutionalAlphaItem {
  alpha_id: string;
  family_code: string;
  family_vi: string;
  name_vi: string;
  score: number;
  rank_ic: number;
  active_after_prune: boolean;
  effective_weight: number;
  signal: "MUA_MANH" | "UNG_HO_MUA" | "TRUNG_LAP" | "CANH_BAO_BAN";
}
export interface Alpha500Synthesis {
  symbol: string;
  total_ecosystem_count: number;
  legends_count: number;
  math_formulas_count: number;
  institutional_alphas_count: number;
  active_ic_verified_count: number;
  pruned_redundant_or_noisy_count: number;
  bullish_active_count: number;
  bearish_active_count: number;
  orthogonal_alpha_score: number;
  mean_rank_ic: number;
  ic_ir_ratio: number;
  smart_money_phase: "PHA_DAY_GIA_BUNG_NO" | "PHA_RU_BO_CAN_CUNG" | "PHA_GOM_NGAM" | "PHA_PHAN_PHOI_XA";
  smart_money_phase_vi: string;
  ceiling_magnet_score: number;
  t25_absorption_score: number;
  distribution_veto: boolean;
  family_summaries: AlphaFamilySummary[];
  top_active_alphas: InstitutionalAlphaItem[];
  summary_vi: string;
}
export interface PanelMLStockPrediction {
  symbol: string;
  panel_trained: boolean;
  active_head: "BREAKOUT_HUNTER" | "SPRING_REVERSAL";
  active_head_vi: string;
  lgbm_prob_pct: number;
  hist_gbdt_prob_pct: number;
  extra_trees_prob_pct: number;
  logistic_base_prob_pct: number;
  breakout_head_prob_pct: number;
  spring_head_prob_pct: number;
  calibrated_win_prob_pct: number;
  explosive_hit_prob_pct: number;
  super_surge_10pct_prob_pct?: number;
  daily_atr_pct?: number;
  conformal_lower_90_pct: number;
  conformal_upper_90_pct: number;
  conformal_interval_width_pct: number;
  conformal_high_certainty: boolean;
  cross_sectional_ranks: Record<string, number>;
  kelly_fraction_suggested: number;
  market_regime_v23?: string;
  regime_entry_allowed?: boolean;
  score_adjustment: number;
  summary_vi: string;
}
export interface ModelComparisonMetric {
  model_name: string;
  roc_auc: number;
  pr_auc: number;
  brier_score: number;
  top_decile_win_rate_pct: number;
  top_decile_explosive_rate_pct: number;
}
export interface PanelMLTrainingSummary {
  trained_at: string;
  total_panel_rows: number;
  distinct_symbols: number;
  feature_count: number;
  missing_value_rate_pct: number;
  train_rows: number;
  calibration_rows: number;
  test_rows: number;
  purge_embargo_bars: number;
  oos_roc_auc: number;
  oos_pr_auc: number;
  oos_brier_score: number;
  oos_top_decile_t25_win_rate_pct: number;
  oos_top_decile_explosive_hit_pct: number;
  oos_ci95_win_low_pct: number;
  oos_ci95_win_high_pct: number;
  conformal_alpha_level: number;
  conformal_q90_width_pct: number;
  model_comparisons: ModelComparisonMetric[];
  top_features: Array<[string, number]>;
  artifact_path: string;
}
export interface FinalOrderDecision {
  symbol: string;
  company_name?: string;
  sector?: string;
  exchange: ExchangeCode;
  budget_vnd: number;
  risk_profile: RiskProfileCode;
  should_place_order: boolean;
  verdict_code: "MUA_NGAY" | "MUA_THAM_DO" | "CHO_THEM" | "KHONG_MUA";
  verdict_title_vi: string;
  verdict_summary_vi: string;
  entrade_steps_vi?: string[];
  master_score: number;
  confluence_win_prob_pct?: number;
  sniper_tier_vi?: string;
  parallel_workers_used?: number;
  recommended_shares: number;
  preview_shares_if_triggered: number;
  lot_type: "LO_CHAN" | "LO_LE" | "KHONG_DAT";
  lot_explanation_vi: string;
  recommended_entry_vnd: number;
  stop_loss_vnd: number;
  take_profit_vnd: number;
  big_wave_target_vnd?: number;
  chandelier_Lock_profit_vnd?: number;
  risk_reward_ratio: number;
  estimated_total_cost_vnd: number;
  estimated_fee_and_slippage_vnd: number;
  remaining_budget_vnd: number;
  budget_utilization_pct: number;
  max_loss_if_stopped_vnd: number;
  max_loss_pct_of_budget: number;
  expected_profit_at_tp_vnd: number;
  expected_profit_pct_of_budget: number;
  reasons_vi: string[];
  warnings_vi: string[];
  candle_patterns: CandlePatternReading[];
  ai_votes: AIModelVotes;
  market_regime: MarketRegimeSnapshot;
  orthogonal_pillars?: FiveOrthogonalPillarsReport | null;
  regime_gate_v23?: MarketRegimeGateResult | null;
  world_knowledge?: WorldKnowledgeSynthesis | null;
  math_report?: QuantitativeMathReport | null;
  omni_intel?: SymbolOmniIntel | null;
  winrate_calibration?: WinRateCalibrationReport | null;
  alpha_500?: Alpha500Synthesis | null;
  panel_ml?: PanelMLStockPrediction | null;
  monte_carlo?: BlockBootstrapMonteCarloReport | null;
  bandit_memory?: ThompsonBanditSnapshot | null;
  execution_tactic_vi?: string;
  kelly_conviction_tier_vi?: string;
  symbol_rank: number;
  universe_size: number;
  top_alternatives: PeerComparisonItem[];
  compute_latency_ms: number;
}
