from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from backend.ai.context_builder import sanitize_outbound_payload
from backend.ai.llm_router import normalize_gemini_model_name
from backend.brokers.dnse_adapter import (
    DNSELightSpeedAdapter,
    compute_dnse_hmac_signature,
    compute_dnse_openapi_signature,
    normalize_dnse_base_url,
)
from backend.config import Settings
from backend.core.models import Exchange, OrderRequest, OrderSide, OrderStatus, OrderType
from backend.core.vn_rules import ICT_TZ
from backend.data.vnstock_service import generate_deterministic_test_ohlcv
from backend.main import create_app


def _make_test_settings(tmp_path: Path) -> Settings:
    return Settings(
        duckdb_path=str(tmp_path / "test_p3.duckdb"),
        sqlite_path=str(tmp_path / "test_p3.sqlite3"),
        initial_cash_vnd=1_000_000_000.0,
        execution_mode="SEMI_AUTO",
        live_trading_enabled=False,
        gemini_api_key="",
        groq_api_key="",
        openrouter_api_key="",
        nvidia_api_key="",
        ntfy_topic_url="",
        default_universe=["FPT", "SSI"],
    )


def test_ai_payload_sanitizer_and_gemini_model_upgrade() -> None:
    assert normalize_gemini_model_name("gemini-2.5-flash") == "gemini-4-hydrogen"
    assert normalize_gemini_model_name("gemini-2.5-pro") == "gemini-4-hydrogen"
    assert normalize_gemini_model_name("gemini-4-hydrogen") == "gemini-4-hydrogen"

    dirty_payload = {
        "symbol": "FPT",
        "conviction_score": 82.5,
        "dnse_api_key": "SECRET123",
        "dnse_api_secret": "TOPSECRET",
        "trading_token": "TOK_8H_SECRET",
        "custody_code": "064C000000",
        "account_no": "000123456",
        "cash_vnd": 950_000_000.0,
        "nav_vnd": 1_000_000_000.0,
        "note": "Leak attempt AIzaSyDummyTokenValue1234567890ABCD in text",
    }
    cleaned = sanitize_outbound_payload(dirty_payload)
    assert "dnse_api_key" not in cleaned
    assert "dnse_api_secret" not in cleaned
    assert "trading_token" not in cleaned
    assert "custody_code" not in cleaned
    assert "account_no" not in cleaned
    assert "cash_vnd" not in cleaned
    assert "nav_vnd" not in cleaned
    assert "[REDACTED]" in cleaned["note"]
    assert cleaned["symbol"] == "FPT"


