import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.db import create_engine, create_sessionmaker
from app.core.logging import configure_logging

logger = logging.getLogger("folio")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    # Everything before `yield` runs once at startup (M1: DB engine, M6: embedding model).
    engine = create_engine(settings)
    app.state.engine = engine
    app.state.sessionmaker = create_sessionmaker(engine)
    logger.info(
        "startup: %s %s (%s)", settings.app_name, settings.app_version, settings.environment
    )

    yield
    # Everything after `yield` runs once at shutdown (M1: engine.dispose()).
    logger.info("shutdown: %s", settings.app_name)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        openapi_url=settings.openapi_url or None,
        lifespan=lifespan,
    )
    app.state.settings = settings

    # If a caller passed its own Settings (tests do), make every Depends(get_settings)
    # resolve to that same object instead of the cached global one.
    # `async def`, not a lambda: FastAPI runs sync dependencies in the threadpool (M1 lab).
    async def _settings_override() -> Settings:
        return settings

    app.dependency_overrides[get_settings] = _settings_override

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)
    return app


app = create_app()
