from uuid import UUID

from pydantic import Field, field_validator
from fastapi_users import schemas
from shared.models import UserRole


class UserRead(schemas.BaseUser[UUID]):
    role: UserRole


class UserCreate(schemas.BaseUserCreate):
    password: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    role: UserRole = UserRole.RESEARCHER
    client_salt: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")

    @field_validator("role")
    @classmethod
    def force_self_registered_role(cls, role: UserRole) -> UserRole:
        return UserRole.RESEARCHER


class UserUpdate(schemas.BaseUserUpdate):
    pass