@pytest.mark.asyncio
async def test_dnse_lightspeed_hmac_and_hard_safety_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert normalize_dnse_base_url("https://services.entrade.com.vn") == "https://openapi.dnse.com.vn"
    assert normalize_dnse_base_url("") == "https://openapi.dnse.com.vn"

    settings = _make_test_settings(tmp_path).model_copy(
        update={
            "dnse_api_key": "pub_key_demo",
            "dnse_api_secret": "sec_key_demo",
            "dnse_account_no": "",
            "live_trading_enabled": False,
        }
    )
    adapter = DNSELightSpeedAdapter(settings)
    fixed_date = "Wed, 25 Nov 2026 10:00:00 GMT"
    headers, body_str = adapter.build_signed_headers(
        method="POST",
        path="/accounts/001/orders?marketType=STOCK&orderCategory=NORMAL",
        body_payload={"symbol": "SHB", "quantity": 15},
        date_str=fixed_date,
        nonce="fixed_nonce_hex",
    )
    expected_openapi_sig = compute_dnse_openapi_signature(
        api_key="pub_key_demo",
        api_secret="sec_key_demo",
        method="POST",
        path="/accounts/001/orders?marketType=STOCK&orderCategory=NORMAL",
        date_str=fixed_date,
        nonce="fixed_nonce_hex",
    )
    assert headers["X-Signature"] == expected_openapi_sig
    assert headers["x-api-key"] == "pub_key_demo"
    assert headers["version"] == "2026-07-23"
    assert '"symbol":"SHB"' in body_str
    assert compute_dnse_hmac_signature("POST", "/p", "1", "n", "", "s")

    with pytest.raises(PermissionError):
        adapter.assert_live_trading_unlocked()

    locked_order = await adapter.submit_order(
        OrderRequest(
            symbol="FPT",
            exchange=Exchange.HOSE,
            side=OrderSide.BUY,
            order_type=OrderType.LO,
            quantity=100,
            price_vnd=85_000.0,
        )
    )
    assert locked_order.status == OrderStatus.REJECTED
    assert "LIVE_TRADING_ENABLED=false" in locked_order.reason

    live_settings = settings.model_copy(
        update={
            "live_trading_enabled": True,
            "max_single_position_weight_pct": 0.90,
            "max_total_exposure_pct": 0.95,
        }
    )
    live_app = create_app(live_settings, seed_on_startup=False)
    live_container = live_app.state.container
    captured_posts: list[tuple[str, dict[str, object] | None, bool]] = []

    async def fake_dnse_request(
        method: str,
        path_with_query: str,
        body_payload: dict[str, object] | None = None,
        include_trading_token: bool = False,
    ) -> object:
        if method == "GET" and path_with_query == "/accounts":
            return {
                "name": "Test Investor",
                "custodyCode": "064CTEST99",
                "accounts": [{"id": "0009998888", "dealAccount": True, "derivativeAccount": False}],
            }
        if method == "GET" and "/balances" in path_with_query:
            return {"stock": {"totalCash": 200_000, "availableCash": 200_000, "orderSecured": 0, "totalDebt": 0}}
        if method == "GET" and "/positions" in path_with_query:
            return {"positions": []}
        if method == "GET" and "orderCategory=STOP" in path_with_query:
            return {
                "orders": [
                    {
                        "id": "STOP-7711",
                        "symbol": "SHB",
                        "side": "NS",
                        "quantity": 15,
                        "stopPrice": 10600,
                        "price": 10500,
                        "conditionOperator": "<=",
                        "orderStatus": "new",
                        "durationDateTime": "2026-12-15T14:30:00.000+07:00",
                    }
                ]
            }
        if method == "GET" and "/orders?" in path_with_query:
            return {"orders": []}
        if method == "GET" and "/loan-packages" in path_with_query:
            return {
                "loanPackages": [
                    {"id": 1769, "initialRate": 0.5, "name": "Margin 50%"},
                    {"id": 1775, "initialRate": 1.0, "name": "GD Tiền mặt"},
                ]
            }
        if method == "GET" and "/secdef" in path_with_query:
            return {"symbol": "SHB", "basicPrice": 11.2, "ceilingPrice": 11.95, "floorPrice": 10.45}
        if method == "POST" and path_with_query == "/registration/trading-token":
            return {"trading-token": "mock_live_trading_token_8h"}
        if method == "POST" and "/orders?" in path_with_query:
            captured_posts.append((path_with_query, body_payload, include_trading_token))
            if "orderCategory=STOP" in path_with_query:
                return {"id": "STOP-7711", "orderStatus": "new", "symbol": "SHB"}
            return {"id": "88991", "orderStatus": "New", "symbol": "SHB", "price": 11200, "quantity": 15}
        if method == "DELETE" and "/orders/STOP-7711" in path_with_query:
            return {"id": "STOP-7711", "orderStatus": "cancelled"}
        if method == "DELETE" and "/orders/88991" in path_with_query:
            return {"id": "88991", "orderStatus": "PendingCancel"}
        return {}

    monkeypatch.setattr(live_container.dnse_adapter, "_request_dnse", fake_dnse_request)

    with TestClient(live_app) as client:
        st_resp = client.get("/api/dnse/status?force=true").json()
        assert st_resp["broker_mode"] == "DNSE_LIGHTSPEED_V2"
        assert st_resp["dnse"]["account_no"] == "0009998888"
        assert st_resp["dnse"]["available_cash_vnd"] == 200_000.0
        assert st_resp["dnse"]["trading_token_active"] is False

        pre_otp_ord = client.post(
            "/api/orders",
            json={"symbol": "SHB", "side": "BUY", "quantity": 15, "price_vnd": 11_200.0, "allow_odd_lot": True},
        ).json()
        assert pre_otp_ord["order"]["status"] == "REJECTED"
        assert "OTP" in pre_otp_ord["order"]["reason"]

        otp_ok = client.post(
            "/api/dnse/otp/verify",
            json={"passcode": "123456", "otp_type": "smart_otp"},
        )
        assert otp_ok.status_code == 200
        assert otp_ok.json()["dnse"]["trading_token_active"] is True

        reloaded_adapter = DNSELightSpeedAdapter(
            settings=live_settings,
            state_store=live_container.state_store,
        )
        assert reloaded_adapter.has_valid_trading_token() is True

        bot_cfg = client.post("/api/autobot/config", json={"enabled": True, "interval_seconds": 45}).json()
        assert bot_cfg["autobot"]["enabled"] is True
        assert bot_cfg["autobot"]["interval_seconds"] == 45

        live_ord = client.post(
            "/api/orders",
            json={"symbol": "SHB", "side": "BUY", "quantity": 15, "price_vnd": 11_200.0, "allow_odd_lot": True},
        ).json()
        assert live_ord["broker_mode"] == "DNSE_LIGHTSPEED_V2"
        assert live_ord["order"]["order_id"] == "88991"
        assert live_ord["order"]["status"] == "PENDING"
        assert len(captured_posts) == 1
        sent_path, sent_body, used_tok = captured_posts[0]
        assert "0009998888" in sent_path
        assert used_tok is True
        assert sent_body is not None
        assert sent_body["loanPackageId"] == 1775
        assert sent_body["side"] == "NB"
        assert sent_body["quantity"] == 15
        assert sent_body["price"] == 11200

        cancel_resp = client.delete("/api/orders/88991")
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["cancelled_order_id"] == "88991"

        stop_create = client.post(
            "/api/dnse/stop-orders",
            json={
                "symbol": "SHB",
                "side": "SELL",
                "quantity": 15,
                "stop_price_vnd": 10_600.0,
                "order_price_vnd": 10_500.0,
                "condition_operator": "<=",
                "valid_days": 15,
            },
        )
        assert stop_create.status_code == 200
        assert stop_create.json()["stop_order"]["order_id"] == "STOP-7711"
        assert len(stop_create.json()["stop_orders"]) == 1

        stop_del = client.delete("/api/dnse/stop-orders/STOP-7711")
        assert stop_del.status_code == 200
        assert stop_del.json()["cancelled_stop_order_id"] == "STOP-7711"


