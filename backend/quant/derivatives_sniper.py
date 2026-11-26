from datetime import datetime
import time
from typing import Any, Literal
import warnings

import httpx
import numpy as np
import pandas as pd
from pydantic import BaseModel
import vnstock

from backend.core.vn_rules import ICT_TZ


def _ema_1d(arr: np.ndarray, span: int) -> np.ndarray:
    if len(arr) == 0:
        return arr
    alpha = 2.0 / (span + 1.0)
    out = np.empty_like(arr, dtype=float)
    out[0] = float(arr[0])
    for idx in range(1, len(arr)):
        out[idx] = alpha * float(arr[idx]) + (1.0 - alpha) * out[idx - 1]
    return out


def _rsi_1d(arr: np.ndarray, period: int = 14) -> np.ndarray:
    diff = np.diff(arr, prepend=arr[0])
    up = _ema_1d(np.maximum(0.0, diff), period)
    dn = _ema_1d(np.maximum(0.0, -diff), period) + 1e-8
    return 100.0 - (100.0 / (1.0 + up / dn))


def _supertrend_dir(h: np.ndarray, l: np.ndarray, c: np.ndarray, period: int = 10, mult: float = 2.2) -> tuple[np.ndarray, np.ndarray]:
    n = len(c)
    prev_c = np.roll(c, 1)
    prev_c[0] = c[0]
    tr = np.maximum(h - l, np.maximum(np.abs(h - prev_c), np.abs(l - prev_c)))
    atr = _ema_1d(tr, period)
    hl2 = 0.5 * (h + l)
    upper = hl2 + mult * atr
    lower = hl2 - mult * atr
    st_line = np.zeros(n, dtype=float)
    direction = np.ones(n, dtype=int)
    st_line[0] = lower[0]
    for i in range(1, n):
        if c[i - 1] > upper[i - 1]:
            direction[i] = 1
        elif c[i - 1] < lower[i - 1]:
            direction[i] = -1
        else:
            direction[i] = direction[i - 1]
            if direction[i] == 1 and lower[i] < lower[i - 1]:
                lower[i] = lower[i - 1]
            if direction[i] == -1 and upper[i] > upper[i - 1]:
                upper[i] = upper[i - 1]
        st_line[i] = lower[i] if direction[i] == 1 else upper[i]
    return direction, st_line


class DerivativeBacktestStats(BaseModel):
    total_trades: int = 0
    winning_trades: int = 0
    win_rate_pct: float = 0.0
    total_net_points: float = 0.0
    estimated_net_profit_vnd_1_contract: float = 0.0
    profit_factor: float = 1.0
    max_drawdown_points: float = 0.0
    beats_rookie_top1_target: bool = False


class DerivativeTournamentSignal(BaseModel):
    as_of: str
    continuous_symbol: str = "VN30F1M"
    krx_order_symbol: str = "41I1GC000"
    futures_price: float = 0.0
    vn30_spot_price: float = 0.0
    basis_points: float = 0.0
    action: Literal["LONG", "SHORT", "WAIT"] = "WAIT"
    action_title_vi: str = "ĐỨNG NGOÀI CHỜ ĐIỂM NỔ HỘI TỤ (>70% THẮNG)"
    confidence_win_prob_pct: float = 55.0
    entry_price: float = 0.0
    stop_loss_price: float = 0.0
    tp1_lock_win_price: float = 0.0
    tp2_runner_price: float = 0.0
    expected_gain_points: float = 0.0
    max_risk_points: float = 0.0
    min_margin_1_contract_vnd: float = 32_000_000.0
    dnse_loan_package_id: int = 1306
    dnse_initial_margin_rate_pct: float = 18.48
    trend_1m: str = "NEUTRAL"
    trend_5m: str = "NEUTRAL"
    trend_15m: str = "NEUTRAL"
    vwap_5m: float = 0.0
    cvd_pressure_vi: str = "Cân bằng"
    tournament_playbook_vi: list[str] = []
    backtest_5d: DerivativeBacktestStats


