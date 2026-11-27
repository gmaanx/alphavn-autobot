import hashlib
import threading
import time
from typing import Any

import numpy as np
import pandas as pd
from pydantic import BaseModel

from backend.core.models import Exchange


ARM_LABELS_VI: dict[str, str] = {
    "WQ_101": "WorldQuant 101 Formulaic Alphas",
    "SMART_MONEY": "Dòng Tiền Cá Mập 4 Pha (Pocket Pivot & VSA)",
    "VN_MICRO": "Hút Trần & Hấp Thụ Hàng Về T+2.5",
    "CROSS_SEC": "Kháng Bão & Vượt Trội VN-Index",
    "NONLINEAR": "Nén Lò Xo Biến Động & Độ Lồi Đuôi Phải",
    "BREAKOUT_HUNTER": "Đầu Săn Vượt Đỉnh Bứt Phá",
    "SPRING_REVERSAL": "Đầu Bắt Đáy Rũ Bỏ Wyckoff Spring",
}


class BanditArmStatus(BaseModel):
    arm_code: str
    arm_label_vi: str
    alpha_wins: float
    beta_losses: float
    posterior_win_rate_pct: float
    thompson_multiplier: float


class ThompsonBanditSnapshot(BaseModel):
    evaluated_samples: int = 0
    leading_arm_code: str = "SMART_MONEY"
    leading_arm_vi: str = ARM_LABELS_VI["SMART_MONEY"]
    leading_win_rate_pct: float = 60.0
    coldest_arm_code: str = "BREAKOUT_HUNTER"
    coldest_arm_vi: str = ARM_LABELS_VI["BREAKOUT_HUNTER"]
    arm_multipliers: dict[str, float] = {k: 1.0 for k in ARM_LABELS_VI}
    arms: list[BanditArmStatus] = []
    summary_vi: str = "Đang hiệu chuẩn Trí nhớ Thompson Sampling tuần hiện tại"


class BlockBootstrapMonteCarloReport(BaseModel):
    symbol: str
    paths_simulated: int = 1000
    horizon_days: int = 6
    prob_profit_post_t25_pct: float = 55.0
    prob_hit_big_wave_pct: float = 30.0
    prob_hit_stop_pct: float = 20.0
    expected_return_pct: float = 1.5
    p90_bull_case_pct: float = 9.0
    p10_bear_case_pct: float = -4.5
    payoff_asymmetry_ratio: float = 1.8
    stress_passed: bool = True
    score_adjustment: float = 0.0
    summary_vi: str = "Đang chạy 1.000 kịch bản Monte Carlo đuôi dày"


