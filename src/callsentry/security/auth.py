"""Authentication (API Key + JWT) and Role-Based Access Control (RBAC)."""

import hmac
from dataclasses import dataclass
from typing import Optional, Set

import jwt
from fastapi import Header, HTTPException, status

from callsentry.config import get_settings

# Role hierarchy and permissions
ROLE_PERMISSIONS: dict[str, Set[str]] = {
    "admin": {"ingest", "read", "audit", "policy:write", "invariant:run", "admin"},
    "auditor": {"read", "audit", "invariant:run"},
    "ingestor": {"ingest", "read"},
    "viewer": {"read"},
}


@dataclass(frozen=True)
class Principal:
    """Authenticated caller identity and role."""

    subject: str
    role: str
    auth_method: str

    def has_permission(self, perm: str) -> bool:
        return perm in ROLE_PERMISSIONS.get(self.role, set())


def authenticate_request(
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> Principal:
    """Validate API key or Bearer JWT and return a Principal."""
    settings = get_settings()
    if not settings.auth_required:
        return Principal(subject="anonymous-dev", role="admin", auth_method="disabled")

    # 1. Check X-API-Key with constant-time comparison
    if x_api_key:
        key_map = settings.parsed_api_keys()
        for configured_key, role in key_map.items():
            if hmac.compare_digest(x_api_key, configured_key):
                return Principal(
                    subject=f"apikey:{role}",
                    role=role,
                    auth_method="api_key",
                )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )

    # 2. Check Bearer JWT
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        try:
            payload = jwt.decode(
                token,
                settings.jwt_secret,
                algorithms=[settings.jwt_algorithm],
            )
            role = str(payload.get("role", "viewer")).lower()
            if role not in ROLE_PERMISSIONS:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Unsupported role in token",
                )
            return Principal(
                subject=str(payload.get("sub", "jwt-user")),
                role=role,
                auth_method="jwt",
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Invalid bearer token: {exc}",
            ) from exc

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing credentials (provide X-API-Key or Bearer JWT)",
    )


def require_permission(principal: Principal, permission: str) -> None:
    """Enforce RBAC permission on the authenticated principal."""
    if not principal.has_permission(permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{principal.role}' lacks required permission '{permission}'",
        )
