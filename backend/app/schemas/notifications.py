"""Pydantic schemas for the notifications API.

Two-layer config validation:
  - The ChannelCreateRequest model_validator instantiates the type-
    specific config schema (SlackChannelConfig / EmailChannelConfig)
    so we get a clean 422 on bad webhook URLs / email addresses.
  - The DB CHECK constraint on channel_type is the second layer.

For pulling channel records back to the frontend we MASK the slack
webhook_url to avoid spilling secrets onto the wire on every page
load. The full URL is only returned on the create response (so the
admin can copy it back into the form when editing).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    HttpUrl,
    model_validator,
)

from app.models.notification_channel import ChannelType
from app.models.notification_preference import EventType


# ---------------------------------------------------------------------------
# Per-channel-type config models (used internally for validation; not
# exposed as endpoints — the API takes a free-form dict and we route to
# the right validator based on channel_type).
# ---------------------------------------------------------------------------
class SlackChannelConfig(BaseModel):
    webhook_url: HttpUrl


class EmailChannelConfig(BaseModel):
    to_address: EmailStr
    cc: Optional[list[EmailStr]] = None


def _validate_channel_config(channel_type: ChannelType, config: dict[str, Any]) -> None:
    """Raises ValidationError (caught + re-raised as 422) on bad config."""
    if channel_type == ChannelType.SLACK:
        SlackChannelConfig.model_validate(config)
    elif channel_type == ChannelType.EMAIL:
        EmailChannelConfig.model_validate(config)


# ---------------------------------------------------------------------------
# Channel CRUD
# ---------------------------------------------------------------------------
class ChannelCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    channel_type: ChannelType
    config: dict[str, Any]
    is_enabled: bool = True

    @model_validator(mode="after")
    def _validate_config_against_type(self):
        _validate_channel_config(self.channel_type, self.config)
        return self


class ChannelUpdateRequest(BaseModel):
    """Partial update. channel_type is intentionally absent — to switch
    types, soft-delete and re-create. Avoids invalid (channel_type,
    config) combinations during edit."""
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    config: Optional[dict[str, Any]] = None
    is_enabled: Optional[bool] = None


# ---------------------------------------------------------------------------
# Preference upsert
# ---------------------------------------------------------------------------
class PreferenceUpsertRequest(BaseModel):
    is_enabled: bool
    config: dict[str, Any] = Field(default_factory=dict)


class PreferenceResponse(BaseModel):
    event_type: EventType
    is_enabled: bool
    config: dict[str, Any]

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Channel response — webhook_url masked (see module docstring)
# ---------------------------------------------------------------------------
class ChannelResponse(BaseModel):
    id: UUID
    name: str
    channel_type: ChannelType
    config: dict[str, Any]
    is_enabled: bool
    preferences: list[PreferenceResponse]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


def mask_channel_config(channel_type: str, config: dict[str, Any]) -> dict[str, Any]:
    """Strip secrets from a channel's config before returning to the API.

    Slack webhook URLs end in a per-channel secret token; we keep the
    https://hooks.slack.com/services/T... prefix for human recognition
    and mask the trailing token. Email addresses aren't secret in the
    same way — return as-is.
    """
    if channel_type == ChannelType.SLACK and "webhook_url" in config:
        url = str(config["webhook_url"])
        # Slack URLs are ~https://hooks.slack.com/services/T.../B.../<token>~
        # — keep the path prefix, mask the final token.
        parts = url.rsplit("/", 1)
        masked = parts[0] + "/****" if len(parts) == 2 else "****"
        return {**config, "webhook_url": masked}
    return dict(config)
