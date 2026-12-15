from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.core.models import Exchange
from backend.core.vn_rules import ICT_TZ
from backend.data.vnstock_service import generate_deterministic_test_ohlcv
from backend.main import create_app


def test_500k_micro_budget_world_masters_autopilot_and_sell_advisor(tmp_path: Path) -> None:
    settings = Settings(
        duckdb_path=str(tmp_path / "brain_ohlcv.duckdb"),
        sqlite_path=str(tmp_path / "brain_state.sqlite3"),
        initial_cash_vnd=1_000_000_000.0,
        live_trading_enabled=False,
        default_universe=["HPG", "SSI", "SHB", "FPT"],
        max_single_position_weight_pct=0.90,
        max_total_exposure_pct=0.95,
    )
    app = create_app(settings, seed_on_startup=False)
    container = app.state.container

    prices = {"HPG": 20_400.0, "SSI": 19_800.0, "SHB": 11_200.0, "FPT": 85_500.0}
    for idx, (sym, start_px) in enumerate(prices.items()):
        df = generate_deterministic_test_ohlcv(sym, bars=220, start_price_vnd=start_px, seed=50 + idx)
        container.duckdb_store.upsert_dataframe(df, sym, Exchange.HOSE, "1D")
    vni = generate_deterministic_test_ohlcv("VNINDEX", bars=220, start_price_vnd=1_290.0, seed=90)
    container.duckdb_store.upsert_dataframe(vni, "VNINDEX", Exchange.HOSE, "1D")

    with TestClient(app) as client:
        res1 = client.post(
            "/api/advisor/decide",
            json={
                "symbol": "HPG",
                "budget_vnd": 500_000.0,
                "risk_profile": "CAN_BANG",
                "allow_odd_lot": True,
                "timeframe": "1D",
            },
        )
        assert res1.status_code == 200
        dec1 = res1.json()["decision"]
        assert dec1["budget_vnd"] == 500_000.0
        assert dec1["world_knowledge"]["total_masters"] == 160
        assert len(dec1["world_knowledge"]["master_votes"]) == 160
        assert len(dec1["world_knowledge"]["school_summaries"]) == 10
        total_wt = sum(v["weight"] for v in dec1["world_knowledge"]["master_votes"])
        assert abs(total_wt - 1.0) < 1e-6
        assert dec1["math_report"]["total_formulas"] == 148
        assert len(dec1["math_report"]["formulas"]) == 148
        assert len(dec1["math_report"]["domain_summaries"]) == 11
        assert dec1["winrate_calibration"] is not None
        assert 20.0 <= dec1["winrate_calibration"]["bayesian_win_rate_pct"] <= 95.0
        assert dec1["alpha_500"] is not None
        assert dec1["alpha_500"]["total_ecosystem_count"] == 500
        assert dec1["alpha_500"]["institutional_alphas_count"] == 192
        assert dec1["alpha_500"]["active_ic_verified_count"] > 0
        assert dec1["panel_ml"] is not None
        assert dec1["monte_carlo"] is not None
        assert dec1["monte_carlo"]["paths_simulated"] == 1000
        assert dec1["bandit_memory"] is not None
        ml_st = client.get("/api/ml/panel-status")
        assert ml_st.status_code == 200
        v13_cmp = client.get("/api/v13/compass")
        assert v13_cmp.status_code == 200
        v14_bb = client.get("/api/v14/barbell?budget_vnd=200000")
        assert v14_bb.status_code == 200
        bb_json = v14_bb.json()["barbell"]
        assert abs((bb_json["moonshot_target_pct"] + bb_json["rocket_target_pct"] + bb_json["reserve_target_pct"]) - 100.0) < 0.5
        assert bb_json["moonshot_sleeve"]["expected_gain_pct"] >= 50.0
        assert bb_json["rocket_sleeve"]["expected_gain_pct"] >= 10.0
        assert 3.0 <= bb_json["reserve_sleeve"]["expected_gain_pct"] <= 8.0
        assert bb_json["ai_residual_cash_plan"] is not None
        assert len(bb_json["ai_residual_cash_plan"]["optimal_legs"]) >= 1
        v16_camp = client.get("/api/v16/campaign?budget_vnd=300000")
        assert v16_camp.status_code == 200
        camp_json = v16_camp.json()["campaign"]
        assert camp_json["target_net_profit_vnd"] == 1_000_000.0
        assert len(camp_json["milestones"]) == 4
        assert camp_json["cw_sniper_report"]["passed_safety_cws"] >= 1
        assert 15.0 <= dec1["confluence_win_prob_pct"] <= 96.0

        aggr_res = client.post(
            "/api/advisor/decide",
            json={
                "symbol": "HPG",
                "budget_vnd": 200_000.0,
                "risk_profile": "SAN_SONG_MANH_BAO",
                "allow_odd_lot": True,
                "timeframe": "1D",
            },
        )
        assert aggr_res.status_code == 200
        aggr_dec = aggr_res.json()["decision"]
        assert aggr_dec["stop_loss_vnd"] >= aggr_dec["recommended_entry_vnd"] * 0.935
        assert dec1["parallel_workers_used"] >= 2
        assert dec1["world_knowledge"]["weinstein_stage"] in (1, 2, 3, 4)
        assert len(dec1["entrade_steps_vi"]) >= 3
        assert dec1["preview_shares_if_triggered"] >= 1
        assert dec1["preview_shares_if_triggered"] < 100

        sniper_res = client.post(
            "/api/advisor/decide",
            json={
                "symbol": "HPG",
                "budget_vnd": 500_000.0,
                "risk_profile": "BAN_TIA_XAC_SUAT_CAO",
                "allow_odd_lot": True,
                "timeframe": "1D",
            },
        )
        assert sniper_res.status_code == 200
        sniper_dec = sniper_res.json()["decision"]
        assert sniper_dec["risk_profile"] == "BAN_TIA_XAC_SUAT_CAO"
        assert sniper_dec["verdict_code"] in ("MUA_NGAY", "CHO_THEM", "KHONG_MUA")

        auto_res = client.post(
            "/api/advisor/autopilot",
            json={
                "budget_vnd": 500_000.0,
                "risk_profile": "CAN_BANG",
                "allow_odd_lot": True,
            },
        )
        assert auto_res.status_code == 200
        auto_plan = auto_res.json()["plan"]
        assert auto_plan["best_pick"]["symbol"] in ("HPG", "SSI", "SHB", "FPT")
        assert len(auto_plan["watchlist_candidates"]) >= 1
        assert auto_plan["barbell_plan"] is not None
        assert auto_plan["barbell_plan"]["moonshot_sleeve"]["expected_gain_pct"] >= 50.0
        assert auto_plan["barbell_plan"]["ai_residual_cash_plan"] is not None
        assert auto_plan["campaign_1m"] is not None
        assert auto_plan["campaign_1m"]["all_weather_report"] is not None
        assert auto_plan["campaign_1m"]["target_profit_per_t25_turn_vnd"] > 0
        assert len(auto_plan["campaign_1m"]["scale_up_roadmap_vi"]) >= 3

        camp_res = client.get("/api/v16/campaign?budget_vnd=300000&allow_network_cw=false")
        assert camp_res.status_code == 200
        camp_json = camp_res.json()["campaign"]
        assert camp_json["all_weather_report"]["weather_code"] in (
            "SEASON_1_BULL_BREAKOUT",
            "SEASON_2_SIDEWAYS_ROTATION",
            "SEASON_3_RED_MEAN_REVERSION",
            "SEASON_4_PANIC_V_BOUNCE",
        )
        assert len(camp_json["scale_up_roadmap_vi"]) >= 3
        assert camp_json["house_shield"]["month1_challenge_target_pct"] == 200.0
        assert camp_json["house_shield"]["active_gear_code"] == "GEAR1_MICRO_TURBO_200PCT"
        assert len(camp_json["house_shield"]["house_scenarios"]) >= 4

        vault_res = client.get("/api/v16/campaign?budget_vnd=400000000&allow_network_cw=false")
        assert vault_res.status_code == 200
        vault_json = vault_res.json()["campaign"]
        assert vault_json["house_shield"]["active_gear_code"] == "GEAR4_HOUSE_VAULT_SHIELD"
        assert vault_json["house_shield"]["max_cw_allocation_pct"] == 0.0
        assert vault_json["auto_cw_booster_authorized"] is False

        goal_get = client.get("/api/autobot/goal")
        assert goal_get.status_code == 200
        assert goal_get.json()["goal_mode"] == "AUTO_MAX_COMPOUND_NEXUS"

        goal_set = client.post("/api/autobot/goal", json={"goal_mode": "AUTO_TURBO_200PCT_MONTH1"})
        assert goal_set.status_code == 200
        assert goal_set.json()["autobot"]["goal_mode"] == "AUTO_TURBO_200PCT_MONTH1"
        assert goal_set.json()["autobot"]["interval_seconds"] == 15

        apex_res = client.get("/api/apex/telemetry?allow_network=false")
        assert apex_res.status_code == 200
        apex_tel = apex_res.json()["apex_telemetry"]
        assert apex_tel["failover_ready"] is True
        assert "CW_BLACK_SCHOLES" in apex_tel["meta_rl_engine_weights"]
        assert camp_json["cw_sniper_report"]["watchlist"][0]["implied_vol_pct"] > 0

        v22_res = client.get("/api/v22/topup-advisor")
        assert v22_res.status_code == 200
        v22_bundle = v22_res.json()["bundle"]
        assert v22_bundle["calibration_1000"]["cases_scanned"] >= 1
        assert v22_bundle["calibration_1000"]["sniper_gate_win_rate_pct"] > 0
        assert v22_bundle["topup_plan"]["urgency_code"] in (
            "DIAMOND_TOPUP_NOW",
            "GOLD_OPTIONAL_TOPUP",
            "HOLD_NO_TOPUP",
        )
        if v22_bundle["topup_plan"]["should_topup_now"]:
            assert v22_bundle["topup_plan"]["max_topup_vnd"] >= v22_bundle["topup_plan"]["min_topup_vnd"]

        sell_unsettled = client.post(
            "/api/advisor/sell-check",
            json={"symbol": "HPG", "buy_price_vnd": 20_000.0, "quantity": 20, "days_held": 1},
        ).json()["advice"]
        assert sell_unsettled["action_code"] == "CHO_HANG_VE_T25"
        assert sell_unsettled["settled_t25"] is False

        sell_cut = client.post(
            "/api/advisor/sell-check",
            json={"symbol": "HPG", "buy_price_vnd": 80_000.0, "quantity": 10, "days_held": 5},
        ).json()["advice"]
        assert sell_cut["action_code"] == "CAT_LO_NGAY"

        wave_res = client.post(
            "/api/replay/control",
            json={"action": "jump_wave", "symbol": "HPG", "timeframe": "1D"},
        ).json()["replay"]
        assert wave_res["symbol"] == "HPG"
        assert wave_res["paused"] is True
        client.post("/api/replay/control", json={"action": "stop"})

        reset_res = client.post(
            "/api/account/reset",
            json={"initial_cash_vnd": 500_000.0, "allow_odd_lot": True},
        ).json()
        assert reset_res["portfolio"]["cash_vnd"] == 500_000.0

        odd_qty = min(15, dec1["preview_shares_if_triggered"])
        ord_res = client.post(
            "/api/orders",
            json={
                "symbol": "HPG",
                "side": "BUY",
                "quantity": odd_qty,
                "price_vnd": dec1["recommended_entry_vnd"],
                "stop_loss_vnd": dec1["stop_loss_vnd"],
                "take_profit_vnd": dec1["take_profit_vnd"],
                "allow_odd_lot": True,
            },
        ).json()
        assert ord_res["order"]["status"] == "FILLED"

        auto_with_holding = client.post(
            "/api/advisor/autopilot",
            json={"budget_vnd": 500_000.0, "risk_profile": "CAN_BANG", "allow_odd_lot": True},
        ).json()["plan"]
        assert len(auto_with_holding["holding_sell_advices"]) == 1

        future_check = container.paper_broker.settlement_book.get_holding_breakdown(
            "HPG",
            as_of=datetime.now(tz=ICT_TZ) + timedelta(days=7),
        )
        assert future_check.sellable_qty == odd_qty
