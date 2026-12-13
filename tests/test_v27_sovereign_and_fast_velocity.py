from collections import deque
import time
from pathlib import Path

from fastapi.testclient import TestClient
import numpy as np
import pandas as pd
import pytest

from backend.ai.llm_router import MultiProviderLLMRouter
from backend.ai.schemas import SanitizedMarketDossier
from backend.ai.sovereign_blackboard import (
    SovereignCIOBlackboard,
    SovereignMasterPayload,
    SovereignPositionDirective,
    SovereignSymbolDirective,
    apply_bounded_bayesian_log_odds,
)
from backend.brokers.dnse.live_holding_watcher import evaluate_holding_live_trajectory
from backend.config import Settings
from backend.core.auth import compute_sovereign_hmac
from backend.core.database import SQLiteStateStore
from backend.core.models import Exchange, TickerHoldingBreakdown
from backend.data.vnstock_service import generate_deterministic_test_ohlcv
from backend.main import create_app
from backend.quant.pillars.fast_velocity_sniper import (
    evaluate_fast_t25_velocity_burst,
    evaluate_intraday_t0_cushion_opportunity,
    should_fast_recycle_stagnant_t3_holding,
)


def test_sovereign_blackboard_persistence_and_bayesian_bounds(tmp_path: Path) -> None:
    store = SQLiteStateStore(tmp_path / "v27_bb.sqlite3", initial_cash_vnd=10_000_000.0)
    bb = SovereignCIOBlackboard()
    payload = SovereignMasterPayload(
        favored_sectors=["Technology", "Banking"],
        market_posture_note_vi="Ưu tiên gồng lãi FPT và săn nổ Vol T+2.5",
        symbol_directives=[
            SovereignSymbolDirective(
                symbol="FPT",
                verdict="APPROVE",
                delta_ai=0.22,
                fast_velocity_boost=1.25,
                thesis_vi="Dòng tiền khối ngoại + IT xuất khẩu dẫn sóng",
            ),
            SovereignSymbolDirective(
                symbol="NVL",
                verdict="APPROVE",
                hard_veto=True,
                delta_ai=0.10,
                thesis_vi="Khóa cứng tránh rủi ro trái phiếu",
            ),
        ],
        position_directives=[
            SovereignPositionDirective(
                symbol="FPT",
                action="HOLD_RUNNER",
                ratchet_stop_vnd=45_800.0,
                enable_t0_intraday_cushion=True,
                reason_vi="Khóa lãi ròng bảo vệ thành quả trước giờ hàng về chiều Thứ Hai",
            )
        ],
    )
    applied = bb.apply_master_payload(payload, state_store=store)
    assert applied.symbol_directives["NVL"].verdict == "VETO"
    assert applied.symbol_directives["FPT"].delta_ai == 0.22

    bb_reloaded = SovereignCIOBlackboard()
    fpt_dir = bb_reloaded.get_symbol_directive("fpt", state_store=store)
    assert fpt_dir is not None
    assert fpt_dir.provider_used == "ANTIGRAVITY_CARBON_4_HIGH"
    fpt_pos = bb_reloaded.get_position_directive("FPT", state_store=store)
    assert fpt_pos is not None
    assert fpt_pos.ratchet_stop_vnd == 45_800.0

    p_up = apply_bounded_bayesian_log_odds(0.65, 0.25, hard_veto=False)
    assert 0.65 < p_up < 0.76
    p_veto = apply_bounded_bayesian_log_odds(0.80, 0.25, hard_veto=True)
    assert p_veto <= 0.05


def test_fast_t25_velocity_t0_cushion_and_t3_recycle() -> None:
    df = generate_deterministic_test_ohlcv("FPT", bars=60, start_price_vnd=42_000.0, seed=101)
    df.loc[df.index[-1], "close"] = float(df["high"].iloc[-5:].max()) * 1.022
    df.loc[df.index[-1], "high"] = float(df.loc[df.index[-1], "close"]) * 1.003
    df.loc[df.index[-1], "low"] = float(df.loc[df.index[-1], "close"]) * 0.975
    df.loc[df.index[-1], "volume"] = float(df["volume"].iloc[-21:-1].mean()) * 2.1

    holding_settled = TickerHoldingBreakdown(
        symbol="FPT",
        exchange=Exchange.HOSE,
        total_qty=100,
        sellable_qty=100,
        pending_t0_qty=0,
        pending_t1_qty=0,
        pending_t2_qty=0,
        avg_cost_vnd=44_669.0,
        market_price_vnd=46_200.0,
        market_value_vnd=4_620_000.0,
        unrealized_pnl_vnd=153_100.0,
        unrealized_pnl_pct=0.0342,
    )
    prof = evaluate_fast_t25_velocity_burst(
        symbol="FPT",
        exchange=Exchange.HOSE,
        asset_kind="EQUITY",
        df=df,
        rt_snap={"price_vnd": float(df["close"].iloc[-1]), "foreign_net_vnd": 8_500_000_000.0},
        net_upside_pct=8.5,
        holdings=[holding_settled],
    )
    assert prof.burst_active is True
    assert prof.t0_cushion_eligible is True
    assert prof.velocity_kelly_mult > 1.25

    t0_sig = evaluate_intraday_t0_cushion_opportunity(
        holding=holding_settled,
        df=df,
        rt_snap={
            "price_vnd": 46_000.0,
            "ref_vnd": 46_800.0,
            "vwap_vnd": 46_050.0,
            "high_vnd": 46_900.0,
            "low_vnd": 45_650.0,
            "best_bid_1_vol": 45_000.0,
            "best_ask_1_vol": 20_000.0,
        },
        available_cash_vnd=5_200_000.0,
    )
    assert t0_sig.should_buy_dip_t0 is True
    assert t0_sig.cushion_qty == 100
    assert t0_sig.intraday_harvest_price_vnd > t0_sig.dip_entry_price_vnd

    flat_dates = pd.bdate_range("2026-10-01", periods=30)
    flat_px = np.full(30, 25_000.0)
    flat_df = pd.DataFrame(
        {
            "ts": flat_dates,
            "open": flat_px,
            "high": flat_px * 1.004,
            "low": flat_px * 0.996,
            "close": flat_px,
            "volume": np.concatenate([np.full(29, 2_000_000.0), np.array([950_000.0])]),
        }
    )
    rec_ok, rec_msg = should_fast_recycle_stagnant_t3_holding(
        days_held=3,
        unrealized_pnl_pct_frac=0.002,
        df=flat_df,
        top_candidate_g_star_pct=0.52,
        top_candidate_burst_active=True,
    )
    assert rec_ok is True
    assert "FAST_T3_VELOCITY_RECYCLE" in rec_msg

    now_s = time.time()
    ticks = deque([(now_s - 60.0, 47_600.0), (now_s - 12.0, 47_100.0), (now_s, 46_200.0)])
    pulse_rev = evaluate_holding_live_trajectory(
        holding=holding_settled,
        snap={
            "price_vnd": 46_200.0,
            "high_vnd": 47_800.0,
            "vwap_vnd": 46_900.0,
            "best_bid_1_vol": 8_000.0,
            "best_ask_1_vol": 35_000.0,
        },
        tick_history=ticks,
        peak_price_seen=47_800.0,
    )
    assert pulse_rev.trajectory_state == "DROPPING_REVERSAL"
    assert pulse_rev.action_recommendation == "PROTECT_PROFIT_SELL_NOW"


