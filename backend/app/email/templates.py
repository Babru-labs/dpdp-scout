"""Inline HTML + text templates for transactional email.

Kept as plain string templates — Jinja would be overkill for two emails.
If this file grows past ~5 templates, switch to Jinja and a templates/ dir.
"""
from __future__ import annotations


def password_reset_email(name: str | None, reset_url: str) -> tuple[str, str]:
    """Returns (html, text) for the password reset email."""
    greeting = f"Hi {name}," if name else "Hi,"
    html = f"""\
<div style="font-family: sans-serif; max-width: 480px; margin: 0 auto;">
  <h2>Reset your DPDP Scout password</h2>
  <p>{greeting}</p>
  <p>You requested a password reset. Click the button below to set a new password:</p>
  <p>
    <a href="{reset_url}"
       style="display: inline-block; padding: 10px 20px;
              background: #0f172a; color: white; text-decoration: none;
              border-radius: 6px;">Reset password</a>
  </p>
  <p style="color: #64748b; font-size: 14px;">
    This link expires in 1 hour. If you didn't request this, ignore this email.
  </p>
</div>
"""
    text = f"""{greeting}

You requested a password reset for DPDP Scout. Open this link to set a new password:

{reset_url}

This link expires in 1 hour. If you didn't request this, ignore this email.
"""
    return html, text
