"""
API-layer persistence tests.

Verifies that the HTTP endpoints correctly read from and write to Postgres.
Background tasks run in the same event loop, so we can await their completion
by polling (or by directly inspecting DB state).
"""
import uuid
from datetime import datetime

import pytest
import uuid6
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Organization, Scan, ScannedDataStore, Finding, Gap


class TestStartScan:
    async def test_post_creates_db_record(self, client, test_engine):
        """POST /api/scans must create a Scan row with status=running before returning."""
        response = await client.post(
            "/api/scans",
            json={
                "aws_credentials": {
                    "access_key_id": "AKIATEST",
                    "secret_access_key": "test-secret",
                    "region": "ap-south-1",
                }
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "running"
        scan_id = uuid.UUID(data["scan_id"])

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            scan = await s.get(Scan, scan_id)
            assert scan is not None
            # Background task may complete before we query; accept both states
            assert scan.status in ("running", "complete", "failed")
            assert scan.started_at is not None

    async def test_scan_id_is_valid_uuid(self, client):
        response = await client.post(
            "/api/scans",
            json={
                "aws_credentials": {
                    "access_key_id": "AKIATEST",
                    "secret_access_key": "test-secret",
                    "region": "ap-south-1",
                }
            },
        )
        assert response.status_code == 200
        # Must be parseable as UUID — not an integer, not a counter
        scan_id = response.json()["scan_id"]
        parsed = uuid.UUID(scan_id)
        assert parsed.version in (4, 7)  # uuid4 fallback or uuid7


class TestGetScan:
    async def test_unknown_scan_returns_404(self, client):
        response = await client.get(f"/api/scans/{uuid6.uuid7()}")
        assert response.status_code == 404

    async def test_invalid_id_returns_400(self, client):
        response = await client.get("/api/scans/not-a-uuid")
        assert response.status_code == 400

    async def test_running_scan_returns_status(self, client, test_engine):
        """A scan that's still running returns {status: running} with no result body."""
        response = await client.post(
            "/api/scans",
            json={
                "aws_credentials": {
                    "access_key_id": "AKIATEST",
                    "secret_access_key": "test-secret",
                    "region": "ap-south-1",
                }
            },
        )
        scan_id = response.json()["scan_id"]

        # Force status back to running in case bg task already ran
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            scan = await s.get(Scan, uuid.UUID(scan_id))
            if scan:
                scan.status = "running"
                await s.commit()

        get_response = await client.get(f"/api/scans/{scan_id}")
        assert get_response.status_code == 200
        assert get_response.json()["status"] == "running"

    async def test_complete_scan_returns_full_report(self, client, test_engine):
        """
        Write a complete scan with findings+gaps directly into DB,
        then verify GET /api/scans/{id} returns the full serialised report.
        """
        from app.api.main import app

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = await s.scalar(select(Organization).where(Organization.name == "default"))
            assert org is not None

            now = datetime.utcnow()
            scan = Scan(
                org_id=org.id,
                status="complete",
                started_at=now,
                completed_at=now,
                compliance_score=49,
                compliance_grade="D",
                compliance_summary="Material non-compliance risk.",
                data_stores_scanned=1,
                errors=[],
            )
            s.add(scan)
            await s.flush()

            store = ScannedDataStore(
                scan_id=scan.id,
                store_type="rds_instance",
                identifier="arn:aws:rds:ap-south-1:123:db:prod",
                display_name="prod-db",
                region="ap-south-1",
                is_encrypted=False,
                is_publicly_accessible=False,
                store_metadata={},
                discovered_at=now,
            )
            s.add(store)
            await s.flush()

            s.add(Finding(
                scan_id=scan.id,
                data_store_id=store.id,
                field_name="aadhaar_number",
                entity_type="IND_AADHAAR",
                confidence=0.95,
                sensitivity="HIGH",
                evidence={},
            ))
            s.add(Gap(
                scan_id=scan.id,
                rule_id="DPDP-008-4-A",
                title="Unencrypted storage",
                description="...",
                dpdp_citation="DPDP Act 2023, Section 8(4)",
                severity="high",
                affected_resources=["prod-db"],
                remediation="Enable encryption.",
                evidence={},
            ))
            await s.commit()
            scan_id = scan.id

        response = await client.get(f"/api/scans/{scan_id}")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "complete"
        assert body["compliance_score"]["score"] == 49
        assert body["compliance_score"]["grade"] == "D"
        assert len(body["findings"]) == 1
        assert body["findings"][0]["entity_type"] == "IND_AADHAAR"
        assert len(body["gaps"]) == 1
        assert body["gaps"][0]["severity"] == "high"


class TestListScans:
    async def test_empty_list(self, client):
        response = await client.get("/api/scans")
        assert response.status_code == 200
        assert response.json() == []

    async def test_lists_only_non_deleted(self, client, test_engine):
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = await s.scalar(select(Organization).where(Organization.name == "default"))
            now = datetime.utcnow()
            scan_visible = Scan(
                org_id=org.id, status="complete", started_at=now, errors=[]
            )
            scan_deleted = Scan(
                org_id=org.id,
                status="complete",
                started_at=now,
                errors=[],
                deleted_at=now,
            )
            s.add_all([scan_visible, scan_deleted])
            await s.commit()
            visible_id = str(scan_visible.id)

        response = await client.get("/api/scans")
        ids = [s["scan_id"] for s in response.json()]
        assert visible_id in ids
        assert str(scan_deleted.id) not in ids


class TestPersistenceAcrossSimulatedRestart:
    async def test_complete_scan_survives_new_session(self, test_engine):
        """
        Write a complete scan in one session.
        Open a brand-new session (simulating a process restart).
        Verify the data is intact.
        """
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        scan_id = uuid6.uuid7()
        org_id = uuid6.uuid7()

        async with Session() as s1:
            org = Organization(id=org_id, name=f"api-restart-{org_id}")
            s1.add(org)
            await s1.flush()

            now = datetime.utcnow()
            scan = Scan(
                id=scan_id,
                org_id=org_id,
                status="complete",
                started_at=now,
                completed_at=now,
                compliance_score=49,
                compliance_grade="D",
                compliance_summary="Material non-compliance risk.",
                data_stores_scanned=4,
                errors=[{
                    "stage": "sampling",
                    "resource": "arn:aws:s3:::legacy",
                    "message": "Access denied",
                    "timestamp": now.isoformat(),
                }],
            )
            s1.add(scan)
            await s1.commit()

        # Simulate restart: fresh engine connection, no shared state
        async with Session() as s2:
            result = await s2.get(Scan, scan_id)
            assert result is not None
            assert result.status == "complete"
            assert result.compliance_score == 49
            assert result.errors[0]["stage"] == "sampling"
            assert result.errors[0]["message"] == "Access denied"
