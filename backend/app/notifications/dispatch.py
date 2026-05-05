# NOTE: This module uses `app.db.session.async_session_factory` via
# late-binding (module-attribute access on app.db.session) rather
# than `from app.db.session import async_session_factory`. This is
# deliberate: tests monkeypatch the module attribute, and a top-level
# `from` import would freeze the original factory at import time.
# If you change this to a `from` import, the test suite will silently
# connect to the wrong DB. See conftest.py test_engine fixture.
"""Dispatch fan-out — runs in the worker after a scan reaches a terminal
status.

Invariants:
  * `dispatch_for_scan` NEVER raises. Outer try/except + per-channel
    isolation guarantees a broken Slack webhook can't crash the worker
    or block other channels.
  * The scan record is already committed before this is called, so a
    catastrophic dispatch failure can't lose the scan result — at worst
    the customer doesn't get a Slack ping.
  * Late-binding session import (see top-of-file NOTE) so tests can
    monkeypatch the factory.

Event decision matrix:
  status='complete' → emit scan.completed (always)
                    + scan a previous complete scan exists with score
                      → maybe emit compliance.score_changed (per-channel
                      threshold check decides)
  status='failed'   → emit scan.failed
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db import session as _db_session
from app.models import (
    AWSConnection,
    NotificationChannel,
    Scan,
)
from app.models.notification_channel import ChannelType
from app.models.notification_preference import EventType
from app.notifications.channels import (
    Channel,
    EmailChannel,
    NotificationPayload,
    SlackChannel,
)
from app.notifications.events import (
    build_scan_completed_payload,
    build_scan_failed_payload,
    build_score_changed_payload,
)

logger = logging.getLogger(__name__)


@dataclass
class _PendingEvent:
    """An event ready to dispatch + the metadata channels need to make
    per-channel routing decisions (e.g., score-change threshold)."""
    event_type: EventType
    payload: NotificationPayload
    # Only populated for compliance.score_changed; |new - previous|.
    delta_abs: Optional[int] = None


# ---------------------------------------------------------------------------
# Public entry — the worker calls this after run_scan_job's commit.
# ---------------------------------------------------------------------------
async def dispatch_for_scan(scan_id: UUID) -> None:
    """Dispatch notifications for a scan that just reached a terminal
    status. Loads the scan, decides which events fire, fans out to
    matching channels.

    Never raises. Logs and swallows. Scan completion is unaffected by
    notification problems.
    """
    try:
        await _dispatch_for_scan_impl(scan_id)
    except Exception:
        # The outer try/except is the last line of defense. If it ever
        # fires we've got a code bug, not a flaky third-party.
        logger.exception(
            "dispatch_for_scan unhandled error scan_id=%s — scan completion is unaffected",
            scan_id,
        )


async def _dispatch_for_scan_impl(scan_id: UUID) -> None:
    async with _db_session.async_session_factory() as session:
        # Eager-load gaps so build_scan_completed_payload can report a
        # gap count without a second query.
        scan = await session.scalar(
            select(Scan)
            .options(selectinload(Scan.gaps))
            .where(Scan.id == scan_id)
        )
        if scan is None:
            logger.warning("dispatch.scan_not_found scan_id=%s", scan_id)
            return
        if scan.status not in ("complete", "failed"):
            # Defensive: dispatch should only be called after terminal
            # transition, but if a misconfigured caller hits us early
            # we should no-op rather than fire a misleading event.
            logger.info(
                "dispatch.non_terminal_skip scan_id=%s status=%s",
                scan_id, scan.status,
            )
            return

        connection = await session.get(AWSConnection, scan.connection_id)
        connection_name = (
            (connection.name if connection else None)
            or (str(connection.id) if connection else "unknown")
        )

        events = await _decide_events(session, scan, connection_name)

        # Load all enabled channels for the org with their preferences.
        # Single query + selectinload keeps this O(1 + N) regardless of
        # event count.
        result = await session.execute(
            select(NotificationChannel)
            .options(selectinload(NotificationChannel.preferences))
            .where(
                NotificationChannel.org_id == scan.org_id,
                NotificationChannel.is_enabled.is_(True),
                NotificationChannel.deleted_at.is_(None),
            )
        )
        channels = list(result.scalars().all())

    # The session is closed at this point — we don't want to hold it
    # while we make HTTP calls to Slack / Resend.
    if not channels or not events:
        return

    tasks: list[asyncio.Task] = []
    for ch_record in channels:
        for event in events:
            if not _channel_should_fire(ch_record, event):
                continue
            channel_impl = _instantiate_channel(ch_record)
            if channel_impl is None:
                continue
            tasks.append(asyncio.create_task(
                _send_with_isolation(
                    channel_impl, event.payload, ch_record.id, event.event_type,
                )
            ))

    if tasks:
        # return_exceptions=True so one failure doesn't cancel the rest.
        # _send_with_isolation already catches everything, but defense
        # in depth is cheap.
        await asyncio.gather(*tasks, return_exceptions=True)


# ---------------------------------------------------------------------------
# Event decision
# ---------------------------------------------------------------------------
async def _decide_events(
    session,
    scan: Scan,
    connection_name: str,
) -> list[_PendingEvent]:
    events: list[_PendingEvent] = []

    if scan.status == "complete":
        events.append(_PendingEvent(
            event_type=EventType.SCAN_COMPLETED,
            payload=build_scan_completed_payload(
                scan, connection_name, settings.app_url,
                gap_count=len(scan.gaps),
            ),
        ))

        previous = await _find_previous_complete_scan(session, scan)
        if previous is not None and previous.compliance_score is not None:
            new_score = scan.compliance_score if scan.compliance_score is not None else 0
            delta_abs = abs(new_score - previous.compliance_score)
            if delta_abs >= 1:
                events.append(_PendingEvent(
                    event_type=EventType.COMPLIANCE_SCORE_CHANGED,
                    payload=build_score_changed_payload(
                        scan,
                        previous.compliance_score,
                        str(previous.id),
                        connection_name,
                        settings.app_url,
                    ),
                    delta_abs=delta_abs,
                ))
    else:  # failed
        events.append(_PendingEvent(
            event_type=EventType.SCAN_FAILED,
            payload=build_scan_failed_payload(
                scan, connection_name, settings.app_url,
            ),
        ))

    return events


async def _find_previous_complete_scan(session, scan: Scan) -> Optional[Scan]:
    """The most recent prior 'complete' scan on the same connection,
    excluding the current one."""
    result = await session.execute(
        select(Scan)
        .where(
            Scan.connection_id == scan.connection_id,
            Scan.id != scan.id,
            Scan.status == "complete",
            Scan.completed_at.isnot(None),
        )
        .order_by(Scan.completed_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


# ---------------------------------------------------------------------------
# Per-channel filtering
# ---------------------------------------------------------------------------
def _channel_should_fire(
    ch_record: NotificationChannel,
    event: _PendingEvent,
) -> bool:
    pref = next(
        (p for p in ch_record.preferences
         if p.event_type == event.event_type and p.is_enabled),
        None,
    )
    if pref is None:
        return False

    if event.event_type == EventType.COMPLIANCE_SCORE_CHANGED:
        threshold = (pref.config or {}).get(
            "threshold", settings.notification_score_change_threshold,
        )
        if event.delta_abs is None or event.delta_abs < threshold:
            return False

    return True


# ---------------------------------------------------------------------------
# Channel instantiation
# ---------------------------------------------------------------------------
def _instantiate_channel(record: NotificationChannel) -> Optional[Channel]:
    if record.channel_type == ChannelType.SLACK:
        url = (record.config or {}).get("webhook_url")
        if not url:
            logger.error(
                "dispatch.slack_missing_webhook channel_id=%s", record.id,
            )
            return None
        return SlackChannel(url)
    if record.channel_type == ChannelType.EMAIL:
        to = (record.config or {}).get("to_address")
        if not to:
            logger.error(
                "dispatch.email_missing_to channel_id=%s", record.id,
            )
            return None
        return EmailChannel(to)
    logger.error(
        "dispatch.unknown_channel_type channel_id=%s type=%r",
        record.id, record.channel_type,
    )
    return None


# ---------------------------------------------------------------------------
# Per-send isolation
# ---------------------------------------------------------------------------
async def _send_with_isolation(
    channel: Channel,
    payload: NotificationPayload,
    channel_id: UUID,
    event_type: EventType,
) -> None:
    """Wraps channel.send so a single channel failure can't bubble out
    of dispatch_for_scan or block sibling channels."""
    try:
        await channel.send(payload)
        logger.info(
            "dispatch.sent channel_id=%s event=%s severity=%s",
            channel_id, event_type, payload.severity,
        )
    except asyncio.TimeoutError:
        logger.warning(
            "dispatch.timeout channel_id=%s event=%s after=%ss",
            channel_id, event_type,
            settings.notification_dispatch_timeout_seconds,
        )
    except Exception:
        logger.exception(
            "dispatch.send_failed channel_id=%s event=%s",
            channel_id, event_type,
        )
