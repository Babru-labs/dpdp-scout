"""Schedule time arithmetic — pure functions, no DB, no Arq.

`compute_next_run` is the only place we resolve a (cadence, hour_utc,
day_of_week, day_of_month, reference) tuple into a concrete datetime.
Every off-by-one bug in scheduled scans will live here, so it's
deliberately isolated from Postgres and pytest fixtures so the unit
tests can exhaustively cover edge cases.

All times are UTC. The frontend converts for display; the DB stores
UTC; the cron fires in UTC. Only place we touch local time is the
"your local time is X" hint label in the schedule form.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Optional

from app.models.scan_schedule import ScheduleCadence

if TYPE_CHECKING:
    from app.models.scan_schedule import ScanSchedule


def compute_next_run(
    cadence: str,
    hour_utc: int,
    day_of_week: Optional[int],
    day_of_month: Optional[int],
    reference: datetime,
) -> datetime:
    """Smallest datetime AT OR AFTER `reference` that satisfies the cadence.

    daily   — today at hour_utc if reference is at-or-before, else tomorrow.
    weekly  — next occurrence of (day_of_week, hour_utc) at or after reference.
              day_of_week: 0 = Monday … 6 = Sunday (matches Python's
              datetime.weekday()).
    monthly — next occurrence of (day_of_month, hour_utc) at or after reference.

    `reference` MUST be UTC. We don't carry tz info to keep the math simple
    (all our datetimes are naive UTC across the codebase).

    Callers that want to STRICTLY ADVANCE past a fired-time should pass
    `reference + 1 microsecond` (see `advance_schedule`).
    """
    if cadence == ScheduleCadence.DAILY:
        return _next_daily(hour_utc, reference)
    if cadence == ScheduleCadence.WEEKLY:
        if day_of_week is None:
            raise ValueError("weekly cadence requires day_of_week")
        return _next_weekly(day_of_week, hour_utc, reference)
    if cadence == ScheduleCadence.MONTHLY:
        if day_of_month is None:
            raise ValueError("monthly cadence requires day_of_month")
        return _next_monthly(day_of_month, hour_utc, reference)
    raise ValueError(f"unknown cadence: {cadence!r}")


def advance_schedule(
    schedule: "ScanSchedule",
    now: Optional[datetime] = None,
) -> datetime:
    """Compute the new next_run_at for a schedule that just fired.

    We strictly advance past `now` (not past schedule.next_run_at) so that
    a worker outage of N days collapses to ONE skip — when the worker
    comes back, the schedule jumps to the next future occurrence. We
    don't backfill the missed runs (see KNOWN TRADEOFFS in the prompt 5
    spec).
    """
    now = now or datetime.utcnow()
    return compute_next_run(
        cadence=schedule.cadence,
        hour_utc=schedule.hour_utc,
        day_of_week=schedule.day_of_week,
        day_of_month=schedule.day_of_month,
        # +1 microsecond so that a `next_run_at == now` schedule advances
        # to TOMORROW (not today again).
        reference=now + timedelta(microseconds=1),
    )


# ---------------------------------------------------------------------------
# Per-cadence resolvers
# ---------------------------------------------------------------------------
def _next_daily(hour_utc: int, reference: datetime) -> datetime:
    candidate = reference.replace(hour=hour_utc, minute=0, second=0, microsecond=0)
    if candidate < reference:
        candidate += timedelta(days=1)
    return candidate


def _next_weekly(day_of_week: int, hour_utc: int, reference: datetime) -> datetime:
    # First, today at hour_utc:00.
    today_at = reference.replace(hour=hour_utc, minute=0, second=0, microsecond=0)
    days_ahead = (day_of_week - reference.weekday()) % 7
    candidate = today_at + timedelta(days=days_ahead)
    if candidate < reference:
        # Same weekday but the time has already passed today → +7 days.
        candidate += timedelta(days=7)
    return candidate


def _next_monthly(day_of_month: int, hour_utc: int, reference: datetime) -> datetime:
    # Try this month first.
    try:
        candidate = reference.replace(
            day=day_of_month,
            hour=hour_utc, minute=0, second=0, microsecond=0,
        )
    except ValueError:
        # Shouldn't happen: day_of_month is capped at 28 by CHECK constraint.
        # If it does (e.g., a developer bypasses the schema), advance to
        # next month.
        candidate = _add_one_month(reference).replace(
            day=day_of_month,
            hour=hour_utc, minute=0, second=0, microsecond=0,
        )

    if candidate < reference:
        candidate = _add_one_month(candidate)

    return candidate


def _add_one_month(dt: datetime) -> datetime:
    """Add roughly one month while keeping day-of-month exact. Safe because
    day_of_month is constrained to [1, 28] — every month has those days."""
    month = dt.month + 1
    year = dt.year
    if month > 12:
        month -= 12
        year += 1
    return dt.replace(year=year, month=month)
