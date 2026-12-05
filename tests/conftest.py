"""Pytest fixtures providing isolated per-test databases and ASGI test clients."""

import os
import shutil
import uuid
from pathlib import Path
from typing import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from callsentry.compliance.registry import seed_default_policies
from callsentry.config import get_settings
from callsentry.db.engine import dispose_engine, get_session_factory, init_db
from callsentry.main import create_app


@pytest_asyncio.fixture
async def test_env() -> AsyncIterator[Path]:
    base_tmp = Path(__file__).resolve().parents[1] / ".pytest_tmp"
    base_tmp.mkdir(parents=True, exist_ok=True)
    run_dir = base_tmp / f"run_{uuid.uuid4().hex[:10]}"
    run_dir.mkdir(parents=True, exist_ok=True)
    db_file = run_dir / "test_callsentry.db"
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    os.environ["EMBEDDED_WORKERS"] = "false"
    os.environ["SEED_DEMO_DATA"] = "false"
    os.environ["AUTH_REQUIRED"] = "true"
    os.environ["RATE_LIMIT_REQUESTS_PER_MINUTE"] = "60000"
    os.environ["RATE_LIMIT_BURST"] = "5000"
    os.environ["JOB_BASE_BACKOFF_SECONDS"] = "0.02"
    os.environ["JOB_MAX_BACKOFF_SECONDS"] = "0.1"
    get_settings.cache_clear()
    await dispose_engine()
    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            await seed_default_policies(session)
    yield run_dir
    await dispose_engine()
    get_settings.cache_clear()
    shutil.rmtree(run_dir, ignore_errors=True)


@pytest_asyncio.fixture
async def client(test_env: Path) -> AsyncIterator[AsyncClient]:
    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


ADMIN_HEADERS = {"X-API-Key": "cs_dev_admin_key_change_me"}
INGEST_HEADERS = {"X-API-Key": "cs_dev_ingest_key_change_me"}
AUDITOR_HEADERS = {"X-API-Key": "cs_dev_audit_key_change_me"}
VIEWER_HEADERS = {"X-API-Key": "cs_dev_view_key_change_me"}
