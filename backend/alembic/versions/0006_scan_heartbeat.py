"""scan resilience: heartbeat_at + error_message columns

Revision ID: 0006
Revises: 0005
Create Date: 2026-05-05

Why:
  Scans were running via FastAPI BackgroundTasks. A SIGKILL'd uvicorn
  (deploy, OOM, ctrl-C) left scans stuck in 'running' forever — the
  background coroutine just disappeared with the process. We're moving
  scan execution to a separate Arq worker; resilience hinges on a
  heartbeat the worker updates every N seconds, plus a janitor cron
  that flips stale scans to 'failed'.

Schema changes:
  - scans.heartbeat_at: nullable timestamp, indexed (janitor query
    filters by status='running' AND heartbeat_at < threshold).
  - scans.error_message: nullable text. The existing `errors` JSON
    column stays — it's the structured per-stage error log produced by
    the orchestrator. error_message is a single human-readable string
    for terminal failures (timeout / worker crash / unhandled exception)
    that the UI can surface directly without parsing JSON.
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scans",
        sa.Column("heartbeat_at", sa.DateTime(), nullable=True),
    )
    op.add_column(
        "scans",
        sa.Column("error_message", sa.Text(), nullable=True),
    )
    # Janitor query: WHERE status='running' AND coalesce(heartbeat_at, started_at) < threshold.
    # Indexing heartbeat_at speeds up that scan, even though running scans
    # are typically a tiny fraction of the table.
    op.create_index("ix_scans_heartbeat_at", "scans", ["heartbeat_at"])


def downgrade() -> None:
    op.drop_index("ix_scans_heartbeat_at", table_name="scans")
    op.drop_column("scans", "error_message")
    op.drop_column("scans", "heartbeat_at")
