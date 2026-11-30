"""FastAPI application factory.

Run with:  uvicorn backend.api.main:create_app --factory --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.errors import install_error_handlers
from backend.api.routes import health
from backend.config import Settings, get_settings
from backend.db.migrate import run_migrations
from backend.db.session import make_engine, make_session_factory


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. Tests pass their own `Settings` (e.g. an in-memory DB)."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        run_migrations(engine)
        app.state.engine = engine
        app.state.session_factory = make_session_factory(engine)
        yield
        engine.dispose()

    app = FastAPI(title="YouTube Comment Analyzer API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    # Order matters: error handling first, so CORSMiddleware wraps it and
    # error responses (including 500s) still carry CORS headers.
    install_error_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
        expose_headers=["Retry-After"],
    )
    app.include_router(health.router)
    return app
