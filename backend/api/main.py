"""FastAPI application factory.

Run with:  uvicorn backend.api.main:create_app --factory --reload
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.api.errors import install_error_handlers
from backend.api.log_setup import configure_logging
from backend.api.routes import analyses, health, videos
from backend.api.services import ServiceOverrides, build_services
from backend.config import Settings, get_settings
from backend.db.migrate import run_migrations
from backend.db.session import make_engine, make_session_factory
from backend.jobs.pipeline import recover_interrupted

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, overrides: ServiceOverrides | None = None) -> FastAPI:
    """Build the app. Tests pass their own `Settings` and `ServiceOverrides` (fake API, fake labeler)."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        run_migrations(engine)
        session_factory = make_session_factory(engine)
        if interrupted := recover_interrupted(session_factory):
            log.warning("marked %d analyses interrupted by the last shutdown as failed", interrupted)
        if not settings.youtube_api_key:
            log.warning("YOUTUBE_API_KEY is not set: only channels and comments already stored can be analyzed")
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.services = build_services(settings, session_factory, overrides)
        yield
        app.state.services.runner.shutdown()  # the running job stops within one batch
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
    app.include_router(analyses.router)
    app.include_router(videos.router)
    return app
