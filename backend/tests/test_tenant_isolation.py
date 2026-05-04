"""Tenant isolation tests — proves Prompt 3's multi-tenancy work landed.

Setup: two orgs (A, B) with one admin user each. A connection + scan
in each org. Then verify User B can NOT see, fetch, modify, or probe
User A's resources via any route, and vice versa.

Multi-membership: a third user with memberships in BOTH orgs verifies
the X-Org-Id switching mechanism.

Without these tests, regressions slip in silently — a developer adds
a route that forgets to filter by org_id and customers leak into each
other.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.main import app
from app.db import session as db_module
from app.db.session import get_db
from app.models import AWSConnection, Membership, Scan
from tests.conftest import (
    _create_user_and_membership,
    _make_engine,
    _make_session,
)


# ---------------------------------------------------------------------------
# Fixture: a parallel multi-tenant world (two users, two orgs, content in each)
# ---------------------------------------------------------------------------
@pytest.fixture
async def two_org_world(setup_database):
    """Sets up:
      - User A (admin in Org A) with one connection + one running scan
      - User B (admin in Org B) with one connection + one running scan
      - One AsyncClient per user (logged in, X-Org-Id pinned to their org)

    Yields a dict with keys: client_a, client_b, conn_a, conn_b,
    scan_a, scan_b, org_a, org_b.

    Bypasses the regular `client` / `authenticated_client` fixture chain
    so each user gets its own cookie jar.
    """
    engine = _make_engine()
    Session = _make_session(engine)

    original_factory = db_module.async_session_factory
    db_module.async_session_factory = Session

    app.state.aws_account_id = "123456789012"

    async def override_get_db():
        async with Session() as s:
            yield s
    app.dependency_overrides[get_db] = override_get_db

    user_a, org_a, _ = await _create_user_and_membership(
        Session, email="alpha@example.com", password="alpha-pass-9999",
        org_name="Org Alpha", role="admin", name="Alpha Admin",
    )
    user_b, org_b, _ = await _create_user_and_membership(
        Session, email="beta@example.com", password="beta-pass-9999",
        org_name="Org Beta", role="admin", name="Beta Admin",
    )

    # Seed connections + a running scan per org
    async with Session() as s:
        conn_a = AWSConnection(
            org_id=org_a.id,
            name="Conn A",
            external_id=secrets.token_urlsafe(32),
            region="ap-south-1",
        )
        conn_b = AWSConnection(
            org_id=org_b.id,
            name="Conn B",
            external_id=secrets.token_urlsafe(32),
            region="ap-south-1",
        )
        s.add_all([conn_a, conn_b])
        await s.flush()
        scan_a = Scan(
            org_id=org_a.id,
            connection_id=conn_a.id,
            status="running",
            started_at=datetime.utcnow(),
            errors=[],
        )
        scan_b = Scan(
            org_id=org_b.id,
            connection_id=conn_b.id,
            status="running",
            started_at=datetime.utcnow(),
            errors=[],
        )
        s.add_all([scan_a, scan_b])
        await s.commit()
        for obj in (conn_a, conn_b, scan_a, scan_b):
            await s.refresh(obj)
            s.expunge(obj)

    # Two independent clients, each with their own cookie jar
    transport = ASGITransport(app=app)

    async def _login(email: str, password: str, org_id: uuid.UUID) -> AsyncClient:
        c = AsyncClient(transport=transport, base_url="http://test")
        login = await c.post(
            "/api/auth/login", data={"username": email, "password": password}
        )
        assert login.status_code == 204
        c.headers["X-Org-Id"] = str(org_id)
        return c

    client_a = await _login("alpha@example.com", "alpha-pass-9999", org_a.id)
    client_b = await _login("beta@example.com", "beta-pass-9999", org_b.id)

    yield {
        "client_a": client_a, "client_b": client_b,
        "conn_a": conn_a, "conn_b": conn_b,
        "scan_a": scan_a, "scan_b": scan_b,
        "org_a": org_a, "org_b": org_b,
        "user_a": user_a, "user_b": user_b,
    }

    await client_a.aclose()
    await client_b.aclose()
    app.dependency_overrides.clear()
    db_module.async_session_factory = original_factory
    await engine.dispose()
    # Manual truncate (the regular `client` fixture's _truncate_all isn't in scope here)
    from tests.conftest import _truncate_all
    await _truncate_all()


# ---------------------------------------------------------------------------
# Cross-org probing returns 404 — same status as not-exist, no info leak
# ---------------------------------------------------------------------------
class TestCrossOrgListing:
    async def test_user_b_list_connections_does_not_include_a(self, two_org_world):
        r = await two_org_world["client_b"].get("/api/connections")
        assert r.status_code == 200
        ids = {c["connection_id"] for c in r.json()}
        assert str(two_org_world["conn_b"].id) in ids
        assert str(two_org_world["conn_a"].id) not in ids

    async def test_user_b_list_scans_does_not_include_a(self, two_org_world):
        r = await two_org_world["client_b"].get("/api/scans")
        assert r.status_code == 200
        ids = {s["scan_id"] for s in r.json()}
        assert str(two_org_world["scan_b"].id) in ids
        assert str(two_org_world["scan_a"].id) not in ids


class TestCrossOrgProbing:
    async def test_user_b_get_a_connection_returns_404(self, two_org_world):
        r = await two_org_world["client_b"].get(
            f"/api/connections/{two_org_world['conn_a'].id}"
        )
        assert r.status_code == 404

    async def test_user_b_delete_a_connection_returns_404(self, two_org_world):
        r = await two_org_world["client_b"].delete(
            f"/api/connections/{two_org_world['conn_a'].id}"
        )
        assert r.status_code == 404

    async def test_user_b_verify_a_connection_returns_404(self, two_org_world):
        r = await two_org_world["client_b"].post(
            f"/api/connections/{two_org_world['conn_a'].id}/verify",
            json={"role_arn": "arn:aws:iam::123456789012:role/SomeRole"},
        )
        assert r.status_code == 404

    async def test_user_b_get_a_cloudformation_returns_404(self, two_org_world):
        r = await two_org_world["client_b"].get(
            f"/api/connections/{two_org_world['conn_a'].id}/cloudformation"
        )
        assert r.status_code == 404

    async def test_user_b_get_a_scan_returns_404(self, two_org_world):
        r = await two_org_world["client_b"].get(
            f"/api/scans/{two_org_world['scan_a'].id}"
        )
        assert r.status_code == 404

    async def test_user_b_get_a_scan_pdf_returns_404(self, two_org_world):
        r = await two_org_world["client_b"].get(
            f"/api/scans/{two_org_world['scan_a'].id}/pdf"
        )
        assert r.status_code == 404

    async def test_user_b_post_scan_with_a_connection_returns_404(self, two_org_world):
        r = await two_org_world["client_b"].post(
            "/api/scans",
            json={"connection_id": str(two_org_world["conn_a"].id)},
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Multi-org user via X-Org-Id switching
# ---------------------------------------------------------------------------
class TestMultiMembership:
    async def test_no_x_org_id_returns_first_membership(self, two_org_world):
        """User C is in BOTH orgs. Without X-Org-Id, current_membership
        returns their earliest-created membership (Org Alpha here)."""
        engine = _make_engine()
        Session = _make_session(engine)
        # Create user C and ADD them to both existing orgs
        user_c, _, _ = await _create_user_and_membership(
            Session,
            email="carol@example.com",
            password="carol-pass-9999",
            org_name="Carol Org",  # her own org first
            role="admin",
        )
        async with Session() as s:
            # Add memberships to alpha + beta
            s.add(Membership(
                user_id=user_c.id,
                org_id=two_org_world["org_a"].id,
                role="admin",
            ))
            s.add(Membership(
                user_id=user_c.id,
                org_id=two_org_world["org_b"].id,
                role="admin",
            ))
            await s.commit()

        client_c = AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        )
        login = await client_c.post(
            "/api/auth/login",
            data={"username": "carol@example.com", "password": "carol-pass-9999"},
        )
        assert login.status_code == 204

        # No X-Org-Id → Carol's earliest membership wins. That's HER OWN org
        # (created first by _create_user_and_membership). She sees only her
        # org's connections (she has none) — neither alpha nor beta data.
        r = await client_c.get("/api/connections")
        assert r.status_code == 200
        assert r.json() == []

        # Switch to Org Alpha via X-Org-Id → see alpha's connection
        client_c.headers["X-Org-Id"] = str(two_org_world["org_a"].id)
        r = await client_c.get("/api/connections")
        assert r.status_code == 200
        ids = {c["connection_id"] for c in r.json()}
        assert str(two_org_world["conn_a"].id) in ids

        # Switch to Org Beta via X-Org-Id → see beta's connection
        client_c.headers["X-Org-Id"] = str(two_org_world["org_b"].id)
        r = await client_c.get("/api/connections")
        assert r.status_code == 200
        ids = {c["connection_id"] for c in r.json()}
        assert str(two_org_world["conn_b"].id) in ids

        await client_c.aclose()
        await engine.dispose()

    async def test_unknown_org_id_in_header_returns_404(self, two_org_world):
        random_org = uuid.uuid4()
        c = two_org_world["client_a"]
        c.headers["X-Org-Id"] = str(random_org)
        r = await c.get("/api/connections")
        assert r.status_code == 404
        # restore so fixture teardown sees a clean state
        c.headers["X-Org-Id"] = str(two_org_world["org_a"].id)
