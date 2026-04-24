import uuid
from datetime import datetime
from typing import Optional, TYPE_CHECKING

import uuid6
from sqlalchemy import String, DateTime, Integer, ForeignKey, JSON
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

    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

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
