"""API tests for /api/team/members.

Coverage:
  - GET viewer/member/admin → 200
  - PATCH role admin-only
  - DELETE admin-only
  - Last-admin guard on PATCH and DELETE
  - Tenant isolation
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime

import pytest
import uuid6
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.main import app
from app.db import session as db_module
from app.db.session import get_db
from app.models import Membership, Organization, User
from tests.conftest import (
    _create_user_and_membership,
    _make_engine,
    _make_session,
    _truncate_all,
)


@pytest.fixture
async def team_world(setup_database):
    """Two orgs. Org A has TWO admins + one member + one viewer.
    Org B has its own admin. Two-admin setup lets us test the
    last-admin guard from both directions."""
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

    admin1, org_a, _ = await _create_user_and_membership(
        Session, email="team-admin1@example.com", password="pass-9999",
        org_name="Team Org A", role="admin",
    )
    admin2_user, _, _ = await _create_user_and_membership(
        Session, email="team-admin2@example.com", password="pass-9999",
        org_name="Admin2 Personal", role="admin",
    )
    member_user, _, _ = await _create_user_and_membership(
        Session, email="team-member@example.com", password="pass-9999",
        org_name="Member Personal", role="admin",
    )
    viewer_user, _, _ = await _create_user_and_membership(
        Session, email="team-viewer@example.com", password="pass-9999",
        org_name="Viewer Personal", role="admin",
    )
    user_b, org_b, _ = await _create_user_and_membership(
        Session, email="team-other@example.com", password="pass-9999",
        org_name="Team Org B", role="admin",
    )
    async with Session() as s:
        s.add(Membership(user_id=admin2_user.id, org_id=org_a.id, role="admin"))
        s.add(Membership(user_id=member_user.id, org_id=org_a.id, role="member"))
        s.add(Membership(user_id=viewer_user.id, org_id=org_a.id, role="viewer"))
        await s.commit()

    transport = ASGITransport(app=app)

    async def _login(email, password, org_id):
        c = AsyncClient(transport=transport, base_url="http://test")
        r = await c.post(
            "/api/auth/login", data={"username": email, "password": password},
        )
        assert r.status_code == 204
        c.headers["X-Org-Id"] = str(org_id)
        return c

    clients = {
        "admin1_a": await _login("team-admin1@example.com", "pass-9999", org_a.id),
        "admin2_a": await _login("team-admin2@example.com", "pass-9999", org_a.id),
        "member_a": await _login("team-member@example.com", "pass-9999", org_a.id),
        "viewer_a": await _login("team-viewer@example.com", "pass-9999", org_a.id),
        "admin_b": await _login("team-other@example.com", "pass-9999", org_b.id),
    }
    yield {
        "clients": clients,
        "org_a": org_a, "org_b": org_b,
        "admin1": admin1, "admin2": admin2_user,
        "member": member_user, "viewer": viewer_user,
    }

    for c in clients.values():
        await c.aclose()
    app.dependency_overrides.clear()
    db_module.async_session_factory = original_factory
    await engine.dispose()
    await _truncate_all()


# ---------------------------------------------------------------------------
# Read access
# ---------------------------------------------------------------------------
class TestListMembers:
    @pytest.mark.parametrize("role", ["admin1_a", "admin2_a", "member_a", "viewer_a"])
    async def test_all_roles_can_list(self, team_world, role):
        r = await team_world["clients"][role].get("/api/team/members")
        assert r.status_code == 200
        rows = r.json()
        emails = {m["email"] for m in rows}
        assert emails == {
            "team-admin1@example.com", "team-admin2@example.com",
            "team-member@example.com", "team-viewer@example.com",
        }


# ---------------------------------------------------------------------------
# Role change
# ---------------------------------------------------------------------------
class TestChangeRole:
    async def test_admin_promotes_member(self, team_world):
        target = str(team_world["member"].id)
        r = await team_world["clients"]["admin1_a"].patch(
            f"/api/team/members/{target}", json={"role": "admin"},
        )
        assert r.status_code == 200
        assert r.json()["role"] == "admin"

    async def test_admin_can_demote_admin_when_others_remain(self, team_world):
        """Two admins exist; demote admin2 → admin1 still admin → ok."""
        target = str(team_world["admin2"].id)
        r = await team_world["clients"]["admin1_a"].patch(
            f"/api/team/members/{target}", json={"role": "member"},
        )
        assert r.status_code == 200

    async def test_cannot_demote_last_admin(self, team_world):
        """First demote admin2 (leaving admin1 as the only admin),
        then try to demote admin1 → 400."""
        # Step 1: admin2 → member (legal — admin1 still admin)
        await team_world["clients"]["admin1_a"].patch(
            f"/api/team/members/{team_world['admin2'].id}",
            json={"role": "member"},
        )
        # Step 2: try to demote admin1 (the last admin)
        target = str(team_world["admin1"].id)
        r = await team_world["clients"]["admin1_a"].patch(
            f"/api/team/members/{target}", json={"role": "member"},
        )
        assert r.status_code == 400
        assert "last admin" in r.json()["detail"]

    @pytest.mark.parametrize("role,expected", [
        ("admin1_a", 200),
        ("admin2_a", 200),
        ("member_a", 403),
        ("viewer_a", 403),
    ])
    async def test_rbac(self, team_world, role, expected):
        target = str(team_world["viewer"].id)
        r = await team_world["clients"][role].patch(
            f"/api/team/members/{target}", json={"role": "member"},
        )
        assert r.status_code == expected

    async def test_org_b_cannot_mutate_org_a(self, team_world):
        target = str(team_world["member"].id)
        r = await team_world["clients"]["admin_b"].patch(
            f"/api/team/members/{target}", json={"role": "admin"},
        )
        assert r.status_code == 404


# ---------------------------------------------------------------------------
# Removal
# ---------------------------------------------------------------------------
class TestRemoveMember:
    async def test_admin_removes_member(self, team_world):
        target = str(team_world["member"].id)
        r = await team_world["clients"]["admin1_a"].delete(
            f"/api/team/members/{target}",
        )
        assert r.status_code == 204

    async def test_cannot_remove_last_admin(self, team_world):
        # Demote admin2 first so admin1 is the only admin
        await team_world["clients"]["admin1_a"].patch(
            f"/api/team/members/{team_world['admin2'].id}",
            json={"role": "member"},
        )
        target = str(team_world["admin1"].id)
        r = await team_world["clients"]["admin1_a"].delete(
            f"/api/team/members/{target}",
        )
        assert r.status_code == 400
        assert "last admin" in r.json()["detail"]

    async def test_admin_removes_self_when_others_remain(self, team_world):
        """Two admins exist; admin1 removes themselves → succeeds."""
        target = str(team_world["admin1"].id)
        r = await team_world["clients"]["admin1_a"].delete(
            f"/api/team/members/{target}",
        )
        assert r.status_code == 204

    @pytest.mark.parametrize("role,expected", [
        ("admin1_a", 204),
        ("member_a", 403),
        ("viewer_a", 403),
    ])
    async def test_rbac(self, team_world, role, expected):
        target = str(team_world["viewer"].id)
        r = await team_world["clients"][role].delete(
            f"/api/team/members/{target}",
        )
        assert r.status_code == expected
