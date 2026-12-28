import uuid

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio


async def test_create_and_get_tenant(client: AsyncClient) -> None:
    created = await client.post("/tenants", json={"name": "Acme"})

    assert created.status_code == 201
    body = created.json()
    assert body["name"] == "Acme"
    uuid.UUID(body["id"])  # a real UUID
    assert body["created_at"]  # filled in by Postgres, returned by the flush

    fetched = await client.get(f"/tenants/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == body


async def test_unknown_tenant_is_404(client: AsyncClient) -> None:
    response = await client.get(f"/tenants/{uuid.uuid4()}")

    assert response.status_code == 404


async def test_tenant_name_is_validated(client: AsyncClient) -> None:
    response = await client.post("/tenants", json={"name": ""})

    assert response.status_code == 422
