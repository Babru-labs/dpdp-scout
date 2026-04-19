"""
End-to-end demo using a mock AWS scanner.

Run: python demo_mock_scan.py

Simulates what a real customer's AWS account might look like and runs
the full pipeline: discovery → classification → DPDP gap analysis → score.

This is what you'd actually show a prospect in a first demo.
"""
import json
from datetime import datetime
from typing import List

from app.scanners.base import BaseScanner, DataStore, DataStoreType, Field
from app.compliance.dpdp_rules import DPDPRulesEngine, calculate_compliance_score
from app.scanners.base import ScanFinding


class MockCustomerAWS(BaseScanner):
    """Simulates a realistic Indian SaaS customer's AWS account."""

    def list_data_stores(self) -> List[DataStore]:
        return [
            # The classic: production RDS with customer data, unencrypted
            DataStore(
                store_type=DataStoreType.RDS_INSTANCE,
                identifier="arn:aws:rds:ap-south-1:123:db:prod-users",
                display_name="prod-users-db",
                region="ap-south-1",
                is_encrypted=False,          # <-- DPDP gap!
                is_publicly_accessible=False,
                metadata={"engine": "postgres"},
            ),
            # Legacy S3 bucket — publicly accessible, has PII in exports
            DataStore(
                store_type=DataStoreType.S3_BUCKET,
                identifier="arn:aws:s3:::legacy-exports",
                display_name="legacy-exports",
                region="ap-south-1",
                is_encrypted=True,
                is_publicly_accessible=True,  # <-- CRITICAL DPDP gap!
                metadata={},
            ),
            # Analytics bucket in US region — cross-border concern
            DataStore(
                store_type=DataStoreType.S3_BUCKET,
                identifier="arn:aws:s3:::analytics-exports-us",
                display_name="analytics-exports-us",
                region="us-east-1",           # <-- cross-border
                is_encrypted=True,
                is_publicly_accessible=False,
                metadata={},
            ),
            # DynamoDB session store, encrypted, no PII expected
            DataStore(
                store_type=DataStoreType.DYNAMODB_TABLE,
                identifier="arn:aws:dynamodb:ap-south-1:123:table/sessions",
                display_name="sessions",
                region="ap-south-1",
                is_encrypted=True,
                is_publicly_accessible=False,
                metadata={"item_count": 12000},
            ),
        ]

    def sample_fields(self, store: DataStore, sample_size: int = 100) -> List[Field]:
        # Mocked samples that trigger realistic PII findings
        if store.display_name == "prod-users-db":
            return [
                Field(name="aadhaar_number", sample_values=[
                    "2345 6789 1234", "3456 7890 1234", "4567 8901 2345"
                ] * 15),
                Field(name="pan_card", sample_values=[
                    "ABCPE1234F", "XYZCE5678K"
                ] * 20),
                Field(name="email", sample_values=[
                    "rahul@example.com", "priya@test.in"
                ] * 20),
                Field(name="mobile", sample_values=[
                    "+91 9876543210", "+91 8765432109"
                ] * 20),
                Field(name="full_name", sample_values=[
                    "Rahul Sharma", "Priya Patel"
                ] * 20),
            ]
        elif store.display_name == "legacy-exports":
            return [
                Field(name="customers_2023.csv", sample_values=[
                    "id,name,aadhaar,email",
                    "1,Rahul Sharma,2345 6789 1234,rahul@example.com",
                    "2,Priya Patel,3456 7890 1234,priya@test.in",
                ]),
            ]
        elif store.display_name == "analytics-exports-us":
            return [
                Field(name="user_events.json", sample_values=[
                    '{"user_id":"u123","email":"rahul@example.com","event":"login"}',
                ] * 10),
            ]
        return []


def make_finding(store_name, stores, field_name, entity, sensitivity, confidence=0.9):
    store = next(s for s in stores if s.display_name == store_name)
    return ScanFinding(
        data_store=store,
        field_name=field_name,
        entity_type=entity,
        confidence=confidence,
        sensitivity=sensitivity,
        evidence={},
    )


def main():
    scanner = MockCustomerAWS()
    stores = scanner.list_data_stores()

    # Simulate classifier output (since we can't run spaCy in this sandbox,
    # hand-craft findings that a real classifier would produce)
    findings = [
        make_finding("prod-users-db", stores, "aadhaar_number", "IND_AADHAAR", "HIGH", 0.95),
        make_finding("prod-users-db", stores, "pan_card", "IND_PAN", "HIGH", 0.92),
        make_finding("prod-users-db", stores, "email", "EMAIL_ADDRESS", "MEDIUM", 0.99),
        make_finding("prod-users-db", stores, "mobile", "IND_PHONE", "MEDIUM", 0.88),
        make_finding("prod-users-db", stores, "full_name", "PERSON", "MEDIUM", 0.80),
        make_finding("legacy-exports", stores, "customers_2023.csv", "IND_AADHAAR", "HIGH", 0.90),
        make_finding("analytics-exports-us", stores, "user_events.json", "EMAIL_ADDRESS", "MEDIUM", 0.85),
    ]

    engine = DPDPRulesEngine()
    gaps = engine.evaluate(findings, stores)
    score = calculate_compliance_score(gaps)

    # Print human-readable report
    print("\n" + "=" * 70)
    print("  DPDP SCOUT — Compliance Scan Report")
    print("=" * 70)
    print(f"\nData stores scanned:  {len(stores)}")
    print(f"PII findings:         {len(findings)}")
    print(f"Compliance gaps:      {len(gaps)}")
    print(f"\nCompliance Score:     {score.score}/100 (Grade {score.grade})")
    print(f"  {score.summary}")

    print("\n" + "-" * 70)
    print("  DATA STORES")
    print("-" * 70)
    for s in stores:
        enc = "encrypted" if s.is_encrypted else "UNENCRYPTED"
        pub = "PUBLIC" if s.is_publicly_accessible else "private"
        print(f"  [{s.store_type.value}] {s.display_name}")
        print(f"      region={s.region}  {enc}  {pub}")

    print("\n" + "-" * 70)
    print("  PII FINDINGS")
    print("-" * 70)
    for f in findings:
        print(f"  {f.data_store.display_name}.{f.field_name}")
        print(f"      -> {f.entity_type}  (sensitivity: {f.sensitivity}, "
              f"confidence: {f.confidence:.2f})")

    print("\n" + "-" * 70)
    print("  DPDP GAPS (prioritized)")
    print("-" * 70)
    for g in gaps:
        print(f"\n  [{g.severity.value.upper()}] {g.rule_id}: {g.title}")
        print(f"  Citation: {g.dpdp_citation}")
        print(f"  Affected: {', '.join(g.affected_resources[:3])}" +
              (" ..." if len(g.affected_resources) > 3 else ""))
        print(f"  Fix: {g.remediation[:200]}...")

    print("\n" + "=" * 70)
    print("  ** DEMO OUTPUT COMPLETE **")
    print("=" * 70 + "\n")


if __name__ == "__main__":
    main()
