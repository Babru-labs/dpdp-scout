"""
Generate a PDF compliance report that matches the demo walkthrough mock scan.

Usage:
    python generate_demo_pdf.py <output_path>

Called automatically by demo_walkthrough.mjs before the browser starts.
"""

import sys
from pathlib import Path

# Allow running from the backend/ directory without installing the package
sys.path.insert(0, str(Path(__file__).parent))

from app.reports.scan_report import generate_scan_pdf

SCAN = {
    "scan_id": "aabbccdd-1234-5678-abcd-ef0123456789",
    "status": "complete",
    "started_at": "2026-04-26T10:00:00+00:00",
    "completed_at": "2026-04-26T10:00:19+00:00",
    "duration_seconds": 19.5,
    "connection_name": "Production AWS",
    "connection_region": "ap-south-1",
    "compliance_score": {
        "score": 42,
        "grade": "D",
        "summary": (
            "Critical compliance gaps detected in personal data handling. "
            "Immediate remediation required to meet DPDP Act 2023 obligations for "
            "data minimisation, purpose limitation, and data-principal rights."
        ),
    },
    "summary": {
        "data_stores_scanned": 5,
        "findings_count": 12,
        "gaps_count": 6,
        "critical_gaps": 2,
        "high_gaps": 3,
    },
    "findings": [
        {"store": "prod-users-db",        "store_type": "RDS_INSTANCE", "field": "aadhaar_number",  "entity_type": "IND_AADHAAR",      "sensitivity": "HIGH",   "confidence": 0.98, "evidence": {}},
        {"store": "prod-users-db",        "store_type": "RDS_INSTANCE", "field": "pan_number",      "entity_type": "IND_PAN",          "sensitivity": "HIGH",   "confidence": 0.97, "evidence": {}},
        {"store": "prod-users-db",        "store_type": "RDS_INSTANCE", "field": "mobile_number",   "entity_type": "IND_PHONE",        "sensitivity": "MEDIUM", "confidence": 0.96, "evidence": {}},
        {"store": "prod-users-db",        "store_type": "RDS_INSTANCE", "field": "email_address",   "entity_type": "EMAIL_ADDRESS",    "sensitivity": "MEDIUM", "confidence": 0.99, "evidence": {}},
        {"store": "legacy-exports",       "store_type": "S3_BUCKET",    "field": "aadhaar",         "entity_type": "IND_AADHAAR",      "sensitivity": "HIGH",   "confidence": 0.95, "evidence": {}},
        {"store": "legacy-exports",       "store_type": "S3_BUCKET",    "field": "bank_account",    "entity_type": "IND_BANK_ACCOUNT", "sensitivity": "HIGH",   "confidence": 0.93, "evidence": {}},
        {"store": "analytics-exports-us", "store_type": "S3_BUCKET",    "field": "email",           "entity_type": "EMAIL_ADDRESS",    "sensitivity": "MEDIUM", "confidence": 0.99, "evidence": {}},
        {"store": "analytics-exports-us", "store_type": "S3_BUCKET",    "field": "phone",           "entity_type": "IND_PHONE",        "sensitivity": "MEDIUM", "confidence": 0.94, "evidence": {}},
        {"store": "kyc-documents",        "store_type": "S3_BUCKET",    "field": "passport_number", "entity_type": "IND_PASSPORT",     "sensitivity": "HIGH",   "confidence": 0.91, "evidence": {}},
        {"store": "kyc-documents",        "store_type": "S3_BUCKET",    "field": "driving_licence", "entity_type": "IND_DL",           "sensitivity": "HIGH",   "confidence": 0.89, "evidence": {}},
        {"store": "sessions-ddb",         "store_type": "DYNAMODB",     "field": "voter_id",        "entity_type": "IND_VOTER_ID",     "sensitivity": "HIGH",   "confidence": 0.87, "evidence": {}},
        {"store": "sessions-ddb",         "store_type": "DYNAMODB",     "field": "gstin",           "entity_type": "IND_GSTIN",        "sensitivity": "LOW",    "confidence": 0.96, "evidence": {}},
    ],
    "gaps": [
        {
            "rule_id": "R1",
            "title": "Aadhaar stored without encryption",
            "description": (
                "The prod-users-db RDS instance stores Aadhaar numbers in a plaintext column "
                "with no column-level or envelope encryption. Aadhaar is classified as sensitive "
                "personal data under the DPDP Act and must be protected with appropriate safeguards."
            ),
            "dpdp_citation": "Section 8(4) - Reasonable security safeguards",
            "severity": "critical",
            "affected_resources": ["prod-users-db (RDS)", "legacy-exports (S3)"],
            "remediation": (
                "1. Enable RDS encryption at rest with a KMS Customer Managed Key.\n"
                "2. Apply AES-256 column-level encryption to the aadhaar_number field.\n"
                "3. Enable SSE-KMS default encryption on the legacy-exports S3 bucket.\n"
                "4. Rotate all unencrypted snapshots and backups."
            ),
        },
        {
            "rule_id": "R2",
            "title": "Public S3 bucket exposes personal data",
            "description": (
                "legacy-exports has a public read ACL enabled and contains CSV exports with "
                "Aadhaar and bank account numbers, constituting unauthorised disclosure of "
                "sensitive personal data under Section 8(1) of the DPDP Act."
            ),
            "dpdp_citation": "Section 8(1) - Prohibition on unauthorised disclosure",
            "severity": "critical",
            "affected_resources": ["legacy-exports (S3)"],
            "remediation": (
                "1. Immediately enable S3 Block Public Access on legacy-exports.\n"
                "2. Remove all public bucket ACLs and bucket policies.\n"
                "3. Enable S3 Access Analyzer to detect future misconfigurations.\n"
                "4. Notify the Data Protection Officer of a potential exposure incident."
            ),
        },
        {
            "rule_id": "R3",
            "title": "Personal data transferred outside India without consent",
            "description": (
                "analytics-exports-us is an S3 bucket in us-east-1 containing email and phone "
                "numbers of Indian data principals. Cross-border transfer requires express consent "
                "or government notification under DPDP Act Section 17."
            ),
            "dpdp_citation": "Section 17 - Transfer of personal data outside India",
            "severity": "high",
            "affected_resources": ["analytics-exports-us (S3, us-east-1)"],
            "remediation": (
                "1. Migrate the bucket to ap-south-1, or obtain explicit documented consent.\n"
                "2. Update your privacy notice to disclose the cross-border transfer.\n"
                "3. Review data processing agreements with all third-party analytics providers."
            ),
        },
        {
            "rule_id": "R4",
            "title": "Sensitive ID documents retained without a lifecycle policy",
            "description": (
                "Passport scans and driving licence images in kyc-documents lack an S3 Object "
                "Lifecycle rule. The DPDP Act requires personal data to be erased once the "
                "purpose for which it was collected is no longer being served."
            ),
            "dpdp_citation": "Section 8(7) - Erasure on purpose fulfilment",
            "severity": "high",
            "affected_resources": ["kyc-documents (S3)"],
            "remediation": (
                "1. Define a documented retention period (e.g. 7 years per RBI KYC norms).\n"
                "2. Add an S3 Lifecycle Expiration rule to delete objects after that period.\n"
                "3. Require DPO sign-off before any retention period is extended or waived."
            ),
        },
        {
            "rule_id": "R5",
            "title": "PAN and Aadhaar retained beyond onboarding purpose",
            "description": (
                "prod-users-db contains PAN and Aadhaar data for inactive accounts older than "
                "3 years. Under the DPDP Act, personal data must be erased once the original "
                "collection purpose is no longer being served."
            ),
            "dpdp_citation": "Section 8(7) - Erasure on purpose fulfilment",
            "severity": "high",
            "affected_resources": ["prod-users-db (RDS)"],
            "remediation": (
                "1. Identify all accounts with no activity for more than 24 months.\n"
                "2. Run a targeted erasure job for PAN and Aadhaar on those accounts.\n"
                "3. Schedule a quarterly automated erasure job going forward."
            ),
        },
        {
            "rule_id": "R6",
            "title": "No Data Principal rights mechanism implemented",
            "description": (
                "No API or user-facing portal exists for data principals to access, correct, or "
                "request erasure of their personal data. Chapter IV of the DPDP Act makes these "
                "rights mandatory - their absence is a direct statutory violation."
            ),
            "dpdp_citation": "Chapter IV - Rights of Data Principals (Sections 11-14)",
            "severity": "medium",
            "affected_resources": ["prod-users-db (RDS)", "kyc-documents (S3)", "sessions-ddb (DynamoDB)"],
            "remediation": (
                "1. Build a Data Principal portal or API for access and correction requests.\n"
                "2. Implement a deletion flow cascading across all personal data stores.\n"
                "3. Document the grievance redressal process required under Section 14."
            ),
        },
    ],
    "errors": [],
}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("demo-scan-report.pdf")
    out.parent.mkdir(parents=True, exist_ok=True)
    pdf_bytes = generate_scan_pdf(SCAN)
    out.write_bytes(pdf_bytes)
    print(f"[pdf] Generated {len(pdf_bytes):,} bytes -> {out}")
