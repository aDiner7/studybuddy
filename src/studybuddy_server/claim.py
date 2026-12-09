"""A held payment handed to the account it was for (hosted-behavior §11).

    python -m studybuddy_server.claim <email on the card> <email the student signs in with>

The trial's first payment was held under the Gmail on the card while the
student signed in with the school address. This is the claim sign-in
would have made had the addresses matched: every payment held under the
first email becomes the second's, through `record_payment`, and the
Stripe customer is linked so the renewals need nobody.
"""
from __future__ import annotations

import argparse
import sys

from sqlalchemy import Engine, text

from studybuddy_server import billing
from studybuddy_server.db import billing_engine, shared_scope


def main(argv: list[str] | None = None, engine: Engine | None = None) -> int:
    ap = argparse.ArgumentParser(description="Hand a held payment to a named account.")
    ap.add_argument("held_email", help="the email Stripe has for the payment")
    ap.add_argument("account_email", help="the email the student signs in with")
    args = ap.parse_args(argv)
    engine = engine or billing_engine()
    with shared_scope(engine) as c:
        student = c.execute(text("SELECT student_by_email(:e)"), {"e": args.account_email.strip()}).scalar()
    if student is None:
        print(f"no account has signed in as {args.account_email}", file=sys.stderr)
        return 1
    n = billing.claim_held(engine, student, args.held_email)
    print(f"claimed {n} for {args.account_email} student={student}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
