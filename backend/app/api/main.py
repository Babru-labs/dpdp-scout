"""
FastAPI app — DPDP Scout.

Lifespan + middleware + router registration only. Resource-specific code
lives under app.api.routers.*. Scan execution lives in app.tasks.scan
(runs in a separate Arq worker process; see app/tasks/worker.py).
Configuration flows through app.config.settings.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Sentry init runs before the FastAPI app is constructed so the
# integrations can patch Starlette's middleware stack at the right
# moment. Guarded by SENTRY_DSN — no-op when unset.
from app.observability import init_sentry  # noqa: E402

init_sentry(process="api")

from app.api.routers import (
    audit,
    connections,
    health,
    notifications,
    scans,
    schedules,
    users,
)
from app.auth.backend import auth_backend
from app.auth.users import fastapi_users
from app.config import settings
from app.schemas.users import UserRead, UserUpdate  # noqa: F401  (UserCreate kept in schemas for future re-enable of register router)


# Uvicorn's LOGGING_CONFIG leaves the root logger without handlers, so
# application loggers at INFO level go nowhere. Attach one to the "app"
# parent logger so every submodule (app.tasks.scan, etc.) inherits.
_app_logger = logging.getLogger("app")
if not _app_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    _app_logger.addHandler(_handler)
_app_logger.setLevel(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Boot-time setup. Two responsibilities:

    1. Stash AWS account ID on app.state so the cloudformation route
       can read it.
    2. Open the Arq Redis pool used by POST /api/scans to enqueue scan
       jobs. If Redis is unreachable at boot, the app fails fast with a
       clear connection error — better than dropping enqueue calls
       silently when the API is up but Redis isn't.

    Multi-tenancy note: the default-org bootstrap is gone. Org context
    flows through app.api.dependencies.current_org per request, derived
    from the authenticated user's memberships. New customers are
    onboarded via scripts/create_customer.py, not via API.
    """
    app.state.aws_account_id = settings.dpdp_scout_aws_account_id
    app.state.arq_pool = await create_pool(
        RedisSettings.from_dsn(settings.redis_url)
    )
    try:
        yield
    finally:
        await app.state.arq_pool.aclose()


app = FastAPI(
    title="DPDP Scout",
    description="DPDP Act compliance scanning for Indian tech companies.",
    version="0.3.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(connections.router)
app.include_router(scans.router)
app.include_router(schedules.router)  # /api/connections/{id}/schedule
app.include_router(notifications.router)  # /api/notifications/channels[+prefs]
app.include_router(audit.router)  # /api/audit (read-only audit log)
app.include_router(health.router)
app.include_router(users.router)  # /api/users/me/memberships (multi-tenancy)

# fastapi-users routers — login, logout, register, password-reset, /users/me.
# Email verification routes intentionally NOT mounted (Level 1 doesn't gate
# on is_verified). Mount them when adding email verification.
app.include_router(
    fastapi_users.get_auth_router(auth_backend),
    prefix="/api/auth",
    tags=["auth"],
)
# Self-registration is intentionally disabled (closed-beta posture).
# New customers are onboarded via scripts/create_customer.py, which
# atomically creates User + Organization + Membership(role=admin).
#
# When opening to public signup (Prompt 9 + SSO), re-enable this router
# AND add: captcha or rate limiting; email verification gate; a
# UserManager.on_after_register hook that creates a fresh Organization
# + admin Membership for the new user.
#
# app.include_router(
#     fastapi_users.get_register_router(UserRead, UserCreate),
#     prefix="/api/auth",
#     tags=["auth"],
# )
app.include_router(
    fastapi_users.get_reset_password_router(),
    prefix="/api/auth",
    tags=["auth"],
)
app.include_router(
    fastapi_users.get_users_router(UserRead, UserUpdate),
    prefix="/api/users",
    tags=["users"],
)
