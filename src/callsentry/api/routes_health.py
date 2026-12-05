"""Health, queue health, and auth token exchange routes."""

from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from callsentry.analytics.service import get_queue_and_system_health
from callsentry.api.deps import get_db_session, require_read
from callsentry.config import get_settings
from callsentry.db.engine import check_db_health
from callsentry.security.auth import Principal, authenticate_request

router = APIRouter(tags=["health"])


@router.get("/health")
async def liveness_health(request: Request):
    db_ok = await check_db_health()
    worker_pool = getattr(request.app.state, "worker_pool", None)
    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "unreachable",
        "embedded_workers_running": bool(worker_pool.is_running) if worker_pool else False,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/api/v1/health")
async def detailed_health(
    request: Request,
    principal: Principal = Depends(require_read),
    session: AsyncSession = Depends(get_db_session),
):
    db_ok = await check_db_health()
    worker_pool = getattr(request.app.state, "worker_pool", None)
    sys_health = await get_queue_and_system_health(session, worker_pool=worker_pool)
    return {
        "status": "healthy" if db_ok else "degraded",
        "database": "connected" if db_ok else "unreachable",
        **sys_health,
    }


@router.post("/api/v1/auth/token")
async def issue_jwt_token(principal: Principal = Depends(authenticate_request)):
    """Exchange a valid API key for a short-lived signed JWT bearer token."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": principal.subject,
            "role": principal.role,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=8)).timestamp()),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    return {"access_token": token, "token_type": "bearer", "role": principal.role}
