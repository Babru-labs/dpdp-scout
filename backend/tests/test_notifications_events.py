"""Pure-function tests for notification event-payload builders.

No DB, no Arq, no fixtures. Direct asserts on the three build_*_payload
helpers in app/notifications/events.py.
"""
from __future__ import annotations

import uuid
from datetime import datetime

import uuid6

from app.models import Scan
from app.notifications.events import (
    build_scan_completed_payload,
    build_scan_failed_payload,
    build_score_changed_payload,
)


def _scan(**kwargs) -> Scan:
    defaults = dict(
        id=uuid6.uuid7(),
        org_id=uuid.uuid4(),
        connection_id=uuid.uuid4(),
        status="complete",
        triggered_by="manual",
        started_at=datetime(2026, 5, 5, 10, 0),
        completed_at=datetime(2026, 5, 5, 10, 0, 30),
        compliance_score=85,
        compliance_grade="B",
        errors=[],
    )
    defaults.update(kwargs)
    return Scan(**defaults)


# ---------------------------------------------------------------------------
# scan.completed
# ---------------------------------------------------------------------------
class TestCompleted:
    def test_grade_a_is_info(self):
        s = _scan(compliance_score=95, compliance_grade="A")
        p = build_scan_completed_payload(s, "Acme Prod", "https://x.example", gap_count=0)
        assert p.severity == "info"
        assert "Acme Prod" in p.title
        assert "95/100" in p.summary
        assert "grade A" in p.summary
        assert p.action_url == f"https://x.example/scans/{s.id}"

    def test_grade_b_is_info(self):
        s = _scan(compliance_score=80, compliance_grade="B")
        p = build_scan_completed_payload(s, "x", "https://x.example", gap_count=2)
        assert p.severity == "info"

    def test_grade_c_is_warning(self):
        s = _scan(compliance_score=70, compliance_grade="C")
        p = build_scan_completed_payload(s, "x", "https://x.example", gap_count=3)
        assert p.severity == "warning"

    def test_grade_f_is_warning(self):
        s = _scan(compliance_score=20, compliance_grade="F")
        p = build_scan_completed_payload(s, "x", "https://x.example", gap_count=10)
        assert p.severity == "warning"

    def test_gap_count_in_details(self):
        s = _scan()
        p = build_scan_completed_payload(s, "x", "https://x.example", gap_count=7)
        assert any("7 compliance gap" in d for d in p.details)

    def test_triggered_by_in_details(self):
        s = _scan(triggered_by="schedule")
        p = build_scan_completed_payload(s, "x", "https://x.example", gap_count=0)
        assert any("Triggered by: schedule" in d for d in p.details)


# ---------------------------------------------------------------------------
# scan.failed
# ---------------------------------------------------------------------------
class TestFailed:
    def test_scheduled_failure_is_warning(self):
        s = _scan(
            status="failed", triggered_by="schedule",
            error_message="boto3 timed out", compliance_score=None,
            compliance_grade=None,
        )
        p = build_scan_failed_payload(s, "Acme Prod", "https://x.example")
        assert p.severity == "warning"  # nobody was watching
        assert "boto3 timed out" in p.summary
        assert "Acme Prod" in p.title

    def test_manual_failure_is_info(self):
        s = _scan(
            status="failed", triggered_by="manual",
            error_message="something",
        )
        p = build_scan_failed_payload(s, "x", "https://x.example")
        assert p.severity == "info"  # user is in the UI watching

    def test_no_error_message_uses_fallback_summary(self):
        s = _scan(status="failed", error_message=None)
        p = build_scan_failed_payload(s, "x", "https://x.example")
        assert "without error message" in p.summary.lower()


# ---------------------------------------------------------------------------
# compliance.score_changed
# ---------------------------------------------------------------------------
class TestScoreChanged:
    def test_improvement_is_info(self):
        s = _scan(compliance_score=92)
        p = build_score_changed_payload(s, 80, "prev-id", "x", "https://x.example")
        assert p.severity == "info"
        assert "improved 12 points" in p.title

    def test_small_drop_is_warning(self):
        s = _scan(compliance_score=72)
        p = build_score_changed_payload(s, 80, "prev-id", "x", "https://x.example")
        assert p.severity == "warning"
        assert "dropped 8 points" in p.title

    def test_big_drop_is_critical(self):
        s = _scan(compliance_score=60)
        p = build_score_changed_payload(s, 80, "prev-id", "x", "https://x.example")
        assert p.severity == "critical"
        assert "dropped 20 points" in p.title

    def test_summary_shows_both_scores(self):
        s = _scan(compliance_score=85)
        p = build_score_changed_payload(s, 90, "prev-id", "x", "https://x.example")
        assert "from 90 to 85" in p.summary

    def test_uses_app_url(self):
        s = _scan(compliance_score=85)
        p = build_score_changed_payload(s, 80, "prev-id", "x", "https://app.example")
        assert p.action_url.startswith("https://app.example/")
