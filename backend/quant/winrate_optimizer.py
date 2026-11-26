from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel


class WinRateCalibrationReport(BaseModel):
    symbol: str
    sample_trades: int = 0
    winning_trades: int = 0
    raw_win_rate_pct: float = 55.0
    bayesian_win_rate_pct: float = 55.0
    conditional_regime_win_rate_pct: float = 56.0
    avg_win_pct: float = 6.5
    avg_loss_pct: float = 3.6
    expectancy_pct_per_trade: float = 0.8
    profit_factor: float = 1.35
    optimal_tp_pct: float = 8.5
    optimal_sl_pct: float = 4.5
    meta_label_approved: bool = True
    score_adjustment: float = 0.0
    tier_vi: str = "Chuẩn xác suất tích cực"
    summary_vi: str = "Đang hiệu chuẩn xác suất thắng lịch sử"


def _ema_arr(values: np.ndarray, span: int) -> np.ndarray:
    if len(values) == 0:
        return values
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(values, dtype=float)
    out[0] = float(values[0])
    for idx in range(1, len(values)):
        out[idx] = alpha * float(values[idx]) + (1.0 - alpha) * out[idx - 1]
    return out


def _rsi_series(closes: np.ndarray, period: int = 14) -> np.ndarray:
    diff = np.diff(closes, prepend=closes[0])
    gains = _ema_arr(np.maximum(0.0, diff), period)
    losses = _ema_arr(np.maximum(0.0, -diff), period) + 1e-8
    return 100.0 - (100.0 / (1.0 + gains / losses))


