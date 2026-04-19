import uuid
from datetime import datetime
from typing import Optional, TYPE_CHECKING

import uuid6
from sqlalchemy import String, DateTime, Boolean, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.scan import Scan
    from app.models.finding import Finding


class ScannedDataStore(TimestampMixin, Base):
    """
    Persisted record of a data store discovered during a scan.
    Named ScannedDataStore to avoid collision with the scanner-layer DataStore dataclass.
    """
    __tablename__ = "scanned_data_stores"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid6.uuid7
    )
    scan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("scans.id", ondelete="CASCADE"),
        nullable=False,
    )
    store_type: Mapped[str] = mapped_column(String(50), nullable=False)
    identifier: Mapped[str] = mapped_column(String(1000), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    region: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    is_encrypted: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    is_publicly_accessible: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    store_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    discovered_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    scan: Mapped["Scan"] = relationship(back_populates="data_stores")
    findings: Mapped[list["Finding"]] = relationship(
        back_populates="data_store", cascade="all, delete-orphan"
    )
