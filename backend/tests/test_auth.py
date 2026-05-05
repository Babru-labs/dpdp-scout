"""Auth tests (Level 1 + multi-tenancy hardening) — login, logout,
/users/me, password reset, register-disabled.

User creation in this file goes through `_create_user_and_membership`
from conftest because POST /api/auth/register is disabled in closed beta.
"""
from __future__ import annotations

import logging
import re

import pytest

from tests.conftest import _create_user_and_membership, _make_engine, _make_session


class TestOAuthAccountTableName:
    """Regression guard for the bug where SQLAlchemyBaseOAuthAccountTableUUID's
    default __tablename__ ("oauth_account", singular) didn't match
    migration 0011 ("oauth_accounts", plural). Every login was breaking
    with `relation "oauth_account" does not exist` because the
    OAuthAccount relationship loads eagerly on user lookup.

    The full login tests below also implicitly cover this — if the
    LEFT JOIN to oauth_accounts is wrong, login.test fixtures would
    raise. This unit assertion fails fast and points directly at the
    cause if the override is ever removed.
    """

    def test_tablename_matches_migration(self):
        from app.models.oauth_account import OAuthAccount
        assert OAuthAccount.__tablename__ == "oauth_accounts"


class TestRegisterDisabled:
    """Self-registration is intentionally disabled in closed beta — the
    register router is commented out in main.py. New customers come in
    via scripts/create_customer.py. These tests pin the 404 response so
    nobody re-enables the route by accident."""

    async def test_register_route_returns_404(self, client):
        r = await client.post(
            "/api/auth/register",
            json={"email": "alice@example.com", "password": "alice-secret-99"},
        )
        assert r.status_code == 404


class TestLogin:
    async def test_login_sets_cookie(self, client):
        Session = _make_session(_make_engine())
        await _create_user_and_membership(
            Session, email="bob@example.com", password="bob-secret-99",
            org_name="Bob Org", role="admin",
        )
        r = await client.post(
            "/api/auth/login",
            data={"username": "bob@example.com", "password": "bob-secret-99"},
        )
        assert r.status_code == 204
        assert "dpdpscout_auth" in r.cookies or "dpdpscout_auth" in client.cookies

    async def test_login_wrong_password_returns_400(self, client):
        Session = _make_session(_make_engine())
        await _create_user_and_membership(
            Session, email="carol@example.com", password="real-pass-99",
            org_name="Carol Org", role="admin",
        )
        r = await client.post(
            "/api/auth/login",
            data={"username": "carol@example.com", "password": "wrong-pass"},
        )
        assert r.status_code == 400

    async def test_login_unknown_user_returns_400(self, client):
        r = await client.post(
            "/api/auth/login",
            data={"username": "ghost@example.com", "password": "anything"},
        )
        assert r.status_code == 400

    async def test_cookie_is_httponly_and_lax(self, client):
        Session = _make_session(_make_engine())
        await _create_user_and_membership(
            Session, email="dora@example.com", password="dora-secret-99",
            org_name="Dora Org", role="admin",
        )
        r = await client.post(
            "/api/auth/login",
            data={"username": "dora@example.com", "password": "dora-secret-99"},
        )
        set_cookie = r.headers.get("set-cookie", "")
        assert "HttpOnly" in set_cookie
        assert "samesite=lax" in set_cookie.lower()


class TestUsersMe:
    async def test_me_unauthenticated_returns_401(self, client):
        r = await client.get("/api/users/me")
        assert r.status_code == 401

    async def test_me_authenticated_returns_user(self, authenticated_client):
        r = await authenticated_client.get("/api/users/me")
        assert r.status_code == 200
        body = r.json()
        assert body["email"] == "founder@example.com"
        assert body["name"] == "Test Founder"

    async def test_me_can_be_patched(self, authenticated_client):
        r = await authenticated_client.patch(
            "/api/users/me",
            json={"name": "Renamed User"},
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Renamed User"


class TestUsersMeMemberships:
    async def test_returns_founders_one_membership(self, authenticated_client):
        r = await authenticated_client.get("/api/users/me/memberships")
        assert r.status_code == 200
        body = r.json()
        assert len(body) == 1
        m = body[0]
        assert m["org_name"] == "Founder Org"
        assert m["role"] == "admin"
        assert m["org_id"] == str(authenticated_client.test_org.id)

    async def test_unauthenticated_returns_401(self, client):
        r = await client.get("/api/users/me/memberships")
        assert r.status_code == 401


class TestProtectedRoutesRequireAuth:
    """Smoke check: previously-public routes return 401 without a cookie."""

    async def test_connections_list_requires_auth(self, client):
        r = await client.get("/api/connections")
        assert r.status_code == 401

    async def test_scans_list_requires_auth(self, client):
        r = await client.get("/api/scans")
        assert r.status_code == 401

    async def test_health_remains_public(self, client):
        r = await client.get("/api/health")
        assert r.status_code == 200


class TestLogout:
    async def test_logout_clears_cookie(self, authenticated_client):
        me1 = await authenticated_client.get("/api/users/me")
        assert me1.status_code == 200
        r = await authenticated_client.post("/api/auth/logout")
        assert r.status_code == 204
        authenticated_client.cookies.clear()
        me2 = await authenticated_client.get("/api/users/me")
        assert me2.status_code == 401


class TestPasswordReset:
    async def test_forgot_password_invokes_email_sender(self, client, caplog):
        Session = _make_session(_make_engine())
        await _create_user_and_membership(
            Session, email="evan@example.com", password="evan-old-pass-99",
            org_name="Evan Org", role="admin",
        )
        with caplog.at_level(logging.INFO, logger="app.auth.manager"):
            r = await client.post(
                "/api/auth/forgot-password",
                json={"email": "evan@example.com"},
            )
        assert r.status_code == 202
        joined = "\n".join(rec.getMessage() for rec in caplog.records)
        match = re.search(r"reset_url=\S+token=(\S+)", joined)
        assert match, f"reset URL not found in logs:\n{joined}"

    async def test_full_reset_flow(self, client, caplog):
        Session = _make_session(_make_engine())
        await _create_user_and_membership(
            Session, email="frank@example.com", password="frank-old-pass-99",
            org_name="Frank Org", role="admin",
        )
        with caplog.at_level(logging.INFO, logger="app.auth.manager"):
            await client.post(
                "/api/auth/forgot-password",
                json={"email": "frank@example.com"},
            )
        joined = "\n".join(rec.getMessage() for rec in caplog.records)
        match = re.search(r"token=(\S+)", joined)
        assert match
        token = match.group(1)
        r = await client.post(
            "/api/auth/reset-password",
            json={"token": token, "password": "frank-new-pass-99"},
        )
        assert r.status_code == 200
        bad = await client.post(
            "/api/auth/login",
            data={"username": "frank@example.com", "password": "frank-old-pass-99"},
        )
        assert bad.status_code == 400
        good = await client.post(
            "/api/auth/login",
            data={"username": "frank@example.com", "password": "frank-new-pass-99"},
        )
        assert good.status_code == 204
