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
  purge_embargo_bars: number;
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

export interface TickerHoldingBreakdown {
  symbol: string;
  exchange: ExchangeCode;
  pending_t0: number;
  pending_t1: number;
  pending_t2: number;
  sellable_qty: number;
  total_qty: number;
  avg_cost_vnd: number;
  market_price_vnd: number;
  market_value_vnd: number;
  unrealized_pnl_vnd: number;
  unrealized_pnl_pct: number;
  active_stop_loss_vnd: number | null;
  active_take_profit_vnd: number | null;
}

export interface PortfolioSummary {
  as_of: string;
  nav_vnd: number;
  cash_vnd: number;
  market_value_vnd: number;
  unrealized_pnl_vnd: number;
  unrealized_pnl_pct: number;
  daily_drawdown_pct: number;
  high_water_nav_vnd: number;
  total_exposure_pct: number;
  execution_mode: ExecutionMode;
  kill_switch_active: boolean;
  kill_switch_reason: string;
  holdings: TickerHoldingBreakdown[];
}

export interface RiskConfigState {
  risk_per_trade_pct: number;
  max_single_position_weight_pct: number;
  max_total_exposure_pct: number;
  daily_drawdown_kill_pct: number;
  min_conviction_score: number;
  execution_mode: ExecutionMode;
  ai_veto_blocks_auto_execution: boolean;
  allow_ato_atc_automation: boolean;
  allow_odd_lot: boolean;
}

export interface TradeProposal {
  proposal_id: string;
  symbol: string;
  exchange: ExchangeCode;
  side: OrderSide;
  quantity: number;
  entry_price_vnd: number;
  stop_loss_vnd: number;
  take_profit_vnd: number;
  risk_reward: number;
  conviction_score: number;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXECUTED" | "VETOED_DOWNGRADED";
  ai_verdict: AIAnalysisEnvelope | null;
  signal_payload: Record<string, unknown>;
  created_at: string;
  decided_at: string | null;
}

export interface OrderRecord {
  order_id: string;
  client_order_id: string;
  symbol: string;
  exchange: ExchangeCode;
  side: OrderSide;
  order_type: string;
  quantity: number;
  requested_price_vnd: number;
  fill_price_vnd: number | null;
  fee_vnd: number;
  tax_vnd: number;
  slippage_vnd: number;
  status: "PENDING" | "FILLED" | "REJECTED" | "CANCELLED";
  mode: string;
  conviction_score: number | null;
  stop_loss_vnd: number | null;
  take_profit_vnd: number | null;
  ai_decision: string | null;
  reason: string;
  created_at: string;
  updated_at: string;
}

export interface ReplayStatus {
  running: boolean;
  paused: boolean;
  symbol: string;
  timeframe: string;
  speed_multiplier: number;
  cursor_index: number;
  total_bars: number;
  current_timestamp: string | null;
  current_price_vnd: number;
}

export interface BacktestConfigPayload {
  symbols: string[];
  initial_capital_vnd: number;
  train_window_bars: number;
  test_window_bars: number;
  horizon_bars: number;
  conviction_threshold: number;
  risk_per_trade_pct: number;
  max_single_position_weight_pct: number;
  max_total_exposure_pct: number;
  stop_atr_mult: number;
  tp_atr_mult: number;
  slippage_bps: number;
}

export interface BacktestKPIs {
  initial_capital_vnd: number;
  final_nav_vnd: number;
  total_return_pct: number;
  cagr_pct: number;
  sharpe_ratio: number;
  sortino_ratio: number;
  profit_factor: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  expectancy_vnd: number;
  expectancy_pct: number;
  total_trades: number;
  benchmark_return_pct: number;
  benchmark_alpha_pct: number;
  total_fees_and_tax_vnd: number;
}

export interface EquityCurvePoint {
  date: string;
  strategy_nav: number;
  benchmark_nav: number;
  drawdown_pct: number;
  cash_vnd: number;
}

export interface BacktestTradeRecord {
  trade_id: string;
  symbol: string;
  exchange: ExchangeCode;
  entry_date: string;
  exit_date: string;
  quantity: number;
  entry_price_vnd: number;
  exit_price_vnd: number;
  gross_pnl_vnd: number;
  fees_and_tax_vnd: number;
  net_pnl_vnd: number;
  net_return_pct: number;
  holding_bars: number;
  conviction_score: number;
  exit_reason: string;
}

export interface WalkForwardFoldInfo {
  symbol: string;
  fold_index: int_alias;
  train_start: string;
  train_end_purged: string;
  test_start: string;
  test_end: string;
  train_samples: number;
  positive_rate: number;
}

type int_alias = number;

export interface BacktestReport {
  config: BacktestConfigPayload;
  kpis: BacktestKPIs;
  equity_curve: EquityCurvePoint[];
  trades: BacktestTradeRecord[];
  folds: WalkForwardFoldInfo[];
}

export interface AuditLogEntry {
  log_id: number;
  timestamp: string;
  category: string;
  severity: string;
  message: string;
  payload: Record<string, unknown>;
}

