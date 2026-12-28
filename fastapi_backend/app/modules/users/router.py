import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import SessionDep
from app.core.errors import ConflictError, NotFoundError
from app.modules.tenants.repository import TenantRepository
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserCreate, UserRead
from app.modules.users.service import UserService

router = APIRouter(tags=["users"])


async def get_user_service(session: SessionDep) -> UserService:
    return UserService(UserRepository(session), TenantRepository(session))


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


@router.post("/tenants/{tenant_id}/users", status_code=status.HTTP_201_CREATED)
async def create_user(tenant_id: uuid.UUID, data: UserCreate, service: UserServiceDep) -> UserRead:
    try:
        user = await service.create(tenant_id, data)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return UserRead.model_validate(user)


@router.get("/tenants/{tenant_id}/users")
async def list_users(tenant_id: uuid.UUID, service: UserServiceDep) -> list[UserRead]:
    try:
        users = await service.list_for_tenant(tenant_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [UserRead.model_validate(u) for u in users]


@router.get("/users/{user_id}")
async def get_user(user_id: uuid.UUID, service: UserServiceDep) -> UserRead:
    try:
        user = await service.get(user_id)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return UserRead.model_validate(user)
