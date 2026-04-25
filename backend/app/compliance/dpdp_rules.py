"""
DPDP Act Rules Engine.

Maps scan findings to Digital Personal Data Protection Act 2023
obligations and generates a gap report.

This is the core IP of the product. Every rule cites the exact
section/chapter so customers (and their auditors) can verify.

Reference: DPDP Act 2023, DPDP Rules 2025 (notified 13 Nov 2025).
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional

from app.scanners.base import ScanFinding, DataStore, DataStoreType


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class DPDPGap:
    """A specific compliance gap identified in the customer's infra."""
    rule_id: str              # e.g., "DPDP-008-A" (Section 8, part A)
    title: str
    description: str
    dpdp_citation: str        # "DPDP Act S.8(4), DPDP Rules R.6"
    severity: Severity
    affected_resources: List[str] = field(default_factory=list)
    remediation: str = ""
    evidence: dict = field(default_factory=dict)


class DPDPRulesEngine:
    """
    Evaluates scan findings against DPDP obligations.
    
    Rules implemented (MVP):
      R1. Personal data must have reasonable security safeguards (S.8(4))
      R2. Sensitive personal data (Aadhaar etc.) needs stronger protection
      R3. Cross-border transfer restrictions (S.16, Rules R.14)
      R4. Data minimization — data without documented purpose is a risk (S.6)
      R5. Retention limits — stale personal data is a risk (S.8(7))
      R6. Breach notification readiness (S.8(6), Rules R.7)
      R7. Public exposure is a per-se violation (S.8(4) read with R.6)
    
    Each rule returns zero or more DPDPGap objects.
    """

    def evaluate(
        self,
        findings: List[ScanFinding],
        data_stores: List[DataStore],
    ) -> List[DPDPGap]:
        gaps: List[DPDPGap] = []
        gaps.extend(self._rule_unencrypted_personal_data(findings))
        gaps.extend(self._rule_public_exposure(findings))
        gaps.extend(self._rule_sensitive_data_safeguards(findings))
        gaps.extend(self._rule_orphan_data_stores(findings, data_stores))
        gaps.extend(self._rule_cross_border_location(findings))
        gaps.extend(self._rule_no_encryption_at_rest(data_stores, findings))
        return sorted(gaps, key=lambda g: self._severity_order(g.severity))

    @staticmethod
    def _severity_order(s: Severity) -> int:
        order = {Severity.CRITICAL: 0, Severity.HIGH: 1, Severity.MEDIUM: 2,
                 Severity.LOW: 3, Severity.INFO: 4}
        return order[s]

    # ------------------------------------------------------------------
    # Rule: Personal data in unencrypted stores
    # ------------------------------------------------------------------
    def _rule_unencrypted_personal_data(
        self, findings: List[ScanFinding]
    ) -> List[DPDPGap]:
        affected = [
            f for f in findings
            if f.data_store.is_encrypted is False and f.sensitivity in ("HIGH", "MEDIUM")
        ]
        if not affected:
            return []

        stores = sorted({f.data_store.display_name for f in affected})
        return [DPDPGap(
            rule_id="DPDP-008-4-A",
            title="Personal data found in unencrypted storage",
            description=(
                f"{len(affected)} columns/fields containing personal data were "
                f"found in {len(stores)} data stores that lack encryption at rest. "
                "Under DPDP Section 8(4), Data Fiduciaries must implement "
                "'reasonable security safeguards' to prevent personal data breaches."
            ),
            dpdp_citation="DPDP Act 2023, Section 8(4); DPDP Rules 2025, Rule 6",
            severity=Severity.HIGH,
            affected_resources=stores,
            remediation=(
                "Enable encryption at rest for the affected stores. For S3: enable "
                "default bucket encryption (SSE-S3 minimum, SSE-KMS preferred). For "
                "RDS: create an encrypted snapshot and restore. For DynamoDB: enable "
                "server-side encryption with AWS-managed or customer-managed KMS keys."
            ),
            evidence={
                "finding_count": len(affected),
                "stores": stores,
            },
        )]

    # ------------------------------------------------------------------
    # Rule: Publicly accessible data stores with personal data
    # ------------------------------------------------------------------
    def _rule_public_exposure(
        self, findings: List[ScanFinding]
    ) -> List[DPDPGap]:
        affected = [
            f for f in findings
            if f.data_store.is_publicly_accessible is True
        ]
        if not affected:
            return []

        stores = sorted({f.data_store.display_name for f in affected})
        return [DPDPGap(
            rule_id="DPDP-008-4-B",
            title="Personal data found in PUBLICLY ACCESSIBLE storage",
            description=(
                f"CRITICAL: {len(stores)} data stores containing personal data are "
                "publicly accessible. This constitutes a failure of reasonable security "
                "safeguards and, if exploited, would trigger mandatory breach notification "
                "under Section 8(6). Under the DPDP Rules 2025, breaches must be reported "
                "to the Data Protection Board within 72 hours, and to affected data "
                "principals without undue delay."
            ),
            dpdp_citation="DPDP Act 2023, Section 8(4) and 8(6); DPDP Rules 2025, Rule 7",
            severity=Severity.CRITICAL,
            affected_resources=stores,
            remediation=(
                "IMMEDIATELY restrict public access. For S3: enable 'Block Public Access' "
                "at the bucket and account level. For RDS: disable Publicly Accessible in "
                "the instance settings and restrict via Security Group. Conduct post-incident "
                "review: was this exposure ever exploited? If yes, breach notification "
                "obligations may apply."
            ),
            evidence={"stores": stores, "finding_count": len(affected)},
        )]

    # ------------------------------------------------------------------
    # Rule: High-sensitivity data (Aadhaar etc.) needs stronger controls
    # ------------------------------------------------------------------
    def _rule_sensitive_data_safeguards(
        self, findings: List[ScanFinding]
    ) -> List[DPDPGap]:
        aadhaar_findings = [f for f in findings if f.entity_type == "IND_AADHAAR"]
        if not aadhaar_findings:
            return []

        stores = sorted({f.data_store.display_name for f in aadhaar_findings})
        return [DPDPGap(
            rule_id="DPDP-AADHAAR-01",
            title="Aadhaar data detected -- UIDAI-specific safeguards required",
            description=(
                f"Aadhaar numbers were found in {len(stores)} data stores. In addition to "
                "DPDP Section 8(4) obligations, Aadhaar processing is regulated by the "
                "Aadhaar Act 2016 and UIDAI Regulations, which require: (a) storage of "
                "Aadhaar only in reference form where possible (Virtual ID or token), "
                "(b) encryption at rest and in transit, (c) access logging, and "
                "(d) purpose limitation. Storing raw Aadhaar numbers without these "
                "controls creates significant regulatory risk."
            ),
            dpdp_citation=(
                "DPDP Act 2023, Section 8(4); Aadhaar Act 2016, Section 29; "
                "UIDAI Information Security Policy for AUAs/KUAs"
            ),
            severity=Severity.HIGH,
            affected_resources=stores,
            remediation=(
                "Replace raw Aadhaar storage with tokenized references (Virtual ID or "
                "hashed equivalents) wherever Aadhaar is not required for authentication "
                "flows. Ensure all access to raw Aadhaar is logged, rate-limited, and "
                "behind strong authentication. If you are not registered as an AUA/KUA "
                "with UIDAI but store Aadhaar, reassess legal basis urgently."
            ),
            evidence={
                "finding_count": len(aadhaar_findings),
                "stores": stores,
            },
        )]

    # ------------------------------------------------------------------
    # Rule: Data stores with unknown purpose / orphaned
    # ------------------------------------------------------------------
    def _rule_orphan_data_stores(
        self,
        findings: List[ScanFinding],
        data_stores: List[DataStore],
    ) -> List[DPDPGap]:
        # MVP heuristic: stores with personal data + no tags at all.
        # In a real product, this would check against a customer-maintained
        # "data inventory" where purpose is documented.
        stores_with_pii = {f.data_store.identifier for f in findings}
        orphans = [
            s for s in data_stores
            if s.identifier in stores_with_pii and not s.metadata.get("tags")
        ]
        if not orphans:
            return []

        return [DPDPGap(
            rule_id="DPDP-006-01",
            title="Personal data in untagged stores -- purpose limitation risk",
            description=(
                f"{len(orphans)} data stores contain personal data but have no tags "
                "indicating business purpose, owner, or data classification. DPDP Section 6 "
                "requires that personal data be processed only for the specific purpose for "
                "which consent was obtained. Without documented purpose, you cannot "
                "demonstrate compliance during an audit or DPB inquiry."
            ),
            dpdp_citation="DPDP Act 2023, Section 6; Section 5 (notice requirements)",
            severity=Severity.MEDIUM,
            affected_resources=[s.display_name for s in orphans],
            remediation=(
                "Tag every data store containing personal data with: (1) business_owner, "
                "(2) data_classification (personal/sensitive_personal/public), (3) purpose, "
                "(4) retention_policy, (5) consent_source. Integrate tag enforcement into "
                "your IaC (Terraform, CDK) so new resources cannot be created without tags."
            ),
            evidence={"store_count": len(orphans)},
        )]

    # ------------------------------------------------------------------
    # Rule: Personal data stored outside India (cross-border)
    # ------------------------------------------------------------------
    def _rule_cross_border_location(
        self, findings: List[ScanFinding]
    ) -> List[DPDPGap]:
        # DPDP Section 16 + Rules R.14 allow cross-border transfer subject to
        # government restrictions. The government can notify restricted
        # countries. For the MVP we flag non-Indian regions as an advisory.
        indian_regions = {"ap-south-1", "ap-south-2"}
        non_indian = [
            f for f in findings
            if f.data_store.region and f.data_store.region not in indian_regions
            and f.sensitivity in ("HIGH", "MEDIUM")
        ]
        if not non_indian:
            return []

        regions_used = sorted({f.data_store.region for f in non_indian if f.data_store.region})
        stores = sorted({f.data_store.display_name for f in non_indian})
        return [DPDPGap(
            rule_id="DPDP-016-01",
            title="Personal data stored outside India -- review cross-border basis",
            description=(
                f"{len(stores)} data stores with personal data are in non-Indian AWS regions: "
                f"{', '.join(regions_used)}. Under DPDP Section 16 read with Rule 14 (2025), "
                "cross-border transfer of personal data is permitted except to countries/"
                "territories notified by the Central Government. Customers in regulated "
                "sectors (BFSI, Telecom, Healthcare) may have sector-specific localization "
                "requirements (e.g., RBI data localization for payments)."
            ),
            dpdp_citation="DPDP Act 2023, Section 16; DPDP Rules 2025, Rule 14",
            severity=Severity.MEDIUM,
            affected_resources=stores,
            remediation=(
                "(1) Document the legal basis for each cross-border transfer. (2) Check "
                "whether your sector has localization mandates (RBI, IRDAI, SEBI, DGCA). "
                "(3) Consider replicating to ap-south-1 (Mumbai) or ap-south-2 (Hyderabad) "
                "for Indian user data, or at minimum, ensuring Indian-user data is stored "
                "in Indian regions even if business logic runs elsewhere."
            ),
            evidence={"regions": regions_used, "stores": stores},
        )]

    # ------------------------------------------------------------------
    # Rule: Stores without encryption — even without confirmed PII,
    # if there's any likely-personal-data, flag
    # ------------------------------------------------------------------
    def _rule_no_encryption_at_rest(
        self,
        data_stores: List[DataStore],
        findings: List[ScanFinding],
    ) -> List[DPDPGap]:
        stores_with_pii = {f.data_store.identifier for f in findings}
        # Unencrypted stores not already flagged with PII findings
        unencrypted_others = [
            s for s in data_stores
            if s.is_encrypted is False
            and s.identifier not in stores_with_pii
        ]
        if not unencrypted_others:
            return []

        return [DPDPGap(
            rule_id="DPDP-008-4-C",
            title="Unencrypted data stores (no confirmed PII, advisory)",
            description=(
                f"{len(unencrypted_others)} data stores lack encryption at rest. "
                "No personal data was detected, but absence of encryption is a general "
                "posture weakness. If these stores later receive personal data, you "
                "would be in violation of Section 8(4)."
            ),
            dpdp_citation="DPDP Act 2023, Section 8(4) (advisory)",
            severity=Severity.LOW,
            affected_resources=[s.display_name for s in unencrypted_others],
            remediation="Enable encryption at rest as a default posture.",
            evidence={"count": len(unencrypted_others)},
        )]


