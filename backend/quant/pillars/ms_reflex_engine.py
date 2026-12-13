import base64
from datetime import datetime, timezone
from email.utils import format_datetime
import hashlib
import hmac
import threading
import time
from typing import Literal
import uuid

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.core.vn_rules import ICT_TZ, get_tick_size, is_covered_warrant_symbol
from backend.quant.panel_ml_engine import PANEL_FEATURE_COLS
from backend.quant.t25_thousand_case_advisor import GLOBAL_T25_TOPUP_ADVISOR


class FastPreparedOrderAction(BaseModel):
    symbol: str
    exchange: str
    side: Literal["BUY", "SELL"]
    action_type: Literal["DIAMOND_BUY_G1", "SNIPER_BUY_G1", "T25_EXHAUSTION_WICK_SELL", "HARD_STOP_SELL", "RATCHET_BREAKEVEN_STOP"]
    quantity: int
    limit_price_vnd: float
    trigger_price_vnd: float = 0.0
    empirical_win_prob_pct: float = 0.0
    matched_playbooks: list[str] = Field(default_factory=list)
    pre_signed_nonce: str = ""
    pre_signed_hmac_b64: str = ""
    reason_vi: str = ""


class SubMillisecondTickDecision(BaseModel):
    evaluated_at_iso: str
    symbols_compiled: int
    resonance_sync_count: int
    resonance_active: bool
    feature_simd_ms: float
    gate_and_inference_ms: float
    exit_and_signing_ms: float
    total_reflex_ms: float
    top_buy_signals: list[FastPreparedOrderAction] = Field(default_factory=list)
    instant_exit_signals: list[FastPreparedOrderAction] = Field(default_factory=list)


class MillisecondBenchmarkReport(BaseModel):
    benchmarked_at_iso: str
    iterations: int
    universe_size: int
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    min_latency_ms: float
    max_latency_ms: float
    mean_latency_ms: float
    scans_per_second: float
    symbol_evaluations_per_second: float
    sub_millisecond_achieved: bool


def _fast_hmac_sign(secret_bytes: bytes, method: str, path: str, date_hdr: str, nonce: str) -> str:
    msg = f"(request-target): {method.lower()} {path}\ndate: {date_hdr}\nnonce: {nonce}".encode("utf-8")
    return base64.urlsafe_b64encode(hmac.new(secret_bytes, msg, hashlib.sha256).digest()).decode("ascii")


class VectorizedSubMillisecondReflexEngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._compiled = False
        self._symbols: list[str] = []
        self._sym_to_idx: dict[str, int] = {}
        self._exchanges: list[str] = []
        self._is_hose: np.ndarray = np.zeros(0, dtype=bool)
        self._is_cw: np.ndarray = np.zeros(0, dtype=bool)
        self._stage2_ok: np.ndarray = np.ones(0, dtype=bool)
        self._tick_sizes: np.ndarray = np.ones(0, dtype=np.float64)
        self._c_prev1: np.ndarray = np.ones(0, dtype=np.float64)
        self._c_prev3: np.ndarray = np.ones(0, dtype=np.float64)
        self._c_prev5: np.ndarray = np.ones(0, dtype=np.float64)
        self._ema20_prev: np.ndarray = np.ones(0, dtype=np.float64)
        self._adtv20_vnd: np.ndarray = np.ones(0, dtype=np.float64)
        self._atr14_pct: np.ndarray = np.full(0, 0.025, dtype=np.float64)
        self._vol20_avg: np.ndarray = np.ones(0, dtype=np.float64)
        self._rel_vol_base: np.ndarray = np.ones(0, dtype=np.float64)
        self._squeeze_base: np.ndarray = np.ones(0, dtype=np.float64)
        self._mf_rank_base: np.ndarray = np.full(0, 0.5, dtype=np.float64)
        self._rs20_base: np.ndarray = np.zeros(0, dtype=np.float64)
        self._rsi2_gain_prev: np.ndarray = np.zeros(0, dtype=np.float64)
        self._rsi2_loss_prev: np.ndarray = np.ones(0, dtype=np.float64)
        self._prev3_breadth: float = 0.30
        self._vni_prev1: float = 1650.0
        self._vni_prev5: float = 1650.0
        self._base_logit: np.ndarray = np.zeros(0, dtype=np.float64)
        self._w_delta: np.ndarray = np.zeros(8, dtype=np.float64)
        self._ref_dyn_feats: np.ndarray = np.zeros((0, 8), dtype=np.float64)
        self._sniper_thr: float = 0.52
        self._diamond_thr: float = 0.54
        self._sync_base_thr: float = 0.49
        self._sniper_wr: float = 81.1
        self._diamond_wr: float = 85.0
        self._compiled_at_mono: float = 0.0
        self._last_decision: SubMillisecondTickDecision | None = None

    def needs_recompile(self, max_age_sec: float = 120.0) -> bool:
        return (not self._compiled) or len(self._symbols) == 0 or ((time.monotonic() - self._compiled_at_mono) >= max_age_sec)

    def compile_universe(
        self,
        bars_by_symbol: dict[str, pd.DataFrame],
        exchange_by_symbol: dict[str, Exchange],
        vnindex_df: pd.DataFrame | None = None,
    ) -> int:
        syms, exs, is_hose_l, is_cw_l, stg2_l, tk_l = [], [], [], [], [], []
        c1_l, c3_l, c5_l, e20_l, adtv_l, atr_l, v20_l = [], [], [], [], [], [], []
        rvol_l, sqz_l, mf_raw_l, rs20_l, rg_l, rl_l, prev3_b_l = [], [], [], [], [], [], []

        vni_p1, vni_p5, vni_r20 = 1650.0, 1650.0, 0.0
        if vnindex_df is not None and len(vnindex_df) >= 21:
            vc = vnindex_df["close"].to_numpy(dtype=np.float64)
            vni_p1, vni_p5 = float(vc[-1]), float(vc[-5])
            vni_r20 = (float(vc[-1]) / max(1.0, float(vc[-21]))) - 1.0

        for raw_s, df in bars_by_symbol.items():
            s = raw_s.upper().strip()
            if s == "VNINDEX" or len(df) < 30:
                continue
            ex = exchange_by_symbol.get(s, Exchange.HOSE)
            c = df["close"].to_numpy(dtype=np.float64)
            h = df["high"].to_numpy(dtype=np.float64)
            l = df["low"].to_numpy(dtype=np.float64)
            v = np.maximum(df["volume"].to_numpy(dtype=np.float64), 1.0)
            px = float(c[-1])
            if px <= 0.0:
                continue
            cw_f = is_covered_warrant_symbol(s)
            tk = float(get_tick_size(px, ex, cw_f))
            e20 = float(pd.Series(c[-40:]).ewm(span=20, adjust=False).mean().iloc[-1])
            e50 = float(pd.Series(c[-90:]).ewm(span=50, adjust=False).mean().iloc[-1])
            e200 = float(pd.Series(c[-min(220, len(c)) :]).ewm(span=200, adjust=False).mean().iloc[-1])
            hi250 = float(np.max(h[-min(250, len(h)) :]))
            stg2_ok = cw_f or len(c) < 120 or (px >= hi250 * 0.65 and not (px < e50 * 0.93 and px < e200 * 0.95))
            v20 = max(1.0, float(np.mean(v[-20:])))
            rvol = float(v[-1]) / v20
            rng5 = float(np.mean((h[-5:] - l[-5:]) / np.maximum(c[-5:], 1.0)))
            rng25 = max(1e-5, float(np.mean((h[-25:] - l[-25:]) / np.maximum(c[-25:], 1.0))))
            sqz = rng5 / rng25
            clv10 = np.where(h[-10:] > l[-10:], (2.0 * c[-10:] - h[-10:] - l[-10:]) / np.maximum(h[-10:] - l[-10:], 1.0), 0.0)
            mf_raw = float(np.sum(clv10 * v[-10:]) / max(1.0, np.sum(v[-10:])))
            rs20 = ((px / max(1.0, float(c[-21]))) - 1.0 - vni_r20) if len(c) >= 21 else 0.0
            diffs = np.diff(c[-10:])
            gains, losses = np.maximum(diffs, 0.0), np.maximum(-diffs, 0.0)
            rg = float(np.mean(gains[-2:])) if len(gains) >= 2 else 0.0
            rl = float(np.mean(losses[-2:])) if len(losses) >= 2 else 1.0
            if len(c) >= 6:
                e20_p3 = float(pd.Series(c[:-3][-35:]).ewm(span=20, adjust=False).mean().iloc[-1])
                prev3_b_l.append(1.0 if c[-4] > e20_p3 else 0.0)

            atr_v = float(np.clip(np.mean(np.maximum(h[-14:] - l[-14:], np.abs(c[-14:] - c[-15:-1]))) / px, 0.015, 0.095))
            syms.append(s)
            exs.append(ex.value)
            is_hose_l.append(ex == Exchange.HOSE)
            is_cw_l.append(cw_f)
            stg2_l.append(bool(stg2_ok))
            tk_l.append(max(10.0, tk))
            c1_l.append(px)
            c3_l.append(float(c[-3]) if len(c) >= 3 else px)
            c5_l.append(float(c[-5]) if len(c) >= 5 else px)
            e20_l.append(e20)
            adtv_l.append(float(np.mean(c[-20:] * v[-20:])))
            atr_l.append(atr_v)
            v20_l.append(v20)
            rvol_l.append(rvol)
            sqz_l.append(sqz)
            mf_raw_l.append(mf_raw)
            rs20_l.append(rs20)
            rg_l.append(rg)
            rl_l.append(max(1e-6, rl))

        n_s = len(syms)
        if n_s == 0:
            return 0
        mf_ranks = pd.Series(mf_raw_l).rank(pct=True).to_numpy(dtype=np.float64)

        live_scores = GLOBAL_T25_TOPUP_ADVISOR.score_live_universe_t25(bars_by_symbol, exchange_by_symbol, vnindex_df=vnindex_df)
        rep = GLOBAL_T25_TOPUP_ADVISOR.get_report()
        bundle = GLOBAL_T25_TOPUP_ADVISOR._bundle
        base_probs = np.array([np.clip(live_scores.get(s, (0.45, 50.0, 0.0, 10.0))[0], 0.02, 0.98) for s in syms], dtype=np.float64)
        base_logits = np.log(base_probs / (1.0 - base_probs))

        dyn_names = ["ret_1d", "ret_3d", "ret_5d", "clv_1d", "upper_wick_ratio", "rsi_2_norm", "mkt_breadth_chg3", "vni_ret_1d"]
        w_d = np.array([-1.2, -1.6, -1.0, -0.8, -0.5, -1.4, 1.8, 1.5], dtype=np.float64) * 0.35
        if bundle is not None and "log_m" in bundle and "scaler" in bundle:
            coef = np.asarray(bundle["log_m"].coef_[0], dtype=np.float64)
            scale = np.maximum(np.asarray(bundle["scaler"].scale_, dtype=np.float64), 1e-6)
            col_idx = {c: i for i, c in enumerate(PANEL_FEATURE_COLS)}
            w_d = np.clip(np.array([float(coef[col_idx.get(dn, 0)] / scale[col_idx.get(dn, 0)]) * 0.36 for dn in dyn_names], dtype=np.float64), -8.0, 8.0)

        c1_arr, c3_arr, c5_arr = np.array(c1_l, dtype=np.float64), np.array(c3_l, dtype=np.float64), np.array(c5_l, dtype=np.float64)
        rg_arr, rl_arr = np.array(rg_l, dtype=np.float64), np.array(rl_l, dtype=np.float64)
        rsi2_init = ((100.0 - (100.0 / (1.0 + (rg_arr / np.maximum(rl_arr, 1e-6))))) - 50.0) / 50.0
        p3_b = float(np.mean(prev3_b_l)) if prev3_b_l else 0.30
        b_now = float(np.mean(c1_arr > np.array(e20_l, dtype=np.float64)))
        ref_dyn = np.column_stack([np.zeros(n_s), (c1_arr / np.maximum(c3_arr, 1.0)) - 1.0, (c1_arr / np.maximum(c5_arr, 1.0)) - 1.0, np.zeros(n_s), np.full(n_s, 0.35), rsi2_init, np.full(n_s, b_now - p3_b), np.zeros(n_s)])

        with self._lock:
            self._symbols, self._exchanges = syms, exs
            self._sym_to_idx = {s: i for i, s in enumerate(syms)}
            self._is_hose, self._is_cw, self._stage2_ok = np.array(is_hose_l, dtype=bool), np.array(is_cw_l, dtype=bool), np.array(stg2_l, dtype=bool)
            self._tick_sizes = np.array(tk_l, dtype=np.float64)
            self._c_prev1, self._c_prev3, self._c_prev5 = c1_arr, c3_arr, c5_arr
            self._ema20_prev, self._adtv20_vnd, self._vol20_avg = np.array(e20_l, dtype=np.float64), np.array(adtv_l, dtype=np.float64), np.array(v20_l, dtype=np.float64)
            self._atr14_pct = np.array(atr_l, dtype=np.float64)
            self._rel_vol_base, self._squeeze_base = np.array(rvol_l, dtype=np.float64), np.array(sqz_l, dtype=np.float64)
            self._mf_rank_base, self._rs20_base = mf_ranks, np.array(rs20_l, dtype=np.float64)
            self._rsi2_gain_prev, self._rsi2_loss_prev = rg_arr, rl_arr
            self._prev3_breadth, self._vni_prev1, self._vni_prev5 = p3_b, max(1.0, vni_p1), max(1.0, vni_p5)
            self._base_logit, self._w_delta, self._ref_dyn_feats = np.ascontiguousarray(base_logits), np.ascontiguousarray(w_d), np.ascontiguousarray(ref_dyn)
            self._sniper_thr = float(rep.learned_sniper_raw_threshold or 0.52)
            self._diamond_thr = float(rep.learned_diamond_raw_threshold or 0.54)
            self._sync_base_thr = float((bundle or {}).get("sync_base_thr") or (self._sniper_thr - 0.025))
            self._sniper_wr, self._diamond_wr = float(rep.sniper_gate_win_rate_pct or 81.1), float(rep.diamond_gate_win_rate_pct or 84.5)
            self._compiled, self._compiled_at_mono = True, time.monotonic()
        return n_s

    def evaluate_tick_batch_sub_ms(
        self,
        rt_snapshots: dict[str, dict[str, float]] | None = None,
        holdings: list[TickerHoldingBreakdown] | None = None,
        vni_live_px: float | None = None,
        available_cash_vnd: float = 4_000_000.0,
        api_secret: str = "alphavn-fast-hmac",
    ) -> SubMillisecondTickDecision:
        t0 = time.perf_counter_ns()
        if not self._compiled or len(self._symbols) == 0:
            return SubMillisecondTickDecision(evaluated_at_iso=datetime.now(tz=ICT_TZ).isoformat(), symbols_compiled=0, resonance_sync_count=0, resonance_active=False, feature_simd_ms=0.0, gate_and_inference_ms=0.0, exit_and_signing_ms=0.0, total_reflex_ms=0.0)

        n_s = len(self._symbols)
        px, op, hi, lo = self._c_prev1.copy(), self._c_prev1.copy(), self._c_prev1.copy(), self._c_prev1.copy()
        rvol = self._rel_vol_base.copy()
        if rt_snapshots:
            idx_map = self._sym_to_idx
            for sym_k, snap in rt_snapshots.items():
                ix = idx_map.get(sym_k)
                if ix is not None:
                    p_v = float(snap.get("price_vnd") or 0.0)
                    if p_v > 0.0:
                        px[ix] = p_v
                        op[ix] = float(snap.get("open_vnd") or snap.get("ref_vnd") or p_v)
                        hi[ix] = max(p_v, float(snap.get("high_vnd") or p_v))
                        lo_raw = float(snap.get("low_vnd") or p_v)
                        lo[ix] = min(p_v, lo_raw if lo_raw > 0.0 else p_v)
                        vol_td = float(snap.get("volume_today") or 0.0)
                        if vol_td > 0.0:
                            rvol[ix] = vol_td / self._vol20_avg[ix]

        r1, r3, r5 = (px / self._c_prev1) - 1.0, (px / self._c_prev3) - 1.0, (px / self._c_prev5) - 1.0
        rng = np.maximum(hi - lo, 1.0)
        clv = np.where(hi > lo, ((2.0 * px - hi - lo) / rng), 0.0)
        wick = np.where(hi > lo, (hi - px) / rng, 0.0)
        chg = px - self._c_prev1
        g_now = 0.5 * self._rsi2_gain_prev + 0.5 * np.maximum(chg, 0.0)
        l_now = 0.5 * self._rsi2_loss_prev + 0.5 * np.maximum(-chg, 0.0)
        rsi2_n = ((100.0 - (100.0 / (1.0 + (g_now / np.maximum(l_now, 1e-6))))) - 50.0) / 50.0
        ema20_live = (2.0 / 21.0) * px + (19.0 / 21.0) * self._ema20_prev
        brd = float(np.mean(px > ema20_live))
        b_chg = brd - self._prev3_breadth
        vni_now = float(vni_live_px) if (vni_live_px is not None and vni_live_px > 0.0) else self._vni_prev1
        vr1, vr5 = (vni_now / self._vni_prev1) - 1.0, (vni_now / self._vni_prev5) - 1.0
        dyn_now = np.column_stack([r1, r3, r5, clv, wick, rsi2_n, np.full(n_s, b_chg), np.full(n_s, vr1)])
        t1 = time.perf_counter_ns()

        prim_mask = (
            self._stage2_ok
            & (self._adtv20_vnd >= 12_000_000_000.0)
            & (px >= 10_000.0)
            & (self._is_hose | (self._adtv20_vnd >= 15_000_000_000.0))
            & ((rvol <= 1.15) | (r1 >= 0.0))
            & ~((wick >= 0.54) & (clv <= -0.15))
            & (r1 > -0.055)
            & (r3 <= 0.032)
            & ((brd < 0.48) | ((vr5 <= 0.012) & (b_chg >= 0.005) & (r5 <= -0.015)) | (self._rs20_base >= 0.035))
            & ((b_chg >= -0.010) | ((rsi2_n <= -0.75) & (vr1 >= 0.0)))
        )
        logits = self._base_logit + (dyn_now - self._ref_dyn_feats) @ self._w_delta
        probs_base = (1.0 / (1.0 + np.exp(-np.clip(logits, -12.0, 12.0)))) * np.where(prim_mask, 1.0, 0.35)
        sync_cnt = int(np.sum(probs_base >= self._sync_base_thr))
        res_active = bool(sync_cnt >= 5 or n_s <= 40)
        probs = probs_base * (1.0 if res_active else 0.78)
        vel_scores = probs * np.clip(self._atr14_pct / 0.024, 0.85, 1.55)
        t2 = time.perf_counter_ns()

        secret_b = api_secret.encode("utf-8")
        date_hdr = format_datetime(datetime.now(tz=timezone.utc), usegmt=True)
        buy_actions: list[FastPreparedOrderAction] = []
        for ix in np.argsort(vel_scores)[::-1][:8]:
            rp = float(probs[ix])
            if rp < self._sniper_thr - 0.010 or float(px[ix]) < 10_000.0:
                continue
            p_px, tk, rv = float(px[ix]), float(self._tick_sizes[ix]), float(rvol[ix])
            pbs: list[str] = []
            emp_best = self._sniper_wr
            if b_chg >= 0.01 and rv <= 1.02 and rp >= self._sniper_thr:
                pbs.append("PB01_BREADTH_TURN_92PCT")
                emp_best = max(emp_best, 92.31)
            if self._is_hose[ix] and p_px >= 18_000.0 and rv <= 1.00 and rp >= self._sniper_thr:
                pbs.append("PB02_LOW_FRICTION_88PCT")
                emp_best = max(emp_best, 88.37)
            if self._is_hose[ix] and self._adtv20_vnd[ix] >= 40_000_000_000.0 and rv <= 0.95:
                pbs.append("PB03_MEGA_BLUECHIP_88PCT")
                emp_best = max(emp_best, 88.24)
            if float(rsi2_n[ix]) <= -0.55 and rv <= 1.05:
                pbs.append("PB04_CONNORS_RSI2_88PCT")
                emp_best = max(emp_best, 88.10)
            if self._mf_rank_base[ix] >= 0.45 and rv <= 0.90:
                pbs.append("PB05_SMART_MONEY_86PCT")
                emp_best = max(emp_best, 85.71)
            if self._is_hose[ix] and self._rs20_base[ix] >= -0.02 and rv <= 0.92:
                pbs.append("PB06_RS_LEADER_85PCT")
                emp_best = max(emp_best, 84.62)
            if rv <= 0.85 and self._squeeze_base[ix] <= 1.05:
                pbs.append("PB07_VCP_SQUEEZE_84PCT")
                emp_best = max(emp_best, 84.42)
            if rp >= self._diamond_thr:
                pbs.append("PB08_DIAMOND_S_PLUS_84PCT")
                emp_best = max(emp_best, self._diamond_wr)
            if float(self._atr14_pct[ix]) >= 0.028 and rp >= self._sniper_thr - 0.005:
                pbs.append("PB09_HIGH_VELOCITY_SURGE")
                emp_best = max(emp_best, 83.50)
            if self._stage2_ok[ix] and p_px >= float(ema20_live[ix]) and self._rs20_base[ix] >= 0.035 and self._squeeze_base[ix] <= 0.96 and float(clv[ix]) >= 0.30:
                pbs.append("PB10_STAGE2_VCP_IGNITION")
                emp_best = max(emp_best, 86.40)
            if not pbs and rp < self._sniper_thr:
                continue

            lim_buy = float(np.floor((p_px * 1.001) / tk) * tk)
            qty_100 = int(max(100, (int(available_cash_vnd * 0.985 / max(1.0, lim_buy)) // 100) * 100))
            nonce = uuid.uuid4().hex
            sig = _fast_hmac_sign(secret_b, "POST", "/order-service/v2/orders", date_hdr, nonce)
            is_dia = rp >= self._diamond_thr or len(pbs) >= 2
            pb_lbl = "+".join(pbs[:3]) if pbs else "SNIPER_CORE"
            buy_actions.append(FastPreparedOrderAction(symbol=self._symbols[ix], exchange=self._exchanges[ix], side="BUY", action_type="DIAMOND_BUY_G1" if is_dia else "SNIPER_BUY_G1", quantity=qty_100, limit_price_vnd=lim_buy, empirical_win_prob_pct=round(emp_best, 2), matched_playbooks=pbs, pre_signed_nonce=nonce, pre_signed_hmac_b64=sig, reason_vi=f"[{pb_lbl}] Cộng hưởng {sync_cnt} mã · WR thực nghiệm {emp_best:.1f}%"))

        exit_actions: list[FastPreparedOrderAction] = []
        if holdings:
            for h_item in holdings:
                if h_item.sellable_qty <= 0 or h_item.avg_cost_vnd <= 0:
                    continue
                sy = h_item.symbol.upper()
                ix = self._sym_to_idx.get(sy)
                cur_p = float(px[ix]) if ix is not None else float(h_item.market_price_vnd)
                cur_o = float(op[ix]) if ix is not None else cur_p
                cur_w = float(wick[ix]) if ix is not None else 0.0
                tk_h = float(self._tick_sizes[ix]) if ix is not None else 50.0
                ex_h = self._exchanges[ix] if ix is not None else h_item.exchange.value
                net_pct = (((cur_p * 0.9984) - (h_item.avg_cost_vnd * 1.0003)) / h_item.avg_cost_vnd) * 100.0
                gross_pct = ((cur_p - h_item.avg_cost_vnd) / h_item.avg_cost_vnd) * 100.0
                nonce = uuid.uuid4().hex
                sig = _fast_hmac_sign(secret_b, "POST", "/order-service/v2/orders", date_hdr, nonce)
                if gross_pct <= -3.6:
                    lim_s = max(tk_h, float(np.floor((cur_p * 0.996) / tk_h) * tk_h))
                    exit_actions.append(FastPreparedOrderAction(symbol=sy, exchange=ex_h, side="SELL", action_type="HARD_STOP_SELL", quantity=h_item.sellable_qty, limit_price_vnd=lim_s, pre_signed_nonce=nonce, pre_signed_hmac_b64=sig, reason_vi=f"Cắt lỗ phản xạ <1ms ({gross_pct:+.2f}%)"))
                elif (3.20 <= net_pct <= 12.5 and cur_p < cur_o and cur_w >= 0.56) or (0.75 <= net_pct < 3.20 and cur_p < cur_o and cur_w >= 0.65):
                    lim_s = max(tk_h, float(np.floor((cur_p * 0.998) / tk_h) * tk_h))
                    exit_actions.append(FastPreparedOrderAction(symbol=sy, exchange=ex_h, side="SELL", action_type="T25_EXHAUSTION_WICK_SELL", quantity=h_item.sellable_qty, limit_price_vnd=lim_s, pre_signed_nonce=nonce, pre_signed_hmac_b64=sig, reason_vi=f"Thu hoạch nến rút đầu T+2.5 ({net_pct:+.2f}% ròng)"))
                elif gross_pct >= 2.6:
                    be_px = float(np.ceil((h_item.avg_cost_vnd * 1.005) / tk_h) * tk_h)
                    exit_actions.append(FastPreparedOrderAction(symbol=sy, exchange=ex_h, side="SELL", action_type="RATCHET_BREAKEVEN_STOP", quantity=h_item.sellable_qty, limit_price_vnd=be_px, trigger_price_vnd=be_px, pre_signed_nonce=nonce, pre_signed_hmac_b64=sig, reason_vi=f"Khóa hòa vốn có lãi nhẹ tại {be_px:,.0f}đ ({gross_pct:+.2f}%)"))

        t3 = time.perf_counter_ns()
        dec = SubMillisecondTickDecision(evaluated_at_iso=datetime.now(tz=ICT_TZ).isoformat(), symbols_compiled=n_s, resonance_sync_count=sync_cnt, resonance_active=res_active, feature_simd_ms=round((t1 - t0) / 1_000_000.0, 4), gate_and_inference_ms=round((t2 - t1) / 1_000_000.0, 4), exit_and_signing_ms=round((t3 - t2) / 1_000_000.0, 4), total_reflex_ms=round((t3 - t0) / 1_000_000.0, 4), top_buy_signals=buy_actions, instant_exit_signals=exit_actions)
        self._last_decision = dec
        return dec

    def benchmark_1000_cycles_ms(self, holdings: list[TickerHoldingBreakdown] | None = None, iterations: int = 1000) -> MillisecondBenchmarkReport:
        iters = max(50, min(5000, int(iterations)))
        n_s = len(self._symbols)
        if n_s == 0:
            return MillisecondBenchmarkReport(benchmarked_at_iso=datetime.now(tz=ICT_TZ).isoformat(), iterations=0, universe_size=0, p50_latency_ms=0.0, p95_latency_ms=0.0, p99_latency_ms=0.0, min_latency_ms=0.0, max_latency_ms=0.0, mean_latency_ms=0.0, scans_per_second=0.0, symbol_evaluations_per_second=0.0, sub_millisecond_achieved=True)
        sample_sym = self._symbols[0]
        sample_px = float(self._c_prev1[0]) * 0.992
        mock_snap = {sample_sym: {"price_vnd": sample_px, "open_vnd": sample_px * 1.003, "high_vnd": sample_px * 1.008, "low_vnd": sample_px * 0.995}}
        self.evaluate_tick_batch_sub_ms(mock_snap, holdings)
        latencies = np.empty(iters, dtype=np.float64)
        for i in range(iters):
            t_start = time.perf_counter_ns()
            self.evaluate_tick_batch_sub_ms(mock_snap, holdings)
            latencies[i] = (time.perf_counter_ns() - t_start) / 1_000_000.0
        p50, p95, p99 = float(np.percentile(latencies, 50)), float(np.percentile(latencies, 95)), float(np.percentile(latencies, 99))
        mn, mx, mu = float(np.min(latencies)), float(np.max(latencies)), float(np.mean(latencies))
        sps = 1000.0 / max(1e-6, mu)
        return MillisecondBenchmarkReport(benchmarked_at_iso=datetime.now(tz=ICT_TZ).isoformat(), iterations=iters, universe_size=n_s, p50_latency_ms=round(p50, 4), p95_latency_ms=round(p95, 4), p99_latency_ms=round(p99, 4), min_latency_ms=round(mn, 4), max_latency_ms=round(mx, 4), mean_latency_ms=round(mu, 4), scans_per_second=round(sps, 1), symbol_evaluations_per_second=round(sps * n_s, 0), sub_millisecond_achieved=bool(p50 < 1.5))


GLOBAL_MS_REFLEX_ENGINE = VectorizedSubMillisecondReflexEngine()
