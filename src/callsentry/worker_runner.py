"""Standalone asynchronous worker process entrypoint with graceful signal handling."""

import asyncio
import logging
import signal

from callsentry.compliance.registry import seed_default_policies
from callsentry.config import get_settings
from callsentry.db.engine import dispose_engine, get_session_factory, init_db
from callsentry.logging_setup import configure_logging
from callsentry.pipeline.worker import WorkerPool

logger = logging.getLogger("callsentry.worker_runner")


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Initializing standalone CallSentry worker runner (concurrency=%d)", settings.worker_concurrency)

    await init_db()
    factory = get_session_factory()
    async with factory() as session:
        async with session.begin():
            await seed_default_policies(session)

    pool = WorkerPool(concurrency=settings.worker_concurrency)
    await pool.start()

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        await stop_event.wait()
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        logger.info("Shutdown signal received; draining active jobs...")
        await pool.stop(timeout=15.0)
        await dispose_engine()
        logger.info("Standalone worker runner exited cleanly")


if __name__ == "__main__":
    asyncio.run(main())
