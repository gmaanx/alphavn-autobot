from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.core.models import Exchange
from backend.data.vnstock_service import generate_deterministic_test_ohlcv
from backend.main import create_app


def test_end_to_end_replay_semi_and_full_auto_loop(tmp_path: Path) -> None:
    settings = Settings(
        duckdb_path=str(tmp_path / "e2e_ohlcv.duckdb"),
        sqlite_path=str(tmp_path / "e2e_state.sqlite3"),
        initial_cash_vnd=1_000_000_000.0,
        execution_mode="FULL_AUTO",
        ai_conviction_threshold=65.0,
        ai_veto_blocks_auto_execution=True,
        live_trading_enabled=False,
        default_universe=["FPT", "VCB", "SSI"],
    )
    app = create_app(settings, seed_on_startup=False)
    container = app.state.container

    for idx, sym in enumerate(["FPT", "VCB", "SSI"]):
        df = generate_deterministic_test_ohlcv(sym, bars=240, start_price_vnd=60_000.0 + idx * 15_000.0, seed=100 + idx)
        container.duckdb_store.upsert_dataframe(df, sym, Exchange.HOSE, "1D")
    vni = generate_deterministic_test_ohlcv("VNINDEX", bars=240, start_price_vnd=1_280.0, seed=777)
    container.duckdb_store.upsert_dataframe(vni, "VNINDEX", Exchange.HOSE, "1D")

    container.risk_manager.config.min_conviction_score = 45.0

    with TestClient(app) as client:
        with client.websocket_connect("/ws/stream") as ws:
            initial = ws.receive_json()
            assert initial["type"] == "snapshot"

            load_res = client.post(
                "/api/replay/control",
                json={"action": "load", "symbol": "FPT", "timeframe": "1D"},
            ).json()
            assert load_res["replay"]["symbol"] == "FPT"
            start_cursor = load_res["replay"]["cursor_index"]

            received_ticks = 0
            for _ in range(10):
                step_resp = client.post("/api/replay/control", json={"action": "step"})
                assert step_resp.status_code == 200
                msg = ws.receive_json()
                while msg["type"] != "replay_tick":
                    msg = ws.receive_json()
                received_ticks += 1
                assert msg["data"]["bar"]["symbol"] == "FPT"
                assert "signal" in msg["data"]
                assert "portfolio" in msg["data"]

            assert received_ticks == 10
            end_status = client.get("/api/replay/status").json()["replay"]
            assert end_status["cursor_index"] == start_cursor + 10

            port_res = client.get("/api/portfolio").json()["portfolio"]
            assert port_res["nav_vnd"] > 0

            orders_res = client.get("/api/orders").json()["orders"]
            if orders_res:
                first_fill = orders_res[0]
                assert first_fill["quantity"] % 100 == 0
                assert first_fill["fee_vnd"] > 0
