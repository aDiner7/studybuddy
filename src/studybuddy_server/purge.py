"""Delete every account but one (decision 2026-10-03, the old path shelved).

    python -m studybuddy_server.purge --keep <email>          # lists what it would delete
    python -m studybuddy_server.purge --keep <email> --yes    # deletes

The kept account must be an admin (STUDYBUDDY_ADMIN_EMAILS), so a typo cannot keep
the wrong one. Each account goes the way the admin page deletes one: its Stripe
subscriptions cancelled first, now and with no refund, then account.delete_account
(Canvas token, Google, connector grants, the rows). An account with a Stripe
customer and no Stripe key is left alone and named, never deleted while it may
still be charged.
"""
from __future__ import annotations

import argparse
import sys
import uuid
from typing import Any, Callable

from sqlalchemy import Engine, text

from studybuddy_server import account, billing, stripe_api
from studybuddy_server.crypto import MasterKeys


def plan(owner: Engine, keep: str) -> list[dict]:
    """Every account that is not deleted, but the one kept, oldest first."""
    with owner.begin() as c:
        rows = c.execute(text("SELECT id, email, state FROM students WHERE state <> 'deleted' ORDER BY created_at")).mappings()
        return [dict(r) for r in rows if r["email"].lower() != keep.lower()]


def run(app: Engine, billing_db: Engine | None, keys: MasterKeys, stripe: Any, accounts: list[dict],
        say: Callable[[str], None] = print, **revoke: Any) -> int:
    """Delete each account; how many went. `revoke` is passed to delete_account (tests fake the outside)."""
    gone = 0
    for a in accounts:
        sid = uuid.UUID(str(a["id"]))
        customers = billing.student_customers(billing_db, sid) if billing_db is not None else []
        if customers and stripe is None:
            say(f"kept {a['email']}: a Stripe customer and no Stripe key; cancel by hand, then run again")
            continue
        cancelled = 0
        try:
            for customer in customers:
                for subscription in stripe.live_subscriptions(customer):
                    stripe.cancel(subscription)
                    cancelled += 1
        except stripe_api.StripeError as exc:
            say(f"kept {a['email']}: Stripe refused ({exc})")
            continue
        done = account.delete_account(app, keys, sid, **revoke)
        gone += done["deleted"]
        say(f"{'deleted' if done['deleted'] else 'NOT deleted'} {a['email']}: {cancelled} subscription(s) cancelled, "
            f"canvas {done['canvas']}, google {done['google']}, {done['connector']} grant(s)")
    return gone


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Delete every account but one admin's.")
    ap.add_argument("--keep", required=True, help="the admin email to keep")
    ap.add_argument("--yes", action="store_true", help="delete; without it, only list")
    args = ap.parse_args(argv)
    from studybuddy_server.db import app_engine, billing_engine, migrate_engine
    from studybuddy_server.settings import ServerSettings
    s = ServerSettings.from_env()
    if args.keep.lower() not in s.admin_emails:
        print(f"{args.keep} is not in STUDYBUDDY_ADMIN_EMAILS; nothing done", file=sys.stderr)
        return 2
    owner = migrate_engine()
    with owner.begin() as c:
        if not c.execute(text("SELECT 1 FROM students WHERE lower(email) = lower(:e) AND state <> 'deleted'"),
                         {"e": args.keep}).scalar():
            print(f"no live account for {args.keep}; nothing done", file=sys.stderr)
            return 2
    accounts = plan(owner, args.keep)
    for a in accounts:
        print(f"{'delete' if args.yes else 'would delete'} {a['email']} ({a['state']})")
    print(f"{len(accounts)} account(s); {args.keep} is kept")
    if not args.yes:
        return 0
    stripe = stripe_api.Stripe(s.stripe_api_key) if s.stripe_api_key else None
    gone = run(app_engine(), billing_engine(), s.master_keys, stripe, accounts)
    print(f"{gone} of {len(accounts)} deleted")
    return 0 if gone == len(accounts) else 1


if __name__ == "__main__":
    sys.exit(main())
