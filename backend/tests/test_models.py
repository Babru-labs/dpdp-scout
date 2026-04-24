"""
Model-layer tests: create + query each entity, verify relationships,
and confirm persistence survives a fresh session (simulated restart).
"""
import secrets
from datetime import datetime

import pytest
import uuid6
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import AWSConnection, Finding, Gap, Organization, Scan, ScannedDataStore


# ---------------------------------------------------------------------------
# Organization
# ---------------------------------------------------------------------------
class TestOrganization:
    async def test_create_and_query(self, db: AsyncSession):
        org = Organization(name="test-org")
        db.add(org)
        await db.flush()

        result = await db.scalar(select(Organization).where(Organization.name == "test-org"))
        assert result is not None
        assert result.id == org.id

    async def test_soft_delete_filter(self, db: AsyncSession):
        from datetime import datetime

        org = Organization(name="deleted-org")
        db.add(org)
        await db.flush()

        org.deleted_at = datetime.utcnow()
        await db.flush()

        active = await db.scalar(
            select(Organization).where(Organization.name == "deleted-org", Organization.not_deleted())
        )
        assert active is None

        # Without filter, still visible
        all_orgs = await db.scalar(select(Organization).where(Organization.name == "deleted-org"))
        assert all_orgs is not None

    async def test_timestamps_set_on_insert(self, db: AsyncSession):
        org = Organization(name="ts-org")
        db.add(org)
        await db.commit()
        await db.refresh(org)
        assert org.created_at is not None
        assert org.updated_at is not None


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------
class TestScan:
    async def test_create_with_org(self, db: AsyncSession, connection: AWSConnection):
        org = Organization(name="scan-org")
        db.add(org)
        await db.flush()

        scan = Scan(
            org_id=org.id,
            connection_id=connection.id,
            status="running",
            started_at=datetime.utcnow(),
            errors=[],
        )
        db.add(scan)
        await db.flush()

        result = await db.get(Scan, scan.id)
        assert result is not None
        assert result.status == "running"
        assert result.org_id == org.id

    async def test_complete_scan(self, db: AsyncSession, connection: AWSConnection):
        org = Organization(name="complete-org")
        db.add(org)
        await db.flush()

        now = datetime.utcnow()
        scan = Scan(
            org_id=org.id,
            connection_id=connection.id,
            status="complete",
            started_at=now,
            completed_at=now,
            compliance_score=75,
            compliance_grade="B",
            compliance_summary="Moderate gaps.",
            data_stores_scanned=3,
            errors=[],
        )
        db.add(scan)
        await db.flush()

        result = await db.get(Scan, scan.id)
        assert result.compliance_score == 75
        assert result.compliance_grade == "B"

    async def test_errors_json_shape(self, db: AsyncSession, connection: AWSConnection):
        org = Organization(name="err-org")
        db.add(org)
        await db.flush()

        error = {
            "stage": "discovery",
            "resource": "",
            "message": "Connection refused",
            "timestamp": datetime.utcnow().isoformat(),
        }
        scan = Scan(
            org_id=org.id,
            connection_id=connection.id,
            status="failed",
            started_at=datetime.utcnow(),
            errors=[error],
        )
        db.add(scan)
        await db.commit()
        await db.refresh(scan)

        assert scan.errors[0]["stage"] == "discovery"
        assert scan.errors[0]["message"] == "Connection refused"

    async def test_soft_delete(self, db: AsyncSession, connection: AWSConnection):
        org = Organization(name="soft-del-scan-org")
        db.add(org)
        await db.flush()

        scan = Scan(org_id=org.id, connection_id=connection.id, status="complete", started_at=datetime.utcnow(), errors=[])
        db.add(scan)
        await db.flush()

        scan.deleted_at = datetime.utcnow()
        await db.flush()

        result = await db.scalar(select(Scan).where(Scan.id == scan.id, Scan.not_deleted()))
        assert result is None


# ---------------------------------------------------------------------------
# ScannedDataStore
# ---------------------------------------------------------------------------
class TestScannedDataStore:
    async def test_create_and_query(self, db: AsyncSession, connection: AWSConnection):
        org = Organization(name="ds-org")
        db.add(org)
        await db.flush()

        scan = Scan(org_id=org.id, connection_id=connection.id, status="running", started_at=datetime.utcnow(), errors=[])
        db.add(scan)
        await db.flush()

        store = ScannedDataStore(
            scan_id=scan.id,
            store_type="s3_bucket",
            identifier="arn:aws:s3:::test-bucket",
            display_name="test-bucket",
            region="ap-south-1",
            is_encrypted=True,
            is_publicly_accessible=False,
            store_metadata={"versioning": "enabled"},
            discovered_at=datetime.utcnow(),
        )
        db.add(store)
        await db.flush()

        result = await db.get(ScannedDataStore, store.id)
        assert result.display_name == "test-bucket"
        assert result.store_metadata["versioning"] == "enabled"


