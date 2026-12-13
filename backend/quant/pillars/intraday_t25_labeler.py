from datetime import time as dt_time
import math
from typing import Literal

import numpy as np
import pandas as pd
from pydantic import BaseModel
from scipy.stats import norm

from backend.core.models import Exchange
from backend.core.vn_rules import compute_dynamic_roundtrip_friction, is_covered_warrant_symbol


class IntradayT25LabelOutcome(BaseModel):
    won: int
    realized_net_return_pct: float
    peak_post_13h00_net_pct: float
    roundtrip_friction_pct: float
    exit_reason: Literal[
        "GAP_DOWN_OPEN_13H00_SL",
        "POST_13H00_SL",
        "POST_13H00_NET_TP",
        "HOLD_EXPIRY_T7",
    ]


def compute_intraday_t25_13h00_single_trade(
    entry_price_vnd: float,
    tp_net_target_pct: float,
    sl_loss_pct: float,
    exchange: Exchange,
    post_entry_15m_df: pd.DataFrame,
    t2_session_date: str | pd.Timestamp,
    t7_session_date: str | pd.Timestamp | None = None,
    order_value_vnd: float = 10_000_000.0,
    adtv20_vnd: float = 50_000_000_000.0,
    symbol: str = "",
) -> IntradayT25LabelOutcome:
    is_cw = is_covered_warrant_symbol(symbol) if symbol else False
    rt_fric = compute_dynamic_roundtrip_friction(
        price_vnd=entry_price_vnd,
        exchange=exchange,
        is_cw=is_cw,
        order_value_vnd=order_value_vnd,
        adtv20_vnd=adtv20_vnd,
    )
    sl_px = entry_price_vnd * (1.0 - abs(sl_loss_pct))
    req_tp_px = entry_price_vnd * (1.0 + abs(tp_net_target_pct) + rt_fric)

    if post_entry_15m_df.empty or entry_price_vnd <= 0.0:
        return IntradayT25LabelOutcome(
            won=0,
            realized_net_return_pct=round(-rt_fric * 100.0, 4),
            peak_post_13h00_net_pct=round(-rt_fric * 100.0, 4),
            roundtrip_friction_pct=round(rt_fric * 100.0, 4),
            exit_reason="HOLD_EXPIRY_T7",
        )

    w = post_entry_15m_df.sort_values("ts").reset_index(drop=True)
    ts_ser = pd.to_datetime(w["ts"])
    t2_dt = pd.Timestamp(t2_session_date).normalize()
    t2_13h00 = t2_dt + pd.Timedelta(hours=13)
    if ts_ser.dt.tz is not None:
        t2_13h00 = t2_13h00.tz_localize(ts_ser.dt.tz)

    mask_sellable = ts_ser >= t2_13h00
    if t7_session_date is not None:
        t7_end = pd.Timestamp(t7_session_date).normalize() + pd.Timedelta(hours=23, minutes=59)
        if ts_ser.dt.tz is not None:
            t7_end = t7_end.tz_localize(ts_ser.dt.tz)
        mask_sellable = mask_sellable & (ts_ser <= t7_end)

    sellable_bars = w.loc[mask_sellable].reset_index(drop=True)
    if sellable_bars.empty:
        return IntradayT25LabelOutcome(
            won=0,
            realized_net_return_pct=round(-rt_fric * 100.0, 4),
            peak_post_13h00_net_pct=round(-rt_fric * 100.0, 4),
            roundtrip_friction_pct=round(rt_fric * 100.0, 4),
            exit_reason="HOLD_EXPIRY_T7",
        )

    o_arr = sellable_bars["open"].to_numpy(dtype=float)
    h_arr = sellable_bars["high"].to_numpy(dtype=float)
    l_arr = sellable_bars["low"].to_numpy(dtype=float)
    c_arr = sellable_bars["close"].to_numpy(dtype=float)

    open_13h00 = float(o_arr[0])
    if open_13h00 <= sl_px:
        gap_net = ((open_13h00 - entry_price_vnd) / entry_price_vnd) - rt_fric
        return IntradayT25LabelOutcome(
            won=0,
            realized_net_return_pct=round(gap_net * 100.0, 4),
            peak_post_13h00_net_pct=round(gap_net * 100.0, 4),
            roundtrip_friction_pct=round(rt_fric * 100.0, 4),
            exit_reason="GAP_DOWN_OPEN_13H00_SL",
        )

    peak_net = -1.0
    for idx_b in range(len(sellable_bars)):
        ob = float(o_arr[idx_b])
        hb = float(h_arr[idx_b])
        lb = float(l_arr[idx_b])
        hi_net = ((hb - entry_price_vnd) / entry_price_vnd) - rt_fric
        peak_net = max(peak_net, hi_net)

        if idx_b > 0 and ob <= sl_px:
            gap_sl_net = ((ob - entry_price_vnd) / entry_price_vnd) - rt_fric
            return IntradayT25LabelOutcome(
                won=0,
                realized_net_return_pct=round(gap_sl_net * 100.0, 4),
                peak_post_13h00_net_pct=round(peak_net * 100.0, 4),
                roundtrip_friction_pct=round(rt_fric * 100.0, 4),
                exit_reason="POST_13H00_SL",
            )
        if lb <= sl_px:
            sl_net = ((sl_px - entry_price_vnd) / entry_price_vnd) - rt_fric
            return IntradayT25LabelOutcome(
                won=0,
                realized_net_return_pct=round(sl_net * 100.0, 4),
                peak_post_13h00_net_pct=round(peak_net * 100.0, 4),
                roundtrip_friction_pct=round(rt_fric * 100.0, 4),
                exit_reason="POST_13H00_SL",
            )
        if hb >= req_tp_px:
            tp_net = ((req_tp_px - entry_price_vnd) / entry_price_vnd) - rt_fric
            return IntradayT25LabelOutcome(
                won=1,
                realized_net_return_pct=round(tp_net * 100.0, 4),
                peak_post_13h00_net_pct=round(peak_net * 100.0, 4),
                roundtrip_friction_pct=round(rt_fric * 100.0, 4),
                exit_reason="POST_13H00_NET_TP",
            )

    end_net = ((float(c_arr[-1]) - entry_price_vnd) / entry_price_vnd) - rt_fric
    return IntradayT25LabelOutcome(
        won=0,
        realized_net_return_pct=round(end_net * 100.0, 4),
        peak_post_13h00_net_pct=round(max(peak_net, end_net) * 100.0, 4),
        roundtrip_friction_pct=round(rt_fric * 100.0, 4),
        exit_reason="HOLD_EXPIRY_T7",
    )


