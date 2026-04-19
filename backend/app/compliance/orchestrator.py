"""
Scan Orchestrator.

Coordinates the scan workflow:
  1. Scanner discovers data stores
  2. For each store, sample fields
  3. Classifier identifies PII in samples
  4. Compliance engine evaluates findings against DPDP rules
  5. Result is a ScanReport ready for persistence + dashboard
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import List

from app.scanners.base import BaseScanner, DataStore, ScanFinding
from app.classifiers.classifier import PIIClassifier
from app.compliance.dpdp_rules import (
    DPDPRulesEngine,
    DPDPGap,
    ComplianceScore,
    calculate_compliance_score,
)
from app.schemas import ScanError

logger = logging.getLogger(__name__)


@dataclass
class ScanReport:
    """End-to-end scan output. This is what the dashboard renders."""
    scan_id: str
    started_at: datetime
    completed_at: datetime
    data_stores_scanned: int
    data_stores: List[DataStore]
    findings: List[ScanFinding]
    gaps: List[DPDPGap]
    compliance_score: ComplianceScore
    errors: List[ScanError] = field(default_factory=list)


class ScanOrchestrator:
    def __init__(self, sample_size: int = 100):
        self.classifier = PIIClassifier()
        self.rules_engine = DPDPRulesEngine()
        self.sample_size = sample_size

    def run_scan(self, scanner: BaseScanner, scan_id: str) -> ScanReport:
        started = datetime.utcnow()
        errors: List[ScanError] = []

        # Step 1: discover data stores
        try:
            stores = scanner.list_data_stores()
        except Exception as e:
            logger.exception("Discovery failed")
            errors.append(ScanError(
                stage="discovery",
                resource="",
                message=str(e),
                timestamp=datetime.utcnow().isoformat(),
            ))
            stores = []

        logger.info(f"[{scan_id}] Discovered {len(stores)} stores")

        # Steps 2 + 3: sample each store, classify
        findings: List[ScanFinding] = []
        for store in stores:
            try:
                fields = scanner.sample_fields(store, self.sample_size)
            except Exception as e:
                logger.exception(f"Sampling failed for {store.display_name}")
                errors.append(ScanError(
                    stage="sampling",
                    resource=store.identifier,
                    message=str(e),
                    timestamp=datetime.utcnow().isoformat(),
                ))
                continue

            logger.info(f"[{scan_id}] {store.display_name}: sampled {len(fields)} fields")

            for field_obj in fields:
                try:
                    name_hint = self.classifier.classify_column_name(field_obj.name)
                    classification = self.classifier.classify_sample(
                        samples=field_obj.sample_values,
                        column_name=field_obj.name,
                    )
                except Exception as e:
                    logger.exception(f"Classification failed for {field_obj.name}")
                    errors.append(ScanError(
                        stage="classification",
                        resource=store.identifier,
                        message=f"{field_obj.name}: {e}",
                        timestamp=datetime.utcnow().isoformat(),
                    ))
                    continue

                if classification and classification.is_likely_pii:
                    findings.append(ScanFinding(
                        data_store=store,
                        field_name=field_obj.name,
                        entity_type=classification.entity_type,
                        confidence=classification.confidence,
                        sensitivity=classification.sensitivity,
                        estimated_records=field_obj.row_count,
                        evidence={
                            "match_rate": classification.match_rate,
                            "sample_size": classification.sample_size,
                            "name_hint": name_hint,
                        },
                    ))
                elif name_hint and not classification:
                    findings.append(ScanFinding(
                        data_store=store,
                        field_name=field_obj.name,
                        entity_type=name_hint,
                        confidence=0.5,
                        sensitivity="MEDIUM",
                        evidence={"basis": "column_name_heuristic"},
                    ))

        logger.info(f"[{scan_id}] Found {len(findings)} PII findings")

        # Step 4: evaluate against DPDP rules
        gaps = self.rules_engine.evaluate(findings, stores)

        # Step 5: score
        score = calculate_compliance_score(gaps)

        return ScanReport(
            scan_id=scan_id,
            started_at=started,
            completed_at=datetime.utcnow(),
            data_stores_scanned=len(stores),
            data_stores=stores,
            findings=findings,
            gaps=gaps,
            compliance_score=score,
            errors=errors,
        )
