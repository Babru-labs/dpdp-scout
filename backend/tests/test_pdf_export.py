"""
Tests for GET /api/scans/{scan_id}/pdf.

These tests insert scan rows directly into the test DB using the `connection`
and `db` fixtures from conftest, bypassing the scan orchestrator.
"""
from datetime import datetime

import pytest
import uuid6

from app.models import Gap, Scan


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _insert_complete_scan(db, connection, with_gap=True):
    """Insert a complete scan (+ optional gap) directly and commit."""
    from app.api.main import app as fastapi_app

    scan_id = uuid6.uuid7()
    now = datetime.utcnow()
    scan = Scan(
        id=scan_id,
        org_id=connection.org_id,
        connection_id=connection.id,
        status="complete",
        started_at=now,
        completed_at=now,
        compliance_score=77,
        compliance_grade="B",
        compliance_summary="Scan summary for PDF test.",
        data_stores_scanned=1,
        errors=[],
    )
    db.add(scan)

    if with_gap:
        gap = Gap(
            scan_id=scan_id,
            rule_id="DPDP-TEST-01",
            title="Personal data stored without encryption at rest",
            description="S3 bucket lacks server-side encryption for PII data.",
            dpdp_citation="DPDP Act §8(4)",
            severity="high",
            affected_resources=["s3://test-bucket"],
            remediation="Enable SSE-KMS on the S3 bucket.",
            evidence={},
        )
        db.add(gap)

    await db.commit()
    return scan_id


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
class TestScanPDFExport:
    async def test_pdf_response_is_pdf_bytes(self, authenticated_client, db, connection):
        scan_id = await _insert_complete_scan(db, connection)
        response = await authenticated_client.get(f"/api/scans/{scan_id}/pdf")
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.content[:4] == b"%PDF"

    async def test_pdf_body_is_non_empty(self, authenticated_client, db, connection):
        scan_id = await _insert_complete_scan(db, connection)
        response = await authenticated_client.get(f"/api/scans/{scan_id}/pdf")
        assert len(response.content) > 1024  # at least 1 KB

    async def test_pdf_content_disposition_filename(self, authenticated_client, db, connection):
        scan_id = await _insert_complete_scan(db, connection)
        response = await authenticated_client.get(f"/api/scans/{scan_id}/pdf")
        disposition = response.headers["content-disposition"]
        short_id = str(scan_id)[:8]
        assert "attachment" in disposition
        assert f"dpdp-scan-{short_id}" in disposition
        assert ".pdf" in disposition

    async def test_pdf_running_scan_returns_400(self, authenticated_client, db, connection):
        from app.api.main import app as fastapi_app

        scan_id = uuid6.uuid7()
        scan = Scan(
            id=scan_id,
            org_id=connection.org_id,
            connection_id=connection.id,
            status="running",
            started_at=datetime.utcnow(),
            errors=[],
        )
        db.add(scan)
        await db.commit()

        response = await authenticated_client.get(f"/api/scans/{scan_id}/pdf")
        assert response.status_code == 400
        assert "running" in response.json()["detail"]

    async def test_pdf_failed_scan_returns_400(self, authenticated_client, db, connection):
        scan_id = uuid6.uuid7()
        scan = Scan(
            id=scan_id,
            org_id=connection.org_id,
            connection_id=connection.id,
            status="failed",
            started_at=datetime.utcnow(),
            errors=[],
        )
        db.add(scan)
        await db.commit()

        response = await authenticated_client.get(f"/api/scans/{scan_id}/pdf")
        assert response.status_code == 400
        assert "failed" in response.json()["detail"]

    async def test_pdf_unknown_scan_returns_404(self, authenticated_client):
        response = await authenticated_client.get(f"/api/scans/{uuid6.uuid7()}/pdf")
        assert response.status_code == 404

    async def test_pdf_invalid_id_returns_400(self, authenticated_client):
        response = await authenticated_client.get("/api/scans/not-a-uuid/pdf")
        assert response.status_code == 400

    async def test_pdf_works_without_gaps(self, authenticated_client, db, connection):
        """PDF must render even when a scan has no compliance gaps."""
        scan_id = await _insert_complete_scan(db, connection, with_gap=False)
        response = await authenticated_client.get(f"/api/scans/{scan_id}/pdf")
        assert response.status_code == 200
        assert response.content[:4] == b"%PDF"