def compute_intraday_t25_13h00_series(
    symbol: str,
    exchange: Exchange,
    df_1d: pd.DataFrame,
    df_15m: pd.DataFrame | None = None,
    tp_atr_mult: float = 2.10,
    sl_atr_mult: float = 1.75,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    w1d = df_1d.sort_values("ts").reset_index(drop=True)
    n_b = len(w1d)
    y_win = np.full(n_b, np.nan, dtype=float)
    realized_pct = np.full(n_b, np.nan, dtype=float)
    peak_pct = np.full(n_b, np.nan, dtype=float)
    if n_b < 35:
        return y_win, realized_pct, peak_pct

    c = w1d["close"].to_numpy(dtype=float)
    o = w1d["open"].to_numpy(dtype=float)
    h = w1d["high"].to_numpy(dtype=float)
    l = w1d["low"].to_numpy(dtype=float)
    v = np.maximum(w1d["volume"].to_numpy(dtype=float), 1.0)
    dts_1d = pd.to_datetime(w1d["ts"]).dt.normalize()

    has_15m = df_15m is not None and not df_15m.empty
    w15 = df_15m.sort_values("ts").reset_index(drop=True) if has_15m else pd.DataFrame()
    dts_15_norm = pd.to_datetime(w15["ts"]).dt.tz_localize(None).dt.normalize() if has_15m else pd.Series(dtype="datetime64[ns]")
    min_15m_dt = dts_15_norm.min() if has_15m and len(dts_15_norm) > 0 else pd.Timestamp.max

    is_cw = is_covered_warrant_symbol(symbol)
    for idx in range(25, n_b - 8):
        entry = float(c[idx])
        if entry <= 0.0:
            continue
        tr_win = np.maximum(h[idx - 13 : idx + 1] - l[idx - 13 : idx + 1], np.abs(c[idx - 13 : idx + 1] - c[idx - 14 : idx]))
        atr_pct = float(np.clip(np.mean(tr_win) / entry, 0.016, 0.080))
        tp_net = max(0.048, min(0.095, atr_pct * max(2.10, tp_atr_mult)))
        sl_loss = max(0.032, min(0.048, atr_pct * min(1.45, sl_atr_mult)))
        adtv20 = float(np.mean(c[idx - 19 : idx + 1] * v[idx - 19 : idx + 1]))
        t2_dt = pd.Timestamp(dts_1d.iloc[idx + 2]).tz_localize(None).normalize()
        t7_dt = pd.Timestamp(dts_1d.iloc[idx + 7]).tz_localize(None).normalize()

        if has_15m and t2_dt >= min_15m_dt:
            sub_15 = w15.loc[(dts_15_norm >= t2_dt) & (dts_15_norm <= t7_dt)]
            if not sub_15.empty:
                out = compute_intraday_t25_13h00_single_trade(
                    entry_price_vnd=entry,
                    tp_net_target_pct=tp_net,
                    sl_loss_pct=sl_loss,
                    exchange=exchange,
                    post_entry_15m_df=sub_15,
                    t2_session_date=t2_dt,
                    t7_session_date=t7_dt,
                    order_value_vnd=max(2_000_000.0, entry * 100.0),
                    adtv20_vnd=adtv20,
                    symbol=symbol,
                )
                y_win[idx] = float(out.won)
                realized_pct[idx] = out.realized_net_return_pct
                peak_pct[idx] = out.peak_post_13h00_net_pct
                continue

        rt_fric = compute_dynamic_roundtrip_friction(
            price_vnd=entry,
            exchange=exchange,
            is_cw=is_cw,
            order_value_vnd=max(2_000_000.0, entry * 100.0),
            adtv20_vnd=adtv20,
        )
        sl_px = entry * (1.0 - sl_loss)
        req_tp_px = entry * (1.0 + tp_net + rt_fric)
        c2 = float(c[idx + 2])
        o2 = float(o[idx + 2])
        h2 = float(h[idx + 2])
        l2 = float(l[idx + 2])
        t2_pm_proxy_open = 0.5 * (o2 + c2)
        if c2 <= sl_px or t2_pm_proxy_open <= sl_px:
            gap_px = min(c2, t2_pm_proxy_open)
            net_r = ((gap_px - entry) / entry) - rt_fric
            y_win[idx] = 0.0
            realized_pct[idx] = net_r * 100.0
            peak_pct[idx] = net_r * 100.0
            continue
        if c2 >= req_tp_px:
            y_win[idx] = 1.0
            realized_pct[idx] = tp_net * 100.0
            peak_pct[idx] = max(tp_net, ((h2 - entry) / entry) - rt_fric) * 100.0
            continue

        c2_net = ((c2 - entry) / entry) - rt_fric
        wick2 = (h2 - c2) / max(1e-6, h2 - l2)
        if c2_net >= 0.0055 and (c2 < o2 or wick2 >= 0.52):
            y_win[idx] = 1.0
            realized_pct[idx] = c2_net * 100.0
            peak_pct[idx] = max(c2_net, ((h2 - entry) / entry) - rt_fric) * 100.0
            continue

        lock_lvl = -sl_loss
        if c2 >= entry * (1.0 + rt_fric + 0.020):
            lock_lvl = rt_fric + 0.012
        elif c2 >= entry * (1.0 + rt_fric + 0.008):
            lock_lvl = rt_fric + 0.0025
        elif h2 >= entry * (1.0 + rt_fric + 0.011) and c2 >= entry * (1.0 + rt_fric + 0.001):
            lock_lvl = rt_fric + 0.0015

        net_r = ((float(c[idx + 5]) - entry) / entry) - rt_fric
        pk_r = c2_net
        for step in range(3, 6):
            ob_s = float(o[idx + step])
            hb_s = float(h[idx + step])
            lb_s = float(l[idx + step])
            cb_s = float(c[idx + step])
            eff_sl = entry * (1.0 + lock_lvl)
            pk_r = max(pk_r, ((hb_s - entry) / entry) - rt_fric)
            if ob_s <= eff_sl:
                net_r = ((ob_s - entry) / entry) - rt_fric
                break
            if hb_s >= req_tp_px:
                net_r = tp_net
                break
            if lb_s <= eff_sl:
                net_r = lock_lvl - rt_fric
                break
            cb_net = ((cb_s - entry) / entry) - rt_fric
            wick_s = (hb_s - cb_s) / max(1e-6, hb_s - lb_s)
            if cb_net >= 0.0060 and (cb_s < ob_s or wick_s >= 0.55):
                net_r = cb_net
                break
            if hb_s >= entry * (1.0 + rt_fric + 0.025):
                lock_lvl = max(lock_lvl, rt_fric + 0.015)
            elif hb_s >= entry * (1.0 + rt_fric + 0.010):
                lock_lvl = max(lock_lvl, rt_fric + 0.0025)
        y_win[idx] = 1.0 if net_r > 0.0 else 0.0
        realized_pct[idx] = net_r * 100.0
        peak_pct[idx] = max(pk_r, net_r) * 100.0

    return y_win, realized_pct, peak_pct


def compute_deflated_sharpe_ratio(
    returns_pct: np.ndarray,
    num_trials: int = 16,
    trial_sr_std: float | None = None,
) -> tuple[float, float]:
    r = np.asarray(returns_pct, dtype=float)
    r = r[np.isfinite(r)]
    n_obs = len(r)
    if n_obs < 5:
        return 0.0, 0.0
    mu = float(np.mean(r))
    sd = float(np.std(r, ddof=1))
    if sd <= 1e-9:
        return 0.0, 0.0
    sr_hat = mu / sd
    z = (r - mu) / sd
    skew_hat = float(np.mean(z**3))
    kurt_hat = float(np.mean(z**4))

    m_trials = max(1, int(num_trials))
    if m_trials <= 1:
        sr_zero = 0.0
    else:
        euler_gamma = 0.5772156649015329
        sigma_sr = float(trial_sr_std) if (trial_sr_std is not None and trial_sr_std > 1e-6) else (1.0 / math.sqrt(max(2.0, float(n_obs))))
        q1 = float(norm.ppf(1.0 - 1.0 / float(m_trials)))
        q2 = float(norm.ppf(1.0 - 1.0 / (float(m_trials) * math.e)))
        sr_zero = sigma_sr * ((1.0 - euler_gamma) * q1 + euler_gamma * q2)

    denom_sq = max(1e-8, 1.0 - skew_hat * sr_hat + ((kurt_hat - 1.0) / 4.0) * (sr_hat**2))
    z_stat = ((sr_hat - sr_zero) * math.sqrt(float(n_obs - 1))) / math.sqrt(denom_sq)
    dsr_prob = float(norm.cdf(z_stat))
    return round(sr_hat, 4), round(float(np.clip(dsr_prob, 0.0, 1.0)), 4)


def three_way_purged_embargo_split(
    panel_df: pd.DataFrame,
    train_frac: float = 0.60,
    val_frac: float = 0.20,
    purge_bars: int = 10,
    embargo_bars: int = 5,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, int]:
    gap = max(1, int(purge_bars) + int(embargo_bars))
    if panel_df.empty:
        return panel_df.copy(), panel_df.copy(), panel_df.copy(), gap
    w = panel_df.sort_values(["ts", "symbol"]).reset_index(drop=True)
    unique_dts = np.sort(pd.to_datetime(w["ts"]).dt.normalize().unique())
    n_dts = len(unique_dts)
    if n_dts < (2 * gap + 15):
        raise ValueError(f"Chuỗi lịch sử chỉ có {n_dts} phiên, không đủ chèn 2 khoảng cách ly Purge+Embargo ({gap} phiên/ranh giới).")

    train_end_idx = max(8, int(n_dts * train_frac) - 1)
    val_start_idx = train_end_idx + gap
    raw_val_end = int(n_dts * (train_frac + val_frac)) - 1
    val_end_idx = max(val_start_idx + 4, min(n_dts - gap - 4, raw_val_end))
    holdout_start_idx = val_end_idx + gap

    dts_norm = pd.to_datetime(w["ts"]).dt.normalize()
    tr_df = w.loc[dts_norm <= unique_dts[train_end_idx]].copy()
    val_df = w.loc[(dts_norm >= unique_dts[val_start_idx]) & (dts_norm <= unique_dts[val_end_idx])].copy()
    hold_df = w.loc[dts_norm >= unique_dts[holdout_start_idx]].copy()
    return tr_df, val_df, hold_df, gap
