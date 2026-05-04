"""Pydantic schemas for scan routes. Pure shape — no business logic."""
from __future__ import annotations

from typing import Any, List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
class ScanCreateRequest(BaseModel):
    connection_id: str = Field(..., description="ID of a registered AWSConnection")
    sample_size: int = Field(100, ge=10, le=1000)


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------
class ScanResponse(BaseModel):
    """Returned by POST /api/scans."""
    scan_id: str
    status: str
    message: str


class ScanListItem(BaseModel):
    """Returned per-row by GET /api/scans."""
    scan_id: str
    status: str
    started_at: str
    connection_name: Optional[str]
    compliance_score: Optional[int]
    compliance_grade: Optional[str]
    findings_count: int
    gaps_count: int
    duration_seconds: Optional[float]


class ComplianceScoreResponse(BaseModel):
    score: Optional[int]
    grade: Optional[str]
    summary: Optional[str]


class ScanSummaryResponse(BaseModel):
    data_stores_scanned: Optional[int]
    findings_count: int
    gaps_count: int
    critical_gaps: int
    high_gaps: int


class FindingResponse(BaseModel):
    store: str
    store_type: str
    field: str
    entity_type: str
    sensitivity: str
    confidence: float
    evidence: dict


class GapResponse(BaseModel):
    rule_id: str
    title: str
    description: str
    dpdp_citation: str
    severity: str
    affected_resources: List[str]
    remediation: str


class ScanDetailResponse(BaseModel):
    """Returned by GET /api/scans/{id} when status='complete'.

    The endpoint also returns abbreviated shapes for status='running' and
    status='failed' (just scan_id + status [+ errors]); those are not
    modelled here because they are short and route-local.
    """
    scan_id: str
    status: str
    started_at: str
    completed_at: str
    duration_seconds: float
    compliance_score: ComplianceScoreResponse
    summary: ScanSummaryResponse
    findings: List[FindingResponse]
    gaps: List[GapResponse]
    errors: List[Any]
