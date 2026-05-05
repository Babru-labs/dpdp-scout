"""audit_events: append-only activity log

Revision ID: 0009
Revises: 0008
Create Date: 2026-05-05

Append-only log of meaningful actions across the app — auth, connections,
scans, schedules, channels, and system tasks (worker, scheduler, janitor).

Design notes:
  - id is uuid7 (time-ordered) so it doubles as a pagination cursor —
    `WHERE id < :cursor ORDER BY id DESC LIMIT N` paginates without a
    separate sort key.
  - actor_user_id NULL + actor_label populated for system actions
    (worker/scheduler/janitor) and pre-auth events (login.failed).
  - resource_id has NO foreign key — soft-deleted resources should still
    appear in audit history. Same for hard-deleted (user erasure).
  - metadata JSONB has no shape validation in DB. Each event_type
    documents its expected keys in the recorder helper / hook site.
  - No deleted_at / soft-delete. Audit is append-only by definition.
  - 4 partial / multi-column indexes match the audit-page query
    patterns: by org+time, by category, by actor, and by resource.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_events",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id", UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id", UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("actor_label", sa.String(64), nullable=True),
        sa.Column("event_category", sa.String(32), nullable=False),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(32), nullable=True),
        # No FK — resources may be soft-deleted, audit must persist.
        sa.Column("resource_id", UUID(as_uuid=True), nullable=True),
        sa.Column(
            "metadata", JSONB,
            nullable=False, server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("ip_address", INET, nullable=True),
        sa.Column("user_agent", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime,
            nullable=False, server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "event_category IN ('auth', 'connection', 'scan', 'schedule', "
            "'channel', 'settings', 'system')",
            name="ck_audit_events_category",
        ),
    )
    # Default audit list query — newest first per org.
    op.create_index(
        "ix_audit_events_org_created",
        "audit_events",
        ["org_id", sa.text("created_at DESC")],
    )
    # Filter by category — common dashboard slice.
    op.create_index(
        "ix_audit_events_org_category",
        "audit_events",
        ["org_id", "event_category", sa.text("created_at DESC")],
    )
    # Filter by actor — useful for "what did this user do?"
    op.create_index(
        "ix_audit_events_org_actor",
        "audit_events",
        ["org_id", "actor_user_id", sa.text("created_at DESC")],
        postgresql_where=sa.text("actor_user_id IS NOT NULL"),
    )
    # Filter by resource — useful for "what happened to this connection?"
    op.create_index(
        "ix_audit_events_resource",
        "audit_events",
        ["resource_type", "resource_id"],
        postgresql_where=sa.text("resource_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_audit_events_resource", table_name="audit_events")
    op.drop_index("ix_audit_events_org_actor", table_name="audit_events")
    op.drop_index("ix_audit_events_org_category", table_name="audit_events")
    op.drop_index("ix_audit_events_org_created", table_name="audit_events")
    op.drop_table("audit_events")