def test_cloud_password_access_gate(tmp_path: Path) -> None:
    secured_settings = _make_test_settings(tmp_path).model_copy(
        update={"app_access_password": "UltraSafeCloudPass!2026"}
    )
    secured_app = create_app(secured_settings, seed_on_startup=False)
    with TestClient(secured_app) as client:
        unauth_health = client.get("/api/health").json()
        assert unauth_health["status"] == "ok"
        assert unauth_health["auth_required"] is True
        assert "dnse" not in unauth_health

        blocked = client.get("/api/portfolio")
        assert blocked.status_code == 401

        wrong_login = client.post("/api/auth/login", json={"password": "wrong"})
        assert wrong_login.status_code == 401

        ok_login = client.post("/api/auth/login", json={"password": "UltraSafeCloudPass!2026"})
        assert ok_login.status_code == 200
        tok = ok_login.json()["token"]
        assert tok

        allowed = client.get("/api/portfolio", headers={"X-AlphaVN-Token": tok})
        assert allowed.status_code == 200
        assert "portfolio" in allowed.json()


@pytest.mark.asyncio
async def test_paper_broker_t25_lifecycle_and_cash_accounting(tmp_path: Path) -> None:
    app = create_app(_make_test_settings(tmp_path), seed_on_startup=False)
    container = app.state.container

    monday_buy_ts = datetime(2026, 11, 16, 10, 0, tzinfo=ICT_TZ)
    buy_rec = await container.paper_broker.submit_order(
        OrderRequest(
            symbol="FPT",
            exchange=Exchange.HOSE,
            side=OrderSide.BUY,
            order_type=OrderType.LO,
            quantity=500,
            price_vnd=80_000.0,
            reference_price_vnd=80_000.0,
            stop_loss_vnd=76_000.0,
            take_profit_vnd=88_000.0,
            timestamp=monday_buy_ts,
        )
    )
    assert buy_rec.status == OrderStatus.FILLED
    assert buy_rec.fee_vnd > 0.0

    t1_sell = await container.paper_broker.submit_order(
        OrderRequest(
            symbol="FPT",
            exchange=Exchange.HOSE,
            side=OrderSide.SELL,
            order_type=OrderType.LO,
            quantity=200,
            price_vnd=82_000.0,
            reference_price_vnd=80_000.0,
            timestamp=datetime(2026, 11, 17, 10, 30, tzinfo=ICT_TZ),
        )
    )
    assert t1_sell.status == OrderStatus.REJECTED
    assert "settled" in t1_sell.reason.lower() or "t0=" in t1_sell.reason.lower()

    t25_sell = await container.paper_broker.submit_order(
        OrderRequest(
            symbol="FPT",
            exchange=Exchange.HOSE,
            side=OrderSide.SELL,
            order_type=OrderType.LO,
            quantity=200,
            price_vnd=82_000.0,
            reference_price_vnd=80_000.0,
            timestamp=datetime(2026, 11, 18, 13, 30, tzinfo=ICT_TZ),
        )
    )
    assert t25_sell.status == OrderStatus.FILLED
    assert t25_sell.tax_vnd > 0.0

    port = container.paper_broker.get_portfolio_summary(
        market_prices={"FPT": 82_000.0},
        as_of=datetime(2026, 11, 18, 14, 0, tzinfo=ICT_TZ),
    )
    assert len(port.holdings) == 1
    assert port.holdings[0].sellable_qty == 300


