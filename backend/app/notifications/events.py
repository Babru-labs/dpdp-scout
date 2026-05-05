"""Pure-function event-payload builders.

Each takes a Scan + context and returns a NotificationPayload. No DB
session, no IO. The dispatcher is responsible for loading any
relations these need (e.g., gap_count) before calling.

`severity` is set per event:
  scan.completed         — info if grade A/B, warning otherwise
  scan.failed            — warning when triggered_by='schedule' (the
                           customer wasn't watching), info when manual
                           (they'll see it in the UI immediately)
  compliance.score_changed — critical when drop ≥ 10pts, warning when
                              drop 1-9pts, info on improvements
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from app.models.scan import Scan
from app.notifications.channels import NotificationPayload


# ---------------------------------------------------------------------------
# scan.completed
# ---------------------------------------------------------------------------
def build_scan_completed_payload(
    scan: Scan,
    connection_name: str,
    app_url: str,
    *,
    gap_count: int = 0,
) -> NotificationPayload:
    score = scan.compliance_score if scan.compliance_score is not None else 0
    grade = scan.compliance_grade or "?"
    completed_iso = (scan.completed_at or datetime.utcnow()).isoformat()

    return NotificationPayload(
        title=f"Scan completed: {connection_name}",
        summary=f"Compliance score: {score}/100 (grade {grade})",
        details=[
            f"{gap_count} compliance gap(s) found",
            f"Triggered by: {scan.triggered_by}",
            f"Completed at: {completed_iso}Z",
        ],
        action_url=f"{app_url}/scans/{scan.id}",
        severity="info" if grade in ("A", "B") else "warning",
    )


# ---------------------------------------------------------------------------
# scan.failed
# ---------------------------------------------------------------------------
def build_scan_failed_payload(
    scan: Scan,
    connection_name: str,
    app_url: str,
) -> NotificationPayload:
    failed_at = (scan.completed_at or datetime.utcnow()).isoformat()

    return NotificationPayload(
        title=f"Scan failed: {connection_name}",
        summary=scan.error_message or "Scan failed without error message.",
        details=[
            f"Triggered by: {scan.triggered_by}",
            f"Started at: {scan.started_at.isoformat()}Z",
            f"Failed at: {failed_at}Z",
        ],
        action_url=f"{app_url}/scans/{scan.id}",
        # Scheduled failures are scarier — nobody was watching. Manual
        # failures the user will see in the UI immediately, no need to
        # alarm them in the inbox too.
        severity="warning" if scan.triggered_by == "schedule" else "info",
    )


# ---------------------------------------------------------------------------
# compliance.score_changed
# ---------------------------------------------------------------------------
def build_score_changed_payload(
    scan: Scan,
    previous_score: int,
    previous_scan_id: str,
    connection_name: str,
    app_url: str,
) -> NotificationPayload:
    new_score = scan.compliance_score if scan.compliance_score is not None else 0
    delta = new_score - previous_score
    direction = "improved" if delta > 0 else "dropped"

    if delta < 0 and abs(delta) >= 10:
        severity = "critical"
    elif delta < 0:
        severity = "warning"
    else:
        severity = "info"

    completed_iso = (scan.completed_at or datetime.utcnow()).isoformat()

    return NotificationPayload(
        title=f"Compliance score {direction} {abs(delta)} points: {connection_name}",
        summary=f"Score moved from {previous_score} to {new_score}.",
        details=[
            f"Previous scan: {app_url}/scans/{previous_scan_id}",
            f"This scan triggered by: {scan.triggered_by}",
            f"Completed at: {completed_iso}Z",
        ],
        action_url=f"{app_url}/scans/{scan.id}",
        severity=severity,
    )
