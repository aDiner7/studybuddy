"""Report course news that arrived by school mail since the last run.

    PYTHONPATH=src python scripts/mail_watch.py            # report + save state
    PYTHONPATH=src python scripts/mail_watch.py --dry-run  # report, do not save

Exit codes: 0 = nothing new, 10 = news found, 1 = error -- same contract as
canvas_watch.py, so run-calendar-fill.sh treats them alike.

This REPORTS and does not act. It will not move a calendar event or change a
deadline off the back of an email: a misread message silently rewriting the
schedule is exactly the failure this tool exists to prevent. Ari reads the
line and decides.
"""
from __future__ import annotations

import os
from datetime import datetime
import sys

from studybuddy.platform import notify
from studybuddy.mail import (
    course_mail_query, fetch_recent, load_seen, mail_service, new_items, save_seen,
    write_digest,
)




def main() -> int:
    credentials = os.environ.get("GOOGLE_CREDENTIALS_PATH", "./credentials.json")
    token = os.environ.get("GOOGLE_SCHOOL_TOKEN_PATH", "./token-school.json")

    if not os.path.exists(token):
        print("no school mail token -- run scripts/school_mail_auth.py once")
        return 0

    try:
        service = mail_service(credentials, token)
        items = fetch_recent(service, course_mail_query(days=14))
    except Exception as exc:                  # noqa: BLE001 - report, don't crash the job
        print(f"mail watch FAILED: {type(exc).__name__}: {exc}")
        return 1

    seen = load_seen()
    # Bank EVERYTHING fetched, not just what is new: the dashboard shows the
    # state of the inbox, and a panel that empties itself once a message has
    # been seen once would be blank most of the time.
    write_digest(items, datetime.now().strftime("%Y-%m-%d %H:%M"))

    fresh = new_items(items, seen)

    if not fresh:
        print(f"no new course mail ({len(items)} recent message(s) checked)")
    for item in fresh:
        print(f"  [{item.category}] {item.subject}")
        print(f"      from {item.sender} · {item.received}")

    if "--dry-run" not in sys.argv:
        save_seen(seen | {i.message_id for i in fresh})

    if fresh and "--notify" in sys.argv:
        headline = (fresh[0].subject if len(fresh) == 1
                    else f"{len(fresh)} course emails need a look")
        notify("Canvas Agent — school mail", headline)
    return 10 if fresh else 0


if __name__ == "__main__":
    raise SystemExit(main())