def test_fastapi_rest_websocket_replay_ai_and_proposals(tmp_path: Path) -> None:
    settings = _make_test_settings(tmp_path)
    app = create_app(settings, seed_on_startup=False)
    container = app.state.container

    fpt_df = generate_deterministic_test_ohlcv("FPT", bars=220, start_price_vnd=85_000.0, seed=10)
    ssi_df = generate_deterministic_test_ohlcv("SSI", bars=220, start_price_vnd=26_000.0, seed=20)
    vni_df = generate_deterministic_test_ohlcv("VNINDEX", bars=220, start_price_vnd=1_260.0, seed=30)
    container.duckdb_store.upsert_dataframe(fpt_df, "FPT", Exchange.HOSE, "1D")
    container.duckdb_store.upsert_dataframe(ssi_df, "SSI", Exchange.HOSE, "1D")
    container.duckdb_store.upsert_dataframe(vni_df, "VNINDEX", Exchange.HOSE, "1D")

    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert health["status"] == "ok"
        assert health["live_trading_enabled"] is False

        scanner = client.get("/api/scanner").json()
        assert scanner["count"] == 2
        assert scanner["opportunities"][0]["conviction_score"] >= scanner["opportunities"][1]["conviction_score"]

        chart = client.get("/api/chart/FPT?timeframe=1D&limit=120").json()
        assert len(chart["candles"]) == 120
        assert chart["signal"] is not None

        ai_res1 = client.post("/api/ai/analyze/FPT").json()
        assert ai_res1["ai_analysis"]["verdict"]["decision"] in ("APPROVE", "WAIT", "VETO")
        assert ai_res1["ai_analysis"]["cached"] is False

        ai_res2 = client.post("/api/ai/analyze/FPT").json()
        assert ai_res2["ai_analysis"]["cached"] is True

        prop_res = client.post("/api/proposals/from-signal/FPT").json()
        prop_id = prop_res["proposal"]["proposal_id"]
        approve_res = client.post(f"/api/proposals/{prop_id}/approve").json()
        assert approve_res["order"]["status"] == "FILLED"
        assert approve_res["proposal"]["status"] == "EXECUTED"

        with client.websocket_connect("/ws/stream") as ws:
            snap = ws.receive_json()
            assert snap["type"] == "snapshot"
            ws.send_text("ping")
            pong = ws.receive_json()
            assert pong["type"] == "pong"

            client.post("/api/replay/control", json={"action": "load", "symbol": "SSI", "timeframe": "1D"})
            step_resp = client.post("/api/replay/control", json={"action": "step"})
            assert step_resp.status_code == 200
            tick_msg = ws.receive_json()
            assert tick_msg["type"] == "replay_tick"
            assert tick_msg["data"]["bar"]["symbol"] == "SSI"

        bt_resp = client.post(
            "/api/backtest/run",
            json={
                "symbols": ["FPT", "SSI"],
                "initial_capital_vnd": 1_000_000_000.0,
                "train_window_bars": 100,
                "test_window_bars": 40,
                "horizon_bars": 6,
                "conviction_threshold": 55.0,
            },
        )
        assert bt_resp.status_code == 200
        bt_json = bt_resp.json()
        assert "kpis" in bt_json
        assert len(bt_json["equity_curve"]) > 50

        ks_resp = client.post("/api/risk/kill-switch", json={"active": True, "reason": "Drill test"})
        assert ks_resp.json()["portfolio"]["kill_switch_active"] is True

        alert_resp = client.post("/api/alerts/test")
        alert_res = alert_resp.json()["result"]
        assert alert_res["dry_run"] is True
        assert "GIÁ BÁN CHỐT LỜI" in alert_res["body"]
        assert "GIÁ BÁN CẮT LỖ" in alert_res["body"]


