from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from config import get_settings
from main import create_app
from tests.test_auth_validation import build_auth_keypair, issue_token


def reset_settings() -> None:
    get_settings.cache_clear()


def build_upstream_app(jwk: dict[str, str]) -> FastAPI:
    app = FastAPI()

    @app.get("/auth/jwks")
    async def jwks() -> dict[str, list[dict[str, str]]]:
        return {"keys": [jwk]}

    @app.get("/admin/users")
    async def users(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "role": request.headers.get("x-authenticated-user-role"),
                "source": request.headers.get("x-authenticated-source"),
                "admin_token": request.headers.get("x-internal-admin-token"),
            }
        )

    @app.patch("/admin/users/{user_id}/role")
    async def update_role(user_id: str, request: Request) -> JSONResponse:
        body = await request.json()
        return JSONResponse(
            {
                "id": user_id,
                "role": body["role"],
                "admin_token": request.headers.get("x-internal-admin-token"),
            }
        )

    return app


async def test_admin_proxy_injects_internal_token_and_strips_client_spoofing(monkeypatch) -> None:
    reset_settings()
    monkeypatch.setenv("API_GATEWAY_AUTH_ADMIN_INTERNAL_TOKEN", "gateway-admin-token")
    private_key, jwk = build_auth_keypair()
    token = issue_token(private_key, role="Admin")
    app = create_app(upstream_transport=ASGITransport(app=build_upstream_app(jwk)))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(
            "/admin/users",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Internal-Admin-Token": "client-spoof",
                "X-Authenticated-User-Role": "Researcher",
            },
        )

    assert response.status_code == 200, response.text
    assert response.json()["role"] == "Admin"
    assert response.json()["source"] == "api-gateway"
    assert response.json()["admin_token"] == "gateway-admin-token"


async def test_admin_proxy_requires_admin_role(monkeypatch) -> None:
    reset_settings()
    monkeypatch.setenv("API_GATEWAY_AUTH_ADMIN_INTERNAL_TOKEN", "gateway-admin-token")
    private_key, jwk = build_auth_keypair()
    token = issue_token(private_key, role="Researcher")
    app = create_app(upstream_transport=ASGITransport(app=build_upstream_app(jwk)))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/admin/users", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403


async def test_admin_role_update_forwards_internal_token(monkeypatch) -> None:
    reset_settings()
    monkeypatch.setenv("API_GATEWAY_AUTH_ADMIN_INTERNAL_TOKEN", "gateway-admin-token")
    private_key, jwk = build_auth_keypair()
    token = issue_token(private_key, role="Admin")
    app = create_app(upstream_transport=ASGITransport(app=build_upstream_app(jwk)))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.patch(
            "/admin/users/11111111-1111-1111-1111-111111111111/role",
            json={"role": "Editor"},
            headers={"Authorization": f"Bearer {token}"},
        )

    assert response.status_code == 200, response.text
    assert response.json()["role"] == "Editor"
    assert response.json()["admin_token"] == "gateway-admin-token"