@pytest.mark.asyncio
async def test_gemini_decision1_and_sovereign_hmac_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = Settings(
        duckdb_path=str(tmp_path / "v27_api.duckdb"),
        sqlite_path=str(tmp_path / "v27_api.sqlite3"),
        app_access_password="cloud_gate_secret_pwd",
        dnse_api_key="dnse_pub_test",
        dnse_api_secret="dnse_hmac_secret_2026",
        gemini_api_key="AIzaFakeTestKeyForMocking123456789",
        live_trading_enabled=False,
        default_universe=["FPT", "SSI"],
    )
    router_llm = MultiProviderLLMRouter(cfg)

    class FakeResp:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {
                "answers": {
                    "structural_veto_event": {"noul": 0.018, "confidence": 0.98, "type": "noul"},
                    "bull_trap_risk": {"noul": 0.12, "confidence": 0.89, "type": "noul"},
                    "t25_fast_explosion": {"noul": 0.86, "confidence": 0.91, "type": "noul"},
                }
            }

    class FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, url: str, headers: dict[str, str], json: dict[str, object]) -> FakeResp:
            assert "/v1beta/decisions" in url
            assert json["model"] == "gemini-decision-1"
            return FakeResp()

    monkeypatch.setattr("backend.ai.llm_router.httpx.AsyncClient", FakeClient)
    dossier = SanitizedMarketDossier(
        symbol="FPT",
        exchange="HOSE",
        company_name="FPT Corp",
        sector="Technology",
        current_price_vnd=46_800.0,
        conviction_score=84.0,
        ml_probability=0.76,
        deterministic_score=82.0,
        trend_alignment_state="Stage 2 Uptrend",
        relative_volume_ratio=1.85,
        atr_stop_loss_vnd=44_200.0,
        take_profit_vnd=51_500.0,
        risk_reward_ratio=2.4,
        rsi_14=61.0,
        vnindex_breadth_state="Bullish",
        factor_highlights=["RelVol 1.85x"],
        recent_news=[],
    )
    cal = await router_llm.query_gemini_decision_1(dossier)
    assert cal is not None
    assert cal["t25_fast_explosion"]["p_yes"] == 0.86
    assert cal["structural_veto_event"]["p_yes"] == 0.018

    app = create_app(cfg, seed_on_startup=False)
    with TestClient(app) as client:
        unauth = client.get("/api/v27/sovereign-brief")
        assert unauth.status_code == 401

        ts_str = str(int(time.time()))
        sig_post = compute_sovereign_hmac(cfg.dnse_api_secret, ts_str, "POST", "/api/v27/sovereign-directive")
        dir_resp = client.post(
            "/api/v27/sovereign-directive",
            headers={"X-Sovereign-Ts": ts_str, "X-Sovereign-Sig": sig_post},
            json={
                "favored_sectors": ["Technology"],
                "market_posture_note_vi": "Antigravity Carbon 4 High Lead",
                "position_directives": [
                    {
                        "symbol": "FPT",
                        "action": "HOLD_RUNNER",
                        "ratchet_stop_vnd": 45_800.0,
                        "enable_t0_intraday_cushion": True,
                        "reason_vi": "Giữ trọn sóng FPT mở khóa chiều Thứ Hai",
                    }
                ],
            },
        )
        assert dir_resp.status_code == 200
        assert dir_resp.json()["status"] == "APPLIED"

        sig_get = compute_sovereign_hmac(cfg.dnse_api_secret, ts_str, "GET", "/api/v27/sovereign-brief")
        brief_resp = client.get(
            "/api/v27/sovereign-brief",
            headers={"X-Sovereign-Ts": ts_str, "X-Sovereign-Sig": sig_get},
        )
        assert brief_resp.status_code == 200
        bb_out = brief_resp.json()["sovereign_blackboard"]
        assert bb_out["provider_id"] == "ANTIGRAVITY_CARBON_4_HIGH"
        assert bb_out["position_directives"]["FPT"]["ratchet_stop_vnd"] == 45_800.0
