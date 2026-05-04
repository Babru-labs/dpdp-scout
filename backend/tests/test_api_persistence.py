"""
API-layer persistence tests.

Verifies that the HTTP endpoints correctly read from and write to Postgres.
Background tasks run in the same event loop, so we can await their completion
by polling (or by directly inspecting DB state).
"""
import secrets
import uuid
from datetime import datetime

import pytest
import uuid6
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import AWSConnection, Organization, Scan, ScannedDataStore, Finding, Gap


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
_VALID_ROLE_ARN = "arn:aws:iam::123456789012:role/DPDPScoutScanner"


async def _create_connection_via_api(authenticated_client) -> str:
    """POST /api/connections and return the connection_id string."""
    resp = await authenticated_client.post(
        "/api/connections",
        json={"name": "Test Connection", "region": "ap-south-1"},
    )
    assert resp.status_code == 201
    return resp.json()["connection_id"]


async def _create_connection_in_engine(engine, org_id) -> uuid.UUID:
    """Insert an AWSConnection directly via test_engine for tests that bypass the API."""
    Session = async_sessionmaker(engine, expire_on_commit=False)
    connection_id = uuid6.uuid7()
    async with Session() as s:
        s.add(AWSConnection(
            id=connection_id,
            org_id=org_id,
            role_arn=_VALID_ROLE_ARN,
            external_id=secrets.token_urlsafe(32),
            region="ap-south-1",
        ))
        await s.commit()
    return connection_id


