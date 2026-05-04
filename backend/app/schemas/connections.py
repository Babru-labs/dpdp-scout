"""Pydantic schemas for connection routes. Pure shape — no business logic."""
from __future__ import annotations

import re
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


_ROLE_ARN_RE = re.compile(r"^arn:aws:iam::\d{12}:role/[\w+=,.@/-]+$")


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
class ConnectionCreateRequest(BaseModel):
    region: str = Field("ap-south-1", description="AWS region to scan")
    name: Optional[str] = Field(None, description="Human-readable label for this connection")


class ConnectionVerifyRequest(BaseModel):
    role_arn: str

    @field_validator("role_arn")
    @classmethod
    def validate_role_arn(cls, v: str) -> str:
        if not _ROLE_ARN_RE.match(v):
            raise ValueError(
                "role_arn must match arn:aws:iam::<12-digits>:role/<name>"
            )
        return v


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------
ConnectionStatus = Literal["pending", "verified", "failed"]


class ConnectionResponse(BaseModel):
    """Returned by POST /api/connections."""
    connection_id: str
    name: Optional[str]
    external_id: str
    region: str
    cloudformation_url: str
    launch_stack_url: Optional[str]


class ConnectionListItem(BaseModel):
    """Returned per-row by GET /api/connections."""
    connection_id: str
    name: Optional[str]
    external_id: str
    region: str
    status: ConnectionStatus
    verified_at: Optional[str]
    last_scanned_at: Optional[str]
    launch_stack_url: Optional[str]


class ConnectionScanItem(BaseModel):
    """Embedded in ConnectionDetailResponse — last 50 scans for the connection."""
    scan_id: str
    status: str
    started_at: str
    compliance_score: Optional[int]
    compliance_grade: Optional[str]
    findings_count: int
    gaps_count: int
    duration_seconds: Optional[float]


class ConnectionDetailResponse(BaseModel):
    """Returned by GET /api/connections/{id}."""
    connection_id: str
    name: Optional[str]
    external_id: str
    region: str
    role_arn: Optional[str]
    status: ConnectionStatus
    verified_at: Optional[str]
    last_scanned_at: Optional[str]
    created_at: Optional[str]
    launch_stack_url: Optional[str]
    scans: List[ConnectionScanItem]


class ConnectionVerifyResponse(BaseModel):
    """Returned by POST /api/connections/{id}/verify on success."""
    account_id: str
    assumed_role_arn: str
    verified: bool
