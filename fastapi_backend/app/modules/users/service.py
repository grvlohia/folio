import asyncio
import uuid
from collections.abc import Sequence

from app.core.errors import NotFoundError
from app.core.security import hash_password
from app.modules.tenants.repository import TenantRepository
from app.modules.users.models import User
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserCreate


class UserService:
    def __init__(self, users: UserRepository, tenants: TenantRepository) -> None:
        self.users = users
        self.tenants = tenants

    async def create(self, tenant_id: uuid.UUID, data: UserCreate) -> User:
        if await self.tenants.get(tenant_id) is None:
            raise NotFoundError(f"tenant {tenant_id} not found")

        # Argon2 is deliberately slow CPU work (~20 ms). Off the event loop it goes.
        hashed = await asyncio.to_thread(hash_password, data.password)
        user = User(
            tenant_id=tenant_id,
            email=data.email.lower(),
            hashed_password=hashed,
            role=data.role,
        )
        return await self.users.add(user)

    async def get(self, user_id: uuid.UUID) -> User:
        user = await self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"user {user_id} not found")
        return user

    async def list_for_tenant(self, tenant_id: uuid.UUID) -> Sequence[User]:
        if await self.tenants.get(tenant_id) is None:
            raise NotFoundError(f"tenant {tenant_id} not found")
        return await self.users.list_by_tenant(tenant_id)
