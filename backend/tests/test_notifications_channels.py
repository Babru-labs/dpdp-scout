"""API tests for /api/notifications/channels.

CRUD + validation + RBAC + tenant isolation + default-preference
seeding + masked-config-on-read.

The /test endpoint is covered here too — including the success path
(SlackChannel.send patched to no-op) and the failure path (raise →
502 with error string).
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime

import pytest
import uuid6
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.main import app
from app.db import session as db_module
from app.db.session import get_db
from app.models import AWSConnection, Membership, NotificationChannel, NotificationPreference
from tests.conftest import (
    _create_user_and_membership,
    _make_engine,
    _make_session,
    _truncate_all,
)


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------
class TestCreateChannel:
    async def test_create_slack_channel_inserts_default_preferences(
        self, authenticated_client, test_engine,
    ):
        resp = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "#sec-alerts",
                "channel_type": "slack",
                "config": {"webhook_url": "https://hooks.slack.com/services/T/B/abc"},
            },
        )
        assert resp.status_code == 201, resp.text
        data = resp.json()
        assert data["name"] == "#sec-alerts"
        assert data["channel_type"] == "slack"
        assert len(data["preferences"]) == 3
        events = {p["event_type"] for p in data["preferences"]}
        assert events == {"scan.completed", "scan.failed", "compliance.score_changed"}
        # All 3 default to is_enabled=true
        assert all(p["is_enabled"] for p in data["preferences"])

    async def test_create_email_channel(self, authenticated_client):
        resp = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "compliance@example.com",
                "channel_type": "email",
                "config": {"to_address": "compliance@example.com"},
            },
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["channel_type"] == "email"

    async def test_invalid_slack_url_returns_422(self, authenticated_client):
        resp = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "bad",
                "channel_type": "slack",
                "config": {"webhook_url": "not-a-url"},
            },
        )
        assert resp.status_code == 422

    async def test_invalid_email_returns_422(self, authenticated_client):
        resp = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "bad",
                "channel_type": "email",
                "config": {"to_address": "not-an-email"},
            },
        )
        assert resp.status_code == 422

    async def test_unknown_channel_type_returns_422(self, authenticated_client):
        resp = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "x",
                "channel_type": "discord",
                "config": {},
            },
        )
        assert resp.status_code == 422


class TestSlackUrlMasked:
    async def test_get_returns_masked_webhook_url(self, authenticated_client):
        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "#alerts",
                "channel_type": "slack",
                "config": {"webhook_url": "https://hooks.slack.com/services/T1/B2/secret-token"},
            },
        )
        cid = c.json()["id"]
        get_resp = await authenticated_client.get(f"/api/notifications/channels/{cid}")
        assert get_resp.status_code == 200
        masked = get_resp.json()["config"]["webhook_url"]
        assert "secret-token" not in masked
        assert masked.endswith("/****")
        # Path prefix preserved for human recognition
        assert "T1/B2" in masked


class TestUpdate:
    async def test_patch_name(self, authenticated_client):
        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "old",
                "channel_type": "email",
                "config": {"to_address": "x@example.com"},
            },
        )
        cid = c.json()["id"]
        upd = await authenticated_client.patch(
            f"/api/notifications/channels/{cid}",
            json={"name": "new"},
        )
        assert upd.status_code == 200
        assert upd.json()["name"] == "new"

    async def test_patch_invalid_config_returns_422(self, authenticated_client):
        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "x",
                "channel_type": "email",
                "config": {"to_address": "ok@example.com"},
            },
        )
        cid = c.json()["id"]
        upd = await authenticated_client.patch(
            f"/api/notifications/channels/{cid}",
            json={"config": {"to_address": "not-an-email"}},
        )
        assert upd.status_code == 422


class TestDelete:
    async def test_delete_then_get_returns_404(self, authenticated_client):
        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "x",
                "channel_type": "email",
                "config": {"to_address": "x@example.com"},
            },
        )
        cid = c.json()["id"]
        d = await authenticated_client.delete(f"/api/notifications/channels/{cid}")
        assert d.status_code == 204
        g = await authenticated_client.get(f"/api/notifications/channels/{cid}")
        assert g.status_code == 404


# ---------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------
class TestPreferences:
    async def test_upsert_disable_score_changed(self, authenticated_client):
        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "x",
                "channel_type": "email",
                "config": {"to_address": "x@example.com"},
            },
        )
        cid = c.json()["id"]
        upd = await authenticated_client.put(
            f"/api/notifications/channels/{cid}/preferences/compliance.score_changed",
            json={"is_enabled": False, "config": {}},
        )
        assert upd.status_code == 200
        assert upd.json()["is_enabled"] is False

    async def test_upsert_with_threshold_config(self, authenticated_client):
        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "x",
                "channel_type": "email",
                "config": {"to_address": "x@example.com"},
            },
        )
        cid = c.json()["id"]
        upd = await authenticated_client.put(
            f"/api/notifications/channels/{cid}/preferences/compliance.score_changed",
            json={"is_enabled": True, "config": {"threshold": 1}},
        )
        assert upd.status_code == 200
        assert upd.json()["config"] == {"threshold": 1}

    async def test_upsert_unknown_event_type_returns_400(self, authenticated_client):
        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "x",
                "channel_type": "email",
                "config": {"to_address": "x@example.com"},
            },
        )
        cid = c.json()["id"]
        upd = await authenticated_client.put(
            f"/api/notifications/channels/{cid}/preferences/scan.bogus",
            json={"is_enabled": False, "config": {}},
        )
        assert upd.status_code == 400

    async def test_delete_preference_disables(self, authenticated_client):
        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "x",
                "channel_type": "email",
                "config": {"to_address": "x@example.com"},
            },
        )
        cid = c.json()["id"]
        d = await authenticated_client.delete(
            f"/api/notifications/channels/{cid}/preferences/scan.completed"
        )
        assert d.status_code == 204
        # Channel still exists, pref is_enabled=false
        get_resp = await authenticated_client.get(f"/api/notifications/channels/{cid}")
        prefs = {p["event_type"]: p for p in get_resp.json()["preferences"]}
        assert prefs["scan.completed"]["is_enabled"] is False


# ---------------------------------------------------------------------------
# Test endpoint
# ---------------------------------------------------------------------------
class TestTestEndpoint:
    async def test_success_returns_204(self, authenticated_client, monkeypatch):
        async def noop_send(self, payload):
            return None

        monkeypatch.setattr(
            "app.notifications.channels.SlackChannel.send", noop_send,
        )

        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "#x",
                "channel_type": "slack",
                "config": {"webhook_url": "https://hooks.slack.com/services/T/B/x"},
            },
        )
        cid = c.json()["id"]
        t = await authenticated_client.post(f"/api/notifications/channels/{cid}/test")
        assert t.status_code == 204

    async def test_failure_returns_502_with_error_string(
        self, authenticated_client, monkeypatch,
    ):
        async def boom(self, payload):
            raise RuntimeError("404 from Slack")

        monkeypatch.setattr(
            "app.notifications.channels.SlackChannel.send", boom,
        )

        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "#x",
                "channel_type": "slack",
                "config": {"webhook_url": "https://hooks.slack.com/services/T/B/x"},
            },
        )
        cid = c.json()["id"]
        t = await authenticated_client.post(f"/api/notifications/channels/{cid}/test")
        assert t.status_code == 502
        assert "404 from Slack" in t.json()["detail"]

    async def test_slack_3xx_redirect_returns_friendly_message(
        self, authenticated_client, monkeypatch,
    ):
        """Bogus Slack webhooks redirect (302 → docs). The /test endpoint
        catches httpx.HTTPStatusError specifically and returns a
        plain-English explanation instead of the raw redirect dump."""
        import httpx

        async def redirect_boom(self, payload):
            response = httpx.Response(
                status_code=302,
                headers={"location": "https://api.slack.com/"},
            )
            raise httpx.HTTPStatusError(
                "Redirect", request=httpx.Request("POST", "https://x"),
                response=response,
            )

        monkeypatch.setattr(
            "app.notifications.channels.SlackChannel.send", redirect_boom,
        )

        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "#x",
                "channel_type": "slack",
                "config": {"webhook_url": "https://hooks.slack.com/services/T/B/bogus"},
            },
        )
        cid = c.json()["id"]
        t = await authenticated_client.post(f"/api/notifications/channels/{cid}/test")
        assert t.status_code == 502
        detail = t.json()["detail"]
        assert "Slack rejected this webhook URL" in detail
        assert "Incoming Webhook" in detail
        # Must NOT spray the raw redirect/HTTPStatusError dump
        assert "302" not in detail
        assert "HTTPStatusError" not in detail

    async def test_slack_4xx_returns_concise_error(
        self, authenticated_client, monkeypatch,
    ):
        import httpx

        async def four_oh_oh(self, payload):
            response = httpx.Response(
                status_code=400,
                content=b"no_service",
            )
            raise httpx.HTTPStatusError(
                "Bad", request=httpx.Request("POST", "https://x"),
                response=response,
            )

        monkeypatch.setattr(
            "app.notifications.channels.SlackChannel.send", four_oh_oh,
        )

        c = await authenticated_client.post(
            "/api/notifications/channels",
            json={
                "name": "#x",
                "channel_type": "slack",
                "config": {"webhook_url": "https://hooks.slack.com/services/T/B/x"},
            },
        )
        cid = c.json()["id"]
        t = await authenticated_client.post(f"/api/notifications/channels/{cid}/test")
        assert t.status_code == 502
        detail = t.json()["detail"]
        assert "Slack returned 400" in detail
        assert "no_service" in detail
        assert "webhook URL is current" in detail


# ---------------------------------------------------------------------------
# Tenant isolation + RBAC
# ---------------------------------------------------------------------------
@pytest.fixture
async def notif_role_world(setup_database):
    """Two orgs (A + B), three roles in A, one channel in A."""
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
        Session, email="notif-admin@example.com", password="pass-9999",
        org_name="Notif Org A", role="admin",
    )
    member_user, _, _ = await _create_user_and_membership(
        Session, email="notif-member@example.com", password="pass-9999",
        org_name="Member Personal", role="admin",
    )
    viewer_user, _, _ = await _create_user_and_membership(
        Session, email="notif-viewer@example.com", password="pass-9999",
        org_name="Viewer Personal", role="admin",
    )
    user_b, org_b, _ = await _create_user_and_membership(
        Session, email="notif-other@example.com", password="pass-9999",
        org_name="Notif Org B", role="admin",
    )

    async with Session() as s:
        s.add(Membership(user_id=member_user.id, org_id=org_a.id, role="member"))
        s.add(Membership(user_id=viewer_user.id, org_id=org_a.id, role="viewer"))
        ch = NotificationChannel(
            org_id=org_a.id,
            channel_type="email",
            name="alerts@a.example",
            config={"to_address": "alerts@a.example"},
            is_enabled=True,
        )
        s.add(ch)
        await s.flush()
        for et in ("scan.completed", "scan.failed", "compliance.score_changed"):
            s.add(NotificationPreference(
                channel_id=ch.id, event_type=et, is_enabled=True, config={},
            ))
        await s.commit()
        await s.refresh(ch, attribute_names=["preferences"])
        s.expunge(ch)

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
        "admin_a": await _login("notif-admin@example.com", "pass-9999", org_a.id),
        "member_a": await _login("notif-member@example.com", "pass-9999", org_a.id),
        "viewer_a": await _login("notif-viewer@example.com", "pass-9999", org_a.id),
        "admin_b": await _login("notif-other@example.com", "pass-9999", org_b.id),
    }
    yield {"clients": clients, "channel": ch}

    for c in clients.values():
        await c.aclose()
    app.dependency_overrides.clear()
    db_module.async_session_factory = original_factory
    await engine.dispose()
    await _truncate_all()


class TestTenantIsolation:
    async def test_org_b_cannot_get_org_a_channel(self, notif_role_world):
        cid = str(notif_role_world["channel"].id)
        r = await notif_role_world["clients"]["admin_b"].get(
            f"/api/notifications/channels/{cid}"
        )
        assert r.status_code == 404

    async def test_org_b_cannot_delete_org_a_channel(self, notif_role_world):
        cid = str(notif_role_world["channel"].id)
        r = await notif_role_world["clients"]["admin_b"].delete(
            f"/api/notifications/channels/{cid}"
        )
        assert r.status_code == 404


class TestRBAC:
    @pytest.mark.parametrize("role", ["admin_a", "member_a", "viewer_a"])
    async def test_get_allowed_for_all_roles(self, notif_role_world, role):
        r = await notif_role_world["clients"][role].get(
            "/api/notifications/channels"
        )
        assert r.status_code == 200

    @pytest.mark.parametrize("role,expected", [
        ("admin_a", 201),
        ("member_a", 403),
        ("viewer_a", 403),
    ])
    async def test_create_admin_only(self, notif_role_world, role, expected):
        r = await notif_role_world["clients"][role].post(
            "/api/notifications/channels",
            json={
                "name": "x",
                "channel_type": "email",
                "config": {"to_address": "x@example.com"},
            },
        )
        assert r.status_code == expected

    @pytest.mark.parametrize("role,expected", [
        ("admin_a", 200),
        ("member_a", 403),
        ("viewer_a", 403),
    ])
    async def test_patch_admin_only(self, notif_role_world, role, expected):
        cid = str(notif_role_world["channel"].id)
        r = await notif_role_world["clients"][role].patch(
            f"/api/notifications/channels/{cid}", json={"name": "renamed"},
        )
        assert r.status_code == expected
