"""
Shared test fixtures.

Requires Postgres running at TEST_DATABASE_URL (default: localhost:5432/dpdp_scout_test).
Start with: docker compose up -d  (from the dpdp-scout/ project root)

Design notes
------------
* `setup_database` is a **synchronous** session-scoped fixture that uses
  asyncio.run() to create / drop all tables once per pytest session.
  Keeping it sync avoids the pytest-asyncio 0.24 deadlock that arises when
  a session-scoped async fixture and function-scoped async fixtures share the
  same event loop.

* Every async fixture creates a fresh async engine (with NullPool) so asyncpg
  connections are never reused across coroutines or event-loop contexts.
"""
import asyncio
import os
import secrets
import uuid

import pytest
import uuid6
from sqlalchemy.pool import NullPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy import select

from app.models import Base, Organization, AWSConnection


# ---------------------------------------------------------------------------
# Recognizer / classifier fixtures (module-scoped — spaCy load is slow)
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def analyzer_engine():
    """Bare Presidio AnalyzerEngine with predefined + Indian recognizers.

    Mirrors the build that classifier.py performs MINUS the date-stripping.
    Use this for raw-recognizer tests that want to observe what each
    recognizer does in isolation, including DATE_TIME spans.
    """
    from presidio_analyzer import AnalyzerEngine, RecognizerRegistry
    from presidio_analyzer.nlp_engine import NlpEngineProvider

    from app.classifiers.indian_recognizers import get_indian_recognizers

    config = {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}],
    }
    nlp_engine = NlpEngineProvider(nlp_configuration=config).create_engine()
    registry = RecognizerRegistry()
    registry.load_predefined_recognizers(nlp_engine=nlp_engine)
    for r in get_indian_recognizers():
        registry.add_recognizer(r)
    return AnalyzerEngine(registry=registry, nlp_engine=nlp_engine)


@pytest.fixture(scope="module")
def pii_classifier():
    """Production PIIClassifier (DOES strip DateRecognizer + DATE_TIME).

    Use this for accuracy / column-level tests that should reflect what
    runs in production scans.
    """
    from app.classifiers.classifier import PIIClassifier
    return PIIClassifier(confidence_threshold=0.5)

from app.config import settings  # noqa: E402

TEST_DATABASE_URL = settings.test_database_url


def _make_engine():
    return create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)


def _make_session(engine):
    return async_sessionmaker(engine, expire_on_commit=False)


# ---------------------------------------------------------------------------
# Session-scoped SYNC fixture — creates / drops tables once per run
# ---------------------------------------------------------------------------
@pytest.fixture(scope="session")
def setup_database():
    async def _create():
        engine = _make_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    async def _drop():
        engine = _make_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
        await engine.dispose()

    asyncio.run(_create())
    yield
    asyncio.run(_drop())


# ---------------------------------------------------------------------------
# Helper — wipe all rows between tests
# ---------------------------------------------------------------------------
async def _truncate_all():
    engine = _make_engine()
    Session = _make_session(engine)
    async with Session() as s:
        for table in reversed(Base.metadata.sorted_tables):
            await s.execute(table.delete())
        await s.commit()
    await engine.dispose()


# ---------------------------------------------------------------------------
# Function-scoped async fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
async def test_engine(setup_database):
    """Yields a fresh async engine (NullPool) per test.

    Also patches `app.db.session.async_session_factory` to point at this
    test engine for the duration of the test, so any code that opens a
    session via the module-level factory (e.g., `app.tasks.scan` running
    inside the Arq worker) hits the test DB rather than the prod one.
    The `client` fixture does the same patch — using both fixtures in
    the same test is safe; they patch to compatible factories.
    """
    from app.db import session as db_module
    engine = _make_engine()
    Session = _make_session(engine)
    original_factory = db_module.async_session_factory
    db_module.async_session_factory = Session
    try:
        yield engine
    finally:
        db_module.async_session_factory = original_factory
        await engine.dispose()


@pytest.fixture(autouse=True)
async def _truncate_after_each(setup_database):
    """Wipe all rows after every test. Autouse + only depends on
    setup_database, so it's set up FIRST and torn down LAST — well after
    every other fixture has closed its sessions/engines. Centralizing the
    truncate here avoids the deadlock that arises when both `db` and
    `client` fixtures call `_truncate_all` in their own teardown and one
    is still holding row locks.
    """
    yield
    await _truncate_all()


@pytest.fixture
async def db(setup_database) -> AsyncSession:
    """Function-scoped session.

    Explicit rollback before close: tests that only `flush()` (without
    commit) leave the session in an open transaction holding SHARE locks
    on FK parents. The autouse `_truncate_after_each` runs after this
    fixture's teardown, by which point we've rolled back and disposed.
    """
    engine = _make_engine()
    Session = _make_session(engine)
    session = Session()
    try:
        yield session
    finally:
        await session.rollback()
        await session.close()
        await engine.dispose()


@pytest.fixture
async def connection(authenticated_client, db: AsyncSession) -> AWSConnection:
    """A persisted AWSConnection in the founder's org.

    Multi-tenancy note: previously this fixture made its own org; now it
    uses the org that `authenticated_client` set up so the founder can
    actually access the connection through the API (which scopes by
    org_id from membership).
    """
    conn = AWSConnection(
        org_id=authenticated_client.test_org.id,
        role_arn="arn:aws:iam::123456789012:role/DPDPScoutScanner",
        external_id=secrets.token_urlsafe(32),
        region="ap-south-1",
    )
    db.add(conn)
    await db.flush()
    return conn


