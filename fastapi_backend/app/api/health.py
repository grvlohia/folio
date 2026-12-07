from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import SettingsDep




router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str

class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, str]


@router.get("/healthz")
async def healthz(settings: SettingsDep) -> HealthResponse:
    """Liveness: 200 while the process can serve HTTP. Checks nothing external"""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment
    )

@router.get("/readyz")
async def readyz() -> ReadinessResponse:
    """Readiness: stub until M1 (Postgres) and M5 (Redis) add real checks."""
    return ReadinessResponse(status="ready", checks={})
