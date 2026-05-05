"""Notification channels + preferences API.

RBAC matrix:
  GET    /api/notifications/channels                            viewer+
  GET    /api/notifications/channels/{id}                       viewer+
  POST   /api/notifications/channels                            admin
  PATCH  /api/notifications/channels/{id}                       admin
  DELETE /api/notifications/channels/{id}                       admin
  PUT    /api/notifications/channels/{id}/preferences/{event}   admin
  DELETE /api/notifications/channels/{id}/preferences/{event}   admin
  POST   /api/notifications/channels/{id}/test                  admin

Tenant scoping: every handler resolves the channel via
`_get_channel_for_org` so cross-org probing returns 404.

Default preferences: when a channel is created, three preferences
(one per EventType) are inserted with is_enabled=true. Customers
opt out individually.

The /test endpoint dispatches a real notification through the channel
so the customer can immediately verify the webhook URL works. It
intentionally does NOT swallow exceptions — surfacing the error string
back to the UI is the whole point ("test failed: 404 Not Found").
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Optional
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import current_membership, parse_uuid, require_role
from app.audit.recorder import record_audit
from app.db.session import get_db
from app.models import NotificationChannel, NotificationPreference
from app.models.audit_event import AuditCategory
from app.models.membership import Membership, MembershipRole
from app.models.notification_channel import ChannelType
from app.models.notification_preference import EventType
from app.notifications.channels import (
    EmailChannel,
    NotificationPayload,
    SlackChannel,
)
from app.schemas.notifications import (
    ChannelCreateRequest,
    ChannelUpdateRequest,
    PreferenceUpsertRequest,
    _validate_channel_config,
    mask_channel_config,
)

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _audit_safe_config(channel_type: str, config: dict) -> dict:
    """Strip secrets before persisting to audit metadata. Slack URLs end
    in a per-channel secret token; we keep only the domain for audit
    so the audit log itself never holds the live webhook."""
    safe = {}
    for k, v in (config or {}).items():
        if k == "webhook_url" and channel_type == ChannelType.SLACK:
            safe["webhook_url"] = "<redacted>"
        else:
            safe[k] = v
    return safe


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _get_channel_for_org(
    channel_id: UUID, org_id: UUID, db: AsyncSession,
    *, with_preferences: bool = True,
) -> NotificationChannel:
    """Cross-org probe prevention: same 404 whether it doesn't exist
    or belongs to another org."""
    stmt = select(NotificationChannel)
    if with_preferences:
        stmt = stmt.options(selectinload(NotificationChannel.preferences))
    stmt = (
        stmt
        .where(NotificationChannel.id == channel_id)
        .where(NotificationChannel.org_id == org_id)
        .where(NotificationChannel.not_deleted())
    )
    result = await db.scalar(stmt)
    if result is None:
        raise HTTPException(status_code=404, detail="Channel not found")
    return result


def _serialize_channel(c: NotificationChannel) -> dict:
    """Match ChannelResponse shape; mask secrets in config."""
    return {
        "id": str(c.id),
        "name": c.name,
        "channel_type": c.channel_type,
        "config": mask_channel_config(c.channel_type, c.config or {}),
        "is_enabled": c.is_enabled,
        "preferences": [
            {
                "event_type": p.event_type,
                "is_enabled": p.is_enabled,
                "config": p.config or {},
            }
            for p in (c.preferences or [])
        ],
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


def _default_preferences(channel_id: UUID) -> list[NotificationPreference]:
    """One preference per EventType, all enabled."""
    return [
        NotificationPreference(
            channel_id=channel_id,
            event_type=event_type.value,
            is_enabled=True,
            config={},
        )
        for event_type in EventType
    ]


# ---------------------------------------------------------------------------
# Channel CRUD
# ---------------------------------------------------------------------------
@router.get("/channels")
async def list_channels(
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
):
    rows = await db.scalars(
        select(NotificationChannel)
        .options(selectinload(NotificationChannel.preferences))
        .where(NotificationChannel.org_id == membership.org_id)
        .where(NotificationChannel.not_deleted())
        .order_by(NotificationChannel.created_at.desc())
    )
    return [_serialize_channel(c) for c in rows]


@router.get("/channels/{channel_id}")
async def get_channel(
    channel_id: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(current_membership)],
):
    uid = parse_uuid(channel_id)
    channel = await _get_channel_for_org(uid, membership.org_id, db)
    return _serialize_channel(channel)


@router.post("/channels", status_code=201)
async def create_channel(
    payload: ChannelCreateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    channel = NotificationChannel(
        org_id=membership.org_id,
        channel_type=payload.channel_type.value,
        name=payload.name,
        config=payload.config,
        is_enabled=payload.is_enabled,
    )
    db.add(channel)
    await db.flush()  # populate channel.id
    for pref in _default_preferences(channel.id):
        db.add(pref)
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.CHANNEL,
        event_type="channel.created",
        resource_type="channel",
        resource_id=channel.id,
        metadata={
            "name": channel.name,
            "channel_type": channel.channel_type,
            "config": _audit_safe_config(channel.channel_type, channel.config),
        },
        request=request,
    )
    await db.commit()
    # Reload with preferences for the response.
    await db.refresh(channel, attribute_names=["preferences"])
    return _serialize_channel(channel)


@router.patch("/channels/{channel_id}")
async def update_channel(
    channel_id: str,
    payload: ChannelUpdateRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    uid = parse_uuid(channel_id)
    channel = await _get_channel_for_org(uid, membership.org_id, db)

    fields_changed: list[str] = []
    if payload.name is not None:
        channel.name = payload.name
        fields_changed.append("name")
    if payload.is_enabled is not None:
        channel.is_enabled = payload.is_enabled
        fields_changed.append("is_enabled")
    if payload.config is not None:
        # Re-validate the new config against the channel's existing
        # type — type itself is immutable.
        try:
            _validate_channel_config(ChannelType(channel.channel_type), payload.config)
        except Exception as e:
            raise HTTPException(status_code=422, detail=str(e))
        channel.config = payload.config
        fields_changed.append("config")

    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.CHANNEL,
        event_type="channel.updated",
        resource_type="channel",
        resource_id=channel.id,
        metadata={"fields_changed": fields_changed},
        request=request,
    )
    await db.commit()
    await db.refresh(channel, attribute_names=["preferences"])
    return _serialize_channel(channel)


@router.delete("/channels/{channel_id}", status_code=204)
async def delete_channel(
    channel_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    uid = parse_uuid(channel_id)
    channel = await _get_channel_for_org(uid, membership.org_id, db, with_preferences=False)
    channel.deleted_at = datetime.utcnow()
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.CHANNEL,
        event_type="channel.deleted",
        resource_type="channel",
        resource_id=channel.id,
        metadata={"name": channel.name, "channel_type": channel.channel_type},
        request=request,
    )
    await db.commit()
    return None


# ---------------------------------------------------------------------------
# Preference upsert / disable
# ---------------------------------------------------------------------------
@router.put("/channels/{channel_id}/preferences/{event_type}")
async def upsert_preference(
    channel_id: str,
    event_type: str,
    payload: PreferenceUpsertRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """PUT semantics: create or update the (channel, event_type)
    preference row. UNIQUE constraint on (channel_id, event_type)
    keeps this idempotent."""
    try:
        et = EventType(event_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown event_type: {event_type}")

    uid = parse_uuid(channel_id)
    channel = await _get_channel_for_org(uid, membership.org_id, db)

    pref = next((p for p in channel.preferences if p.event_type == et.value), None)
    if pref is None:
        pref = NotificationPreference(
            channel_id=channel.id,
            event_type=et.value,
            is_enabled=payload.is_enabled,
            config=payload.config,
        )
        db.add(pref)
    else:
        pref.is_enabled = payload.is_enabled
        pref.config = payload.config

    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.CHANNEL,
        event_type="channel.preference_updated",
        resource_type="channel",
        resource_id=channel.id,
        metadata={
            "event_type": et.value,
            "is_enabled": payload.is_enabled,
            "config": payload.config,
        },
        request=request,
    )
    await db.commit()
    await db.refresh(pref)
    return {
        "event_type": pref.event_type,
        "is_enabled": pref.is_enabled,
        "config": pref.config or {},
    }


@router.delete(
    "/channels/{channel_id}/preferences/{event_type}",
    status_code=204,
)
async def delete_preference(
    channel_id: str,
    event_type: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Soft-disable: flips is_enabled=false rather than deleting the
    row. Keeping the row preserves the customer's saved config (e.g.,
    threshold) for re-enable."""
    try:
        et = EventType(event_type)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Unknown event_type: {event_type}")

    uid = parse_uuid(channel_id)
    channel = await _get_channel_for_org(uid, membership.org_id, db)
    pref = next((p for p in channel.preferences if p.event_type == et.value), None)
    if pref is None:
        raise HTTPException(status_code=404, detail="Preference not found")
    pref.is_enabled = False
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.CHANNEL,
        event_type="channel.preference_updated",
        resource_type="channel",
        resource_id=channel.id,
        metadata={"event_type": et.value, "is_enabled": False},
        request=request,
    )
    await db.commit()
    return None