@pytest.mark.asyncio
async def test_telegram_bot_owner_lock_otp_and_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_test_settings(tmp_path).model_copy(
        update={
            "telegram_bot_token": "123456:FAKE_TELEGRAM_TOKEN",
            "telegram_allowed_chat_id": "",
            "dnse_api_key": "pub_demo",
            "dnse_api_secret": "sec_demo",
            "live_trading_enabled": True,
        }
    )
    app = create_app(settings, seed_on_startup=False)
    container = app.state.container
    bot = container.telegram_bot

    sent_messages: list[tuple[str, str]] = []

    async def fake_send(
        text: str,
        chat_id: str | None = None,
        reply_markup: dict[str, object] | None = None,
    ) -> bool:
        sent_messages.append((chat_id or bot.resolved_owner_chat_id(), text))
        return True

    async def fake_req_email_otp() -> dict[str, object]:
        return {"sent": True, "otp_type": "email_otp", "message_vi": "Mock Email OTP sent"}

    async def fake_verify_otp(passcode: str, otp_type: str = "email_otp") -> dict[str, object]:
        assert passcode == "654321"
        assert otp_type == "email_otp"
        container.dnse_adapter.set_trading_token("tok_tele_8h", ttl_hours=8.0)
        return {"trading_token_minutes_left": 480, "available_cash_vnd": 200_000.0}

    monkeypatch.setattr(bot, "send_message", fake_send)
    monkeypatch.setattr(container.dnse_adapter, "request_email_otp", fake_req_email_otp)
    monkeypatch.setattr(container.dnse_adapter, "verify_otp_for_trading_token", fake_verify_otp)

    await bot.handle_update({"message": {"chat": {"id": 999001}, "text": "/start"}})
    assert bot.resolved_owner_chat_id() == "999001"
    assert len(sent_messages) == 1

    await bot.handle_update({"message": {"chat": {"id": 888002}, "text": "/stop"}})
    assert container.risk_manager.kill_switch_active is False
    assert len(sent_messages) == 1

    await bot.handle_update({"message": {"chat": {"id": 999001}, "text": "/otp"}})
    assert "Mock Email OTP sent" in sent_messages[-1][1]

    await bot.handle_update({"message": {"chat": {"id": 999001}, "text": "654321"}})
    assert container.dnse_adapter.has_valid_trading_token() is True
    assert "8 TIẾNG" in sent_messages[-1][1]

    await bot.handle_update({"message": {"chat": {"id": 999001}, "text": "/stop"}})
    assert container.risk_manager.kill_switch_active is True

    await bot.handle_update({"message": {"chat": {"id": 999001}, "text": "/resume"}})
    assert container.risk_manager.kill_switch_active is False

    before_cnt = len(sent_messages)
    await container.alert_client.send_raw("Test Mirror", "Noi dung test", category="ORDER_ALERT")
    assert len(sent_messages) == before_cnt + 1
    assert "Test Mirror" in sent_messages[-1][1]

    shutdown_calls: list[bool] = []

    def fake_shutdown(abort: bool = False) -> bool:
        shutdown_calls.append(abort)
        return True

    async def fake_answer_cb(callback_id: str, text: str = "") -> None:
        return None

    monkeypatch.setattr(bot, "_execute_windows_shutdown", fake_shutdown)
    monkeypatch.setattr(bot, "_answer_callback", fake_answer_cb)

    await bot.handle_update({"message": {"chat": {"id": 999001}, "text": "/tatmay"}})
    assert shutdown_calls == []
    assert "XÁC NHẬN TẮT HẲN NGUỒN" in sent_messages[-1][1]

    await bot.handle_update(
        {"callback_query": {"id": "cb1", "data": "cb:confirm_shutdown", "message": {"chat": {"id": 888002}}}}
    )
    assert shutdown_calls == []

    await bot.handle_update(
        {"callback_query": {"id": "cb2", "data": "cb:confirm_shutdown", "message": {"chat": {"id": 999001}}}}
    )
    assert shutdown_calls == [False]
    assert "15 giây" in sent_messages[-1][1]

    await bot.handle_update(
        {"callback_query": {"id": "cb3", "data": "cb:abort_shutdown", "message": {"chat": {"id": 999001}}}}
    )
    assert shutdown_calls == [False, True]
    assert "HỦY TẮT NGUỒN" in sent_messages[-1][1]

    from backend.core.models import Exchange
    from backend.data.vnstock_service import generate_deterministic_test_ohlcv

    hpg_df = generate_deterministic_test_ohlcv("HPG", bars=180, start_price_vnd=26_000.0, seed=77)
    vni_df = generate_deterministic_test_ohlcv("VNINDEX", bars=180, start_price_vnd=1_280.0, seed=88)
    container.duckdb_store.upsert_dataframe(hpg_df, "HPG", Exchange.HOSE, "1D")
    container.duckdb_store.upsert_dataframe(vni_df, "VNINDEX", Exchange.HOSE, "1D")

    await bot.handle_update({"message": {"chat": {"id": 999001}, "text": "HPG"}})
    assert "HỒ SƠ MẮT THẦN HPG" in sent_messages[-1][1]

    await bot.handle_update({"message": {"chat": {"id": 999001}, "text": "/baocao"}})
    assert "BÁO CÁO TỔNG KẾT CUỐI PHIÊN" in sent_messages[-1][1]

    await bot.handle_update(
        {"callback_query": {"id": "cb4", "data": "cb:ask_buy:HPG:5:26500", "message": {"chat": {"id": 999001}}}}
    )
    assert "XÁC NHẬN ĐẶT LỆNH MUA THẬT" in sent_messages[-1][1]

    from backend.quant.derivatives_sniper import VN30FuturesSniperEngine

    fut_eng = VN30FuturesSniperEngine()
    synth_5m = generate_deterministic_test_ohlcv("VN30F1M", bars=160, start_price_vnd=1_720.0, seed=101)
    fut_sig = fut_eng.analyze_live_futures(df1_override=synth_5m, df5_override=synth_5m, df15_override=synth_5m, spot_override=1_718.0)
    assert fut_sig.action in ("LONG", "SHORT", "WAIT")
    assert fut_sig.min_margin_1_contract_vnd > 10_000_000.0
