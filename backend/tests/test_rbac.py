"""RBAC tests — verify require_role(min_role) gates routes correctly.

Matrix:
  Route                                         Required role
  POST /api/connections                         admin
  DELETE /api/connections/{id}                  admin
  POST /api/connections/{id}/verify             admin
  POST /api/scans                               member+
  GET routes (connections, scans, my mems)      viewer+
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
from app.models import AWSConnection
from tests.conftest import (
    _create_user_and_membership,
    _make_engine,
    _make_session,
    _truncate_all,
)


@pytest.fixture
async def role_world(setup_database):
    """Sets up one Org with three users (admin / member / viewer) and one
    connection seeded directly. Yields a dict of clients keyed by role."""
    engine = _make_engine()
    Session = _make_session(engine)
    original_factory = db_module.async_session_factory
    db_module.async_session_factory = Session
    app.state.aws_account_id = "123456789012"

    async def override_get_db():
        async with Session() as s:
            yield s
    app.dependency_overrides[get_db] = override_get_db

    # Admin creates the org
    admin_user, org, _ = await _create_user_and_membership(
        Session, email="admin@example.com", password="admin-pass-9999",
        org_name="Role Test Org", role="admin",
    )
    # Add member + viewer to the same org
    from app.models import Membership
    member_user, _, _ = await _create_user_and_membership(
        Session, email="member@example.com", password="member-pass-9999",
        org_name="Member Personal Org", role="admin",  # personal org membership
    )
    viewer_user, _, _ = await _create_user_and_membership(
        Session, email="viewer@example.com", password="viewer-pass-9999",
        org_name="Viewer Personal Org", role="admin",
    )
    async with Session() as s:
        s.add(Membership(user_id=member_user.id, org_id=org.id, role="member"))
        s.add(Membership(user_id=viewer_user.id, org_id=org.id, role="viewer"))
        # Seed one connection so we can test deletes
        conn = AWSConnection(
            org_id=org.id,
            name="Test conn",
            external_id=secrets.token_urlsafe(32),
            region="ap-south-1",
            role_arn="arn:aws:iam::123456789012:role/Test",
            verified_at=datetime.utcnow(),
        )
        s.add(conn)
        await s.commit()
        await s.refresh(conn)
        s.expunge(conn)

    transport = ASGITransport(app=app)

    async def _login(email: str, password: str) -> AsyncClient:
        c = AsyncClient(transport=transport, base_url="http://test")
        r = await c.post(
            "/api/auth/login", data={"username": email, "password": password}
        )
        assert r.status_code == 204
        c.headers["X-Org-Id"] = str(org.id)
        return c

    clients = {
        "admin": await _login("admin@example.com", "admin-pass-9999"),
        "member": await _login("member@example.com", "member-pass-9999"),
        "viewer": await _login("viewer@example.com", "viewer-pass-9999"),
    }

    yield {"clients": clients, "org": org, "conn": conn}

    for c in clients.values():
        await c.aclose()
    app.dependency_overrides.clear()
    db_module.async_session_factory = original_factory
    await engine.dispose()
    await _truncate_all()


# ---------------------------------------------------------------------------
# Read-only routes — viewer+ allowed
# ---------------------------------------------------------------------------
class TestReadAccess:
    @pytest.mark.parametrize("role", ["admin", "member", "viewer"])
    async def test_list_connections_allowed(self, role_world, role):
        r = await role_world["clients"][role].get("/api/connections")
        assert r.status_code == 200

    @pytest.mark.parametrize("role", ["admin", "member", "viewer"])
    async def test_list_scans_allowed(self, role_world, role):
        r = await role_world["clients"][role].get("/api/scans")
        assert r.status_code == 200


# ---------------------------------------------------------------------------
# POST /api/scans — member+
# ---------------------------------------------------------------------------
class TestScanCreate:
    async def test_admin_can_start_scan(self, role_world):
        r = await role_world["clients"]["admin"].post(
            "/api/scans", json={"connection_id": str(role_world["conn"].id)}
        )
        assert r.status_code == 200

    async def test_member_can_start_scan(self, role_world):
        r = await role_world["clients"]["member"].post(
            "/api/scans", json={"connection_id": str(role_world["conn"].id)}
        )
        assert r.status_code == 200

    async def test_viewer_cannot_start_scan(self, role_world):
        r = await role_world["clients"]["viewer"].post(
            "/api/scans", json={"connection_id": str(role_world["conn"].id)}
        )
        assert r.status_code == 403


# ---------------------------------------------------------------------------
# Admin-only routes
# ---------------------------------------------------------------------------
class TestConnectionCreate:
    async def test_admin_can_create_connection(self, role_world):
        r = await role_world["clients"]["admin"].post(
            "/api/connections", json={"name": "By admin"}
        )
        assert r.status_code == 201

    async def test_member_cannot_create_connection(self, role_world):
        r = await role_world["clients"]["member"].post(
            "/api/connections", json={"name": "By member"}
        )
        assert r.status_code == 403

    async def test_viewer_cannot_create_connection(self, role_world):
        r = await role_world["clients"]["viewer"].post(
            "/api/connections", json={"name": "By viewer"}
        )
        assert r.status_code == 403


class TestConnectionDelete:
    async def test_admin_can_delete(self, role_world):
        r = await role_world["clients"]["admin"].delete(
            f"/api/connections/{role_world['conn'].id}"
        )
        assert r.status_code == 204

    async def test_member_cannot_delete(self, role_world):
        r = await role_world["clients"]["member"].delete(
            f"/api/connections/{role_world['conn'].id}"
        )
        assert r.status_code == 403

    async def test_viewer_cannot_delete(self, role_world):
        r = await role_world["clients"]["viewer"].delete(
            f"/api/connections/{role_world['conn'].id}"
        )
        assert r.status_code == 403


class TestConnectionVerify:
    async def test_member_cannot_verify(self, role_world):
        r = await role_world["clients"]["member"].post(
            f"/api/connections/{role_world['conn'].id}/verify",
            json={"role_arn": "arn:aws:iam::123456789012:role/X"},
        )
        assert r.status_code == 403

    async def test_viewer_cannot_verify(self, role_world):
        r = await role_world["clients"]["viewer"].post(
            f"/api/connections/{role_world['conn'].id}/verify",
            json={"role_arn": "arn:aws:iam::123456789012:role/X"},
        )
        assert r.status_code == 403
