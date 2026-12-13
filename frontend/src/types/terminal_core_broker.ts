import type { StructuralRiskAudit, StructuralRiskFlag } from "./terminal_v23_shared";
export type ExchangeCode = "HOSE" | "HNX" | "UPCOM";
export type ExecutionMode = "SEMI_AUTO" | "FULL_AUTO";
export type BrokerMode = "DNSE_LIGHTSPEED_V2" | "PAPER";
export type DNSEOtpType = "smart_otp" | "email_otp";
export type OrderSide = "BUY" | "SELL";
export type AIDecisionType = "APPROVE" | "WAIT" | "VETO";
export type WorkspaceId = "beginner" | "terminal" | "quantlab" | "execution";
export type RiskProfileCode =
  | "AN_TOAN"
  | "CAN_BANG"
  | "TAP_TRUNG_VON_NHO"
  | "BAN_TIA_XAC_SUAT_CAO"
  | "SAN_SONG_MANH_BAO";
export interface DNSEConnectionStatus {
  configured: boolean;
  live_trading_enabled: boolean;
  connected: boolean;
  base_url: string;
  account_no: string;
  custody_code: string;
  investor_name: string;
  available_cash_vnd: number;
  total_cash_vnd: number;
  order_secured_vnd: number;
  nav_vnd: number;
  trading_token_active: boolean;
  trading_token_expires_at: string | null;
  trading_token_minutes_left: number;
  last_sync_at: string | null;
  last_error: string;
}
export type AutonomousGoalMode =
  | "AUTO_MAX_COMPOUND_NEXUS"
  | "AUTO_TURBO_200PCT_MONTH1"
  | "AUTO_CAMPAIGN_1M_VND"
  | "AUTO_HOUSE_VAULT_COMPOUNDER";
