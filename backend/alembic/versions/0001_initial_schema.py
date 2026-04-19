"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-04-19
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Shorthand for repeated server defaults
_now = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False, unique=True),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=_now),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=_now),
    )

    op.create_table(
        "scans",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "org_id",
            UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="running"),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("compliance_score", sa.Integer(), nullable=True),
        sa.Column("compliance_grade", sa.String(2), nullable=True),
        sa.Column("compliance_summary", sa.String(500), nullable=True),
        sa.Column("data_stores_scanned", sa.Integer(), nullable=True),
        # List of {"stage", "resource", "message", "timestamp"} objects
        sa.Column("errors", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=_now),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=_now),
    )
    op.create_index("ix_scans_org_id", "scans", ["org_id"])
    op.create_index("ix_scans_status", "scans", ["status"])
    # Partial index: only non-deleted scans, avoids full-scan when filtering
    op.create_index(
        "ix_scans_active", "scans", ["org_id", "started_at"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )

    op.create_table(
        "scanned_data_stores",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "scan_id",
            UUID(as_uuid=True),
            sa.ForeignKey("scans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("store_type", sa.String(50), nullable=False),
        sa.Column("identifier", sa.String(1000), nullable=False),
        sa.Column("display_name", sa.String(255), nullable=False),
        sa.Column("region", sa.String(50), nullable=True),
        sa.Column("is_encrypted", sa.Boolean(), nullable=True),
        sa.Column("is_publicly_accessible", sa.Boolean(), nullable=True),
        sa.Column("store_metadata", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("discovered_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=_now),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=_now),
    )
    op.create_index("ix_scanned_data_stores_scan_id", "scanned_data_stores", ["scan_id"])

    op.create_table(
        "findings",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "scan_id",
            UUID(as_uuid=True),
            sa.ForeignKey("scans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "data_store_id",
            UUID(as_uuid=True),
            sa.ForeignKey("scanned_data_stores.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("field_name", sa.String(255), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("sensitivity", sa.String(20), nullable=False),
        sa.Column("estimated_records", sa.Integer(), nullable=True),
        sa.Column("evidence", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=_now),
    )
    op.create_index("ix_findings_scan_id", "findings", ["scan_id"])
    op.create_index("ix_findings_entity_type", "findings", ["entity_type"])

    op.create_table(
        "gaps",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "scan_id",
            UUID(as_uuid=True),
            sa.ForeignKey("scans.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_id", sa.String(100), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("dpdp_citation", sa.String(500), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("affected_resources", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("remediation", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=_now),
    )
    op.create_index("ix_gaps_scan_id", "gaps", ["scan_id"])
    op.create_index("ix_gaps_severity", "gaps", ["severity"])


def downgrade() -> None:
    op.drop_table("gaps")
    op.drop_table("findings")
    op.drop_table("scanned_data_stores")
    op.drop_table("scans")
    op.drop_table("organizations")
