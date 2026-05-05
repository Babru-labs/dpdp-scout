# NOTE: This module uses `app.db.session.async_session_factory` via
# late-binding (module-attribute access on app.db.session) rather
# than `from app.db.session import async_session_factory`. This is
# deliberate: tests monkeypatch the module attribute, and a top-level
# `from` import would freeze the original factory at import time.
# If you change this to a `from` import, the test suite will silently
# connect to the wrong DB. See conftest.py test_engine fixture.
"""Arq job: execute a scan asynchronously.

The same logic that used to live in app/api/background.py:run_scan_task,
plus the resilience primitives the BackgroundTasks version lacked:

  * `_heartbeat_loop` — bumps scans.heartbeat_at every
    scan_heartbeat_interval_seconds while the orchestrator runs. The
    janitor (app/tasks/janitor.py) uses staleness as proof the worker
    process died.
  * Terminal failures populate scans.error_message with a single human
    string the UI can display directly. The structured `errors` JSON
    column still gets the per-stage orchestrator error log.

This module imports nothing from FastAPI. It runs inside the Arq worker
process, which has no HTTP request scope.

Session factory is referenced via `_db_session.async_session_factory`
(not `from ... import async_session_factory`) so tests can monkeypatch
`app.db.session.async_session_factory` to point at the test engine —
a top-level `from` import would freeze the prod factory.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.recorder import record_audit
from app.compliance.orchestrator import ScanOrchestrator, ScanReport
from app.config import settings
from app.db import session as _db_session
from app.models import AWSConnection, Finding, Gap, Scan, ScannedDataStore
from app.models.audit_event import AuditCategory
from app.scanners.aws_scanner import AWSScanner

logger = logging.getLogger(__name__)


async def run_scan_job(
    ctx: dict[str, Any],
    scan_id: uuid.UUID,
    connection_id: uuid.UUID,
    sample_size: int,
) -> None:
    """Arq job entry point. ctx is the per-job context arq injects;
    we don't currently use it but keep the signature so it stays a
    valid arq job."""
    await _execute_scan(scan_id, connection_id, sample_size)


async def _execute_scan(
    scan_id: uuid.UUID,
    connection_id: uuid.UUID,
    sample_size: int,
) -> None:
    """Body of run_scan_job, factored out so tests can call it directly
    without going through arq's Job/ctx machinery."""
    t0 = time.monotonic()
    logger.info(
        "scan.start scan_id=%s connection_id=%s sample_size=%d",
        scan_id, connection_id, sample_size,
    )

    # Heartbeat task runs alongside the orchestrator. It uses its own
    # short-lived sessions so it never blocks behind the main scan
    # transaction. Cancelled in `finally`.
    heartbeat_task = asyncio.create_task(
        _heartbeat_loop(scan_id, settings.scan_heartbeat_interval_seconds)
    )

    # True iff THIS invocation transitioned the scan to a terminal
    # status (complete or failed). Used in the finally block to decide
    # whether to dispatch notifications. Without this flag we'd also
    # fire notifications on the "already terminal" idempotency-guard
    # return path (double-fire on retry).
    terminal_transitioned = False

    try:
        async with _db_session.async_session_factory() as session:
            scan = await session.get(Scan, scan_id)
            if scan is None:
                logger.error("scan.not_found scan_id=%s", scan_id)
                return
            if scan.status != "running":
                # Idempotency guard: arq's `_job_id` already prevents
                # double-enqueue, but if a stale job from before the
                # janitor marked us failed gets picked up, don't run it.
                logger.warning(
                    "scan.already_terminal scan_id=%s status=%s", scan_id, scan.status
                )
                return

            connection = await session.get(AWSConnection, connection_id)
            if connection is None or connection.role_arn is None:
                await _mark_failed(
                    session, scan,
                    "Connection not found or role_arn unset (was it deleted?).",
                )
                await session.commit()
                terminal_transitioned = True
                return

            logger.info(
                "scan.connection_loaded scan_id=%s role_arn=%s region=%s",
                scan_id, connection.role_arn, connection.region,
            )

            scanner = AWSScanner.from_connection(
                role_arn=connection.role_arn,
                external_id=connection.external_id,
                region=connection.region,
            )
            orchestrator = ScanOrchestrator(sample_size=sample_size)

            logger.info("scan.orchestrator_start scan_id=%s", scan_id)
            t_scan = time.monotonic()
            try:
                report = await asyncio.to_thread(
                    orchestrator.run_scan, scanner, str(scan_id)
                )
            except Exception as exc:
                logger.exception("scan.orchestrator_failed scan_id=%s", scan_id)
                await _mark_failed(session, scan, str(exc)[:500])
                await session.commit()
                terminal_transitioned = True
                return

            logger.info(
                "scan.orchestrator_done scan_id=%s elapsed=%.1fs stores=%d "
                "findings=%d gaps=%d score=%s",
                scan_id, time.monotonic() - t_scan,
                report.data_stores_scanned, len(report.findings), len(report.gaps),
                report.compliance_score.score if report.compliance_score else None,
            )

            await _persist_report(session, scan, report, connection)
            await session.commit()
            terminal_transitioned = True
            logger.info(
                "scan.complete scan_id=%s total_elapsed=%.1fs",
                scan_id, time.monotonic() - t0,
            )
    except Exception as exc:
        logger.exception("scan.unhandled scan_id=%s", scan_id)
        # Outer catch-all: open a fresh session because the original may
        # be in a broken state after the exception.
        async with _db_session.async_session_factory() as session:
            scan = await session.get(Scan, scan_id)
            if scan is not None and scan.status == "running":
                await _mark_failed(session, scan, str(exc)[:500])
                await session.commit()
                terminal_transitioned = True
    finally:
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except (asyncio.CancelledError, Exception):
            pass
        # Dispatch notifications AFTER the scan is durably terminal.
        # dispatch_for_scan has its own outer try/except and shouldn't
        # raise; the extra safety net here exists so even a CODE bug in
        # the dispatch module can't take the worker down with it. The
        # local import avoids a notifications → tasks import cycle.
        if terminal_transitioned:
            try:
                from app.notifications.dispatch import dispatch_for_scan
                await dispatch_for_scan(scan_id)
            except Exception:
                logger.exception(
                    "scan.dispatch_hook_failed scan_id=%s — scan record is unaffected",
                    scan_id,
                )


