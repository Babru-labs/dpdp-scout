"""Sentry initialization — shared by API process (uvicorn) and worker
process (arq).

If `settings.sentry_dsn` is None we skip `sentry_sdk.init()` entirely.
The SDK becomes a no-op (cheap import, no network) which keeps dev /
test environments quiet without conditional imports scattered around
the codebase.

The `process` argument tags every event so we can split API vs worker
in the Sentry UI without reading stack traces.
"""
from __future__ import annotations

import logging
from typing import Optional

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from app.config import settings

logger = logging.getLogger(__name__)


def init_sentry(process: str) -> bool:
    """Initialize Sentry if SENTRY_DSN is set. Returns True if init ran.

    `process` is one of {'api', 'worker'} and tags every event for
    quick filtering in the Sentry UI.
    """
    if not settings.sentry_dsn:
        # Stay quiet in dev and tests. No `sentry_sdk.init()` call =
        # SDK is fully disabled with zero runtime cost.
        return False

    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        release=settings.sentry_release,
        traces_sample_rate=settings.sentry_traces_sample_rate,
        profiles_sample_rate=0.0,  # disabled — performance overhead
        send_default_pii=False,    # we add user.id explicitly via middleware
        integrations=[
            FastApiIntegration(),
            StarletteIntegration(),
            SqlalchemyIntegration(),
        ],
    )
    sentry_sdk.set_tag("process", process)
    logger.info(
        "sentry.initialized process=%s environment=%s release=%s",
        process, settings.sentry_environment, settings.sentry_release,
    )
    return True
