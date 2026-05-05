"""Pure-function tests for app/services/schedule_advance.py.

Off-by-one errors in scheduled scans live here, so cover edges
exhaustively. No DB, no Arq, no fixtures — direct asserts on
compute_next_run() with carefully chosen reference datetimes.

Conventions:
  - All datetimes UTC.
  - day_of_week: 0 = Monday, 6 = Sunday (Python's datetime.weekday()).
  - References below use 2026 dates because they map to specific
    weekdays the human reader can verify with a calendar:
      2026-01-05 = Monday
      2026-01-06 = Tuesday
      ...
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app.models.scan_schedule import ScheduleCadence
from app.services.schedule_advance import compute_next_run


# ---------------------------------------------------------------------------
# Daily
# ---------------------------------------------------------------------------
class TestDaily:
    def test_before_hour_returns_today(self):
        # Mon 01:00, schedule fires at 02:00 → Mon 02:00
        ref = datetime(2026, 1, 5, 1, 0)
        nxt = compute_next_run(ScheduleCadence.DAILY, hour_utc=2,
                               day_of_week=None, day_of_month=None,
                               reference=ref)
        assert nxt == datetime(2026, 1, 5, 2, 0)

    def test_after_hour_returns_tomorrow(self):
        # Mon 03:00, schedule fires at 02:00 → Tue 02:00
        ref = datetime(2026, 1, 5, 3, 0)
        nxt = compute_next_run(ScheduleCadence.DAILY, hour_utc=2,
                               day_of_week=None, day_of_month=None,
                               reference=ref)
        assert nxt == datetime(2026, 1, 6, 2, 0)

    def test_exactly_at_hour_returns_today(self):
        # Mon 02:00 exactly, schedule fires at 02:00 → Mon 02:00
        # (at-or-after; advance_schedule offsets by +1us to avoid this)
        ref = datetime(2026, 1, 5, 2, 0)
        nxt = compute_next_run(ScheduleCadence.DAILY, hour_utc=2,
                               day_of_week=None, day_of_month=None,
                               reference=ref)
        assert nxt == datetime(2026, 1, 5, 2, 0)

    def test_midnight_hour(self):
        # Tue 02:00, schedule fires at 00:00 → Wed 00:00
        ref = datetime(2026, 1, 6, 2, 0)
        nxt = compute_next_run(ScheduleCadence.DAILY, hour_utc=0,
                               day_of_week=None, day_of_month=None,
                               reference=ref)
        assert nxt == datetime(2026, 1, 7, 0, 0)


# ---------------------------------------------------------------------------
# Weekly
# ---------------------------------------------------------------------------
class TestWeekly:
    def test_same_weekday_before_hour_returns_today(self):
        # Mon 08:00, schedule = Mon 09:00 → Mon 09:00 same day
        ref = datetime(2026, 1, 5, 8, 0)  # Monday
        nxt = compute_next_run(ScheduleCadence.WEEKLY, hour_utc=9,
                               day_of_week=0, day_of_month=None, reference=ref)
        assert nxt == datetime(2026, 1, 5, 9, 0)

    def test_same_weekday_after_hour_returns_next_week(self):
        # Mon 10:00, schedule = Mon 09:00 → next Monday 09:00
        ref = datetime(2026, 1, 5, 10, 0)
        nxt = compute_next_run(ScheduleCadence.WEEKLY, hour_utc=9,
                               day_of_week=0, day_of_month=None, reference=ref)
        assert nxt == datetime(2026, 1, 12, 9, 0)

    def test_earlier_weekday_returns_this_week(self):
        # Sunday, schedule = Mon → tomorrow
        ref = datetime(2026, 1, 4, 12, 0)  # Sunday
        nxt = compute_next_run(ScheduleCadence.WEEKLY, hour_utc=9,
                               day_of_week=0, day_of_month=None, reference=ref)
        assert nxt == datetime(2026, 1, 5, 9, 0)

    def test_later_weekday_returns_next_week(self):
        # Tuesday, schedule = Mon → next Monday
        ref = datetime(2026, 1, 6, 12, 0)
        nxt = compute_next_run(ScheduleCadence.WEEKLY, hour_utc=9,
                               day_of_week=0, day_of_month=None, reference=ref)
        assert nxt == datetime(2026, 1, 12, 9, 0)

    def test_sunday_schedule(self):
        # Mon, schedule = Sun (day_of_week=6) → next Sunday
        ref = datetime(2026, 1, 5, 12, 0)
        nxt = compute_next_run(ScheduleCadence.WEEKLY, hour_utc=9,
                               day_of_week=6, day_of_month=None, reference=ref)
        assert nxt == datetime(2026, 1, 11, 9, 0)


# ---------------------------------------------------------------------------
# Monthly
# ---------------------------------------------------------------------------
class TestMonthly:
    def test_before_day_returns_this_month(self):
        # 10th, schedule = 15th of month → 15th this month
        ref = datetime(2026, 3, 10, 12, 0)
        nxt = compute_next_run(ScheduleCadence.MONTHLY, hour_utc=2,
                               day_of_week=None, day_of_month=15, reference=ref)
        assert nxt == datetime(2026, 3, 15, 2, 0)

    def test_after_day_returns_next_month(self):
        # 20th, schedule = 15th → 15th next month
        ref = datetime(2026, 3, 20, 12, 0)
        nxt = compute_next_run(ScheduleCadence.MONTHLY, hour_utc=2,
                               day_of_week=None, day_of_month=15, reference=ref)
        assert nxt == datetime(2026, 4, 15, 2, 0)

    def test_same_day_before_hour_returns_today(self):
        # 15th 01:00, schedule = 15th 02:00 → today
        ref = datetime(2026, 3, 15, 1, 0)
        nxt = compute_next_run(ScheduleCadence.MONTHLY, hour_utc=2,
                               day_of_week=None, day_of_month=15, reference=ref)
        assert nxt == datetime(2026, 3, 15, 2, 0)

    def test_same_day_after_hour_returns_next_month(self):
        # 15th 03:00, schedule = 15th 02:00 → 15th next month
        ref = datetime(2026, 3, 15, 3, 0)
        nxt = compute_next_run(ScheduleCadence.MONTHLY, hour_utc=2,
                               day_of_week=None, day_of_month=15, reference=ref)
        assert nxt == datetime(2026, 4, 15, 2, 0)

    def test_february_28_safe(self):
        # Feb 27 → Feb 28 same month (28 is the cap; no leap-year issue)
        ref = datetime(2026, 2, 27, 12, 0)
        nxt = compute_next_run(ScheduleCadence.MONTHLY, hour_utc=2,
                               day_of_week=None, day_of_month=28, reference=ref)
        assert nxt == datetime(2026, 2, 28, 2, 0)

    def test_february_28_evening_advances_to_march(self):
        # Feb 28 03:00, schedule = 28th 02:00 → Mar 28 02:00
        ref = datetime(2026, 2, 28, 3, 0)
        nxt = compute_next_run(ScheduleCadence.MONTHLY, hour_utc=2,
                               day_of_week=None, day_of_month=28, reference=ref)
        assert nxt == datetime(2026, 3, 28, 2, 0)

    def test_december_rolls_to_january(self):
        # Dec 20, schedule = 15th → next Jan 15
        ref = datetime(2026, 12, 20, 12, 0)
        nxt = compute_next_run(ScheduleCadence.MONTHLY, hour_utc=2,
                               day_of_week=None, day_of_month=15, reference=ref)
        assert nxt == datetime(2027, 1, 15, 2, 0)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
class TestValidation:
    def test_weekly_requires_day_of_week(self):
        with pytest.raises(ValueError, match="day_of_week"):
            compute_next_run(ScheduleCadence.WEEKLY, hour_utc=9,
                             day_of_week=None, day_of_month=None,
                             reference=datetime(2026, 1, 5))

    def test_monthly_requires_day_of_month(self):
        with pytest.raises(ValueError, match="day_of_month"):
            compute_next_run(ScheduleCadence.MONTHLY, hour_utc=2,
                             day_of_week=None, day_of_month=None,
                             reference=datetime(2026, 1, 5))

    def test_unknown_cadence_raises(self):
        with pytest.raises(ValueError, match="unknown cadence"):
            compute_next_run("hourly", hour_utc=0, day_of_week=None,
                             day_of_month=None, reference=datetime(2026, 1, 5))


# ---------------------------------------------------------------------------
# advance_schedule strict-advance
# ---------------------------------------------------------------------------
class TestAdvanceSchedule:
    def test_strict_advance_past_now(self):
        """If next_run_at == now, advance_schedule must move FORWARD."""
        from app.models import ScanSchedule
        from app.services.schedule_advance import advance_schedule

        s = ScanSchedule(
            cadence="daily", hour_utc=2,
            day_of_week=None, day_of_month=None,
            sample_size=20, paused=False,
            next_run_at=datetime(2026, 3, 15, 2, 0),
        )
        # Worker fires the schedule at exactly 02:00 — advance must give 02:00 tomorrow
        nxt = advance_schedule(s, now=datetime(2026, 3, 15, 2, 0))
        assert nxt == datetime(2026, 3, 16, 2, 0)
