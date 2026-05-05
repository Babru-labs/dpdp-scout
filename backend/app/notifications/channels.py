"""Channel abstraction — Slack (incoming webhook) + Email (Resend).

`NotificationPayload` is the render-ready intermediate format every
event builder produces; channels know how to translate that into their
wire format. Adding a new channel type later (Discord, MS Teams,
generic webhook) means subclassing `Channel` and a registry update
in `dispatch._instantiate_channel`.

Channels MUST never block longer than
`settings.notification_dispatch_timeout_seconds` — dispatch wraps
every send in a timeout via httpx / asyncio.wait_for.
"""
from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

import httpx

from app.config import settings
from app.email.sender import EmailSender, get_email_sender

logger = logging.getLogger(__name__)


@dataclass
class NotificationPayload:
    """Render-ready notification.

    `severity` is consumed by SlackChannel to pick the attachment
    color and button style; email rendering ignores it for now.
    Values: 'info' | 'warning' | 'critical'.
    """
    title: str
    summary: str
    details: list[str] = field(default_factory=list)
    action_url: Optional[str] = None
    severity: str = "info"


class Channel(ABC):
    @abstractmethod
    async def send(self, payload: NotificationPayload) -> None: ...


# ---------------------------------------------------------------------------
# Slack
# ---------------------------------------------------------------------------
_SLACK_COLORS = {
    "info":     "#36a64f",
    "warning":  "#ff9900",
    "critical": "#dc2626",
}


class SlackChannel(Channel):
    """Posts a Block Kit message to an incoming webhook URL."""

    def __init__(self, webhook_url: str):
        self._webhook_url = webhook_url

    async def send(self, payload: NotificationPayload) -> None:
        body = {
            "attachments": [
                {
                    "color": _SLACK_COLORS.get(payload.severity, "#6b7280"),
                    "blocks": self._build_blocks(payload),
                }
            ]
        }
        async with httpx.AsyncClient(
            timeout=settings.notification_dispatch_timeout_seconds,
        ) as client:
            response = await client.post(self._webhook_url, json=body)
            response.raise_for_status()

    def _build_blocks(self, payload: NotificationPayload) -> list[dict]:
        blocks: list[dict] = [
            {
                "type": "header",
                "text": {"type": "plain_text", "text": payload.title},
            },
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": payload.summary},
            },
        ]
        if payload.details:
            detail_text = "\n".join(f"• {d}" for d in payload.details)
            blocks.append({
                "type": "section",
                "text": {"type": "mrkdwn", "text": detail_text},
            })
        if payload.action_url:
            blocks.append({
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "View scan"},
                        "url": payload.action_url,
                        "style": "danger" if payload.severity == "critical" else "primary",
                    }
                ],
            })
        return blocks


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------
class EmailChannel(Channel):
    """Sends a notification email via the existing EmailSender abstraction
    (Resend in prod, StubSender in dev/tests)."""

    def __init__(self, to_address: str, sender: Optional[EmailSender] = None):
        self._to = to_address
        self._sender = sender or get_email_sender()

    async def send(self, payload: NotificationPayload) -> None:
        html, text = self._render(payload)
        subject = f"[DPDP Scout] {payload.title}"
        # Wrap in wait_for so a stuck Resend send doesn't outlive the
        # configured dispatch timeout. SMTP / API hangs are the most
        # common silent failure mode for transactional email.
        await asyncio.wait_for(
            self._sender.send(self._to, subject, html, text),
            timeout=settings.notification_dispatch_timeout_seconds,
        )

    def _render(self, payload: NotificationPayload) -> tuple[str, str]:
        # Inline-CSS, max-width 480px, brand-consistent with welcome_email.
        # No remote assets — image-blockers everywhere.
        details_html = ""
        if payload.details:
            items = "".join(
                f"<li style='margin:4px 0;color:#444;font-size:13px;'>{_html_escape(d)}</li>"
                for d in payload.details
            )
            details_html = f"<ul style='padding-left:18px;margin:12px 0;'>{items}</ul>"

        action_html = ""
        if payload.action_url:
            action_html = (
                f"<p style='margin:18px 0;'>"
                f"<a href='{payload.action_url}' "
                f"style='display:inline-block;padding:8px 14px;background:#111;"
                f"color:#fff;text-decoration:none;border-radius:4px;font-size:13px;'>"
                f"View scan</a></p>"
            )

        html = (
            "<div style='font-family:-apple-system,BlinkMacSystemFont,sans-serif;"
            "max-width:480px;color:#222;'>"
            f"<h2 style='font-size:16px;margin:0 0 8px;'>{_html_escape(payload.title)}</h2>"
            f"<p style='margin:0 0 8px;color:#444;font-size:14px;'>"
            f"{_html_escape(payload.summary)}</p>"
            f"{details_html}{action_html}"
            "<p style='margin:18px 0 0;font-size:11px;color:#888;'>"
            "Sent by DPDP Scout. Manage notifications in workspace settings."
            "</p></div>"
        )

        text_lines = [payload.title, "", payload.summary]
        if payload.details:
            text_lines.append("")
            text_lines.extend(f"- {d}" for d in payload.details)
        if payload.action_url:
            text_lines.append("")
            text_lines.append(f"View scan: {payload.action_url}")
        text_lines.append("")
        text_lines.append("Sent by DPDP Scout.")
        text = "\n".join(text_lines)

        return html, text


def _html_escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
