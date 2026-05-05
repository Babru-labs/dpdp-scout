"""ScanSchedule — one schedule per AWS connection.

The Arq scheduler cron (`app/tasks/scheduler.py`) selects rows where
paused=False AND deleted_at IS NULL AND next_run_at <= now AND the
parent connection is verified, then enqueues a scan for each.

DB-level invariants enforced via CHECK constraints (see migration
0007):
  - cadence ∈ {daily, weekly, monthly}
  - hour_utc ∈ [0, 23]
  - day_of_week ∈ [0, 6]   (0 = Monday)  — non-null only when weekly
  - day_of_month ∈ [1, 28] — non-null only when monthly
  - sample_size ∈ [1, 1000]

day_of_month caps at 28 to dodge Feb edge cases — "last day of month"
is a future feature.
"""
import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Optional

import uuid6
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.aws_connection import AWSConnection
    from app.models.organization import Organization


class ScheduleCadence(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class ScanSchedule(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "scan_schedules"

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
        ForeignKey("aws_connections.id", ondelete="CASCADE"),
        nullable=False,
    )
    cadence: Mapped[str] = mapped_column(String(16), nullable=False)
    hour_utc: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    day_of_week: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    day_of_month: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    next_run_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    organization: Mapped["Organization"] = relationship()
    connection: Mapped["AWSConnection"] = relationship(back_populates="schedule")
