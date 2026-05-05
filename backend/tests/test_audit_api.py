"""GET /api/audit — pagination, filtering, tenant isolation, RBAC.

Cursor-pagination property: id is uuid7 (time-ordered) so
`id < cursor ORDER BY id DESC` paginates without a separate sort key.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta

import pytest
import uuid6
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.main import app
from app.db import session as db_module
from app.db.session import get_db
from app.models import AuditEvent, Membership, Organization
from tests.conftest import (
    _create_user_and_membership,
    _make_engine,
    _make_session,
    _truncate_all,
)


# ---------------------------------------------------------------------------
# Two-org world for tenant isolation tests
# ---------------------------------------------------------------------------
@pytest.fixture
async def audit_world(setup_database):
    engine = _make_engine()
    Session = _make_session(engine)
    original_factory = db_module.async_session_factory
    db_module.async_session_factory = Session
    app.state.aws_account_id = "123456789012"
    from unittest.mock import AsyncMock
    app.state.arq_pool = AsyncMock()

    async def override_get_db():
        async with Session() as s:
            yield s
    app.dependency_overrides[get_db] = override_get_db

    admin_user, org_a, _ = await _create_user_and_membership(
        Session, email="audit-admin@example.com", password="pass-9999",
        org_name="Audit Org A", role="admin",
    )
    viewer_user, _, _ = await _create_user_and_membership(
        Session, email="audit-viewer@example.com", password="pass-9999",
        org_name="Viewer Personal", role="admin",
    )
    user_b, org_b, _ = await _create_user_and_membership(
        Session, email="audit-other@example.com", password="pass-9999",
        org_name="Audit Org B", role="admin",
    )
    async with Session() as s:
        s.add(Membership(user_id=viewer_user.id, org_id=org_a.id, role="viewer"))
        # Seed a varied set of audit rows in Org A
        base = datetime.utcnow()
        for i, (cat, et) in enumerate([
            ("auth", "auth.login"),
            ("connection", "connection.created"),
            ("scan", "scan.triggered"),
            ("scan", "scan.completed"),
            ("schedule", "schedule.created"),
        ]):
            s.add(AuditEvent(
                org_id=org_a.id,
                actor_user_id=admin_user.id,
                event_category=cat,
                event_type=et,
                metadata_={"i": i},
            ))
        # Seed one event in Org B for the cross-org isolation check
        s.add(AuditEvent(
            org_id=org_b.id,
            actor_user_id=user_b.id,
            event_category="auth",
            event_type="auth.login",
            metadata_={},
        ))
        await s.commit()

    transport = ASGITransport(app=app)

    async def _login(email, password, org_id):
        c = AsyncClient(transport=transport, base_url="http://test")
        r = await c.post(
            "/api/auth/login", data={"username": email, "password": password}
        )
        assert r.status_code == 204
        c.headers["X-Org-Id"] = str(org_id)
        return c

    clients = {
        "admin_a": await _login("audit-admin@example.com", "pass-9999", org_a.id),
        "viewer_a": await _login("audit-viewer@example.com", "pass-9999", org_a.id),
        "admin_b": await _login("audit-other@example.com", "pass-9999", org_b.id),
    }

    yield {"clients": clients, "org_a": org_a, "org_b": org_b}

    for c in clients.values():
        await c.aclose()
    app.dependency_overrides.clear()
    db_module.async_session_factory = original_factory
    await engine.dispose()
    await _truncate_all()


# ---------------------------------------------------------------------------
# Tenant isolation
# ---------------------------------------------------------------------------
class TestTenantIsolation:
    async def test_lists_only_current_org(self, audit_world):
        # Admin A sees the 5 events seeded for Org A; Org B has 1 login
        # but it must NOT appear here. Plus the actual login for admin_a
        # also fires its own event during fixture setup.
        r = await audit_world["clients"]["admin_a"].get("/api/audit")
        assert r.status_code == 200
        events = r.json()["events"]
        # Each one's org context must be Org A's seeded users — verify
        # via metadata's `i` field, plus Org B's event_type ('auth.login')
        # is in the seeded list but should be Org A's login event_type
        # only. Easier: assert no event has the Org B user as actor.
        actor_emails = {e["actor_email"] for e in events}
        assert "audit-other@example.com" not in actor_emails

    async def test_org_b_does_not_see_org_a(self, audit_world):
        r = await audit_world["clients"]["admin_b"].get("/api/audit")
        events = r.json()["events"]
        # Admin B should ONLY see their own events, including auth.login
        # which was emitted on this fixture's login — at least 1, much
        # less than Org A's 5+ events.
        for e in events:
            # actor_email is either admin_b or None (system events)
            assert e["actor_email"] in (None, "audit-other@example.com")


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------
class TestPagination:
    async def test_cursor_pagination(self, audit_world):
        client = audit_world["clients"]["admin_a"]
        page1 = await client.get("/api/audit?limit=3")
        assert page1.status_code == 200
        body1 = page1.json()
        assert len(body1["events"]) == 3
        assert body1["next_cursor"] is not None

        page2 = await client.get(f"/api/audit?limit=3&cursor={body1['next_cursor']}")
        body2 = page2.json()
        # No overlap with page1
        page1_ids = {e["id"] for e in body1["events"]}
        page2_ids = {e["id"] for e in body2["events"]}
        assert page1_ids.isdisjoint(page2_ids)

    async def test_invalid_cursor_returns_400(self, audit_world):
        r = await audit_world["clients"]["admin_a"].get("/api/audit?cursor=not-a-uuid")
        assert r.status_code == 400

    async def test_limit_capped(self, audit_world):
        r = await audit_world["clients"]["admin_a"].get("/api/audit?limit=200")
        # FastAPI Query(le=100) returns 422 on out-of-range
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------
class TestFilters:
    async def test_filter_by_category(self, audit_world):
        r = await audit_world["clients"]["admin_a"].get("/api/audit?category=scan")
        events = r.json()["events"]
        assert all(e["event_category"] == "scan" for e in events)
        assert len(events) == 2  # scan.triggered + scan.completed seeded

    async def test_filter_by_event_type(self, audit_world):
        r = await audit_world["clients"]["admin_a"].get(
            "/api/audit?event_type=scan.completed"
        )
        events = r.json()["events"]
        assert all(e["event_type"] == "scan.completed" for e in events)

    async def test_filter_by_unknown_category_returns_422(self, audit_world):
        r = await audit_world["clients"]["admin_a"].get("/api/audit?category=bogus")
        assert r.status_code == 422


# ---------------------------------------------------------------------------
# RBAC — viewer can read
# ---------------------------------------------------------------------------
class TestRBAC:
    async def test_viewer_can_list(self, audit_world):
        r = await audit_world["clients"]["viewer_a"].get("/api/audit")
        assert r.status_code == 200
        # Viewer is in Org A, sees at least the seeded events.
        assert len(r.json()["events"]) >= 5