export interface CommodityPulseItem {
  yahoo_code: string;
  label_vi: string;
  last_price: number;
  change_1d_pct: number;
  change_5d_pct: number;
  beneficiary_tickers: string[];
}
export interface IntradayClockWindow {
  window_code:
    | "OPENING_FOMO_GUARD"
    | "MORNING_PRIME_FLOW"
    | "T25_FLUSH_GOLDEN_BUY"
    | "POWER_HOUR_MARKUP"
    | "OFF_CONTINUOUS";
  window_title_vi: string;
  buy_entry_discount_mult: number;
  defer_soft_take_profit: boolean;
  buy_kelly_boost_mult: number;
}
export interface LivermorePyramidSignal {
  symbol: string;
  held_qty: number;
  current_gain_pct: number;
  locked_stop_vnd: number;
  recommended_addon_qty: number;
  addon_entry_vnd: number;
  rationale_vi: string;
}
export interface ApexOmniscientTelemetry {
  computed_in_ms: number;
  board_keepalive_latency_ms: number;
  intraday_clock: IntradayClockWindow;
  commodity_pulses: CommodityPulseItem[];
  favored_commodity_symbols: string[];
  odd_lot_arbitrage_opportunities: string[];
  hawkes_surge_symbols: string[];
  meta_rl_engine_weights: Record<string, number>;
  livermore_pyramid_candidates: LivermorePyramidSignal[];
  failover_heartbeat_iso: string;
  failover_ready: boolean;
  summary_vi: string;
}
export interface HistoricalCaseSample {
  symbol: string;
  exchange: string;
  trade_date: string;
  entry_price_vnd: number;
  predicted_t25_prob_pct: number;
  realized_t25_net_pct: number;
  peak_t25_pct: number;
  won_t25: boolean;
}
export interface SlicePerformanceItem {
  slice_name: string;
  sample_count: number;
  sniper_win_rate_pct: number;
  avg_net_return_pct: number;
  profit_factor: number;
}
export interface ThousandCaseCalibrationReport {
  calibrated_at_iso: string;
  cases_scanned: number;
  total_oos_pool_rows: number;
  distinct_symbols: number;
  missing_feature_rate_pct: number;
  train_rows?: number;
  validation_rows?: number;
  holdout_rows?: number;
  purge_bars?: number;
  embargo_bars?: number;
  purge_embargo_bars: number;
  validation_sniper_sample_count?: number;
  validation_min_200_passed?: boolean;
  trials_tested_m?: number;
  holdout_sharpe_raw?: number;
  holdout_deflated_sharpe_dsr?: number;
  holdout_expectancy_positive?: boolean;
  holdout_gate_passed?: boolean;
  random_baseline_win_rate_pct: number;
  random_baseline_net_ret_pct: number;
  logistic_baseline_auc: number;
  ensemble_oos_auc: number;
  ensemble_oos_pr_auc: number;
  ensemble_oos_f1: number;
  ensemble_oos_brier: number;
  sniper_gate_win_rate_pct: number;
  sniper_ci95_low_pct: number;
  sniper_ci95_high_pct: number;
  sniper_avg_net_return_pct: number;
  sniper_profit_factor: number;
  diamond_gate_win_rate_pct: number;
  diamond_avg_net_return_pct: number;
  diamond_profit_factor: number;
  confusion_tp: number;
  confusion_fp: number;
  confusion_tn: number;
  confusion_fn: number;
  learned_ensemble_weights: Record<string, number>;
  learned_sniper_raw_threshold: number;
  learned_diamond_raw_threshold: number;
  learned_tp_atr_mult: number;
  learned_sl_atr_mult: number;
  learned_anti_chase_3d_max_pct: number;
  slice_metrics: SlicePerformanceItem[];
  verified_case_samples: HistoricalCaseSample[];
  summary_vi: string;
}
export interface T25HighConvictionPick {
  rank: number;
  symbol: string;
  underlying_symbol: string;
  asset_kind: "EQUITY" | "COVERED_WARRANT";
  exchange: string;
  certainty_tier: "DIAMOND_S_PLUS" | "GOLD_A_PLUS" | "WATCH_ONLY";
  certainty_badge_vi: string;
  empirical_t25_win_prob_pct: number;
  conformal_lower_90_pct: number;
  expected_t25_net_gain_pct: number;
  full_wave_upside_pct: number;
  stop_loss_risk_pct: number;
  entry_price_vnd: number;
  t25_target_price_vnd: number;
  full_wave_target_vnd: number;
  stop_loss_vnd: number;
  bullish_legends_count: number;
  total_legends: number;
  bullish_math_count: number;
  total_math_formulas: number;
  kelly_log_growth_g_star_pct: number;
  chase_3d_pct: number;
  adtv_20d_billion_vnd: number;
  rationale_vi: string;
}
export interface SmartTopUpRecommendation {
  should_topup_now: boolean;
  urgency_code: "DIAMOND_TOPUP_NOW" | "GOLD_OPTIONAL_TOPUP" | "HOLD_NO_TOPUP";
  headline_vi: string;
  target_symbol: string;
  target_asset_kind: "EQUITY" | "COVERED_WARRANT";
  target_exchange: string;
  empirical_t25_win_prob_pct: number;
  current_cash_vnd: number;
  current_nav_vnd: number;
  entry_price_vnd: number;
  stop_loss_vnd: number;
  t25_target_vnd: number;
  full_wave_target_vnd: number;
  min_topup_vnd: number;
  min_total_qty: number;
  expected_t25_profit_min_vnd: number;
  expected_wave_profit_min_vnd: number;
  max_risk_loss_min_vnd: number;
  optimal_lot100_topup_vnd: number;
  optimal_lot100_qty: number;
  expected_t25_profit_lot100_vnd: number;
  max_topup_vnd: number;
  max_total_qty: number;
  expected_t25_profit_max_vnd: number;
  expected_wave_profit_max_vnd: number;
  max_risk_loss_max_vnd: number;
  kelly_optimal_fraction_pct: number;
  rolling_tranche_vnd?: number;
  rolling_3day_total_vnd?: number;
  rolling_conveyor_guide_vi?: string;
  overbet_warning_vi: string;
  action_guide_vi: string;
}
export interface ThousandCaseAndTopUpBundle {
  calibration_1000: ThousandCaseCalibrationReport;
  top_t25_picks: T25HighConvictionPick[];
  topup_plan: SmartTopUpRecommendation;
}
export interface AutonomousExecutionCandidate {
  rank: number;
  symbol: string;
  underlying_symbol?: string;
  asset_kind: "COVERED_WARRANT" | "EQUITY";
  exchange: ExchangeCode;
  source_engine: string;
  sleeve_tag: "MOONSHOT_50_PLUS" | "ROCKET_10_25" | "INCOME_RESERVE";
  affordable_now: boolean;
  is_pyramid_addon?: boolean;
  recommended_qty: number;
  preview_qty: number;
  entry_price_vnd: number;
  stop_loss_vnd: number;
  take_profit_vnd: number;
  estimated_cost_vnd: number;
  win_prob_pct: number;
  conformal_p_low_pct?: number;
  net_upside_pct: number;
  net_downside_pct: number;
  payoff_b_ratio: number;
  kelly_fraction_pct: number;
  kelly_log_growth_g_star_pct: number;
  bullish_legends_count?: number;
  total_legends?: number;
  bullish_math_count?: number;
  total_math_formulas?: number;
  alpha_500_score?: number;
  holding_correlation?: number;
  odd_lot_discount_pct?: number;
  cw_iv_edge_pct?: number;
  meta_rl_weight?: number;
  empirical_1000case_t25_win_pct?: number;
  t25_certainty_tier?: string;
  smart_money_phase_vi?: string;
  synced_at_hms?: string;
  rationale_vi: string;
}
export interface LiveAutoBotStatus {
  enabled: boolean;
  loop_running: boolean;
  interval_seconds: number;
  goal_mode?: AutonomousGoalMode;
  goal_title_vi?: string;
  in_trading_session: boolean;
  session_code: string;
  session_label_vi: string;
  scan_count: number;
  auto_orders_placed: number;
  last_scan_at: string | null;
  next_scan_at: string | null;
  last_best_symbol: string;
  last_best_score: number;
  last_market_badge_vi: string;
  last_action_vi: string;
  autonomous_queue_preview?: AutonomousExecutionCandidate[];
  apex_telemetry?: ApexOmniscientTelemetry | null;
  t25_topup_bundle?: ThousandCaseAndTopUpBundle | null;
}
export interface DNSEStopOrderRecord {
  order_id: string;
  symbol: string;
  side: OrderSide;
  quantity: number;
  stop_price_vnd: number;
  order_price_vnd: number;
  condition_operator: "<=" | ">=";
  status: string;
  duration_date_time: string;
  created_at: string;
}
export interface SymbolMeta {
  symbol: string;
  exchange: ExchangeCode;
  company_name: string;
  sector: string;
}
export interface SignalFactorContribution {
  factor_key: string;
  label: string;
  raw_value: number;
  normalized_score: number;
  weight: number;
  weighted_points: number;
  rationale: string;
}
export interface AlphaSignal {
  symbol: string;
  exchange: ExchangeCode;
  as_of: string;
  action: "BUY" | "HOLD" | "AVOID";
  conviction_score: number;
  ml_probability: number;
  deterministic_score: number;
  entry_price_vnd: number;
  stop_loss_vnd: number;
  take_profit_vnd: number;
  risk_reward_ratio: number;
  atr_vnd: number;
  ema_20_vnd: number;
  ema_50_vnd: number;
  rsi_14: number;
  rel_volume: number;
  regime_hash: string;
  factor_breakdown: SignalFactorContribution[];
}
export interface SanitizedNewsItem {
  source: string;
  title: string;
  summary: string;
  published_at: string;
  url: string;
}
export interface AIDecisionVerdict {
  decision: AIDecisionType;
  ai_confidence: number;
  catalyst_summary: string;
  bull_thesis: string[];
  risk_red_flags: string[];
  execution_note: string;
  structural_flags?: StructuralRiskFlag[];
  score_boost?: number;
  structural_audit?: StructuralRiskAudit;
}
export interface AIAnalysisEnvelope {
  symbol: string;
  regime_hash: string;
  verdict: AIDecisionVerdict;
  provider: string;
  model: string;
  latency_ms: number;
  cached: boolean;
  news_sources: SanitizedNewsItem[];
  analyzed_at: string;
}
export interface ScannerOpportunity extends AlphaSignal {
  company_name: string;
  sector: string;
  change_pct: number;
  ai_analysis: AIAnalysisEnvelope | null;
}
export interface ChartCandlePoint {
  time: string | number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  ema20: number | null;
  ema50: number | null;
  atrStopBand: number | null;
  atrUpperBand: number | null;
}
export interface ChartExecutionMarker {
  time: string | number;
  position: "belowBar" | "aboveBar";
  color: string;
  shape: "arrowUp" | "arrowDown";
  text: string;
}
export interface ChartSeriesResponse {
  symbol: string;
  exchange: ExchangeCode;
  timeframe: string;
  candles: ChartCandlePoint[];
  markers: ChartExecutionMarker[];
  signal: AlphaSignal | null;
  ai_analysis: AIAnalysisEnvelope | null;
}
