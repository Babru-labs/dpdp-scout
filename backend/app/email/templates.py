"""Inline HTML + text templates for transactional email.

Kept as plain string templates — Jinja would be overkill for two emails.
If this file grows past ~5 templates, switch to Jinja and a templates/ dir.
"""
from __future__ import annotations


def welcome_email(
    name: str | None,
    org_name: str,
    login_url: str,
    temp_password: str | None,
) -> tuple[str, str]:
    """Welcome email for closed-beta customer onboarding.

    If temp_password is supplied, includes it (initial password set by the
    operator running create_customer.py). Otherwise tells the recipient to
    use the password the founder shared out-of-band.
    """
    greeting = f"Hi {name}," if name else "Hi,"
    creds_block_html = (
        f'<p>Your initial password: <code style="background:#f1f5f9;padding:2px 6px;'
        f'border-radius:4px;">{temp_password}</code></p>'
        f'<p style="color:#64748b;font-size:14px;">Please change it after first login.</p>'
        if temp_password
        else "<p>Use the password your administrator shared with you.</p>"
    )
    creds_block_text = (
        f"\nYour initial password: {temp_password}\nPlease change it after first login.\n"
        if temp_password
        else "\nUse the password your administrator shared with you.\n"
    )
    html = f"""\
<div style="font-family: sans-serif; max-width: 480px; margin: 0 auto;">
  <h2>Welcome to DPDP Scout</h2>
  <p>{greeting}</p>
  <p>You've been added to the <strong>{org_name}</strong> workspace.</p>
  {creds_block_html}
  <p>
    <a href="{login_url}"
       style="display: inline-block; padding: 10px 20px;
              background: #0f172a; color: white; text-decoration: none;
              border-radius: 6px;">Sign in</a>
  </p>
  <p style="color: #64748b; font-size: 14px;">
    DPDP Scout helps Indian tech companies discover personal data,
    assess gaps against the DPDP Act 2023, and produce evidence-grade
    compliance reports.
  </p>
</div>
"""
    text = f"""{greeting}

You've been added to the {org_name} workspace on DPDP Scout.
{creds_block_text}
Sign in: {login_url}
"""
    return html, text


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
