"""Pydantic request/response schemas.

Routers should import from the resource-specific submodule directly
(e.g., `from app.schemas.connections import ConnectionCreateRequest`),
not via the package re-export. Keeps imports local and avoids circular-
import surprises if a schema file ever needs to reference another.

Only ScanError is re-exported here because it's used by code outside
the API layer (the scan orchestrator) and was already at this path.
"""
from app.schemas.errors import ScanError

__all__ = ["ScanError"]