async def _heartbeat_loop(scan_id: uuid.UUID, interval_seconds: float) -> None:
    """Update scans.heartbeat_at every interval_seconds.

    Each tick uses its own session — the heartbeat must never share a
    transaction with the orchestrator, otherwise an in-flight orchestrator
    holds a lock that delays the heartbeat write and a slow scan looks
    stuck to the janitor.
    """
    try:
        while True:
            await asyncio.sleep(interval_seconds)
            async with _db_session.async_session_factory() as session:
                scan = await session.get(Scan, scan_id)
                if scan is None or scan.status != "running":
                    return
                scan.heartbeat_at = datetime.utcnow()
                await session.commit()
    except asyncio.CancelledError:
        # Normal teardown when the orchestrator finishes / fails.
        raise


async def _mark_failed(session: AsyncSession, scan: Scan, error: str) -> None:
    """Sets terminal-failed state + emits scan.failed audit. Caller must commit."""
    scan.status = "failed"
    scan.completed_at = datetime.utcnow()
    scan.error_message = error
    # heartbeat_at intentionally preserved — useful for diagnosing
    # how far the worker got before it died.
    await record_audit(
        session=session,
        org_id=scan.org_id,
        actor_user_id=None,
        actor_label="system:worker",
        event_category=AuditCategory.SCAN,
        event_type="scan.failed",
        resource_type="scan",
        resource_id=scan.id,
        metadata={"error_message": error},
    )


async def _persist_report(
    session: AsyncSession,
    scan: Scan,
    report: ScanReport,
    connection: AWSConnection,
) -> None:
    """Lifted from the legacy app/api/background.py. Same tables, same
    dependency order: data_stores → findings → gaps → scan summary."""
    store_map: dict[str, ScannedDataStore] = {}
    for ds in report.data_stores:
        db_store = ScannedDataStore(
            scan_id=scan.id,
            store_type=ds.store_type.value,
            identifier=ds.identifier,
            display_name=ds.display_name,
            region=ds.region,
            is_encrypted=ds.is_encrypted,
            is_publicly_accessible=ds.is_publicly_accessible,
            store_metadata=ds.metadata,
            discovered_at=ds.discovered_at,
        )
        session.add(db_store)
        store_map[ds.identifier] = db_store

    await session.flush()

    for f in report.findings:
        db_store = store_map.get(f.data_store.identifier)
        if db_store:
            session.add(Finding(
                scan_id=scan.id,
                data_store_id=db_store.id,
                field_name=f.field_name,
                entity_type=f.entity_type,
                confidence=f.confidence,
                sensitivity=f.sensitivity,
                estimated_records=f.estimated_records,
                evidence=f.evidence,
            ))

    for g in report.gaps:
        session.add(Gap(
            scan_id=scan.id,
            rule_id=g.rule_id,
            title=g.title,
            description=g.description,
            dpdp_citation=g.dpdp_citation,
            severity=g.severity.value,
            affected_resources=g.affected_resources,
            remediation=g.remediation,
            evidence=g.evidence,
        ))

    scan.status = "complete"
    scan.completed_at = report.completed_at
    scan.compliance_score = report.compliance_score.score
    scan.compliance_grade = report.compliance_score.grade
    scan.compliance_summary = report.compliance_score.summary
    scan.data_stores_scanned = report.data_stores_scanned
    scan.errors = [e.model_dump() for e in report.errors]

    connection.last_scanned_at = datetime.utcnow()

    await record_audit(
        session=session,
        org_id=scan.org_id,
        actor_user_id=None,
        actor_label="system:worker",
        event_category=AuditCategory.SCAN,
        event_type="scan.completed",
        resource_type="scan",
        resource_id=scan.id,
        metadata={
            "compliance_score": scan.compliance_score,
            "compliance_grade": scan.compliance_grade,
            "data_stores_scanned": scan.data_stores_scanned,
            "findings_count": len(report.findings),
            "gaps_count": len(report.gaps),
        },
    )
