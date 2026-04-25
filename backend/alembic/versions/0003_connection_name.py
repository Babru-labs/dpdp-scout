"""add aws_connections.name (nullable)

Revision ID: 0003
Revises: 0002
Create Date: 2026-04-25
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "aws_connections",
        sa.Column("name", sa.String(256), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("aws_connections", "name")
