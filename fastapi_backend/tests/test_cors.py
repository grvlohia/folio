import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.anyio

ALLOWED = "http://localhost:3000"
BLOCKED = "http://evil.example"


async def test_allowed_origin_gets_cors_header(client: AsyncClient) -> None:
    response = await client.get("/healthz", headers={"Origin": ALLOWED})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == ALLOWED
    # Without this header the browser drops the refresh cookie on cross-origin calls.
    assert response.headers["access-control-allow-credentials"] == "true"


async def test_other_origin_still_gets_a_response_but_no_cors_header(client: AsyncClient) -> None:
    response = await client.get("/healthz", headers={"Origin": BLOCKED})

    # The server answers normally: CORS is not access control.
    assert response.status_code == 200
    # It just doesn't grant permission, so a *browser* would hide the body from the page.
    assert "access-control-allow-origin" not in response.headers


async def test_preflight_from_other_origin_is_rejected(client: AsyncClient) -> None:
    response = await client.options(
        "/healthz",
        headers={"Origin": BLOCKED, "Access-Control-Request-Method": "GET"},
    )

    assert response.status_code == 400