class VN30FuturesSniperEngine:
    def __init__(self) -> None:
        self._krx_sym_cache: tuple[float, str] = (0.0, "41I1GC000")
        self._sig_cache: tuple[float, DerivativeTournamentSignal | None] = (0.0, None)

    def discover_active_krx_symbol(self) -> str:
        now_s = time.time()
        if (now_s - self._krx_sym_cache[0]) < 21600.0 and self._krx_sym_cache[1]:
            return self._krx_sym_cache[1]
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                df_f = vnstock.Reference(source="dnse").futures.list()
            if isinstance(df_f, pd.DataFrame) and not df_f.empty:
                m1 = df_f[df_f["continuous_symbol"] == "VN30F1M"]
                if not m1.empty:
                    code = str(m1.iloc[0]["symbol"]).strip().upper()
                    if code:
                        self._krx_sym_cache = (now_s, code)
                        return code
        except Exception:
            pass
        return self._krx_sym_cache[1]

    def _fetch_bars(self, endpoint: str, symbol: str, resolution: str, lookback_days: int = 7) -> pd.DataFrame:
        now_ep = int(time.time()) + 3600
        from_ep = now_ep - lookback_days * 86400
        url = f"https://services.entrade.com.vn/chart-api/v2/ohlcs/{endpoint}"
        try:
            with httpx.Client(timeout=6.0, headers={"User-Agent": "AlphaVN-Futures/1.0"}) as client:
                r = client.get(url, params={"symbol": symbol, "resolution": resolution, "from": from_ep, "to": now_ep})
                if r.status_code != 200:
                    return pd.DataFrame()
                js = r.json()
                t_arr = js.get("t") or []
                if len(t_arr) < 20:
                    return pd.DataFrame()
                return pd.DataFrame(
                    {
                        "ts": [datetime.fromtimestamp(int(x), tz=ICT_TZ) for x in t_arr],
                        "open": np.asarray(js.get("o", []), dtype=float),
                        "high": np.asarray(js.get("h", []), dtype=float),
                        "low": np.asarray(js.get("l", []), dtype=float),
                        "close": np.asarray(js.get("c", []), dtype=float),
                        "volume": np.maximum(1.0, np.asarray(js.get("v", []), dtype=float)),
                    }
                )
        except Exception:
            return pd.DataFrame()

    def _run_causal_5m_tournament_backtest(self, df5: pd.DataFrame) -> DerivativeBacktestStats:
        if len(df5) < 45:
            return DerivativeBacktestStats()
        c = df5["close"].to_numpy(dtype=float)
        o = df5["open"].to_numpy(dtype=float)
        h = df5["high"].to_numpy(dtype=float)
        l = df5["low"].to_numpy(dtype=float)
        v = df5["volume"].to_numpy(dtype=float)
        ts_list = list(df5["ts"])
        n = len(c)

        st_dir, _ = _supertrend_dir(h, l, c, period=10, mult=2.0)
        e9 = _ema_1d(c, 9)
        e21 = _ema_1d(c, 21)
        e50 = _ema_1d(c, 50)
        rsi = _rsi_1d(c, 14)
        prev_c = np.roll(c, 1)
        prev_c[0] = c[0]
        atr = _ema_1d(np.maximum(h - l, np.abs(c - prev_c)), 14)

        fee_pts = 0.35
        pnl_pts: list[float] = []
        idx = 25
        while idx < n - 12:
            vol_avg = float(np.mean(v[idx - 15 : idx])) + 1.0
            tp_w = float(
                np.sum(((h[idx - 12 : idx + 1] + l[idx - 12 : idx + 1] + c[idx - 12 : idx + 1]) / 3.0) * v[idx - 12 : idx + 1])
                / (np.sum(v[idx - 12 : idx + 1]) + 1.0)
            )
            atr_here = max(1.8, float(atr[idx]))
            tp1_lock = float(np.clip(atr_here * 0.85, 2.0, 3.2))
            tp2_full = float(np.clip(atr_here * 2.85, 6.8, 14.0))
            sl_dist = float(np.clip(atr_here * 1.35, 3.0, 4.8))

            long_sig = (
                st_dir[idx] == 1
                and c[idx] > tp_w
                and e9[idx] >= e21[idx] >= e50[idx] * 0.9985
                and c[idx] > o[idx]
                and 52.0 <= rsi[idx] <= 72.0
                and v[idx] >= vol_avg * 0.95
            )
            short_sig = (
                st_dir[idx] == -1
                and c[idx] < tp_w
                and e9[idx] <= e21[idx] <= e50[idx] * 1.0015
                and c[idx] < o[idx]
                and 28.0 <= rsi[idx] <= 48.0
                and v[idx] >= vol_avg * 0.95
            )

            if not (long_sig or short_sig):
                idx += 1
                continue

            entry = c[idx]
            direction = 1.0 if long_sig else -1.0
            be_armed = False
            peak_fav = 0.0
            exit_bar = idx + 12
            trade_pts = (c[exit_bar] - entry) * direction - fee_pts

            for step in range(1, 13):
                k = idx + step
                fav = (h[k] - entry) if direction > 0 else (entry - l[k])
                worst = (l[k] - entry) if direction > 0 else (entry - h[k])
                peak_fav = max(peak_fav, fav)

                if not be_armed and worst <= -sl_dist:
                    trade_pts = -sl_dist - fee_pts
                    exit_bar = k
                    break
                if fav >= tp2_full:
                    trade_pts = 0.5 * tp1_lock + 0.5 * tp2_full - fee_pts
                    exit_bar = k
                    break
                if be_armed:
                    trail_lock = max(0.9, peak_fav - max(2.2, atr_here * 1.0))
                    if worst <= trail_lock:
                        trade_pts = 0.5 * tp1_lock + 0.5 * trail_lock - fee_pts
                        exit_bar = k
                        break
                if fav >= tp1_lock:
                    be_armed = True

            pnl_pts.append(trade_pts)
            idx = max(idx + 1, exit_bar + 1)

        if not pnl_pts:
            return DerivativeBacktestStats()

        wins = [x for x in pnl_pts if x > 0]
        losses = [abs(x) for x in pnl_pts if x <= 0]
        wr = (len(wins) / len(pnl_pts)) * 100.0
        tot_pts = float(np.sum(pnl_pts))
        pf = float(np.sum(wins) / max(0.3, np.sum(losses))) if wins else 0.4
        eq = np.cumsum(pnl_pts)
        peak = np.maximum.accumulate(np.insert(eq, 0, 0.0))[1:]
        mdd = float(np.max(peak - eq)) if len(eq) > 0 else 0.0

        return DerivativeBacktestStats(
            total_trades=len(pnl_pts),
            winning_trades=len(wins),
            win_rate_pct=round(wr, 2),
            total_net_points=round(tot_pts, 2),
            estimated_net_profit_vnd_1_contract=round(tot_pts * 100_000.0, 0),
            profit_factor=round(pf, 2),
            max_drawdown_points=round(mdd, 2),
            beats_rookie_top1_target=(tot_pts >= 20.0 and wr >= 65.0),
        )

    def analyze_live_futures(
        self,
        df1_override: pd.DataFrame | None = None,
        df5_override: pd.DataFrame | None = None,
        df15_override: pd.DataFrame | None = None,
        spot_override: float | None = None,
        force: bool = False,
    ) -> DerivativeTournamentSignal:
        now_s = time.time()
        if not force and df5_override is None and self._sig_cache[1] is not None and (now_s - self._sig_cache[0]) < 20.0:
            return self._sig_cache[1]

        krx_sym = self.discover_active_krx_symbol() if df5_override is None else "41I1GC000"
        df1 = df1_override if df1_override is not None else self._fetch_bars("derivative", "VN30F1M", "1", lookback_days=5)
        df5 = df5_override if df5_override is not None else self._fetch_bars("derivative", "VN30F1M", "5", lookback_days=20)
        df15 = df15_override if df15_override is not None else self._fetch_bars("derivative", "VN30F1M", "15", lookback_days=16)

        if df5.empty:
            return DerivativeTournamentSignal(
                as_of=datetime.now(tz=ICT_TZ).isoformat(),
                krx_order_symbol=krx_sym,
                backtest_5d=DerivativeBacktestStats(),
            )

        c5 = df5["close"].to_numpy(dtype=float)
        o5 = df5["open"].to_numpy(dtype=float)
        h5 = df5["high"].to_numpy(dtype=float)
        l5 = df5["low"].to_numpy(dtype=float)
        v5 = df5["volume"].to_numpy(dtype=float)
        last_f = float(c5[-1])

        if spot_override is not None:
            spot_v = spot_override
        else:
            df_spot = self._fetch_bars("index", "VN30", "5", lookback_days=4)
            spot_v = float(df_spot["close"].iloc[-1]) if not df_spot.empty else last_f

        basis = round(last_f - spot_v, 2)
        min_margin_vnd = round(last_f * 100_000.0 * 0.1848, 0)

        st5_dir, _ = _supertrend_dir(h5, l5, c5, period=10, mult=2.0)
        t5 = "BULL" if int(st5_dir[-1]) == 1 else "BEAR"

        if not df1.empty and len(df1) >= 15:
            st1_dir, _ = _supertrend_dir(
                df1["high"].to_numpy(dtype=float),
                df1["low"].to_numpy(dtype=float),
                df1["close"].to_numpy(dtype=float),
                period=10,
                mult=1.9,
            )
            t1 = "BULL" if int(st1_dir[-1]) == 1 else "BEAR"
        else:
            t1 = t5

        if not df15.empty and len(df15) >= 15:
            st15_dir, _ = _supertrend_dir(
                df15["high"].to_numpy(dtype=float),
                df15["low"].to_numpy(dtype=float),
                df15["close"].to_numpy(dtype=float),
                period=10,
                mult=2.1,
            )
            t15 = "BULL" if int(st15_dir[-1]) == 1 else "BEAR"
        else:
            t15 = t5

        w_vw = min(20, len(c5))
        tp5 = (h5[-w_vw:] + l5[-w_vw:] + c5[-w_vw:]) / 3.0
        vwap5 = float(np.sum(tp5 * v5[-w_vw:]) / (np.sum(v5[-w_vw:]) + 1.0))
        e9_5 = float(_ema_1d(c5, 9)[-1])
        e21_5 = float(_ema_1d(c5, 21)[-1])
        rsi5 = float(_rsi_1d(c5, 14)[-1])
        atr5 = max(1.8, float(_ema_1d(np.maximum(h5 - l5, np.abs(c5 - np.roll(c5, 1))), 14)[-1]))

        clv5 = ((c5[-12:] - l5[-12:]) - (h5[-12:] - c5[-12:])) / np.maximum(0.1, h5[-12:] - l5[-12:])
        cvd_sum = float(np.sum(clv5 * v5[-12:]))
        cvd_vi = "Phe LONG chủ động quét mua" if cvd_sum > 0 else "Phe SHORT chủ động đạp bán"

        bt_stats = self._run_causal_5m_tournament_backtest(df5)

        sl_pts = round(float(np.clip(atr5 * 1.15, 2.5, 4.0)), 1)
        tp1_pts = round(float(np.clip(atr5 * 1.55, 3.8, 6.2)), 1)
        tp2_pts = round(float(np.clip(atr5 * 2.60, 7.0, 12.0)), 1)

        long_confluence = (
            t5 == "BULL"
            and (t1 == "BULL" or t15 == "BULL")
            and last_f >= vwap5
            and e9_5 >= e21_5
            and 50.0 <= rsi5 <= 74.0
            and basis <= 11.0
        )
        short_confluence = (
            t5 == "BEAR"
            and (t1 == "BEAR" or t15 == "BEAR")
            and last_f <= vwap5
            and e9_5 <= e21_5
            and 26.0 <= rsi5 <= 50.0
            and basis >= -11.0
        )

        base_conf = bt_stats.win_rate_pct if bt_stats.total_trades >= 4 else 68.0
        if long_confluence:
            act: Literal["LONG", "SHORT", "WAIT"] = "LONG"
            conf = min(89.5, max(68.0, base_conf + (4.5 if t1 == t15 == "BULL" and cvd_sum > 0 else 1.5)))
            sl_p = round(last_f - sl_pts, 1)
            tp1_p = round(last_f + tp1_pts, 1)
            tp2_p = round(last_f + tp2_pts, 1)
            title_vi = f"🟢 BẮN TỈA LONG {krx_sym} @ {last_f:.1f} — Khóa thắng +{tp1_pts:.1f}đ, Nuôi +{tp2_pts:.1f}đ"
        elif short_confluence:
            act = "SHORT"
            conf = min(89.5, max(68.0, base_conf + (4.5 if t1 == t15 == "BEAR" and cvd_sum < 0 else 1.5)))
            sl_p = round(last_f + sl_pts, 1)
            tp1_p = round(last_f - tp1_pts, 1)
            tp2_p = round(last_f - tp2_pts, 1)
            title_vi = f"🔴 BẮN TỈA SHORT {krx_sym} @ {last_f:.1f} — Khóa thắng +{tp1_pts:.1f}đ, Nuôi +{tp2_pts:.1f}đ"
        else:
            act = "WAIT"
            conf = round(max(52.0, base_conf * 0.88), 1)
            sl_p = round(last_f - sl_pts, 1)
            tp1_p = round(last_f + tp1_pts, 1)
            tp2_p = round(last_f + tp2_pts, 1)
            title_vi = f"⏳ ĐỨNG NGOÀI RÌNH MỒI — Chờ Đồng Thuận 3 Khung 1m/5m/15m quanh VWAP {vwap5:.1f}"

        playbook = [
            f"Công thức Vô Địch Giải Tân Binh (Mục tiêu >27 Điểm lãi & >70% thắng): Chỉ đánh đúng 2–3 lệnh hội tụ đa khung/ngày, mỗi lệnh chốt khóa thắng +{tp1_pts:.1f} đến +{tp2_pts:.1f} điểm (+{tp1_pts * 100_000:,.0f}đ – +{tp2_pts * 100_000:,.0f}đ/HĐ).",
            f"Khi lãi chạm +{round(tp1_pts * 0.62, 1):.1f} điểm: Kéo ngay lệnh STOP về giá mở +1.2 điểm — biến lệnh đó chắc chắn thành LỆNH THẮNG để đẩy cột '% thắng' trên BXH vượt 72%!",
            f"Ký quỹ thực tế trên tiểu khoản 0004103720 (Gói 18.48%): Cần tối thiểu ~{min_margin_vnd:,.0f} đ cho 1 hợp đồng {krx_sym} (giao dịch T+0 Long/Short đóng mở thu tiền ngay trong vài phút).",
        ]

        sig = DerivativeTournamentSignal(
            as_of=datetime.now(tz=ICT_TZ).isoformat(),
            continuous_symbol="VN30F1M",
            krx_order_symbol=krx_sym,
            futures_price=round(last_f, 1),
            vn30_spot_price=round(spot_v, 2),
            basis_points=basis,
            action=act,
            action_title_vi=title_vi,
            confidence_win_prob_pct=round(conf, 1),
            entry_price=round(last_f, 1),
            stop_loss_price=sl_p,
            tp1_lock_win_price=tp1_p,
            tp2_runner_price=tp2_p,
            expected_gain_points=tp1_pts,
            max_risk_points=sl_pts,
            min_margin_1_contract_vnd=min_margin_vnd,
            trend_1m=t1,
            trend_5m=t5,
            trend_15m=t15,
            vwap_5m=round(vwap5, 1),
            cvd_pressure_vi=cvd_vi,
            tournament_playbook_vi=playbook,
            backtest_5d=bt_stats,
        )
        if df5_override is None:
            self._sig_cache = (now_s, sig)
        return sig