# ---------------------------------------------------------------------------
# Test endpoint — fires a real notification so the admin can verify
# ---------------------------------------------------------------------------
@router.post("/channels/{channel_id}/test", status_code=204)
async def test_channel(
    channel_id: str,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    membership: Annotated[Membership, Depends(require_role(MembershipRole.ADMIN))],
):
    """Send a synthetic notification through the channel. Surfaces
    failures back to the caller as 4xx/5xx with a useful body — the
    whole point is to discover broken webhooks immediately rather
    than silently."""
    uid = parse_uuid(channel_id)
    channel = await _get_channel_for_org(uid, membership.org_id, db, with_preferences=False)

    payload = NotificationPayload(
        title="DPDP Scout test notification",
        summary="If you can read this, the channel is wired correctly.",
        details=[
            f"Channel: {channel.name}",
            f"Type: {channel.channel_type}",
        ],
        action_url=None,
        severity="info",
    )

    if channel.channel_type == ChannelType.SLACK:
        url = (channel.config or {}).get("webhook_url")
        if not url:
            raise HTTPException(status_code=400, detail="Slack channel has no webhook_url.")
        instance = SlackChannel(url)
    elif channel.channel_type == ChannelType.EMAIL:
        to = (channel.config or {}).get("to_address")
        if not to:
            raise HTTPException(status_code=400, detail="Email channel has no to_address.")
        instance = EmailChannel(to)
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported channel type: {channel.channel_type}")

    success = False
    error_detail: Optional[str] = None
    try:
        await instance.send(payload)
        success = True
    except httpx.HTTPStatusError as e:
        error_detail = _friendly_http_error(channel.channel_type, e)
    except Exception as e:
        error_detail = f"Test send failed: {type(e).__name__}: {e}"

    # Audit fires either way — both successes and failures are useful
    # signal in the audit trail.
    await record_audit(
        session=db,
        org_id=membership.org_id,
        actor_user_id=membership.user_id,
        event_category=AuditCategory.CHANNEL,
        event_type="channel.test_sent",
        resource_type="channel",
        resource_id=channel.id,
        metadata={
            "success": success,
            "channel_type": channel.channel_type,
            "error": error_detail,
        },
        request=request,
    )
    await db.commit()

    if not success:
        raise HTTPException(status_code=502, detail=error_detail)

    return None


def _friendly_http_error(channel_type: str, exc: httpx.HTTPStatusError) -> str:
    """Translate an HTTPStatusError into something an admin can act on.

    The most common smoke-test failure is a stale or wrong Slack
    webhook URL — Slack redirects (302 → docs page), which surfaces as
    a 3xx HTTPStatusError. The raw httpx message is verbose; the
    friendly version says exactly what's wrong.
    """
    status = exc.response.status_code
    if channel_type == ChannelType.SLACK:
        if 300 <= status < 400:
            return (
                "Slack rejected this webhook URL. Make sure it's an active "
                "'Incoming Webhook' integration URL from your Slack workspace "
                "(starts with https://hooks.slack.com/)."
            )
        if 400 <= status < 500:
            # Slack's body for client errors is short and useful, e.g.
            # "no_service" / "invalid_payload". Trim to a sentence so we
            # don't spray HTML/HTML-error pages onto the UI.
            short = (exc.response.text or "").strip()[:120]
            return (
                f"Slack returned {status}: {short!r}. "
                "Verify the webhook URL is current."
            )
    # Fallback for non-Slack and 5xx
    return f"Test send failed: HTTPStatusError ({status}): {exc}"
