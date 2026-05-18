import hashlib
import pytest
import uuid
from httpx import AsyncClient, ASGITransport
from auth.keys import load_keys

CLIENT_SALT = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
ADMIN_HEADERS = {"X-Internal-Admin-Token": "test-auth-admin-token"}


def derive_password(password: str, salt: str = CLIENT_SALT) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        salt.encode(),
        100_000,
        dklen=32,
    ).hex()


@pytest.mark.asyncio
async def test_healthcheck(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.asyncio
async def test_jwks(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/auth/jwks")
    
    assert response.status_code == 200
    data = response.json()
    assert "keys" in data
    assert len(data["keys"]) > 0
    assert data["keys"][0]["kty"] == "RSA"
    assert data["keys"][0]["alg"] == "RS256"
    assert data["keys"][0]["kid"] == "default"
    assert "n" in data["keys"][0]
    assert "e" in data["keys"][0]

@pytest.mark.asyncio
async def test_register_and_login(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 1. Register a new researcher
        email = f"test-{uuid.uuid4()}@example.com"
        password = "testpassword123"
        derived_password = derive_password(password)
        register_payload = {
            "email": email,
            "password": derived_password,
            "client_salt": CLIENT_SALT,
            "is_active": True,
            "is_superuser": False,
            "is_verified": False,
            "role": "Researcher"
        }
        
        register_response = await ac.post("/auth/register", json=register_payload)
        assert register_response.status_code == 201, register_response.text

        salt_response = await ac.get("/auth/password-salt", params={"email": email})
        assert salt_response.status_code == 200, salt_response.text
        assert salt_response.json() == {"client_salt": CLIENT_SALT}
        
        # 2. Login to get JWT
        login_data = {
            "username": email,
            "password": derived_password
        }
        login_response = await ac.post("/auth/login", data=login_data)
        assert login_response.status_code == 200, login_response.text
        
        token_data = login_response.json()
        assert "access_token" in token_data
        token = token_data["access_token"]
        assert token_data["token_type"] == "bearer"
        
        # 2b. Decode and verify token claims
        import jwt
        _, public_pem = load_keys()
        # Default audience in fastapi-users JWTStrategy is "fastapi-users:auth"
        decoded_token = jwt.decode(token, public_pem, algorithms=["RS256"], audience="fastapi-users:auth")
        assert decoded_token["role"] == "Researcher"
        assert decoded_token["email"] == email
        
        # 3. Verify /users/me
        me_response = await ac.get("/users/me", headers={"Authorization": f"Bearer {token}"})
        assert me_response.status_code == 200
        user_data = me_response.json()
        assert user_data["email"] == email
        assert user_data["role"] == "Researcher"
        assert user_data["is_active"] is True


@pytest.mark.asyncio
async def test_password_salt_lookup(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        email = f"test-{uuid.uuid4()}@example.com"
        register_response = await ac.post(
            "/auth/register",
            json={
                "email": email,
                "password": derive_password("testpassword123"),
                "client_salt": CLIENT_SALT,
                "role": "Researcher",
            },
        )
        assert register_response.status_code == 201, register_response.text

        salt_response = await ac.get("/auth/password-salt", params={"email": email})
        assert salt_response.status_code == 200, salt_response.text
        assert salt_response.json() == {"client_salt": CLIENT_SALT}


@pytest.mark.asyncio
async def test_password_salt_lookup_returns_fake_salt_for_unknown_user(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        email = f"missing-{uuid.uuid4()}@example.com"
        first_response = await ac.get(
            "/auth/password-salt",
            params={"email": email},
        )
        second_response = await ac.get(
            "/auth/password-salt",
            params={"email": email},
        )

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    first_salt = first_response.json()["client_salt"]
    assert len(first_salt) == 64
    assert first_salt != CLIENT_SALT
    assert second_response.json()["client_salt"] == first_salt


@pytest.mark.asyncio
async def test_password_salt_lookup_rejects_invalid_email(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/auth/password-salt", params={"email": "not-an-email"})

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_register_ignores_privileged_role_input(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        email = f"test-{uuid.uuid4()}@example.com"
        register_payload = {
            "email": email,
            "password": derive_password("testpassword123"),
            "client_salt": CLIENT_SALT,
            "role": "Admin",
        }

        register_response = await ac.post("/auth/register", json=register_payload)
        assert register_response.status_code == 201, register_response.text
        assert register_response.json()["role"] == "Researcher"


@pytest.mark.asyncio
async def test_register_rejects_short_password_and_unknown_role(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        short_password_response = await ac.post(
            "/auth/register",
            json={
                "email": f"test-{uuid.uuid4()}@example.com",
                "password": "x",
                "client_salt": CLIENT_SALT,
                "role": "Researcher",
            },
        )
        assert short_password_response.status_code == 422, short_password_response.text

        bad_salt_response = await ac.post(
            "/auth/register",
            json={
                "email": f"test-{uuid.uuid4()}@example.com",
                "password": derive_password("testpassword123"),
                "client_salt": "not-hex",
                "role": "Researcher",
            },
        )
        assert bad_salt_response.status_code == 422, bad_salt_response.text

        unknown_role_response = await ac.post(
            "/auth/register",
            json={
                "email": f"test-{uuid.uuid4()}@example.com",
                "password": derive_password("testpassword123"),
                "client_salt": CLIENT_SALT,
                "role": "DefinitelyNotARole",
            },
        )
        assert unknown_role_response.status_code == 422, unknown_role_response.text


@pytest.mark.asyncio
async def test_users_me_cannot_self_promote(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        email = f"test-{uuid.uuid4()}@example.com"
        password = "testpassword123"
        derived_password = derive_password(password)

        register_response = await ac.post(
            "/auth/register",
            json={"email": email, "password": derived_password, "client_salt": CLIENT_SALT},
        )
        assert register_response.status_code == 201, register_response.text

        login_response = await ac.post(
            "/auth/login",
            data={"username": email, "password": derived_password},
        )
        assert login_response.status_code == 200, login_response.text
        token = login_response.json()["access_token"]

        update_response = await ac.patch(
            "/users/me",
            json={"role": "Admin"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert update_response.status_code == 200, update_response.text
        assert update_response.json()["role"] == "Researcher"


@pytest.mark.asyncio
async def test_admin_users_requires_internal_token(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        response = await ac.get("/admin/users")
        spoofed_response = await ac.get(
            "/admin/users",
            headers={"X-Authenticated-User-Role": "Admin"},
        )

    assert response.status_code == 403
    assert spoofed_response.status_code == 403


@pytest.mark.asyncio
async def test_admin_users_allows_internal_token(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        email = f"admin-target-{uuid.uuid4()}@example.com"
        register_response = await ac.post(
            "/auth/register",
            json={
                "email": email,
                "password": derive_password("testpassword123"),
                "client_salt": CLIENT_SALT,
                "role": "Researcher",
            },
        )
        assert register_response.status_code == 201, register_response.text
        user_id = register_response.json()["id"]

        list_response = await ac.get("/admin/users", headers=ADMIN_HEADERS)
        assert list_response.status_code == 200, list_response.text
        assert any(user["email"] == email for user in list_response.json())

        update_response = await ac.patch(
            f"/admin/users/{user_id}/role",
            json={"role": "Editor"},
            headers=ADMIN_HEADERS,
        )
        assert update_response.status_code == 200, update_response.text
        assert update_response.json()["role"] == "Editor"