# ---------------------------------------------------------------------------
# Finding
# ---------------------------------------------------------------------------
class TestFinding:
    async def test_create_with_data_store(self, db: AsyncSession, connection: AWSConnection):
        org = Organization(name="finding-org")
        db.add(org)
        await db.flush()

        scan = Scan(org_id=org.id, connection_id=connection.id, status="running", started_at=datetime.utcnow(), errors=[])
        db.add(scan)
        await db.flush()

        store = ScannedDataStore(
            scan_id=scan.id,
            store_type="rds_instance",
            identifier="arn:aws:rds:ap-south-1:123:db:prod",
            display_name="prod-db",
            discovered_at=datetime.utcnow(),
        )
        db.add(store)
        await db.flush()

        finding = Finding(
            scan_id=scan.id,
            data_store_id=store.id,
            field_name="aadhaar_number",
            entity_type="IND_AADHAAR",
            confidence=0.95,
            sensitivity="HIGH",
            estimated_records=45000,
            evidence={"match_rate": 0.96, "sample_size": 100},
        )
        db.add(finding)
        await db.flush()

        result = await db.get(Finding, finding.id)
        assert result.entity_type == "IND_AADHAAR"
        assert result.confidence == pytest.approx(0.95)
        assert result.evidence["match_rate"] == pytest.approx(0.96)


# ---------------------------------------------------------------------------
# Gap
# ---------------------------------------------------------------------------
class TestGap:
    async def test_create_and_query(self, db: AsyncSession, connection: AWSConnection):
        org = Organization(name="gap-org")
        db.add(org)
        await db.flush()

        scan = Scan(org_id=org.id, connection_id=connection.id, status="complete", started_at=datetime.utcnow(), errors=[])
        db.add(scan)
        await db.flush()

        gap = Gap(
            scan_id=scan.id,
            rule_id="DPDP-008-4-B",
            title="Public data store",
            description="PII in public bucket",
            dpdp_citation="DPDP Act 2023, Section 8(4)",
            severity="critical",
            affected_resources=["legacy-exports"],
            remediation="Block public access.",
            evidence={"stores": ["legacy-exports"]},
        )
        db.add(gap)
        await db.flush()

        result = await db.get(Gap, gap.id)
        assert result.severity == "critical"
        assert result.affected_resources == ["legacy-exports"]


# ---------------------------------------------------------------------------
# Persistence across simulated restart
# ---------------------------------------------------------------------------
class TestPersistenceAcrossRestart:
    async def test_data_survives_new_session(self, test_engine):
        """Write in session 1, read back in a fresh session 2 — simulates restart."""
        Session = async_sessionmaker(test_engine, expire_on_commit=False)
        scan_id = uuid6.uuid7()
        org_id = uuid6.uuid7()
        connection_id = uuid6.uuid7()

        async with Session() as s1:
            org = Organization(id=org_id, name=f"restart-org-{org_id}")
            s1.add(org)
            await s1.flush()

            conn = AWSConnection(
                id=connection_id,
                org_id=org_id,
                role_arn="arn:aws:iam::123456789012:role/DPDPScoutScanner",
                external_id=secrets.token_urlsafe(32),
                region="ap-south-1",
            )
            s1.add(conn)
            await s1.flush()

            scan = Scan(
                id=scan_id,
                org_id=org_id,
                connection_id=connection_id,
                status="complete",
                started_at=datetime.utcnow(),
                completed_at=datetime.utcnow(),
                compliance_score=49,
                compliance_grade="D",
                compliance_summary="Material non-compliance risk.",
                data_stores_scanned=4,
                errors=[],
            )
            s1.add(scan)
            await s1.commit()

        # New session — simulates a fresh process connecting to the same DB
        async with Session() as s2:
            result = await s2.get(Scan, scan_id)
            assert result is not None
            assert result.status == "complete"
            assert result.compliance_score == 49
            assert result.compliance_grade == "D"
            assert result.data_stores_scanned == 4
