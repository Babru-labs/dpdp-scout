"""scans.triggered_by_user_id — manual-scan attribution

Revision ID: 0010
Revises: 0009
Create Date: 2026-05-05

Captures who clicked "Run Scan" on a manual trigger. NULL for
schedule-triggered scans (triggered_by='schedule') and for legacy rows
predating this column. Partial index because most scans are scheduled
(NULL) — the index pays for itself only when filtering by user.

ON DELETE SET NULL because deleting a user account should not erase
the scan history they kicked off; the org keeps the audit trail.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scans",
        sa.Column(
            "triggered_by_user_id", UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_scans_triggered_by_user_id",
        "scans",
        ["triggered_by_user_id"],
        postgresql_where=sa.text("triggered_by_user_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_scans_triggered_by_user_id", table_name="scans")
    op.drop_column("scans", "triggered_by_user_id")
