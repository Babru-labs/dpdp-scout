"""
Shared FastAPI dependency helpers.

`get_default_org_id` and `get_aws_account_id` are placeholder accessors
that read from app.state today. Prompt 2b will replace
`get_default_org_id` with a current-user → membership lookup. By
funneling every route through this dependency now, that swap is a
single-file change.

`parse_uuid` is a plain helper (not a Depends), used to validate
path-parameter UUIDs and raise a 400 with a consistent message.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException, Request


async def get_default_org_id(request: Request) -> uuid.UUID:
    """Returns the current org_id for the request.

    PLACEHOLDER for Prompt 2b: read from app.state.default_org_id today;
    replace with current_user.workspace_id once auth lands.
    """
    return request.app.state.default_org_id


async def get_aws_account_id(request: Request) -> str:
    """Returns DPDP Scout's AWS account ID.

    Used by the CFN-template route to substitute the trust-policy account.
    Set by the lifespan handler from settings.dpdp_scout_aws_account_id.
    """
    return request.app.state.aws_account_id


def parse_uuid(value: str) -> uuid.UUID:
    """Parse a path-parameter string as a UUID; raise 400 on failure.

    Plain function (not a Depends) — call directly from route bodies.
    """
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid ID format")
