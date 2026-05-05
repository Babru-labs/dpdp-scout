"""Pydantic schemas for the scan schedules API.

The cadence/day-field consistency check lives both here (as a Pydantic
model_validator returning 422 on bad combos) and in the DB
(CHECK constraint, see migration 0007). Two layers because a schema
validator gives the customer a nice 422 with the field name; the DB
constraint catches anything that bypasses the API.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.scan_schedule import ScheduleCadence


def _validate_cadence_fields(
    cadence: ScheduleCadence,
    day_of_week: Optional[int],
    day_of_month: Optional[int],
) -> None:
    """Shared cadence/day-field invariants. Raises ValueError on mismatch."""
    if cadence == ScheduleCadence.DAILY:
        if day_of_week is not None or day_of_month is not None:
            raise ValueError(
                "daily schedule must not set day_of_week or day_of_month"
            )
    elif cadence == ScheduleCadence.WEEKLY:
        if day_of_week is None:
            raise ValueError("weekly schedule requires day_of_week")
        if day_of_month is not None:
            raise ValueError("weekly schedule must not set day_of_month")
    elif cadence == ScheduleCadence.MONTHLY:
        if day_of_month is None:
            raise ValueError("monthly schedule requires day_of_month")
        if day_of_week is not None:
            raise ValueError("monthly schedule must not set day_of_week")


class ScheduleCreateRequest(BaseModel):
    cadence: ScheduleCadence
    hour_utc: int = Field(default=2, ge=0, le=23)
    day_of_week: Optional[int] = Field(default=None, ge=0, le=6)
    day_of_month: Optional[int] = Field(default=None, ge=1, le=28)
    sample_size: int = Field(default=20, ge=1, le=1000)
    paused: bool = False

    @model_validator(mode="after")
    def _check_cadence_fields(self):
        _validate_cadence_fields(self.cadence, self.day_of_week, self.day_of_month)
        return self


class ScheduleUpdateRequest(BaseModel):
    """Partial update. If `cadence` is included, the router re-validates
    the resulting (cadence, day_of_week, day_of_month) tuple against the
    cadence-fields invariant, since the user may be changing only one.
    """
    cadence: Optional[ScheduleCadence] = None
    hour_utc: Optional[int] = Field(default=None, ge=0, le=23)
    day_of_week: Optional[int] = Field(default=None, ge=0, le=6)
    day_of_month: Optional[int] = Field(default=None, ge=1, le=28)
    sample_size: Optional[int] = Field(default=None, ge=1, le=1000)
    paused: Optional[bool] = None


class ScheduleResponse(BaseModel):
    id: UUID
    connection_id: UUID
    cadence: ScheduleCadence
    hour_utc: int
    day_of_week: Optional[int]
    day_of_month: Optional[int]
    sample_size: int
    paused: bool
    last_run_at: Optional[datetime]
    next_run_at: datetime
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
