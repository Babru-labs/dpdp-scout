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
