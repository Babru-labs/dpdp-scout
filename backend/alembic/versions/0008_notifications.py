"""notifications: channels + per-event preferences

Revision ID: 0008
Revises: 0007
Create Date: 2026-05-05

Two tables:
  - notification_channels: one row per Slack webhook / email recipient
    in an org. config JSONB holds channel-type-specific data
    (webhook_url for Slack, to_address for email). channel_type is
    immutable post-create — to switch types, delete and re-create.
  - notification_preferences: one row per (channel, event_type) combo.
    is_enabled toggles the event for that channel. config JSONB holds
    event-specific overrides (e.g., score-change threshold). UNIQUE
    on (channel_id, event_type) so PUT semantics work cleanly.

CHECK constraints enforce the enum sets at the DB level — defense in
depth against the API ever shipping a typo'd event_type. JSONB shape
is validated by Pydantic at the API layer, not in DB.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_channels",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id", UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("channel_type", sa.String(16), nullable=False),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("config", JSONB, nullable=False),
        sa.Column(
            "is_enabled", sa.Boolean,
            nullable=False, server_default=sa.text("true"),
        ),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime, nullable=True),
        sa.CheckConstraint(
            "channel_type IN ('slack', 'email')",
            name="ck_notification_channels_type",
        ),
    )
    # Hot-path index: dispatch_for_scan filters by org_id + active +
    # not-deleted on every scan completion.
    op.create_index(
        "ix_notification_channels_org_id",
        "notification_channels",
        ["org_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "notification_preferences",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "channel_id", UUID(as_uuid=True),
            sa.ForeignKey("notification_channels.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column(
            "is_enabled", sa.Boolean,
            nullable=False, server_default=sa.text("true"),
        ),
        sa.Column(
            "config", JSONB,
            nullable=False, server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint(
            "event_type IN ('scan.completed', 'scan.failed', 'compliance.score_changed')",
            name="ck_notification_preferences_event",
        ),
        # PUT semantics on (channel, event) — one row per combo
        sa.UniqueConstraint(
            "channel_id", "event_type",
            name="uq_notification_preferences_channel_event",
        ),
    )
    op.create_index(
        "ix_notification_preferences_channel_id",
        "notification_preferences",
        ["channel_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_notification_preferences_channel_id", table_name="notification_preferences")
    op.drop_table("notification_preferences")
    op.drop_index("ix_notification_channels_org_id", table_name="notification_channels")
    op.drop_table("notification_channels")
