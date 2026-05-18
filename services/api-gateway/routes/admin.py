from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from clients.http import (
    AUTH_ADMIN_INTERNAL_TOKEN_HEADER,
    PROTECTED_FORWARD_STRIP_HEADERS,
    build_authenticated_forward_headers,
    forward_request,
)
from config import Settings, get_settings
from security import AuthContext, require_role

router = APIRouter(prefix="/admin", tags=["admin"])


async def _forward_admin_request(
    request: Request,
    *,
    auth: AuthContext,
    upstream_path: str,
    settings: Settings,
) -> Response:
    headers = build_authenticated_forward_headers(auth)
    headers[AUTH_ADMIN_INTERNAL_TOKEN_HEADER] = settings.auth_admin_internal_token
    return await forward_request(
        request,
        service="researcher-auth-service",
        upstream_base_url=settings.researcher_auth_base_url,
        upstream_path=upstream_path,
        settings=settings,
        forwarded_headers=headers,
        excluded_headers=PROTECTED_FORWARD_STRIP_HEADERS,
    )


@router.get("/users")
async def proxy_list_users(
    request: Request,
    auth: AuthContext = Depends(require_role("Admin")),
    settings: Settings = Depends(get_settings),
) -> Response:
    return await _forward_admin_request(
        request,
        auth=auth,
        upstream_path="/admin/users",
        settings=settings,
    )


@router.patch("/users/{user_id}/role")
async def proxy_update_user_role(
    user_id: UUID,
    request: Request,
    auth: AuthContext = Depends(require_role("Admin")),
    settings: Settings = Depends(get_settings),
) -> Response:
    return await _forward_admin_request(
        request,
        auth=auth,
        upstream_path=f"/admin/users/{user_id}/role",
        settings=settings,
    )
