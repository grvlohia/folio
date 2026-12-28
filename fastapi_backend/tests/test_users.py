import uuid

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio


@pytest.fixture
async def tenant_id(client: AsyncClient) -> str:
    response = await client.post("/tenants", json={"name": "Acme"})
    tenant_id: str = response.json()["id"]
    return tenant_id


async def test_create_user_never_returns_the_password_hash(
    client: AsyncClient, tenant_id: str
) -> None:
    response = await client.post(
        f"/tenants/{tenant_id}/users",
        json={"email": "Ada@Example.com", "password": "correct-horse", "role": "admin"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "ada@example.com"  # normalised by the service
    assert body["role"] == "admin"
    assert body["tier"] == "free"  # model default
    assert body["tenant_id"] == tenant_id
    assert "password" not in body
    assert "hashed_password" not in body


async def test_duplicate_email_is_409(client: AsyncClient, tenant_id: str) -> None:
    payload = {"email": "ada@example.com", "password": "correct-horse"}
    first = await client.post(f"/tenants/{tenant_id}/users", json=payload)
    second = await client.post(f"/tenants/{tenant_id}/users", json=payload)

    assert first.status_code == 201
    assert second.status_code == 409


async def test_user_in_unknown_tenant_is_404(client: AsyncClient) -> None:
    response = await client.post(
        f"/tenants/{uuid.uuid4()}/users",
        json={"email": "ada@example.com", "password": "correct-horse"},
    )

    assert response.status_code == 404


async def test_invalid_payload_is_422(client: AsyncClient, tenant_id: str) -> None:
    response = await client.post(
        f"/tenants/{tenant_id}/users", json={"email": "nope", "password": "short"}
    )

    assert response.status_code == 422
    fields = {error["loc"][-1] for error in response.json()["detail"]}
    assert fields == {"email", "password"}


async def test_list_users_only_returns_that_tenants_users(client: AsyncClient) -> None:
    acme = (await client.post("/tenants", json={"name": "Acme"})).json()["id"]
    globex = (await client.post("/tenants", json={"name": "Globex"})).json()["id"]
    await client.post(
        f"/tenants/{acme}/users", json={"email": "a@acme.example", "password": "correct-horse"}
    )
    await client.post(
        f"/tenants/{globex}/users", json={"email": "g@globex.example", "password": "correct-horse"}
    )

    response = await client.get(f"/tenants/{acme}/users")

    assert response.status_code == 200
    assert [u["email"] for u in response.json()] == ["a@acme.example"]


async def test_get_user_by_id(client: AsyncClient, tenant_id: str) -> None:
    created = await client.post(
        f"/tenants/{tenant_id}/users",
        json={"email": "ada@example.com", "password": "correct-horse"},
    )
    user_id = created.json()["id"]

    response = await client.get(f"/users/{user_id}")

    assert response.status_code == 200
    assert response.json() == created.json()
