"""Shared API dependencies: DB session, authentication, RBAC, rate limiting, and tracing."""

from typing import AsyncIterator

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.config import get_settings
from callsentry.db.engine import get_session_factory, get_sqlite_lock, is_sqlite_backend
from callsentry.security.auth import Principal, authenticate_request, require_permission
from callsentry.security.rate_limit import TokenBucketRateLimiter

_rate_limiter: TokenBucketRateLimiter | None = None


def get_rate_limiter() -> TokenBucketRateLimiter:
    global _rate_limiter
    if _rate_limiter is None:
        settings = get_settings()
        _rate_limiter = TokenBucketRateLimiter(
            requests_per_minute=settings.rate_limit_requests_per_minute,
            burst=settings.rate_limit_burst,
        )
    return _rate_limiter


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = get_session_factory()
    if is_sqlite_backend() and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        async with get_sqlite_lock():
            async with factory() as session:
                try:
                    yield session
                    await session.commit()
                except Exception:
                    await session.rollback()
                    raise
    else:
        async with factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise


def enforce_rate_limit(request: Request, principal: Principal, cost: float = 1.0) -> None:
    limiter = get_rate_limiter()
    client_host = request.client.host if request.client else "unknown"
    key = f"{principal.subject}:{client_host}"
    allowed, retry_after = limiter.allow(key, cost=cost)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Retry after {retry_after}s",
            headers={"Retry-After": str(retry_after)},
        )


def require_read(principal: Principal = Depends(authenticate_request)) -> Principal:
    require_permission(principal, "read")
    return principal


def require_ingest(principal: Principal = Depends(authenticate_request)) -> Principal:
    require_permission(principal, "ingest")
    return principal


def require_audit(principal: Principal = Depends(authenticate_request)) -> Principal:
    require_permission(principal, "audit")
    return principal


def require_policy_write(principal: Principal = Depends(authenticate_request)) -> Principal:
    require_permission(principal, "policy:write")
    return principal
