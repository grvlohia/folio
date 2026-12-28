"""Liveness and readiness probes."""

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel
from sqlalchemy import text

from app.api.deps import EngineDep, SettingsDep

logger = logging.getLogger(__name__)

router = APIRouter(tags=["health"])

READINESS_TIMEOUT_SECONDS = 2.0


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, Literal["ok", "error"]]


@router.get("/healthz")
async def healthz(settings: SettingsDep) -> HealthResponse:
    """Liveness: 200 while the process can serve HTTP. Checks nothing external"""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
    )


@router.get(
    "/readyz", responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}}
)
async def readyz(engine: EngineDep, response: Response) -> ReadinessResponse:
    """Readiness: can this process serve traffic right now? Checks Postgres (Redis in M5)."""
    checks: dict[str, Literal["ok", "error"]] = {}
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS), engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception:
        logger.warning("readiness: postgres check failed", exc_info=True)
        checks["postgres"] = "error"

    if all(result == "ok" for result in checks.values()):
        return ReadinessResponse(status="ready", checks=checks)
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="not_ready", checks=checks)
