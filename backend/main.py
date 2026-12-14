import asyncio
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
import gc
import os
from pathlib import Path
import sys
from typing import AsyncIterator

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.routes import TerminalContainer, build_api_router
from backend.config import Settings, get_settings
from backend.core.auth import extract_request_token, verify_session_token, verify_sovereign_hmac

PUBLIC_API_PATHS: frozenset[str] = frozenset(
    {
        "/api/health",
        "/api/auth/status",
        "/api/auth/login",
        "/api/auth/logout",
    }
)


def create_app(custom_settings: Settings | None = None, seed_on_startup: bool = True) -> FastAPI:
    settings = custom_settings or get_settings()
    container = TerminalContainer(settings=settings)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        startup_task: asyncio.Task[None] | None = None
        if seed_on_startup:
            if container.telegram_bot.is_configured():
                container.telegram_bot.start_background_loop()

            async def _bootstrap_runtime() -> None:
                try:
                    low_ram = os.getenv("ALPHAVN_LOW_RAM", "").lower() in ("1", "true", "yes")
                    if container.is_live_broker_active():
                        await container.dnse_adapter.sync_live_state(force=True)
                        container.auto_bot.start_background_loop()
                    existing = container.duckdb_store.list_symbols("1D")
                    if low_ram:
                        if len(existing) < 5:
                            await asyncio.to_thread(
                                container.data_service.ingest_universe,
                                settings.default_universe[:6],
                                "1D",
                                320,
                                True,
                            )
                            gc.collect()
                    else:
                        if len(existing) < 80:
                            await container.data_service.discover_and_seed_all_market_liquid_funnel(target_count=220)
                        else:
                            await asyncio.to_thread(container.data_service.load_all_exchange_directory)

                    if not low_ram:
                        def _warm_brain() -> None:
                            from backend.data.vnstock_service import resolve_symbol_exchange

                            for s_item in settings.default_universe[:8]:
                                df_w = container.duckdb_store.load_bars_df(s_item, "1D")
                                if len(df_w) >= 40:
                                    container.deep_brain._evaluate_multi_ai_for_symbol(
                                        s_item,
                                        resolve_symbol_exchange(s_item),
                                        df_w,
                                    )

                        await asyncio.to_thread(_warm_brain)
                except Exception:
                    return

            startup_task = asyncio.create_task(_bootstrap_runtime())
        yield
        if startup_task is not None and not startup_task.done():
            startup_task.cancel()
        await container.telegram_bot.stop_background_loop()
        await container.auto_bot.stop_background_loop()
        await container.replay_engine.stop()

    app = FastAPI(
        title=settings.app_name,
        version="2.0.0",
        lifespan=lifespan,
    )
    app.state.container = container

    allow_lan = bool(
        settings.allow_lan_access
        or os.getenv("ALPHAVN_ALLOW_LAN", "").strip().lower() in ("1", "true", "yes")
    )
    cors_origins = ["*"] if allow_lan else [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def enforce_cloud_password_gate(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        pwd = settings.app_access_password.strip()
        path = request.url.path
        if pwd and path.startswith("/api/") and path not in PUBLIC_API_PATHS and request.method != "OPTIONS":
            if not verify_sovereign_hmac(request, settings.dnse_api_secret):
                token = extract_request_token(request)
                if not verify_session_token(token, pwd):
                    return JSONResponse(
                        status_code=401,
                        content={"detail": "Yêu cầu đăng nhập mật khẩu bảo vệ tài khoản AlphaVN."},
                    )
        return await call_next(request)

    app.include_router(build_api_router(container))

    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    dist_dir = bundle_root / "frontend" / "dist"
    index_html = dist_dir / "index.html"
    if index_html.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}")
        async def serve_spa_bundle(full_path: str) -> FileResponse:
            candidate = dist_dir / full_path
            if full_path and candidate.is_file() and dist_dir in candidate.resolve().parents:
                return FileResponse(str(candidate))
            return FileResponse(str(index_html))

    return app


app = create_app()
