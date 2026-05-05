import uuid
from datetime import datetime
from typing import Optional, TYPE_CHECKING

import uuid6
from sqlalchemy import String, DateTime, Integer, ForeignKey, JSON, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, SoftDeleteMixin

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.aws_connection import AWSConnection
    from app.models.data_store import ScannedDataStore
    from app.models.finding import Finding
    from app.models.gap import Gap


class Scan(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "scans"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid6.uuid7
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("aws_connections.id", ondelete="RESTRICT"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="running"
    )  # "running" | "complete" | "failed"

    # 'manual' (user clicked Run Scan) | 'schedule' (cron fire) |
    # 'api' (reserved for external triggers — e.g., webhook). Existing
    # rows backfilled to 'manual' via the column default in migration 0007.
    triggered_by: Mapped[str] = mapped_column(
        String(16), nullable=False, default="manual"
    )
    # NULL for schedule/api/legacy rows; set to the user's id for
    # manual triggers so the audit trail can attribute "Babru ran this
    # scan" without joining the audit log. Migration 0010.
    triggered_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Heartbeat: bumped by the Arq worker every scan_heartbeat_interval_seconds
    # while a scan is running. The janitor uses staleness as proof the worker
    # crashed. Indexed because the janitor query filters on it. Null until the
    # first heartbeat lands; the janitor falls back to started_at in that window.
    heartbeat_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True, index=True
    )
    # Single human-readable string for terminal failures (timeout / worker
    # crash / unhandled exception). The structured `errors` JSON below is the
    # per-stage orchestrator log; this is what the UI shows directly.
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Populated when status = "complete"
    compliance_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    compliance_grade: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    compliance_summary: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    data_stores_scanned: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # List of ScanError dicts: [{"stage":..., "resource":..., "message":..., "timestamp":...}]
    errors: Mapped[list] = mapped_column(JSON, nullable=False, default=list)

    organization: Mapped["Organization"] = relationship(back_populates="scans")
    connection: Mapped["AWSConnection"] = relationship(back_populates="scans")
    data_stores: Mapped[list["ScannedDataStore"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )
    gaps: Mapped[list["Gap"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan"
    )

    def is_stuck(self, timeout_seconds: int, now: Optional[datetime] = None) -> bool:
        """True if this scan is 'running' with no recent heartbeat.

        Falls back to `started_at` when `heartbeat_at` is null (the worker
        hasn't sent its first heartbeat yet — common in the first
        scan_heartbeat_interval_seconds after enqueue).
        """
        if self.status != "running":
            return False
        ref = self.heartbeat_at or self.started_at
        if ref is None:
            return False  # malformed row; let the janitor leave it alone
        delta = (now or datetime.utcnow()) - ref
        return delta.total_seconds() > timeout_seconds
