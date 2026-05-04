import uuid
from typing import TYPE_CHECKING

import uuid6
from sqlalchemy import String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, SoftDeleteMixin

if TYPE_CHECKING:
    from app.models.aws_connection import AWSConnection
    from app.models.membership import Membership
    from app.models.scan import Scan


class Organization(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid6.uuid7
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)

    scans: Mapped[list["Scan"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )
    connections: Mapped[list["AWSConnection"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )
    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="organization", cascade="all, delete-orphan"
    )
