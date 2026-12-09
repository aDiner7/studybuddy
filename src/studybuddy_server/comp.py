"""An account activated by Ari rather than by Stripe (hosted-behavior §11).

    python -m studybuddy_server.comp <email> [--until YYYY-MM-DD]

The comp goes through the same door as a payment, `record_payment`, as a
$0 entry with product `comp`, so the account's state and expiry move the
one way they can. Without --until the expiry is a month from today, what
a payment would buy. The same email and date twice is one row; a later
date extends the expiry.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from studybuddy_server import billing
from studybuddy_server.db import billing_engine


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Activate an account without a payment.")
    ap.add_argument("email")
    ap.add_argument("--until", type=date.fromisoformat, help="expiry date; default a month from today")
    args = ap.parse_args(argv)
    until = args.until or billing.month_from()
    try:
        out = billing.comp(billing_engine(), args.email, until)
    except LookupError as exc:
        print(exc, file=sys.stderr)
        return 1
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(f"{out.kind}: {args.email} student={out.student_id} requested until {out.expires_on} "
          "(an existing later expiry stands)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
