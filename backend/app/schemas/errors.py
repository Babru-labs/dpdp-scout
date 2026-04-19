from typing import Literal
from pydantic import BaseModel


class ScanError(BaseModel):
    """Structured error record produced during a scan pipeline stage."""
    stage: Literal["discovery", "sampling", "classification"]
    resource: str = ""  # store identifier; empty when stage is "discovery"
    message: str
    timestamp: str  # ISO 8601, e.g. "2026-04-19T10:30:00.123456"
