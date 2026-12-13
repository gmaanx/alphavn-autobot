export type MarketRegimeCodeV23 =
  | "BULL_EXPANSION"
  | "SIDEWAYS_SELECTIVE"
  | "DISTRIBUTION_DEFENSIVE"
  | "PANIC_CAPITULATION";

export type PillarNameV23 =
  | "RiskAdjustedMomentum"
  | "ShortHorizonReversion"
  | "OrderflowMicrostructure"
  | "FundamentalShieldQuality"
  | "InterMarketSectorLead";

export type StructuralRiskFlag =
  | "EXECUTIVE_ARREST_OR_FRAUD"
  | "QUALIFIED_OR_DISCLAIMER_AUDIT"
  | "BOND_OR_DEBT_DEFAULT"
  | "EXCHANGE_RESTRICTION_OR_DELISTING"
  | "MASSIVE_DILUTIVE_ISSUANCE";

export interface StructuralRiskAudit {
  structural_flags: StructuralRiskFlag[];
  max_score_boost: number;
  score_boost: number;
  macro_pessimism_veto_forbidden: boolean;
  evidence_summary: string;
}

export interface MarketRegimeGateResult {
  regime_code: MarketRegimeCodeV23;
  regime_title_vi: string;
  hose_turnover_vs_ma20: number;
  vnindex_last: number;
  vnindex_ema20: number;
  vnindex_ema50: number;
  vnindex_above_ema20: boolean;
  vnindex_above_ema50: boolean;
  liquid_breadth_above_ema20_pct: number;
  usdvnd_10d_roc_pct: number;
  foreign_5d_net_vnd: number;
  upcom_morning_turnover_billion_vnd?: number;
  max_equity_exposure_pct: number;
  chandelier_atr_mult: number;
  max_chase_3d_pct: number;
  allowed_top_sectors_count: number;
  allow_breakout_entries: boolean;
  allow_pullback_entries: boolean;
  allow_trend_entries: boolean;
  allow_upcom_entries: boolean;
  allow_cw_entries: boolean;
  allow_panic_connors_only: boolean;
  rationale_vi: string;
}

export interface FiveOrthogonalPillarsReport {
  symbol: string;
  pillar_z_scores: Record<PillarNameV23, number>;
  pillar_scores_pct: Record<PillarNameV23, number>;
  pillar_voting_weights: Record<PillarNameV23, number>;
  max_pairwise_spearman_abs: number;
  composite_orthogonal_score_pct: number;
}