class OnlineAlphaBanditMemory:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cache: tuple[float, int, ThompsonBanditSnapshot | None] = (0.0, 0, None)

    def evaluate_weekly_bandit(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        vnindex_df: pd.DataFrame | None = None,
    ) -> ThompsonBanditSnapshot:
        now_m = time.monotonic()
        n_syms = len(bars_by_symbol)
        with self._lock:
            c_ts, c_n, c_snap = self._cache
            if c_snap is not None and (now_m - c_ts) < 300.0 and c_n == n_syms:
                return c_snap

        wins: dict[str, float] = {k: 6.0 for k in ARM_LABELS_VI}
        losses: dict[str, float] = {k: 5.0 for k in ARM_LABELS_VI}
        eval_samples = 0

        vni_r5_recent = 0.0
        if vnindex_df is not None and len(vnindex_df) >= 12:
            vc = vnindex_df["close"].to_numpy(dtype=float)
            vni_r5_recent = (vc[-4] - vc[-9]) / max(1.0, vc[-9])

        for sym, df in list(bars_by_symbol.items())[:140]:
            if sym == "VNINDEX" or len(df) < 35:
                continue
            c = df["close"].to_numpy(dtype=float)
            h = df["high"].to_numpy(dtype=float)
            l = df["low"].to_numpy(dtype=float)
            o = df["open"].to_numpy(dtype=float)
            v = np.maximum(df["volume"].to_numpy(dtype=float), 1.0)
            n = len(c)

            for idx in range(max(22, n - 14), n - 4):
                entry = c[idx]
                if entry <= 0:
                    continue
                eval_samples += 1
                max_hi_t25 = float(np.max(h[idx + 3 : min(n, idx + 6)]))
                cl_t3 = float(c[idx + 3])
                win_flag = ((max_hi_t25 - entry) / entry >= 0.028) or ((cl_t3 - entry) / entry >= 0.012)

                r5 = (entry - c[idx - 5]) / max(1.0, c[idx - 5])
                r1 = (entry - c[idx - 1]) / max(1.0, c[idx - 1])
                vol_r = v[idx] / (float(np.mean(v[idx - 20 : idx])) + 1.0)
                hi20 = float(np.max(h[idx - 20 : idx]))
                lo20 = float(np.min(l[idx - 20 : idx]))
                rng_bar = max(1.0, h[idx] - l[idx])
                clv = ((entry - l[idx]) - (h[idx] - entry)) / rng_bar
                std5 = float(np.std(np.diff(c[idx - 6 : idx + 1]) / np.maximum(1.0, c[idx - 6 : idx])))
                std20 = float(np.std(np.diff(c[idx - 21 : idx + 1]) / np.maximum(1.0, c[idx - 21 : idx]))) + 1e-6

                triggered: list[str] = []
                if r5 > 0.02 and clv > 0.25:
                    triggered.append("WQ_101")
                if vol_r >= 1.25 and entry > o[idx] and clv >= 0.30:
                    triggered.append("SMART_MONEY")
                if r1 >= 0.035 or (entry >= c[idx - 3] and vol_r >= 1.15):
                    triggered.append("VN_MICRO")
                if (r5 - vni_r5_recent) >= 0.025:
                    triggered.append("CROSS_SEC")
                if std5 / std20 <= 0.78 and r1 > 0.005:
                    triggered.append("NONLINEAR")
                if entry >= hi20 * 0.985 and vol_r >= 1.15:
                    triggered.append("BREAKOUT_HUNTER")
                if (l[idx] <= lo20 * 1.02 or r5 <= -0.025) and entry > o[idx] and clv >= 0.20:
                    triggered.append("SPRING_REVERSAL")

                for arm_k in triggered:
                    if win_flag:
                        wins[arm_k] += 1.0
                    else:
                        losses[arm_k] += 1.0

        arms_out: list[BanditArmStatus] = []
        raw_posts: dict[str, float] = {}
        for arm_k, label_vi in ARM_LABELS_VI.items():
            aw = wins[arm_k]
            bl = losses[arm_k]
            post_p = aw / (aw + bl)
            raw_posts[arm_k] = post_p

        mean_post = float(np.mean(list(raw_posts.values()))) if raw_posts else 0.52
        mult_map: dict[str, float] = {}
        for arm_k, label_vi in ARM_LABELS_VI.items():
            post_p = raw_posts[arm_k]
            mult = float(np.clip(1.0 + (post_p - mean_post) * 1.85, 0.72, 1.32))
            mult_map[arm_k] = round(mult, 3)
            arms_out.append(
                BanditArmStatus(
                    arm_code=arm_k,
                    arm_label_vi=label_vi,
                    alpha_wins=round(wins[arm_k], 1),
                    beta_losses=round(losses[arm_k], 1),
                    posterior_win_rate_pct=round(post_p * 100.0, 1),
                    thompson_multiplier=round(mult, 3),
                )
            )

        arms_out.sort(key=lambda a: a.posterior_win_rate_pct, reverse=True)
        leader = arms_out[0]
        colder = arms_out[-1]
        sum_vi = (
            f"Thompson Sampling ({eval_samples:,} mẫu 10 phiên gần nhất): "
            f"Trường phái đang thắng đậm nhất tuần này là [{leader.arm_label_vi}] ({leader.posterior_win_rate_pct:.1f}% thắng → ưu tiên {leader.thompson_multiplier:.2f}x) · "
            f"Giảm tỷ trọng [{colder.arm_label_vi}] ({colder.thompson_multiplier:.2f}x)"
        )

        snap = ThompsonBanditSnapshot(
            evaluated_samples=eval_samples,
            leading_arm_code=leader.arm_code,
            leading_arm_vi=leader.arm_label_vi,
            leading_win_rate_pct=leader.posterior_win_rate_pct,
            coldest_arm_code=colder.arm_code,
            coldest_arm_vi=colder.arm_label_vi,
            arm_multipliers=mult_map,
            arms=arms_out,
            summary_vi=sum_vi,
        )
        with self._lock:
            self._cache = (now_m, n_syms, snap)
        return snap


