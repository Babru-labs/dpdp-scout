"""Google OAuth client — instantiated only when client_id + secret are
both set. The router in main.py checks `google_oauth_client` is not
None before mounting; if either env var is missing the
/api/auth/google/* paths simply don't exist and the frontend hides
the "Continue with Google" button (gated separately on
NEXT_PUBLIC_GOOGLE_OAUTH_ENABLED).

This separation keeps closed-beta installations from accidentally
exposing OAuth endpoints they haven't actually configured.
"""
from __future__ import annotations

from typing import Optional

from httpx_oauth.clients.google import GoogleOAuth2

from app.config import settings

google_oauth_client: Optional[GoogleOAuth2] = None

if settings.google_oauth_client_id and settings.google_oauth_client_secret:
    google_oauth_client = GoogleOAuth2(
        client_id=settings.google_oauth_client_id,
        client_secret=settings.google_oauth_client_secret,
    )
