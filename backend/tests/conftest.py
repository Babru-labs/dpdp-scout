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
    """Yields a fresh async engine (NullPool) per test."""
    engine = _make_engine()
    yield engine
    await engine.dispose()


@pytest.fixture
async def db(setup_database) -> AsyncSession:
    """Function-scoped session. Wipes all rows after each test."""
    engine = _make_engine()
    Session = _make_session(engine)
    async with Session() as session:
        yield session
    await engine.dispose()
    await _truncate_all()


@pytest.fixture
async def connection(db: AsyncSession) -> AWSConnection:
    """A persisted AWSConnection for tests that construct Scan rows directly.

    Uses a dedicated org so it doesn't conflict with 'default' org tests.
    Flushed (not committed) — lives for the duration of the test's db session.
    """
    org = Organization(name=f"conn-fixture-org-{uuid6.uuid7()}")
    db.add(org)
    await db.flush()
    conn = AWSConnection(
        org_id=org.id,
        role_arn="arn:aws:iam::123456789012:role/DPDPScoutScanner",
        external_id=secrets.token_urlsafe(32),
        region="ap-south-1",
    )
    db.add(conn)
    await db.flush()
    return conn


@pytest.fixture
async def client(setup_database):
    """
    httpx AsyncClient pointed at the FastAPI app with DB wired to the test engine.
    Does NOT trigger the ASGI lifespan — populates app.state manually instead.
    Wipes all rows after each test.
    """
    from httpx import ASGITransport, AsyncClient

    from app.api.main import app
    from app.db import session as db_module
    from app.db.session import get_db

    engine = _make_engine()
    Session = _make_session(engine)

    # Patch module-level session factory (used by background tasks)
    original_factory = db_module.async_session_factory
    db_module.async_session_factory = Session

    # Replicate what the ASGI lifespan does: ensure the default org row exists
    async with Session() as s:
        result = await s.execute(
            select(Organization).where(Organization.name == "default")
        )
        org = result.scalar_one_or_none()
        if not org:
            org = Organization(name="default")
            s.add(org)
            await s.commit()
        app.state.default_org_id = org.id

    # Provide a test account ID so the CFN template endpoint works without a real env var
    app.state.aws_account_id = os.environ.get("DPDP_SCOUT_AWS_ACCOUNT_ID", "123456789012")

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
    await _truncate_all()


# ---------------------------------------------------------------------------
# Authenticated client — for tests that hit protected routes (post-Prompt-2b).
# Registers a fresh user and logs in so the AsyncClient carries the auth
# cookie automatically. Use this in tests that previously used `client` for
# /api/connections, /api/scans, /api/users/me etc.
# ---------------------------------------------------------------------------
# email-validator rejects .test, .invalid, .local TLDs (reserved per RFC 6761).
# Use the standard example.com domain that's reserved for documentation.
TEST_USER_EMAIL = "test@example.com"
TEST_USER_PASSWORD = "test-password-12345"


@pytest.fixture
async def authenticated_client(client):
    """`client` already wires DB + default org. Layer auth on top: register
    the test user (if not already present) and log in. Cookie sticks on
    the AsyncClient for the rest of the test."""
    # Register — 201 on first call, 400 on subsequent (idempotent here
    # because each test wipes DB; if a prior test left rows, the post-test
    # _truncate_all clears users too).
    reg = await client.post(
        "/api/auth/register",
        json={
            "email": TEST_USER_EMAIL,
            "password": TEST_USER_PASSWORD,
            "name": "Test User",
        },
    )
    assert reg.status_code in (201, 400), f"register: {reg.status_code} {reg.text}"

    # Log in (form-encoded, per OAuth2-password convention used by fastapi-users)
    login = await client.post(
        "/api/auth/login",
        data={"username": TEST_USER_EMAIL, "password": TEST_USER_PASSWORD},
    )
    assert login.status_code == 204, f"login: {login.status_code} {login.text}"
    yield client