def run_1000_monte_carlo_stress_test(
    symbol: str,
    exchange: Exchange,
    df: pd.DataFrame,
    stop_loss_pct: float = 0.052,
    big_wave_target_pct: float = 0.095,
    paths: int = 1000,
    horizon_days: int = 6,
) -> BlockBootstrapMonteCarloReport:
    if len(df) < 35:
        return BlockBootstrapMonteCarloReport(symbol=symbol, paths_simulated=paths, horizon_days=horizon_days)

    c = df["close"].to_numpy(dtype=float)
    h = df["high"].to_numpy(dtype=float)
    l = df["low"].to_numpy(dtype=float)
    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]

    close_rets = (c[1:] - c[:-1]) / np.maximum(1.0, c[:-1])
    hi_up = np.maximum(0.0, (h[1:] - c[:-1]) / np.maximum(1.0, c[:-1]) - close_rets)
    lo_dn = np.maximum(0.0, close_rets - (l[1:] - c[:-1]) / np.maximum(1.0, c[:-1]))

    n_hist = len(close_rets)
    if n_hist < 20:
        return BlockBootstrapMonteCarloReport(symbol=symbol, paths_simulated=paths, horizon_days=horizon_days)

    vol_recent = float(np.std(close_rets[-12:])) if n_hist >= 12 else float(np.std(close_rets))
    vol_long = max(1e-5, float(np.std(close_rets[-120:])))
    vol_scale = float(np.clip(vol_recent / vol_long, 0.70, 1.45))

    band = 0.15 if exchange == Exchange.UPCOM else (0.10 if exchange == Exchange.HNX else 0.07)
    seed_int = int(hashlib.md5(f"{symbol}:{len(df)}:{round(float(c[-1]),1)}".encode("utf-8")).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed_int)

    n_blocks = (horizon_days + 1) // 2
    starts = rng.integers(0, max(1, n_hist - 2), size=(paths, n_blocks))
    idx_mat = np.empty((paths, n_blocks * 2), dtype=int)
    idx_mat[:, 0::2] = starts
    idx_mat[:, 1::2] = np.minimum(n_hist - 1, starts + 1)
    idx_mat = idx_mat[:, :horizon_days]

    sim_c_ret = np.clip(close_rets[idx_mat] * vol_scale, -band, band)
    sim_hi_pad = hi_up[idx_mat] * vol_scale
    sim_lo_pad = lo_dn[idx_mat] * vol_scale

    cum_px = np.cumprod(1.0 + sim_c_ret, axis=1)
    prev_cum = np.column_stack([np.ones(paths, dtype=float), cum_px[:, :-1]])
    path_highs = np.maximum(cum_px, prev_cum * (1.0 + np.clip(sim_c_ret + sim_hi_pad, -band, band)))
    path_lows = np.minimum(cum_px, prev_cum * (1.0 + np.clip(sim_c_ret - sim_lo_pad, -band, band)))

    post_t25_high = np.max(path_highs[:, 2:], axis=1) - 1.0 - 0.0016
    post_t25_low = np.min(path_lows[:, 2:], axis=1) - 1.0 - 0.0016
    end_ret = cum_px[:, -1] - 1.0 - 0.0016

    hit_big_wave = post_t25_high >= big_wave_target_pct
    hit_stop = (post_t25_low <= -abs(stop_loss_pct)) & (~hit_big_wave)
    profitable_t25 = (post_t25_high >= 0.025) | ((~hit_stop) & (end_ret > 0.004))

    prob_prof = float(np.mean(profitable_t25) * 100.0)
    prob_big = float(np.mean(hit_big_wave) * 100.0)
    prob_sl = float(np.mean(hit_stop) * 100.0)
    exp_ret = float(np.mean(end_ret) * 100.0)
    p90_bull = float(np.percentile(post_t25_high, 90) * 100.0)
    p10_bear = float(np.percentile(post_t25_low, 10) * 100.0)
    asym = p90_bull / max(1.0, abs(p10_bear))

    passed = bool(prob_prof >= 46.0 and prob_sl <= 46.0)
    if prob_prof >= 64.0 and asym >= 1.55:
        adj = 2.8
    elif prob_prof >= 55.0:
        adj = 1.2
    elif not passed:
        adj = -4.8
    else:
        adj = -0.8

    sum_vi = (
        f"Monte Carlo {paths:,} kịch bản T+2.5..T+{horizon_days}: "
        f"Xác suất có lãi {prob_prof:.1f}% · Nổ sóng lớn {prob_big:.1f}% · Chạm SL {prob_sl:.1f}% · "
        f"Đỉnh P90 +{p90_bull:.1f}% / Đáy P10 {p10_bear:.1f}% (Lợi thế {asym:.2f}x)"
    )

    return BlockBootstrapMonteCarloReport(
        symbol=symbol,
        paths_simulated=paths,
        horizon_days=horizon_days,
        prob_profit_post_t25_pct=round(prob_prof, 1),
        prob_hit_big_wave_pct=round(prob_big, 1),
        prob_hit_stop_pct=round(prob_sl, 1),
        expected_return_pct=round(exp_ret, 2),
        p90_bull_case_pct=round(p90_bull, 1),
        p10_bear_case_pct=round(p10_bear, 1),
        payoff_asymmetry_ratio=round(asym, 2),
        stress_passed=passed,
        score_adjustment=round(adj, 2),
        summary_vi=sum_vi,
    )


GLOBAL_BANDIT_MEMORY = OnlineAlphaBanditMemory()
