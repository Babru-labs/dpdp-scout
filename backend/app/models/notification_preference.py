"""NotificationPreference — one row per (channel, event_type) combo.

UNIQUE(channel_id, event_type) so the API can use PUT semantics
(upsert by event type). `config` JSONB carries event-specific
overrides; today only compliance.score_changed uses it
(`{"threshold": int}` to override the default 5-point threshold).
"""
import uuid
from enum import StrEnum
from typing import TYPE_CHECKING, Any

import uuid6
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.notification_channel import NotificationChannel


class EventType(StrEnum):
    SCAN_COMPLETED = "scan.completed"
    SCAN_FAILED = "scan.failed"
    COMPLIANCE_SCORE_CHANGED = "compliance.score_changed"


class NotificationPreference(TimestampMixin, Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ('scan.completed', 'scan.failed', 'compliance.score_changed')",
            name="ck_notification_preferences_event",
        ),
        UniqueConstraint(
            "channel_id", "event_type",
            name="uq_notification_preferences_channel_event",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid6.uuid7
    )
    channel_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("notification_channels.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)

    channel: Mapped["NotificationChannel"] = relationship(back_populates="preferences")