@pytest.fixture
async def client(setup_database):
    """httpx AsyncClient pointed at the FastAPI app with DB wired to the
    test engine. Does NOT trigger the ASGI lifespan; sets only what the
    lifespan would set (aws_account_id, arq_pool). Row cleanup is
    centralized in `_truncate_after_each`.

    Arq pool is replaced with an AsyncMock so POST /api/scans returns
    immediately without trying to talk to real Redis. Tests that want to
    assert enqueue happened can read `app.state.arq_pool.enqueue_job`
    directly. Tests that want the scan job to actually run should call
    `app.tasks.scan._execute_scan` directly (see test_scan_resilience.py).

    Multi-tenancy note: `default_org_id` is no longer stashed on
    app.state — routes resolve org from the authenticated user's
    membership. Use the `authenticated_client` fixture (which creates a
    User + Org + Membership) for any test that hits a protected route.
    """
    from unittest.mock import AsyncMock

    from httpx import ASGITransport, AsyncClient

    from app.api.main import app
    from app.db import session as db_module
    from app.db.session import get_db

    engine = _make_engine()
    Session = _make_session(engine)

    # Patch module-level session factory (used by the Arq worker / scan job)
    original_factory = db_module.async_session_factory
    db_module.async_session_factory = Session

    # Provide a test account ID so the CFN template endpoint works without a real env var
    app.state.aws_account_id = os.environ.get("DPDP_SCOUT_AWS_ACCOUNT_ID", "123456789012")

    # Replace the Arq pool with an async mock — tests don't need real Redis.
    # Tests that want to assert enqueue can do:
    #   client.app.state.arq_pool.enqueue_job.assert_awaited_with(...)
    app.state.arq_pool = AsyncMock()

    # Override the FastAPI get_db dependency for route handlers
    async def override_get_db():
        async with Session() as s:
            yield s

    app.dependency_overrides[get_db] = override_get_db

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c

    app.dependency_overrides.clear()
    db_module.async_session_factory = original_factory
    await engine.dispose()
    # _truncate_all happens centrally via `_truncate_after_each` so it
    # only runs once and only after every fixture has released its
    # session/connection.


# ---------------------------------------------------------------------------
# User + Org + Membership fixtures for the multi-tenant test stack.
#
# `authenticated_client` is the workhorse — most existing tests just need
# "an authenticated request". It creates a founder User + a fresh Org +
# an admin Membership, logs in, and sets X-Org-Id on the client headers.
#
# For tests that need to vary the role (RBAC), use `make_user` / `make_org`
# / `make_membership` helpers which let the test compose the exact
# user/org/role triplet it needs.
# ---------------------------------------------------------------------------
# email-validator rejects .test, .invalid, .local TLDs (RFC 6761).
TEST_USER_EMAIL = "founder@example.com"
TEST_USER_PASSWORD = "founder-password-12345"
TEST_ORG_NAME = "Founder Org"


async def _create_user_and_membership(
    db_session_factory,
    *,
    email: str,
    password: str,
    org_name: str,
    role: str = "admin",
    name: str | None = None,
) -> tuple:
    """Insert User + Organization + Membership directly via the DB.
    Returns (user, org, membership). Bypasses the (disabled) registration
    endpoint and the auth router."""
    from fastapi_users.password import PasswordHelper

    from app.models import Membership, Organization, User
    helper = PasswordHelper()
    async with db_session_factory() as s:
        user = User(
            id=uuid.uuid4(),
            email=email.lower(),
            hashed_password=helper.hash(password),
            is_active=True,
            is_superuser=False,
            is_verified=True,
            name=name,
        )
        org = Organization(name=org_name)
        s.add(user)
        s.add(org)
        await s.flush()
        membership = Membership(
            user_id=user.id,
            org_id=org.id,
            role=role,
        )
        s.add(membership)
        await s.commit()
        await s.refresh(user)
        await s.refresh(org)
        await s.refresh(membership)
        # Detach from session so callers can read attributes without triggering IO
        s.expunge(user)
        s.expunge(org)
        s.expunge(membership)
        return user, org, membership


@pytest.fixture
async def authenticated_client(client):
    """Founder user + fresh org + admin membership; logged in; X-Org-Id set.

    Use this for any test that hits a protected route. The user's role is
    'admin' so role-gated routes work. RBAC-specific tests should use the
    `make_user_with_role` helper (see test_rbac.py) instead.
    """
    engine = _make_engine()
    Session = _make_session(engine)
    user, org, _ = await _create_user_and_membership(
        Session,
        email=TEST_USER_EMAIL,
        password=TEST_USER_PASSWORD,
        org_name=TEST_ORG_NAME,
        role="admin",
        name="Test Founder",
    )

    login = await client.post(
        "/api/auth/login",
        data={"username": TEST_USER_EMAIL, "password": TEST_USER_PASSWORD},
    )
    assert login.status_code == 204, f"login: {login.status_code} {login.text}"

    # Pin the active org via X-Org-Id so the founder's org is unambiguous
    # even when other tests add more memberships in the same DB.
    client.headers["X-Org-Id"] = str(org.id)
    # Stash for tests that want to introspect.
    client.test_user = user  # type: ignore[attr-defined]
    client.test_org = org  # type: ignore[attr-defined]
    yield client
    # Dispose the engine we opened, otherwise asyncpg leaves background
    # tasks pending and pytest-asyncio's event loop teardown hangs.
    await engine.dispose()


@pytest.fixture
async def db_session_factory():
    """Yields a per-test async_sessionmaker so a test can build extra
    users/orgs/memberships directly. Async fixture so we can dispose the
    engine on teardown — leaking it deadlocks pytest-asyncio's event loop."""
    engine = _make_engine()
    yield _make_session(engine)
    await engine.dispose()
