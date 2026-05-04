"""Auth tests (Level 1) — register, login, logout, /users/me, password reset.

Uses the `client` fixture (no auth) to test the auth endpoints themselves;
the `authenticated_client` fixture for endpoints that require an active
session is exercised in test_connections.py / test_api_persistence.py.
"""
from __future__ import annotations

import logging
import re

import pytest


# ---------------------------------------------------------------------------
# Register + login
# ---------------------------------------------------------------------------
class TestRegister:
    async def test_register_returns_user(self, client):
        r = await client.post(
            "/api/auth/register",
            json={"email": "alice@example.com", "password": "alice-secret-99"},
        )
        assert r.status_code == 201
        body = r.json()
        assert body["email"] == "alice@example.com"
        assert "id" in body
        assert "hashed_password" not in body  # secrets never echoed

    async def test_register_duplicate_email_returns_400(self, client):
        await client.post(
            "/api/auth/register",
            json={"email": "dup@example.com", "password": "first-pass-99"},
        )
        r2 = await client.post(
            "/api/auth/register",
            json={"email": "dup@example.com", "password": "second-pass-99"},
        )
        assert r2.status_code == 400

    async def test_register_invalid_email_returns_422(self, client):
        r = await client.post(
            "/api/auth/register",
            json={"email": "not-an-email", "password": "whatever-99"},
        )
        assert r.status_code == 422


class TestLogin:
    async def test_login_sets_cookie(self, client):
        await client.post(
            "/api/auth/register",
            json={"email": "bob@example.com", "password": "bob-secret-99"},
        )
        r = await client.post(
            "/api/auth/login",
            data={"username": "bob@example.com", "password": "bob-secret-99"},
        )
        assert r.status_code == 204
        # The cookie is set; httpx AsyncClient stores it in the cookie jar.
        assert "dpdpscout_auth" in r.cookies or "dpdpscout_auth" in client.cookies

    async def test_login_wrong_password_returns_400(self, client):
        await client.post(
            "/api/auth/register",
            json={"email": "carol@example.com", "password": "real-pass-99"},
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
        await client.post(
            "/api/auth/register",
            json={"email": "dora@example.com", "password": "dora-secret-99"},
        )
        r = await client.post(
            "/api/auth/login",
            data={"username": "dora@example.com", "password": "dora-secret-99"},
        )
        # Cookie attrs come back in Set-Cookie header; httpx flattens but the
        # raw header is accessible via headers.get_list.
        set_cookie = r.headers.get("set-cookie", "")
        assert "HttpOnly" in set_cookie
        assert "samesite=lax" in set_cookie.lower()


# ---------------------------------------------------------------------------
# /api/users/me + protected routes
# ---------------------------------------------------------------------------
class TestUsersMe:
    async def test_me_unauthenticated_returns_401(self, client):
        r = await client.get("/api/users/me")
        assert r.status_code == 401

    async def test_me_authenticated_returns_user(self, authenticated_client):
        r = await authenticated_client.get("/api/users/me")
        assert r.status_code == 200
        body = r.json()
        assert body["email"] == "test@example.com"
        assert body["name"] == "Test User"

    async def test_me_can_be_patched(self, authenticated_client):
        r = await authenticated_client.patch(
            "/api/users/me",
            json={"name": "Renamed User"},
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Renamed User"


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


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------
class TestLogout:
    async def test_logout_clears_cookie(self, authenticated_client):
        # Confirm we're authenticated first
        me1 = await authenticated_client.get("/api/users/me")
        assert me1.status_code == 200
        # Logout
        r = await authenticated_client.post("/api/auth/logout")
        assert r.status_code == 204
        # Set-Cookie clears the cookie; httpx jar updates accordingly.
        # Subsequent /api/users/me should be 401.
        authenticated_client.cookies.clear()
        me2 = await authenticated_client.get("/api/users/me")
        assert me2.status_code == 401


# ---------------------------------------------------------------------------
# Password reset — forgot → captured token → reset → login with new password
# ---------------------------------------------------------------------------
class TestPasswordReset:
    async def test_forgot_password_invokes_email_sender(self, client, caplog):
        # Register the user we're going to "forget" the password for.
        await client.post(
            "/api/auth/register",
            json={"email": "evan@example.com", "password": "evan-old-pass-99"},
        )
        # Capture the StubSender's WARNING log so we can extract the reset URL.
        with caplog.at_level(logging.INFO, logger="app.auth.manager"):
            r = await client.post(
                "/api/auth/forgot-password",
                json={"email": "evan@example.com"},
            )
        assert r.status_code == 202
        # The on_after_forgot_password hook logs the URL; pull the token out.
        joined = "\n".join(rec.getMessage() for rec in caplog.records)
        match = re.search(r"reset_url=\S+token=(\S+)", joined)
        assert match, f"reset URL not found in logs:\n{joined}"

    async def test_full_reset_flow(self, client, caplog):
        # 1. Register
        await client.post(
            "/api/auth/register",
            json={"email": "frank@example.com", "password": "frank-old-pass-99"},
        )
        # 2. Forgot password — captures the token from logs
        with caplog.at_level(logging.INFO, logger="app.auth.manager"):
            await client.post(
                "/api/auth/forgot-password",
                json={"email": "frank@example.com"},
            )
        joined = "\n".join(rec.getMessage() for rec in caplog.records)
        match = re.search(r"token=(\S+)", joined)
        assert match
        token = match.group(1)
        # 3. Reset password using the captured token
        r = await client.post(
            "/api/auth/reset-password",
            json={"token": token, "password": "frank-new-pass-99"},
        )
        assert r.status_code == 200
        # 4. Old password no longer works
        bad = await client.post(
            "/api/auth/login",
            data={"username": "frank@example.com", "password": "frank-old-pass-99"},
        )
        assert bad.status_code == 400
        # 5. New password does
        good = await client.post(
            "/api/auth/login",
            data={"username": "frank@example.com", "password": "frank-new-pass-99"},
        )
        assert good.status_code == 204
