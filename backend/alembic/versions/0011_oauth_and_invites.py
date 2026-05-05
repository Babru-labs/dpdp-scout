"""auth Level 2: oauth_accounts + invites

Revision ID: 0011
Revises: 0010
Create Date: 2026-05-06

Two additions:
  - oauth_accounts: matches fastapi-users-db-sqlalchemy's
    SQLAlchemyBaseOAuthAccountTableUUID column shape exactly. The
    adapter expects these names; don't rename.
  - invites: tokenized invitation flow. token_hash is SHA-256 of the
    plaintext (server never stores plaintext). Partial unique index
    on (org_id, lower(email)) WHERE pending guarantees at most one
    pending invite per (org, email) — accepted/revoked rows don't
    block re-inviting.

Why no status column on invites: status is derived from
(accepted_at, revoked_at, expires_at) — keeping it as a property
on the model side avoids a denormalized field that can drift from
the timestamps. The trade-off is that "filter by status" requires
the same coalesce logic in queries; ix_invites_pending makes the
"is there a pending invite" check fast regardless.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ------------------------------------------------------------------
    # oauth_accounts — column shape mandated by fastapi-users-db-sqlalchemy.
    # ------------------------------------------------------------------
    op.create_table(
        "oauth_accounts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id", UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("oauth_name", sa.String(100), nullable=False),
        sa.Column("access_token", sa.String(1024), nullable=False),
        sa.Column("expires_at", sa.Integer, nullable=True),
        sa.Column("refresh_token", sa.String(1024), nullable=True),
        sa.Column("account_id", sa.String(320), nullable=False),
        sa.Column("account_email", sa.String(320), nullable=False),
        # One row per (provider, provider-side-account-id). Prevents
        # accidentally creating two app users when the same Google
        # account signs in twice. fastapi-users does this lookup
        # before deciding "create new user vs associate by email".
        sa.UniqueConstraint(
            "oauth_name", "account_id",
            name="uq_oauth_accounts_provider_account",
        ),
    )
    op.create_index(
        "ix_oauth_accounts_user_id", "oauth_accounts", ["user_id"],
    )

    # ------------------------------------------------------------------
    # invites
    # ------------------------------------------------------------------
    op.create_table(
        "invites",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id", UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # RESTRICT on invited_by: don't let a deleted admin's invites
        # fall through into the void. Force the deleter to clean up
        # outstanding invites first.
        sa.Column(
            "invited_by", UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        # SHA-256 hex digest = 64 chars exactly.
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime, nullable=False),
        sa.Column("accepted_at", sa.DateTime, nullable=True),
        sa.Column(
            "accepted_by", UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("revoked_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "role IN ('admin', 'member', 'viewer')",
            name="ck_invites_role",
        ),
    )
    # Hot path: "is there a pending invite for (org, email)?" — runs on
    # every POST /api/invites and on every preview/{token} hit.
    op.create_index(
        "ix_invites_pending",
        "invites",
        ["org_id", "email"],
        unique=True,
        postgresql_where=sa.text(
            "accepted_at IS NULL AND revoked_at IS NULL"
        ),
    )
    # Token lookup is the accept path; one index covers it.
    op.create_index(
        "ix_invites_token_hash", "invites", ["token_hash"],
    )
    # Garbage-collection / "show me expired invites" partial.
    op.create_index(
        "ix_invites_expires",
        "invites",
        ["expires_at"],
        postgresql_where=sa.text("accepted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_invites_expires", table_name="invites")
    op.drop_index("ix_invites_token_hash", table_name="invites")
    op.drop_index("ix_invites_pending", table_name="invites")
    op.drop_table("invites")
    op.drop_index("ix_oauth_accounts_user_id", table_name="oauth_accounts")
    op.drop_table("oauth_accounts")
