import uuid
from datetime import datetime
from typing import Optional, TYPE_CHECKING

import uuid6
from sqlalchemy import String, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, SoftDeleteMixin

if TYPE_CHECKING:
    from app.models.organization import Organization
    from app.models.scan import Scan
    from app.models.scan_schedule import ScanSchedule


class AWSConnection(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "aws_connections"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid6.uuid7
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    # Set during verify step — null means connection is pending (not yet verified)
    role_arn: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    # secrets.token_urlsafe(32) — 43 URL-safe base64 chars, unique per connection
    external_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    region: Mapped[str] = mapped_column(String(50), nullable=False, default="ap-south-1")
    last_scanned_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # Set on successful AssumeRole verification; null = pending or failed
    verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    organization: Mapped["Organization"] = relationship(back_populates="connections")
    scans: Mapped[list["Scan"]] = relationship(back_populates="connection")
    # At most one active schedule per connection (enforced by partial unique
    # index in migration 0007). viewonly=True because schedule mutations go
    # through the schedules router, not via connection edits.
    schedule: Mapped[Optional["ScanSchedule"]] = relationship(
        back_populates="connection",
        uselist=False,
        primaryjoin=(
            "and_(AWSConnection.id == ScanSchedule.connection_id, "
            "ScanSchedule.deleted_at.is_(None))"
        ),
        viewonly=True,
    )
