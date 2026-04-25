"""connection verify flow: role_arn nullable, add verified_at

Revision ID: 0004
Revises: 0003
Create Date: 2026-04-25

Changes:
  - aws_connections.role_arn: NOT NULL -> NULL
    (role_arn is now provided at verify time, not creation time)
  - aws_connections.verified_at: new nullable DateTime column
    (set on successful AssumeRole verification)
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("aws_connections", "role_arn", nullable=True)
    op.add_column(
        "aws_connections",
        sa.Column("verified_at", sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("aws_connections", "verified_at")
    # Restoring NOT NULL requires no null rows — only safe in dev
    op.alter_column("aws_connections", "role_arn", nullable=False)
