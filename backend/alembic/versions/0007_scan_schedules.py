"""scan schedules + scans.triggered_by

Revision ID: 0007
Revises: 0006
Create Date: 2026-05-05

Two changes in one migration because they're tightly coupled — every
scan now records *why* it ran (manual vs schedule), and the schedule
table is what generates the scheduled ones.

Schema:
  - scan_schedules table:
      id, org_id, connection_id, cadence ('daily'|'weekly'|'monthly'),
      hour_utc 0-23, day_of_week 0-6 NULL, day_of_month 1-28 NULL,
      sample_size 1-1000, paused, last_run_at, next_run_at,
      created_at, updated_at, deleted_at.
  - Partial index on next_run_at filtered by `deleted_at IS NULL AND
    paused = FALSE` — that's the exact filter the scheduler cron uses
    every minute, so this index lets it stay cheap even at high
    schedule counts.
  - Partial unique index on connection_id (where deleted_at IS NULL)
    — at most one active schedule per connection. Soft-deleted
    schedules don't block re-creating one.
  - Cadence/day-field consistency check at the DB level:
      daily   ⇒ both day_* are NULL
      weekly  ⇒ day_of_week is NOT NULL, day_of_month is NULL
      monthly ⇒ day_of_month is NOT NULL, day_of_week is NULL
    Defense-in-depth against an API bug producing a malformed schedule.
  - day_of_month caps at 28 to avoid Feb edge cases. "Last day of
    month" is a future feature; for now customers pick 28.
  - scans.triggered_by VARCHAR(16) NOT NULL DEFAULT 'manual'. Existing
    rows backfilled to 'manual' via the column default. Future audit
    log surfacing this is straightforward.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scan_schedules",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id", UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "connection_id", UUID(as_uuid=True),
            sa.ForeignKey("aws_connections.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cadence", sa.String(16), nullable=False),
        sa.Column("hour_utc", sa.SmallInteger, nullable=False, server_default="2"),
        sa.Column("day_of_week", sa.SmallInteger, nullable=True),
        sa.Column("day_of_month", sa.SmallInteger, nullable=True),
        sa.Column("sample_size", sa.Integer, nullable=False, server_default="20"),
        sa.Column("paused", sa.Boolean, nullable=False, server_default=sa.text("false")),
        sa.Column("last_run_at", sa.DateTime, nullable=True),
        sa.Column("next_run_at", sa.DateTime, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.text("now()")),
        sa.Column("deleted_at", sa.DateTime, nullable=True),
        sa.CheckConstraint(
            "cadence IN ('daily', 'weekly', 'monthly')",
            name="ck_scan_schedules_cadence",
        ),
        sa.CheckConstraint(
            "hour_utc BETWEEN 0 AND 23",
            name="ck_scan_schedules_hour_utc_range",
        ),
        sa.CheckConstraint(
            "day_of_week IS NULL OR day_of_week BETWEEN 0 AND 6",
            name="ck_scan_schedules_day_of_week_range",
        ),
        sa.CheckConstraint(
            "day_of_month IS NULL OR day_of_month BETWEEN 1 AND 28",
            name="ck_scan_schedules_day_of_month_range",
        ),
        sa.CheckConstraint(
            "sample_size > 0 AND sample_size <= 1000",
            name="ck_scan_schedules_sample_size_range",
        ),
        # Cadence/day-field consistency. Defense-in-depth against API bugs.
        sa.CheckConstraint(
            "(cadence = 'daily'   AND day_of_week IS NULL     AND day_of_month IS NULL) "
            "OR "
            "(cadence = 'weekly'  AND day_of_week IS NOT NULL AND day_of_month IS NULL) "
            "OR "
            "(cadence = 'monthly' AND day_of_week IS NULL     AND day_of_month IS NOT NULL)",
            name="ck_scan_schedules_cadence_fields",
        ),
    )

    # Hot-path index: scheduler's `WHERE paused = FALSE AND deleted_at IS NULL
    # AND next_run_at <= now()` runs every minute. Partial index keeps it
    # tight even if soft-deleted/paused rows accumulate.
    op.create_index(
        "ix_scan_schedules_next_run_at",
        "scan_schedules",
        ["next_run_at"],
        postgresql_where=sa.text("deleted_at IS NULL AND paused = FALSE"),
    )
    # Partial unique: at most one active schedule per connection. Soft-deleted
    # schedules don't block creating a new one.
    op.create_index(
        "uq_scan_schedules_connection",
        "scan_schedules",
        ["connection_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    # Add triggered_by to scans. Default 'manual' backfills existing rows.
    op.add_column(
        "scans",
        sa.Column(
            "triggered_by", sa.String(16),
            nullable=False, server_default="manual",
        ),
    )
    op.create_check_constraint(
        "ck_scans_triggered_by",
        "scans",
        "triggered_by IN ('manual', 'schedule', 'api')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_scans_triggered_by", "scans", type_="check")
    op.drop_column("scans", "triggered_by")
    op.drop_index("uq_scan_schedules_connection", table_name="scan_schedules")
    op.drop_index("ix_scan_schedules_next_run_at", table_name="scan_schedules")
    op.drop_table("scan_schedules")