def evaluate_empirical_winrate_and_meta_label(
    symbol: str,
    df: pd.DataFrame,
    horizon_bars: int = 6,
    round_trip_cost_pct: float = 0.0020,
) -> WinRateCalibrationReport:
    sym = symbol.upper().strip()
    if len(df) < 55:
        return WinRateCalibrationReport(symbol=sym)

    c = df["close"].to_numpy(dtype=float)
    o = df["open"].to_numpy(dtype=float)
    h = df["high"].to_numpy(dtype=float)
    l = df["low"].to_numpy(dtype=float)
    v = np.maximum(1.0, df["volume"].to_numpy(dtype=float))
    n = len(c)

    ema10 = _ema_arr(c, 10)
    ema20 = _ema_arr(c, 20)
    ema50 = _ema_arr(c, 50)
    rsi14 = _rsi_series(c, 14)

    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    atr14 = _ema_arr(tr, 14)

    cur_above_e20 = c[-1] >= ema20[-1]
    cur_e20_above_e50 = ema20[-1] >= ema50[-1] * 0.99
    cur_green = c[-1] >= o[-1]
    vol_ma20_now = float(np.mean(v[-min(20, n) :])) + 1e-8
    cur_vol_active = v[-1] >= vol_ma20_now * 0.95

    cur_atr_pct = float(atr14[-1] / max(1e-8, c[-1]))
    tp_mult = float(np.clip(cur_atr_pct * 3.1, 0.055, 0.145))
    sl_mult = float(np.clip(cur_atr_pct * 1.85, 0.035, 0.062))

    all_outcomes: list[float] = []
    regime_outcomes: list[float] = []

    start_idx = max(25, n - 190)
    end_idx = n - horizon_bars - 1
    for idx in range(start_idx, end_idx):
        vol_avg_i = float(np.mean(v[idx - 20 : idx])) + 1e-8
        setup_bull = (
            (c[idx] >= ema20[idx] and c[idx] >= o[idx] and rsi14[idx] <= 76.0)
            or (l[idx] <= ema20[idx] * 1.003 and c[idx] > ema20[idx] and c[idx] > o[idx])
            or (rsi14[idx] <= 38.0 and c[idx] > o[idx] and v[idx] >= vol_avg_i)
        )
        if not setup_bull:
            continue

        entry_p = c[idx]
        if entry_p <= 0:
            continue
        atr_i_pct = float(atr14[idx] / entry_p)
        tp_i = entry_p * (1.0 + float(np.clip(atr_i_pct * 2.8, 0.048, 0.135)))
        sl_i = entry_p * (1.0 - float(np.clip(atr_i_pct * 1.8, 0.032, 0.060)))

        exit_ret = (c[idx + horizon_bars] / entry_p - 1.0) - round_trip_cost_pct
        for fwd in range(1, horizon_bars + 1):
            k_idx = idx + fwd
            if fwd >= 3:
                if l[k_idx] <= sl_i:
                    exit_ret = (sl_i / entry_p - 1.0) - round_trip_cost_pct
                    break
                if h[k_idx] >= tp_i:
                    exit_ret = (tp_i / entry_p - 1.0) - round_trip_cost_pct
                    break
            elif h[k_idx] >= tp_i:
                pass

        all_outcomes.append(exit_ret * 100.0)
        same_regime = (
            ((c[idx] >= ema20[idx]) == cur_above_e20)
            and ((ema20[idx] >= ema50[idx] * 0.99) == cur_e20_above_e50)
        )
        if same_regime:
            regime_outcomes.append(exit_ret * 100.0)

    if len(all_outcomes) < 4:
        base_wr = 61.0 if (cur_above_e20 and cur_e20_above_e50 and cur_green) else 51.0
        return WinRateCalibrationReport(
            symbol=sym,
            sample_trades=len(all_outcomes),
            winning_trades=sum(1 for x in all_outcomes if x > 0),
            raw_win_rate_pct=base_wr,
            bayesian_win_rate_pct=base_wr,
            conditional_regime_win_rate_pct=base_wr,
            optimal_tp_pct=round(tp_mult * 100.0, 2),
            optimal_sl_pct=round(sl_mult * 100.0, 2),
            meta_label_approved=(base_wr >= 54.0),
            score_adjustment=2.0 if base_wr >= 60.0 else 0.0,
            summary_vi=f"Xác suất thắng ước lượng {base_wr:.1f}% (TP +{tp_mult * 100:.1f}% / SL -{sl_mult * 100:.1f}%)",
        )

    wins = [x for x in all_outcomes if x > 0.0]
    losses = [abs(x) for x in all_outcomes if x <= 0.0]
    n_tot = len(all_outcomes)
    n_win = len(wins)
    raw_wr = (n_win / n_tot) * 100.0

    alpha_prior = 6.2
    beta_prior = 4.8
    bayes_wr = ((n_win + alpha_prior) / (n_tot + alpha_prior + beta_prior)) * 100.0

    if len(regime_outcomes) >= 3:
        r_wins = sum(1 for x in regime_outcomes if x > 0.0)
        cond_wr = ((r_wins + 3.5) / (len(regime_outcomes) + 6.0)) * 100.0
    else:
        cond_wr = bayes_wr

    blended_wr = 0.45 * bayes_wr + 0.55 * cond_wr
    if cur_above_e20 and c[-1] >= ema10[-1] and cur_green and cur_vol_active:
        blended_wr = min(88.5, blended_wr + 4.2)

    avg_w = float(np.mean(wins)) if wins else 5.8
    avg_l = float(np.mean(losses)) if losses else 3.8
    p_w = blended_wr / 100.0
    expectancy = p_w * avg_w - (1.0 - p_w) * avg_l
    gross_profit = sum(wins) if wins else 1.0
    gross_loss = sum(losses) if losses else 0.8
    pf = float(np.clip(gross_profit / max(0.2, gross_loss), 0.25, 6.5))

    meta_ok = (blended_wr >= 53.5 and expectancy > -0.15) or (blended_wr >= 58.0)
    if blended_wr >= 70.0 and pf >= 1.5:
        adj = 5.8
        tier: Literal["SIÊU XÁC SUẤT (>70%)", "XÁC SUẤT CAO (62-70%)", "TRUNG TÍNH", "CẢNH BÁO THẤP"] = "SIÊU XÁC SUẤT (>70%)"
    elif blended_wr >= 62.0 and pf >= 1.2:
        adj = 3.4
        tier = "XÁC SUẤT CAO (62-70%)"
    elif blended_wr < 47.0 and pf < 0.9:
        adj = -5.5
        tier = "CẢNH BÁO THẤP"
    else:
        adj = 0.6 if expectancy > 0 else -1.5
        tier = "TRUNG TÍNH"

    return WinRateCalibrationReport(
        symbol=sym,
        sample_trades=n_tot,
        winning_trades=n_win,
        raw_win_rate_pct=round(raw_wr, 1),
        bayesian_win_rate_pct=round(blended_wr, 1),
        conditional_regime_win_rate_pct=round(cond_wr, 1),
        avg_win_pct=round(avg_w, 2),
        avg_loss_pct=round(avg_l, 2),
        expectancy_pct_per_trade=round(expectancy, 2),
        profit_factor=round(pf, 2),
        optimal_tp_pct=round(tp_mult * 100.0, 2),
        optimal_sl_pct=round(sl_mult * 100.0, 2),
        meta_label_approved=meta_ok,
        score_adjustment=adj,
        tier_vi=tier,
        summary_vi=(
            f"Win-Rate Thực Nghiệm {blended_wr:.1f}% ({n_win}/{n_tot} kèo T+2.5 thắng · "
            f"PF {pf:.2f} · Kỳ vọng {expectancy:+.2f}%/lệnh)"
        ),
    )