export interface CandlePatternReading {
  pattern_code: string;
  pattern_name_vi: string;
  bias: "BULLISH" | "BEARISH" | "NEUTRAL";
  strength: number;
  explanation_vi: string;
}

export interface AIModelVotes {
  lgbm_prob_pct: number;
  linear_factor_prob_pct: number;
  forest_regime_prob_pct: number;
  ensemble_prob_pct: number;
  consensus_score_pct: number;
  kelly_fraction_pct: number;
}

export interface MarketRegimeSnapshot {
  market_phase_vi: string;
  breadth_above_ema20_pct: number;
  breadth_above_ema50_pct: number;
  vnindex_last: number;
  vnindex_change_5d_pct: number;
  symbol_rs_rating: number;
  symbol_beta_60d: number;
  symbol_alpha_20d_pct: number;
  trend_efficiency_ratio: number;
  trend_quality_vi: string;
}

export interface PeerComparisonItem {
  rank: number;
  symbol: string;
  company_name?: string;
  exchange: ExchangeCode;
  sector: string;
  price_vnd: number;
  master_score: number;
  math_score?: number;
  confluence_prob_pct?: number;
  conviction_score: number;
  rs_rating: number;
  risk_reward: number;
  min_100_lot_vnd: number;
  fits_100_lot_in_budget: boolean;
  trigger_buy_price_vnd?: number;
  verdict_short_vi: string;
}

export interface WorldMasterVote {
  framework_id: string;
  master_name: string;
  origin_book_or_school: string;
  school_vi?: string;
  signal: "MUA_MANH" | "UNG_HO_MUA" | "TRUNG_LAP" | "CANH_BAO_BAN";
  score: number;
  weight: number;
  finding_vi: string;
  core_lesson_vi: string;
}

export interface LegendSchoolSummary {
  school_code: string;
  school_name_vi: string;
  master_count: number;
  avg_score: number;
  bullish_count: number;
  bearish_count: number;
}

export interface WorldKnowledgeSynthesis {
  composite_world_score: number;
  bullish_masters_count: number;
  bearish_masters_count: number;
  total_masters: number;
  weinstein_stage: 1 | 2 | 3 | 4;
  weinstein_stage_name_vi: string;
  elder_impulse_color: "GREEN" | "BLUE" | "RED";
  elder_impulse_vi: string;
  adx_14: number;
  cmf_20: number;
  vcp_contraction_ratio: number;
  pocket_pivot_detected: boolean;
  wyckoff_spring_detected: boolean;
  bollinger_squeeze_detected: boolean;
  darvas_box_top_vnd: number;
  darvas_box_bottom_vnd: number;
  chandelier_trailing_stop_vnd: number;
  turtle_20d_high_vnd: number;
  turtle_10d_low_exit_vnd: number;
  asymmetric_upside_target_vnd: number;
  school_summaries?: LegendSchoolSummary[];
  master_votes: WorldMasterVote[];
}

export interface MathFormulaResult {
  formula_id: string;
  name_vi: string;
  domain_vi: string;
  citation: string;
  raw_value: number;
  score: number;
  signal: "MUA_MANH" | "UNG_HO_MUA" | "TRUNG_LAP" | "CANH_BAO_BAN";
}

export interface MathDomainSummary {
  domain_code: string;
  domain_name_vi: string;
  formula_count: number;
  avg_score: number;
  bullish_count: number;
  bearish_count: number;
}

export interface QuantitativeMathReport {
  composite_math_score: number;
  total_formulas: number;
  bullish_formulas_count: number;
  bearish_formulas_count: number;
  neutral_formulas_count: number;
  probabilistic_sharpe_pct: number;
  omega_ratio: number;
  hurst_exponent: number;
  ou_half_life_bars: number;
  shannon_entropy_norm: number;
  kalman_velocity_pct: number;
  vpin_order_toxicity: number;
  cvar_95_pct: number;
  regression_r2: number;
  domain_summaries: MathDomainSummary[];
  formulas: MathFormulaResult[];
}

export interface PositionExitAdvice {
  symbol: string;
  buy_price_vnd: number;
  current_price_vnd: number;
  quantity: number;
  days_held: number;
  settled_t25: boolean;
  gross_pnl_pct: number;
  net_pnl_vnd: number;
  action_code:
    | "CHO_HANG_VE_T25"
    | "CAT_LO_NGAY"
    | "CHOT_LOI_TOAN_BO"
    | "CHOT_LOI_MOT_NUA"
    | "GONG_LAI_THEO_SONG"
    | "GIU_QUAN_SAT";
  headline_vi: string;
  instruction_vi: string;
  trailing_stop_vnd: number;
  hard_stop_vnd: number;
  next_profit_target_vnd: number;
  reasons_vi: string[];
}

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
}

export interface ThompsonBanditSnapshot {
  evaluated_samples: number;
  leading_arm_code: string;
  leading_arm_vi: string;
  leading_win_rate_pct: number;
  coldest_arm_code: string;
  coldest_arm_vi: string;
  arm_multipliers: Record<string, number>;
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
