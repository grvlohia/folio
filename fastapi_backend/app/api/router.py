from fastapi import APIRouter

from app.api import health
from app.modules.tenants.router import router as tenants_router
from app.modules.users.router import router as users_router

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(tenants_router)
api_router.include_router(users_router)
