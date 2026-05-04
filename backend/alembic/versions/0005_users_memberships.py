"""auth Level 1: users + memberships tables, founder seed

Revision ID: 0005
Revises: 0004
Create Date: 2026-05-04

Schema changes:
  - users table (fastapi-users SQLAlchemyBaseUserTableUUID columns +
    name, created_at, updated_at, deleted_at)
  - memberships table (user_id + org_id with composite uniqueness, role)

Data migration (idempotent, runs at upgrade time):
  Reads two env vars to seed the founder account:
    FOUNDER_EMAIL              — email for the bootstrap user
    FOUNDER_INITIAL_PASSWORD   — password (will be hashed via fastapi-users
                                 password helper, same scheme used at runtime)

  If either env var is unset, the seed is SKIPPED with a warning log.
  Set both for the first deploy; rotate the password from /account on
  first login, then unset the env vars and don't think about them again.

  The seeded user is linked to the existing 'default' org via a
  Membership row with role='admin'.
"""
import logging
import os
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

logger = logging.getLogger("alembic.runtime.0005_users_memberships")

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_now = sa.text("now()")


def upgrade() -> None:
    # ------------------------------------------------------------------
    # users table — columns mirror SQLAlchemyBaseUserTableUUID exactly.
    # ------------------------------------------------------------------
    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("hashed_password", sa.String(1024), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_superuser", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("name", sa.String(256), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=_now),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=_now),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # ------------------------------------------------------------------
    # memberships table
    # ------------------------------------------------------------------
    op.create_table(
        "memberships",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "org_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(16), nullable=False, server_default="admin"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=_now),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=_now),
        sa.UniqueConstraint("user_id", "org_id", name="uq_user_org"),
    )
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])
    op.create_index("ix_memberships_org_id", "memberships", ["org_id"])

    # ------------------------------------------------------------------
    # Founder seed (data migration). Idempotent + safe to skip.
    # ------------------------------------------------------------------
    _seed_founder()


def downgrade() -> None:
    op.drop_index("ix_memberships_org_id", table_name="memberships")
    op.drop_index("ix_memberships_user_id", table_name="memberships")
    op.drop_table("memberships")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")


def _seed_founder() -> None:
    """Seed the initial founder user + admin membership in the default org.

    No-op if FOUNDER_EMAIL or FOUNDER_INITIAL_PASSWORD is unset, or if a
    user with that email already exists.
    """
    email = (os.getenv("FOUNDER_EMAIL") or "").strip().lower()
    password = os.getenv("FOUNDER_INITIAL_PASSWORD") or ""
    if not email or not password:
        logger.warning(
            "FOUNDER_EMAIL or FOUNDER_INITIAL_PASSWORD not set — skipping "
            "founder seed. Re-run this migration with both env vars set, "
            "or create the user via POST /api/auth/register after boot."
        )
        return

    # Use fastapi-users' password helper so the hash format matches what
    # the runtime UserManager produces (so the founder can log in).
    from fastapi_users.password import PasswordHelper

    bind = op.get_bind()

    # Skip if user already exists.
    existing = bind.execute(
        sa.text("SELECT id FROM users WHERE email = :email"),
        {"email": email},
    ).fetchone()
    if existing:
        logger.info("Founder user %s already exists — skipping seed", email)
        return

    # Find the default org (created by the API lifespan on first boot).
    org_row = bind.execute(
        sa.text(
            "SELECT id FROM organizations WHERE name = 'default' "
            "AND deleted_at IS NULL"
        )
    ).fetchone()
    if not org_row:
        logger.warning(
            "Default org not found — boot the API once to create it, then "
            "re-run this migration. Skipping founder seed for now."
        )
        return
    org_id = org_row[0]

    helper = PasswordHelper()
    user_id = uuid.uuid4()
    hashed = helper.hash(password)
    bind.execute(
        sa.text(
            "INSERT INTO users (id, email, hashed_password, is_active, "
            "is_superuser, is_verified, name) "
            "VALUES (:id, :email, :hashed, TRUE, TRUE, TRUE, :name)"
        ),
        {
            "id": user_id,
            "email": email,
            "hashed": hashed,
            "name": "Founder",
        },
    )

    # uuid7 not available in alembic context; uuid4 is fine for this row.
    bind.execute(
        sa.text(
            "INSERT INTO memberships (id, user_id, org_id, role) "
            "VALUES (:id, :user_id, :org_id, 'admin')"
        ),
        {
            "id": uuid.uuid4(),
            "user_id": user_id,
            "org_id": org_id,
        },
    )
    logger.info(
        "Seeded founder %s with admin membership in default org. "
        "Rotate the password via /account on first login.",
        email,
    )
