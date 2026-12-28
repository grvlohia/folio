import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SessionDep
from app.core.errors import NotFoundError
from app.modules.tenants.repository import TenantRepository
from app.modules.tenants.schemas import TenantCreate, TenantRead
from app.modules.tenants.service import TenantService

router = APIRouter(prefix="/tenants", tags=["tenants"])


async def get_tenant_service(session: SessionDep) -> TenantService:
    return TenantService(TenantRepository(session))


TenantServiceDep = Annotated[TenantService, Depends(get_tenant_service)]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_tenant(data: TenantCreate, service: TenantServiceDep) -> TenantRead:
    tenant = await service.create(data)
    return TenantRead.model_validate(tenant)


@router.get("/{tenant_id}")
async def get_tenant(tenant_id: uuid.UUID, service: TenantServiceDep) -> TenantRead:
    try:
        tenant = await service.get(tenant_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return TenantRead.model_validate(tenant)
