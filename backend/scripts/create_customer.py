"""Create a customer: User + Organization + admin Membership.

Usage:
    python -m scripts.create_customer \\
        --email customer@acme.com \\
        --org-name "Acme Corp" \\
        --name "Jane Doe"

Optional:
    --password <pw>   Set initial password (otherwise prompted, no echo)
    --no-email        Don't send welcome email even if RESEND_API_KEY is set

Behavior:
  - Creates user as is_active=True, is_verified=True (closed beta — we
    trust who we onboard).
  - Inserts User + Organization + Membership(role=admin) atomically.
  - Sends a welcome email via the EmailSender abstraction (StubSender
    logs to stderr in dev when RESEND_API_KEY is unset).
  - Prints credentials to stdout when --no-email or when StubSender is
    in use, so the operator has the password to share out-of-band.

Idempotency:
  - Refuses to create a user whose email already exists.
  - Refuses to create an org whose name already exists.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import re
import sys
import uuid

from sqlalchemy import select

from app.config import settings
from app.db.session import async_session_factory
from app.email.sender import StubSender, get_email_sender
from app.email.templates import welcome_email
from app.models.membership import Membership, MembershipRole
from app.models.organization import Organization
from app.models.user import User

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--email", required=True, help="Customer email address")
    p.add_argument("--org-name", required=True, help="Organization name (must be unique)")
    p.add_argument("--name", default=None, help="Customer's display name (optional)")
    p.add_argument("--password", default=None, help="Initial password (prompts if omitted)")
    p.add_argument("--no-email", action="store_true", help="Skip the welcome email")
    return p.parse_args()


async def _create(args: argparse.Namespace, password: str) -> None:
    from fastapi_users.password import PasswordHelper

    helper = PasswordHelper()
    hashed = helper.hash(password)

    async with async_session_factory() as session:
        # Pre-checks
        existing_user = await session.scalar(
            select(User).where(User.email == args.email.lower())
        )
        if existing_user:
            print(f"ERROR: A user with email {args.email!r} already exists.", file=sys.stderr)
            sys.exit(2)

        existing_org = await session.scalar(
            select(Organization).where(Organization.name == args.org_name)
        )
        if existing_org:
            print(f"ERROR: An organization named {args.org_name!r} already exists.", file=sys.stderr)
            sys.exit(2)

        # Atomic insert
        user = User(
            id=uuid.uuid4(),
            email=args.email.lower(),
            hashed_password=hashed,
            is_active=True,
            is_superuser=False,
            is_verified=True,
            name=args.name,
        )
        org = Organization(name=args.org_name)
        session.add(user)
        session.add(org)
        await session.flush()  # get IDs without committing

        membership = Membership(
            user_id=user.id,
            org_id=org.id,
            role=MembershipRole.ADMIN.value,
        )
        session.add(membership)
        await session.commit()

        print(
            f"Created user {user.email} (id: {user.id})\n"
            f"        in org {org.name} (id: {org.id})\n"
            f"        with role {membership.role}"
        )

    # Send welcome email (after commit so a send-failure doesn't block creation)
    if not args.no_email:
        sender = get_email_sender()
        is_stub = isinstance(sender, StubSender)
        login_url = f"{settings.app_url}/login"
        # Only include the temp password in stub-mode emails (dev) — for real
        # email delivery, surface it on stdout instead so it's not in inbox.
        html, text = welcome_email(
            name=args.name,
            org_name=args.org_name,
            login_url=login_url,
            temp_password=password if is_stub else None,
        )
        await sender.send(
            to=args.email,
            subject=f"Welcome to DPDP Scout — {args.org_name}",
            html=html,
            text=text,
        )
        if not is_stub:
            print(
                f"\nWelcome email sent to {args.email}.\n"
                f"Share this initial password out-of-band: {password}"
            )


def main() -> None:
    args = _parse_args()
    if not _EMAIL_RE.match(args.email):
        print(f"ERROR: {args.email!r} is not a valid email.", file=sys.stderr)
        sys.exit(2)
    if not args.org_name.strip():
        print("ERROR: --org-name cannot be empty.", file=sys.stderr)
        sys.exit(2)

    password = args.password or getpass.getpass("Initial password: ")
    if len(password) < 8:
        print("ERROR: password must be at least 8 characters.", file=sys.stderr)
        sys.exit(2)

    asyncio.run(_create(args, password))


if __name__ == "__main__":
    main()
