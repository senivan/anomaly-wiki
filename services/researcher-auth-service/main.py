import base64
import hashlib
import hmac
import os
import re
import secrets
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi_users import FastAPIUsers
from cryptography.hazmat.primitives import serialization
from pydantic import BaseModel
from sqlalchemy import func, inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from db import engine, get_async_session
from models import Base, User
from schemas import UserRead, UserCreate, UserUpdate
from auth.manager import get_user_manager
from auth.backend import auth_backend
from auth.keys import load_keys
from shared.models import UserRole

ADMIN_INTERNAL_TOKEN_HEADER = "X-Internal-Admin-Token"
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEFAULT_SALT_LOOKUP_SECRET = "dev-auth-salt-lookup-secret-change-me"


def _normalize_email(email: str) -> str:
    return email.strip().casefold()


def _salt_lookup_secret() -> str:
    return os.getenv("AUTH_SALT_LOOKUP_SECRET", DEFAULT_SALT_LOOKUP_SECRET)


def _fake_client_salt(normalized_email: str) -> str:
    return hmac.new(
        _salt_lookup_secret().encode(),
        f"password-salt:{normalized_email}".encode(),
        hashlib.sha256,
    ).hexdigest()


def _admin_internal_token() -> str:
    return os.getenv("AUTH_ADMIN_INTERNAL_TOKEN", "")


async def require_admin_internal_token(
    token: str | None = Header(default=None, alias=ADMIN_INTERNAL_TOKEN_HEADER),
) -> None:
    expected = _admin_internal_token()
    if not expected or token is None or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Forbidden.")


def _ensure_client_salt_column(sync_conn) -> None:
    inspector = inspect(sync_conn)
    columns = {column["name"] for column in inspector.get_columns("user")}
    if "client_salt" not in columns:
        sync_conn.execute(text('ALTER TABLE "user" ADD COLUMN client_salt VARCHAR(64)'))


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create database tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_client_salt_column)
    # Validate key/passphrase configuration during startup instead of failing
    # lazily on first login or JWKS request.
    load_keys()
    yield

app = FastAPI(
    title="Researcher Auth Service",
    description="Identity and Access Management for Researchers",
    version="0.1.0",
    lifespan=lifespan,
)

fastapi_users = FastAPIUsers[User, uuid.UUID](
    get_user_manager,
    [auth_backend],
)

app.include_router(
    fastapi_users.get_auth_router(auth_backend),
    prefix="/auth",
    tags=["auth"],
)

app.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate),
    prefix="/auth",
    tags=["auth"],
)

app.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/users",
    tags=["users"],
)

@app.get("/health")
async def healthcheck():
    return {"status": "ok"}


class UserListItem(BaseModel):
    id: uuid.UUID
    email: str
    role: UserRole
    is_active: bool


class RoleUpdateRequest(BaseModel):
    role: UserRole


@app.get("/admin/users", response_model=list[UserListItem])
async def list_users(
    _: None = Depends(require_admin_internal_token),
    session: AsyncSession = Depends(get_async_session),
):
    result = await session.execute(select(User).order_by(User.email))
    return [
        UserListItem(id=user.id, email=user.email, role=user.role, is_active=user.is_active)
        for user in result.scalars().all()
    ]


@app.patch("/admin/users/{user_id}/role", response_model=UserListItem)
async def update_user_role(
    user_id: uuid.UUID,
    payload: RoleUpdateRequest,
    _: None = Depends(require_admin_internal_token),
    session: AsyncSession = Depends(get_async_session),
):
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.role = payload.role
    await session.commit()
    await session.refresh(user)
    return UserListItem(id=user.id, email=user.email, role=user.role, is_active=user.is_active)


@app.get("/auth/password-salt")
async def get_password_salt(
    email: str,
    session: AsyncSession = Depends(get_async_session),
):
    normalized_email = _normalize_email(email)
    if not EMAIL_PATTERN.fullmatch(normalized_email):
        raise HTTPException(status_code=422, detail="Invalid email.")

    result = await session.execute(
        select(User).where(func.lower(User.email) == normalized_email)
    )
    user = result.scalar_one_or_none()
    # Return a deterministic fake salt for unknown users and legacy accounts
    # without a salt so this endpoint does not directly enumerate accounts.
    client_salt = (
        user.client_salt
        if user and user.client_salt
        else _fake_client_salt(normalized_email)
    )
    return {"client_salt": client_salt}


@app.get("/auth/jwks")
async def get_jwks():
    _, public_pem = load_keys()
    public_key = serialization.load_pem_public_key(public_pem.encode())
    numbers = public_key.public_numbers()
    
    def b64url(n: int):
        b = n.to_bytes((n.bit_length() + 7) // 8, byteorder='big')
        return base64.urlsafe_b64encode(b).decode('utf-8').rstrip('=')

    return {
        "keys": [
            {
                "kty": "RSA",
                "alg": "RS256",
                "use": "sig",
                "kid": "default",
                "n": b64url(numbers.n),
                "e": b64url(numbers.e),
            }
        ]
    }
