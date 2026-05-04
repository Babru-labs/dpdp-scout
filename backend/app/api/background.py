"""
Background task helpers — scan execution + result persistence.

Today these run via FastAPI's BackgroundTasks. Production should migrate
to Celery/Arq (per backend/CLAUDE.md "BackgroundTasks, not Celery"); the
async signatures here stay the same when that swap happens.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.orchestrator import ScanOrchestrator, ScanReport
from app.db.session import get_session
from app.models import AWSConnection, Finding, Gap, Scan, ScannedDataStore
from app.scanners.aws_scanner import AWSScanner

logger = logging.getLogger(__name__)


async def run_scan_task(
    scan_id: uuid.UUID,
    connection_id: uuid.UUID,
    sample_size: int,
) -> None:
    """Background task: execute a scan, persist results, update connection.

    Errors are caught and recorded by setting scan.status='failed'. Process-
    level kills (SIGKILL) bypass this — see RECOGNIZERS.md known-issues for
    the zombie-scan situation flagged for future work.
    """
    t0 = time.monotonic()
    logger.info(
        "scan.start scan_id=%s connection_id=%s sample_size=%d",
        scan_id, connection_id, sample_size,
    )
    async with get_session() as session:
        try:
            connection = await session.get(AWSConnection, connection_id)
            if not connection:
                raise ValueError(f"Connection {connection_id} not found")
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
            report = await asyncio.to_thread(orchestrator.run_scan, scanner, str(scan_id))
            logger.info(
                "scan.orchestrator_done scan_id=%s elapsed=%.1fs stores=%d "
                "findings=%d gaps=%d score=%s",
                scan_id, time.monotonic() - t_scan,
                report.data_stores_scanned, len(report.findings), len(report.gaps),
                report.compliance_score.score if report.compliance_score else None,
            )

            logger.info("scan.persist_start scan_id=%s", scan_id)
            await _persist_report(session, scan_id, report)

            connection.last_scanned_at = datetime.utcnow()
            await session.commit()
            logger.info("scan.complete scan_id=%s total_elapsed=%.1fs", scan_id, time.monotonic() - t0)
        except Exception:
            import traceback
            traceback.print_exc()
            logger.error("scan.failed scan_id=%s elapsed=%.1fs", scan_id, time.monotonic() - t0)
            scan = await session.get(Scan, scan_id)
            if scan:
                scan.status = "failed"
                await session.commit()


async def _persist_report(
    session: AsyncSession,
    scan_id: uuid.UUID,
    report: ScanReport,
) -> None:
    """Write data stores → findings → gaps → scan summary in dependency order."""
    scan = await session.get(Scan, scan_id)
    if not scan:
        return

    store_map: dict[str, ScannedDataStore] = {}
    for ds in report.data_stores:
        db_store = ScannedDataStore(
            scan_id=scan_id,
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
                scan_id=scan_id,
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
            scan_id=scan_id,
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

    await session.commit()
