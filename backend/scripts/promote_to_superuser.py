"""Set is_superuser=True on a user, by email.

Usage:
    python -m scripts.promote_to_superuser --email founder@example.com

Useful for granting yourself superuser access without hand-editing the
DB. Prompts for confirmation before mutating; on success, prints an
audit line to stdout (operator + host + UTC timestamp) so the elevation
is at least traceable in shell history / log capture until a real
audit_events table lands.

Idempotent — safe to re-run; if the user is already a superuser the
script no-ops without prompting.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import socket
import sys
from datetime import datetime, timezone

from sqlalchemy import select

from app.db.session import async_session_factory
from app.models.user import User


async def _promote(email: str) -> None:
    async with async_session_factory() as session:
        user = await session.scalar(
            select(User).where(User.email == email.lower())
        )
        if not user:
            print(f"ERROR: no user with email {email!r}.", file=sys.stderr)
            sys.exit(2)
        if user.is_superuser:
            print(f"User {user.email} is already a superuser. No-op.")
            return

        confirm = input(
            f"Promote {user.email} to superuser? "
            "This grants full administrative access. Type 'yes' to confirm: "
        )
        if confirm.strip() != "yes":
            print("Aborted.")
            sys.exit(0)

        user.is_superuser = True
        await session.commit()
        ts = datetime.now(timezone.utc).isoformat()
        operator = os.getenv("USER", "unknown")
        host = socket.gethostname()
        print(
            f"PROMOTED: {user.email} (id={user.id}) superuser=True "
            f"at {ts} by user={operator}@{host}"
        )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--email", required=True)
    args = p.parse_args()
    asyncio.run(_promote(args.email))


if __name__ == "__main__":
    main()
