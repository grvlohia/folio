import uuid

from app.core.errors import NotFoundError
from app.models import Tenant
from app.modules.tenants.repository import TenantRepository
from app.modules.tenants.schemas import TenantCreate


class TenantService:
    def __init__(self, tenants: TenantRepository) -> None:
        self.tenants = tenants

    async def create(self, data: TenantCreate) -> Tenant:
        return await self.tenants.add(Tenant(name=data.name))

    async def get(self, tenant_id: uuid.UUID) -> Tenant:
        tenant = await self.tenants.get(tenant_id)

        if tenant is None:
            raise NotFoundError(f"tenant {tenant_id} not found")

        return tenant