# ---------------------------------------------------------------------------
# POST /api/scans
# ---------------------------------------------------------------------------
class TestStartScan:
    async def test_post_creates_db_record(self, authenticated_client, test_engine):
        """POST /api/scans must create a Scan row with status=running before returning."""
        connection_id = await _create_connection_via_api(authenticated_client)
        response = await authenticated_client.post("/api/scans", json={"connection_id": connection_id})
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "running"
        scan_id = uuid.UUID(data["scan_id"])

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            scan = await s.get(Scan, scan_id)
            assert scan is not None
            assert scan.status in ("running", "complete", "failed")
            assert scan.started_at is not None
            assert scan.connection_id == uuid.UUID(connection_id)

    async def test_scan_id_is_valid_uuid(self, authenticated_client):
        connection_id = await _create_connection_via_api(authenticated_client)
        response = await authenticated_client.post("/api/scans", json={"connection_id": connection_id})
        assert response.status_code == 200
        scan_id = response.json()["scan_id"]
        parsed = uuid.UUID(scan_id)
        assert parsed.version in (4, 7)

    async def test_unknown_connection_returns_404(self, authenticated_client):
        response = await authenticated_client.post(
            "/api/scans", json={"connection_id": str(uuid6.uuid7())}
        )
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# GET /api/scans/{id}
# ---------------------------------------------------------------------------
class TestGetScan:
    async def test_unknown_scan_returns_404(self, authenticated_client):
        response = await authenticated_client.get(f"/api/scans/{uuid6.uuid7()}")
        assert response.status_code == 404

    async def test_invalid_id_returns_400(self, authenticated_client):
        response = await authenticated_client.get("/api/scans/not-a-uuid")
        assert response.status_code == 400

    async def test_running_scan_returns_status(self, authenticated_client, test_engine):
        connection_id = await _create_connection_via_api(authenticated_client)
        response = await authenticated_client.post("/api/scans", json={"connection_id": connection_id})
        scan_id = response.json()["scan_id"]

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            scan = await s.get(Scan, uuid.UUID(scan_id))
            if scan:
                scan.status = "running"
                await s.commit()

        get_response = await authenticated_client.get(f"/api/scans/{scan_id}")
        assert get_response.status_code == 200
        assert get_response.json()["status"] == "running"

    async def test_complete_scan_returns_full_report(self, authenticated_client, test_engine):
        """Write a complete scan directly into DB, verify GET returns the full report."""
        # Create connection via API so it lives in the test DB's default org
        connection_id = uuid.UUID(await _create_connection_via_api(authenticated_client))

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = await s.scalar(select(Organization).where(Organization.name == "default"))
            assert org is not None

            now = datetime.utcnow()
            scan = Scan(
                org_id=org.id,
                connection_id=connection_id,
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

        response = await authenticated_client.get(f"/api/scans/{scan_id}")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "complete"
        assert body["compliance_score"]["score"] == 49
        assert body["compliance_score"]["grade"] == "D"
        assert len(body["findings"]) == 1
        assert body["findings"][0]["entity_type"] == "IND_AADHAAR"
        assert len(body["gaps"]) == 1
        assert body["gaps"][0]["severity"] == "high"


# ---------------------------------------------------------------------------
# GET /api/scans
# ---------------------------------------------------------------------------
class TestListScans:
    async def test_empty_list(self, authenticated_client):
        response = await authenticated_client.get("/api/scans")
        assert response.status_code == 200
        assert response.json() == []

    async def test_list_includes_enriched_fields(self, authenticated_client, test_engine):
        """GET /api/scans must return findings_count, gaps_count, duration_seconds, connection_name."""
        connection_id = uuid.UUID(await _create_connection_via_api(authenticated_client))

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = await s.scalar(select(Organization).where(Organization.name == "default"))
            now = datetime.utcnow()
            scan = Scan(
                org_id=org.id,
                connection_id=connection_id,
                status="complete",
                started_at=now,
                completed_at=now,
                compliance_score=77,
                compliance_grade="B",
                compliance_summary="OK",
                data_stores_scanned=1,
                errors=[],
            )
            s.add(scan)
            await s.flush()

            store = ScannedDataStore(
                scan_id=scan.id,
                store_type="s3",
                identifier="s3://test",
                display_name="test",
                region="ap-south-1",
                is_encrypted=True,
                is_publicly_accessible=False,
                store_metadata={},
                discovered_at=now,
            )
            s.add(store)
            await s.flush()

            s.add(Finding(
                scan_id=scan.id,
                data_store_id=store.id,
                field_name="email",
                entity_type="EMAIL_ADDRESS",
                confidence=0.9,
                sensitivity="MEDIUM",
                evidence={},
            ))
            s.add(Gap(
                scan_id=scan.id,
                rule_id="DPDP-TEST-01",
                title="Test gap",
                description="...",
                dpdp_citation="DPDP Act §1",
                severity="low",
                affected_resources=["s3://test"],
                remediation="Fix it.",
                evidence={},
            ))
            await s.commit()

        resp = await authenticated_client.get("/api/scans")
        assert resp.status_code == 200
        items = resp.json()
        assert len(items) == 1
        item = items[0]
        assert item["findings_count"] == 1
        assert item["gaps_count"] == 1
        assert item["duration_seconds"] == pytest.approx(0.0, abs=0.1)
        assert item["connection_name"] == "Test Connection"
        assert item["compliance_score"] == 77
        assert item["compliance_grade"] == "B"

    async def test_lists_only_non_deleted(self, authenticated_client, test_engine):
        connection_id = uuid.UUID(await _create_connection_via_api(authenticated_client))

        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        async with Session() as s:
            org = await s.scalar(select(Organization).where(Organization.name == "default"))
            now = datetime.utcnow()
            scan_visible = Scan(
                org_id=org.id,
                connection_id=connection_id,
                status="complete",
                started_at=now,
                errors=[],
            )
            scan_deleted = Scan(
                org_id=org.id,
                connection_id=connection_id,
                status="complete",
                started_at=now,
                errors=[],
                deleted_at=now,
            )
            s.add_all([scan_visible, scan_deleted])
            await s.commit()
            visible_id = str(scan_visible.id)

        response = await authenticated_client.get("/api/scans")
        ids = [s["scan_id"] for s in response.json()]
        assert visible_id in ids
        assert str(scan_deleted.id) not in ids


# ---------------------------------------------------------------------------
# Persistence across simulated restart
# ---------------------------------------------------------------------------
class TestPersistenceAcrossSimulatedRestart:
    async def test_complete_scan_survives_new_session(self, test_engine):
        """Write a complete scan in one session, read it in a brand-new session."""
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        scan_id = uuid6.uuid7()
        org_id = uuid6.uuid7()
        connection_id = uuid6.uuid7()

        async with Session() as s1:
            org = Organization(id=org_id, name=f"api-restart-{org_id}")
            s1.add(org)
            await s1.flush()

            s1.add(AWSConnection(
                id=connection_id,
                org_id=org_id,
                role_arn=_VALID_ROLE_ARN,
                external_id=secrets.token_urlsafe(32),
                region="ap-south-1",
            ))
            await s1.flush()

            now = datetime.utcnow()
            scan = Scan(
                id=scan_id,
                org_id=org_id,
                connection_id=connection_id,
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

        async with Session() as s2:
            result = await s2.get(Scan, scan_id)
            assert result is not None
            assert result.status == "complete"
            assert result.compliance_score == 49
            assert result.connection_id == connection_id
            assert result.errors[0]["stage"] == "sampling"
            assert result.errors[0]["message"] == "Access denied"