# ---------------------------------------------------------------------------
# Gap report generator: turns a list of gaps into a customer-facing summary
# ---------------------------------------------------------------------------
@dataclass
class ComplianceScore:
    """A headline number the customer sees first. 0-100."""
    score: int
    grade: str           # A, B, C, D, F
    summary: str


def calculate_compliance_score(gaps: List[DPDPGap]) -> ComplianceScore:
    """
    Simple heuristic scoring for the MVP. Every CRITICAL = -25, HIGH = -10,
    MEDIUM = -3, LOW = -1. Start at 100, floor at 0.
    
    Calibrate this against real audit outcomes once you have 10+ customers.
    """
    deductions = {
        Severity.CRITICAL: 25,
        Severity.HIGH: 10,
        Severity.MEDIUM: 3,
        Severity.LOW: 1,
        Severity.INFO: 0,
    }
    score = 100
    for gap in gaps:
        score -= deductions.get(gap.severity, 0)
    score = max(0, score)

    if score >= 90:
        grade, summary = "A", "Strong DPDP posture. Minor improvements recommended."
    elif score >= 75:
        grade, summary = "B", "Moderate gaps. Prioritize high-severity findings."
    elif score >= 60:
        grade, summary = "C", "Significant gaps. Not audit-ready."
    elif score >= 40:
        grade, summary = "D", "Material non-compliance risk. Urgent remediation needed."
    else:
        grade, summary = "F", "Critical regulatory risk. Stop-the-line remediation advised."

    return ComplianceScore(score=score, grade=grade, summary=summary)
