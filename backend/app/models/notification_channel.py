"""NotificationChannel — one Slack webhook or email recipient per row.

`channel_type` is immutable post-create (no API path lets you change
it; to switch types, soft-delete and re-create). `config` JSONB holds
the type-specific payload:
  slack:  { "webhook_url": "https://hooks.slack.com/services/..." }
  email:  { "to_address": "alerts@example.com", "cc": ["..."] (optional) }

Default preferences (one row per event type, all is_enabled=true) are
inserted by the API when a channel is created.
"""
import uuid
from enum import StrEnum
from typing import TYPE_CHECKING, Any

import uuid6
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.notification_preference import NotificationPreference
    from app.models.organization import Organization


class ChannelType(StrEnum):
    SLACK = "slack"
    EMAIL = "email"


class NotificationChannel(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "notification_channels"
    __table_args__ = (
        CheckConstraint(
            "channel_type IN ('slack', 'email')",
            name="ck_notification_channels_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid6.uuid7
    )
    org_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
    )
    channel_type: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    organization: Mapped["Organization"] = relationship()
    preferences: Mapped[list["NotificationPreference"]] = relationship(
        back_populates="channel",
        cascade="all, delete-orphan",
    )
