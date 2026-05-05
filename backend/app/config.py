"""
Centralized application configuration.

All env-driven values flow through Settings. Add a field here BEFORE
reading os.getenv() in any new code — scattered env reads were the
original config debt this module replaces.

Settings is instantiated once at import time via the module-level
`settings` singleton. The `Field(...)` defaults without a value (e.g.
dpdp_scout_aws_account_id) cause pydantic-settings to raise at import
time when the env var is missing — same fail-fast behavior we used to
get from the lifespan-time `_require_env` helper, just earlier in boot.
"""
from __future__ import annotations

from functools import lru_cache
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ------------------------------------------------------------------
    # Required
    # ------------------------------------------------------------------
    dpdp_scout_aws_account_id: str = Field(
        ...,
        description=(
            "The AWS account ID DPDP Scout runs under. Substituted into "
            "customer-facing CloudFormation templates so the role they "
            "deploy trusts our account, not theirs."
        ),
    )

    # ------------------------------------------------------------------
    # Database
    # ------------------------------------------------------------------
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/dpdp_scout",
        description="Async Postgres URL. Bare postgresql:// auto-rewrites to +asyncpg.",
    )
    test_database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/dpdp_scout_test",
    )

    # ------------------------------------------------------------------
    # Hosting
    # ------------------------------------------------------------------
    cors_origins: List[str] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        description=(
            "List of allowed CORS origins. Set as comma-separated env: "
            "CORS_ORIGINS=https://app.example.com,https://staging.example.com"
        ),
    )

    # ------------------------------------------------------------------
    # AWS scanning
    # ------------------------------------------------------------------
    aws_default_region: str = Field(default="ap-south-1")
    dpdp_scout_cfn_template_s3_url: Optional[str] = Field(
        default=None,
        description=(
            "Optional S3 URL to the canonical CFN template. When set, the "
            "connection-creation response includes a 'Launch Stack' URL. "
            "When None, that URL is null and customers download the YAML."
        ),
    )

    # ------------------------------------------------------------------
    # Auth (Level 1: email + password + HttpOnly cookie JWT)
    # ------------------------------------------------------------------
    jwt_secret: str = Field(
        ...,
        description=(
            "Secret used to sign JWTs. MUST be set in production. Generate "
            "a fresh value with: "
            "python -c 'import secrets; print(secrets.token_urlsafe(64))'"
        ),
    )
    jwt_lifetime_seconds: int = Field(
        default=60 * 60 * 24 * 7,  # 7 days
        description="JWT lifetime. Cookie expiry matches.",
    )
    cookie_domain: Optional[str] = Field(
        default=None,
        description=(
            "Cookie domain. None = host-only (good for localhost). In prod "
            "set to a parent domain like '.example.com' so api.example.com "
            "and app.example.com share the cookie."
        ),
    )
    cookie_secure: bool = Field(
        default=False,
        description=(
            "Set Secure flag on cookie. False for localhost dev. "
            "MUST be True in production (HTTPS only)."
        ),
    )
    cookie_samesite: str = Field(
        default="lax",
        description="SameSite cookie policy. 'lax' for dev. 'strict' or 'none' in prod.",
    )

    # ------------------------------------------------------------------
    # OAuth (Google) — optional; unset = OAuth login disabled
    # ------------------------------------------------------------------
    google_oauth_client_id: Optional[str] = Field(
        default=None,
        description=(
            "Google OAuth client ID. Unset = the /api/auth/google/* "
            "router is not mounted and the frontend hides the "
            "'Continue with Google' button. Register a Web application "
            "OAuth client in Google Cloud Console and paste the ID here."
        ),
    )
    google_oauth_client_secret: Optional[str] = Field(
        default=None,
        description="Google OAuth client secret (paired with client_id).",
    )
    google_oauth_redirect_url: str = Field(
        default="http://localhost:8000/api/auth/google/callback",
        description=(
            "OAuth redirect URI. MUST match what's registered in Google "
            "Cloud Console exactly (down to the trailing slash). For "
            "prod, set to https://api.<your-domain>/api/auth/google/callback."
        ),
    )

    # ------------------------------------------------------------------
    # Invites (closed-beta onboarding via tokenized email)
    # ------------------------------------------------------------------
    invite_token_lifetime_seconds: int = Field(
        default=60 * 60 * 24 * 14,  # 14 days
        description=(
            "Invite token validity window. After this the recipient "
            "must request a new invite from an admin. The token itself "
            "is never stored — only its SHA-256 hash."
        ),
    )

    # ------------------------------------------------------------------
    # Email (Resend transactional)
    # ------------------------------------------------------------------
    resend_api_key: Optional[str] = Field(
        default=None,
        description=(
            "Resend API key. None = email is logged to stderr instead of "
            "sent (StubSender used in dev + tests)."
        ),
    )
    resend_from_email: str = Field(
        default="onboarding@resend.dev",
        description=(
            "From address. Use Resend's onboarding sandbox until a real "
            "domain is verified."
        ),
    )
    app_url: str = Field(
        default="http://localhost:3000",
        description=(
            "Public URL of the frontend. Used to build links in "
            "transactional emails (e.g., the password-reset URL)."
        ),
    )

    # ------------------------------------------------------------------
    # Job queue (Arq + Redis)
    # ------------------------------------------------------------------
    redis_url: str = Field(
        default="redis://localhost:6379/0",
        description=(
            "Redis URL for the Arq job queue. Use db 0 for jobs; reserve "
            "db 1 for caching if needed later."
        ),
    )

    # ------------------------------------------------------------------
    # Scan resilience — heartbeat + janitor
    # ------------------------------------------------------------------
    scan_timeout_seconds: int = Field(
        default=600,  # 10 minutes
        description=(
            "A scan with no heartbeat update for this long is considered "
            "stuck and marked failed by the janitor."
        ),
    )
    scan_heartbeat_interval_seconds: int = Field(
        default=30,
        description=(
            "How often a running scan updates its heartbeat. Must be "
            "much smaller than scan_timeout_seconds."
        ),
    )
    janitor_interval_seconds: int = Field(
        default=60,
        description=(
            "How often the janitor task runs to check for stuck scans. "
            "Wired into the Arq cron schedule in app/tasks/worker.py."
        ),
    )

    # ------------------------------------------------------------------
    # Notifications (Slack + email channels, dispatched from the worker)
    # ------------------------------------------------------------------
    notification_score_change_threshold: int = Field(
        default=5,
        description=(
            "Default minimum compliance score delta (in absolute points) "
            "to trigger compliance.score_changed event. Per-channel "
            "preference may override via preference.config.threshold."
        ),
    )
    notification_dispatch_timeout_seconds: int = Field(
        default=10,
        description=(
            "Per-channel dispatch timeout. Slack/email sends exceeding "
            "this are abandoned — never block scan completion."
        ),
    )
    slack_webhook_max_retries: int = Field(
        default=0,
        description=(
            "Retry count for failed Slack webhook calls. Default 0 — "
            "flaky Slack should not delay scan completion."
        ),
    )

    # ------------------------------------------------------------------
    # Logging
    # ------------------------------------------------------------------
    log_level: str = Field(default="INFO")

    # ------------------------------------------------------------------
    # Validators
    # ------------------------------------------------------------------
    @field_validator("database_url", "test_database_url")
    @classmethod
    def _normalize_db_url(cls, v: str) -> str:
        """Heroku-style: postgresql:// -> postgresql+asyncpg://."""
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+asyncpg://", 1)
        return v

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors(cls, v):
        """Accept comma-separated env string OR a Python list."""
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v


@lru_cache
def get_settings() -> Settings:
    """Memoised accessor — call this from places that need a fresh Settings
    (e.g., a test that monkeypatches env vars and wants the new values)."""
    return Settings()


# Module-level singleton: import as `from app.config import settings`.
settings = get_settings()
