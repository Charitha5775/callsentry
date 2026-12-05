"""FastAPI application entrypoint, lifespan management, tracing middleware, and error handlers."""

import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from callsentry import __version__
from callsentry.api import (
    routes_analytics,
    routes_calls,
    routes_events,
    routes_health,
    routes_invariants,
    routes_policies,
    routes_violations,
)
from callsentry.compliance.registry import seed_default_policies
from callsentry.config import get_settings
from callsentry.db.engine import dispose_engine, get_session_factory, init_db
from callsentry.logging_setup import configure_logging, request_id_ctx
from callsentry.pipeline.worker import WorkerPool
from callsentry.seed.demo_loader import run_demo_seed_and_drain

logger = logging.getLogger("callsentry.app")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Starting CallSentry v%s (env=%s)", __version__, settings.app_env)

    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            seeded_rules = await seed_default_policies(session)
            if seeded_rules:
                logger.info("Seeded %d default compliance rules", seeded_rules)

    if settings.seed_demo_data:
        seeded_events = await run_demo_seed_and_drain(factory)
        if seeded_events:
            logger.info("Loaded and processed %d clearly labeled synthetic demo events", seeded_events)

    worker_pool: WorkerPool | None = None
    if settings.embedded_workers:
        worker_pool = WorkerPool(concurrency=settings.worker_concurrency)
        await worker_pool.start()
    app.state.worker_pool = worker_pool

    try:
        yield
    finally:
        if worker_pool is not None:
            await worker_pool.stop(timeout=15.0)
        await dispose_engine()
        logger.info("CallSentry shutdown complete")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="CallSentry Compliance & Invariant Platform",
        version=__version__,
        description="Enterprise AI Voice Agent Safety, Compliance Monitoring & Invariant Verification",
        lifespan=lifespan,
    )

    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_tracing_middleware(request: Request, call_next):
        trace_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:16]}"
        token = request_id_ctx.set(trace_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = trace_id
            return response
        finally:
            request_id_ctx.reset(token)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "type": "HTTP_ERROR",
                    "status_code": exc.status_code,
                    "detail": exc.detail,
                    "trace_id": request_id_ctx.get(),
                }
            },
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "type": "SCHEMA_VALIDATION_ERROR",
                    "status_code": 422,
                    "detail": jsonable_encoder(exc.errors()),
                    "trace_id": request_id_ctx.get(),
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "type": "INTERNAL_SERVER_ERROR",
                    "status_code": 500,
                    "detail": "An unexpected internal error occurred.",
                    "trace_id": request_id_ctx.get(),
                }
            },
        )

    app.include_router(routes_health.router)
    app.include_router(routes_events.router)
    app.include_router(routes_calls.router)
    app.include_router(routes_violations.router)
    app.include_router(routes_policies.router)
    app.include_router(routes_analytics.router)
    app.include_router(routes_invariants.router)

    # Serve prebuilt frontend SPA if present (standalone Docker/local single-process mode)
    dist_dir = Path(__file__).resolve().parents[1] / "dashboard" / "dist"
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="dashboard")

    return app


app = create_app()
