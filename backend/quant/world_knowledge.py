import pandas as pd
from typing import Literal
from backend.quant.pillars.legends_models_utils import (
    WORLD_PLAYBOOK_SUMMARY_FOR_LLM,
    LegendSchoolSummary,
    PositionExitAdvice,
    SignalLiteral,
    WorldKnowledgeSynthesis,
    WorldMasterVote,
)
from backend.quant.pillars.legends_step_1 import _legends_step_1
from backend.quant.pillars.legends_step_2 import _legends_step_2
from backend.quant.pillars.legends_step_3 import _legends_step_3
from backend.quant.pillars.legends_step_4 import _legends_step_4
from backend.quant.pillars.legends_sell_1 import _sell_step_1
from backend.quant.pillars.legends_sell_2 import _sell_step_2


def evaluate_world_masters(df: pd.DataFrame, rs_rating: int = 50) -> WorldKnowledgeSynthesis:
    adx_val, asymmetry_rr, atr_now, bb_mid, bb_squeeze, bb_std, bb_upper, box_bottom, box_tight, box_top, bw_now, c, chandelier_stop, close_loc, clv_arr, cmf_20, e10, e20, e50, e50_rising, ema10, ema20, ema50, eps, h, hh_22, high_120, higher_lows, hurst_h, imp_color, imp_vi, l, last_close, last_high, last_low, last_open, liq_vnd_ma, log_c, log_r, low_120, low_w2, m_now, marcus_3, mh_now, mh_prev, minus_di, ms_now, n, no_supply_test, o, obv_arr, obv_rising, plus_di, pocket_pivot, prev_c_arr, prev_close_val, r20_arr, r60_arr, raw_items, reg, rel_vol, ret_20, ret_5, ret_60, rsi14_val, rsi2_val, s2, s200, sc_kell, sc_marcus, sc_morales, sc_qulla, simple_r, tr, turtle_10_low, turtle_20_high, turtle_55_high, upside_swing_target, utad_trap, v, vcp_ratio, vol_ann_20, vol_ann_60, vol_ma20, w20, w60, w_name, w_stage, wyckoff_spring = _legends_step_1(df, rs_rating)
    dd60, m_sr, pos_days_20, s6, sc_carver, sc_chaikin, sc_connors, sc_kaufman, sc_prado, sc_raschke, sd_sr = _legends_step_2(adx_val, asymmetry_rr, atr_now, bb_mid, bb_squeeze, bb_std, bb_upper, box_top, bw_now, c, chandelier_stop, cmf_20, e10, e20, e50, ema10, eps, h, hh_22, high_120, higher_lows, hurst_h, imp_color, imp_vi, l, last_close, last_low, liq_vnd_ma, log_c, log_r, low_120, low_w2, m_now, marcus_3, mh_now, mh_prev, minus_di, ms_now, n, obv_rising, plus_di, prev_c_arr, prev_close_val, r20_arr, r60_arr, reg, rel_vol, ret_20, ret_5, ret_60, rs_rating, rsi14_val, rsi2_val, s2, s200, sc_marcus, tr, turtle_10_low, turtle_20_high, turtle_55_high, v, vcp_ratio, vol_ann_20, vol_ann_60, vol_ma20, w20, w60, w_stage)
    adr20_pct, asym_rr, elder_dip_buy, ema20_u_r, episodic_piv, fomo_chase, g2p, green_today, lower_wick_ratio, rsi2_val, rsi5_val, s9, sc_dalton, sc_elder_dip, stockbee_burst, today_jump, undercut_2b, win_rate_20, z_px20 = _legends_step_3(atr_now, bb_mid, bb_squeeze, box_tight, box_top, c, chandelier_stop, close_loc, cmf_20, dd60, e10, e20, e50, e50_rising, eps, h, high_120, higher_lows, hurst_h, l, last_close, last_high, last_low, last_open, liq_vnd_ma, low_120, m_sr, n, no_supply_test, o, obv_arr, obv_rising, pos_days_20, prev_c_arr, prev_close_val, r20_arr, r60_arr, reg, rel_vol, ret_20, ret_5, rsi14_val, s6, sc_chaikin, sd_sr, simple_r, upside_swing_target, utad_trap, v, vcp_ratio, vol_ma20, w20, w60, w_stage, wyckoff_spring)
    return _legends_step_4(adr20_pct, adx_val, asym_rr, bb_squeeze, box_bottom, box_top, c, chandelier_stop, close_loc, clv_arr, cmf_20, e10, e20, e50, elder_dip_buy, ema10, ema20, ema20_u_r, ema50, episodic_piv, eps, fomo_chase, g2p, green_today, h, imp_color, imp_vi, l, last_close, last_low, last_open, lower_wick_ratio, minus_di, n, o, plus_di, pocket_pivot, raw_items, reg, rel_vol, rs_rating, rsi14_val, rsi2_val, rsi5_val, s200, s9, sc_carver, sc_connors, sc_dalton, sc_elder_dip, sc_kaufman, sc_kell, sc_morales, sc_prado, sc_qulla, sc_raschke, stockbee_burst, today_jump, turtle_10_low, turtle_20_high, undercut_2b, upside_swing_target, v, vcp_ratio, vol_ann_20, vol_ann_60, w20, w_name, w_stage, win_rate_20, wyckoff_spring, z_px20)


def evaluate_when_to_sell_position(
    symbol: str,
    df: pd.DataFrame,
    buy_price_vnd: float,
    quantity: int = 10,
    days_held: int = 3,
    rs_rating: int = 60,
    sleeve_mode: Literal["MOONSHOT_50_PLUS", "ROCKET_10_25", "INCOME_RESERVE"] = "ROCKET_10_25",
    market_breadth_pct: float = 50.0,
) -> PositionExitAdvice:
    world = evaluate_world_masters(df, rs_rating=rs_rating)
    _early_1, _st_1 = _sell_step_1(buy_price_vnd, days_held, df, quantity, sleeve_mode, symbol, world)
    if _early_1 is not None:
        return _early_1
    gross_pct, hard_stop, last_px, net_pnl, next_target, reasons, rsi_now, smart_trailing = _st_1
    return _sell_step_2(buy_price_vnd, days_held, gross_pct, hard_stop, last_px, market_breadth_pct, net_pnl, next_target, quantity, reasons, rsi_now, sleeve_mode, smart_trailing, symbol, world)
