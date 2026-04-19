from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, func
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(AsyncAttrs, DeclarativeBase):
    pass


class TimestampMixin:
    """Adds created_at + updated_at to any model."""
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=datetime.utcnow
    )


class SoftDeleteMixin:
    """
    Adds deleted_at for soft deletion.

    Usage in queries:
        select(Scan).where(Scan.not_deleted())
    """
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    @classmethod
    def not_deleted(cls):
        return cls.deleted_at.is_(None)
