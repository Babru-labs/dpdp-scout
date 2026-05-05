"""Arq worker definition.

Run with:
    cd backend
    arq app.tasks.worker.WorkerSettings

Or via the Makefile:
    make worker

Local dev needs TWO terminals — uvicorn for the API, arq for the worker.
A scan POSTed at the API enqueues a job in Redis; this worker picks it
up and runs the orchestrator. If the worker is down, the API still
returns 202-style "started" but nothing executes until the worker comes
back. The janitor catches anything that's been stuck for too long.
"""
from __future__ import annotations

from arq import cron
from arq.connections import RedisSettings

from app.config import settings
from app.tasks.janitor import mark_stuck_scans_failed
from app.tasks.scan import run_scan_job


def _redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def startup(ctx: dict) -> None:
    """Worker startup hook. Currently a no-op.

    Future optimization candidate: build a single PIIClassifier per
    worker and stash it in ctx so each scan doesn't re-load spaCy
    (~1.5s per scan today). Revisit when scan volume warrants it.
    """
    pass


async def shutdown(ctx: dict) -> None:
    """Worker shutdown hook. Currently a no-op."""
    pass


class WorkerSettings:
    """Arq picks this class up by qualified module path."""

    functions = [run_scan_job]
    cron_jobs = [
        # Run the janitor at the top of every minute (second=0).
        # We document `janitor_interval_seconds` as configurable but
        # arq cron is minute-grained; the timeout default (10 min) is
        # 10x the cron cadence, so this is comfortably fast enough.
        cron(mark_stuck_scans_failed, second={0}),
    ]
    redis_settings = _redis_settings()
    on_startup = startup
    on_shutdown = shutdown

    # No automatic retries on scan failures — masking a real error with
    # a silent retry hurts more than it helps. Operators / customers
    # retry from the UI when they understand why it failed.
    max_tries = 1

    # Hard cap; the janitor catches stuck scans at scan_timeout_seconds
    # (default 10 min) which is well under this. Set this 50% above
    # janitor timeout so a slow-but-progressing scan isn't yanked.
    job_timeout = 900  # 15 min
