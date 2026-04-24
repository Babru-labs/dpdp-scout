"""add aws_connections; make scans.connection_id NOT NULL

Revision ID: 0002
Revises: 0001
Create Date: 2026-04-24

Pre-condition: scans table must be empty before running this migration
(connection_id is NOT NULL with no default — existing rows would fail).
The one test scan in dpdp_scout was deleted manually before this migration
was authored.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

_now = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "aws_connections",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role_arn", sa.String(2048), nullable=False),
        # secrets.token_urlsafe(32) — 43 URL-safe base64 chars
        sa.Column("external_id", sa.String(64), nullable=False, unique=True),
        sa.Column("region", sa.String(50), nullable=False, server_default="ap-south-1"),
        sa.Column("last_scanned_at", sa.DateTime(), nullable=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=_now),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=_now),
    )
    op.create_index("ix_aws_connections_org_id", "aws_connections", ["org_id"])
    op.create_index(
        "ix_aws_connections_active",
        "aws_connections",
        ["org_id", "created_at"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # NOT NULL — safe because scans table is empty at migration time
    op.add_column(
        "scans",
        sa.Column(
            "connection_id",
            UUID(as_uuid=True),
            sa.ForeignKey("aws_connections.id", ondelete="RESTRICT"),
            nullable=False,
        ),
    )
    op.create_index("ix_scans_connection_id", "scans", ["connection_id"])


def downgrade() -> None:
    op.drop_index("ix_scans_connection_id", table_name="scans")
    op.drop_column("scans", "connection_id")
    op.drop_index("ix_aws_connections_active", table_name="aws_connections")
    op.drop_index("ix_aws_connections_org_id", table_name="aws_connections")
    op.drop_table("aws_connections")
