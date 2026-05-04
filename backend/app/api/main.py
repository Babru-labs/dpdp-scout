"""
FastAPI app — DPDP Scout.

Lifespan + middleware + router registration only. Resource-specific code
lives under app.api.routers.* and app.api.background. Configuration
flows through app.config.settings.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app.api.routers import connections, health, scans
from app.auth.backend import auth_backend
from app.auth.users import fastapi_users
from app.config import settings
from app.db.session import get_session
from app.models import Organization
from app.schemas.users import UserCreate, UserRead, UserUpdate


# Uvicorn's LOGGING_CONFIG leaves the root logger without handlers, so
# application loggers at INFO level go nowhere. Attach one to the "app"
# parent logger so every submodule (app.api.background, etc.) inherits.
_app_logger = logging.getLogger("app")
if not _app_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    _app_logger.addHandler(_handler)
_app_logger.setLevel(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Boot-time setup: stash AWS account ID and the default-org UUID
    on app.state so dependencies can read them per request.

    PROMPT 2b NOTE: the default-org bootstrap goes away when real users
    + memberships replace `app.state.default_org_id`. Don't refactor it
    prematurely; the dependency seam is in app.api.dependencies.
    """
    app.state.aws_account_id = settings.dpdp_scout_aws_account_id

    async with get_session() as session:
        result = await session.execute(
            select(Organization).where(
                Organization.name == "default", Organization.not_deleted()
            )
        )
        org = result.scalar_one_or_none()
        if not org:
            org = Organization(name="default")
            session.add(org)
            await session.commit()
        app.state.default_org_id = org.id
    yield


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
app.include_router(health.router)

# fastapi-users routers — login, logout, register, password-reset, /users/me.
# Email verification routes intentionally NOT mounted (Level 1 doesn't gate
# on is_verified). Mount them when adding email verification.
app.include_router(
    fastapi_users.get_auth_router(auth_backend),
    prefix="/api/auth",
    tags=["auth"],
)
app.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate),
    prefix="/api/auth",
    tags=["auth"],
)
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
