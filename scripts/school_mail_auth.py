"""Authorise read-only access to YU student mail, then show what it can see.

    PYTHONPATH=src python scripts/school_mail_auth.py

Opens a consent window ONCE. Sign in as the SCHOOL account (SCHOOL_EMAIL in
.env, an @mail.yu.edu address) -- NOT the personal Gmail. The grant is gmail.readonly and is stored in token-school.json, separate
from the calendar's token.json so neither can do the other's job.

If YU's Workspace admin blocks third-party apps, consent fails here with
admin_policy_enforced and mail is simply not available to the tool.
"""
from __future__ import annotations

import os
import sys

from studybuddy.config import Settings
from studybuddy.mail import (DEFAULT_TOKEN_PATH, course_mail_query, mail_service,
                        school_address)


def main() -> int:
    Settings.load()
    creds = os.getenv("GOOGLE_CREDENTIALS_PATH", "./credentials.json")
    token = os.getenv("GOOGLE_SCHOOL_TOKEN_PATH", DEFAULT_TOKEN_PATH)

    who = school_address() or "your @mail.yu.edu address"
    print(f"A browser will open. Sign in as {who} (the SCHOOL account).")
    try:
        svc = mail_service(creds, token)
    except FileNotFoundError as exc:
        raise SystemExit(str(exc))

    profile = svc.users().getProfile(userId="me").execute()
    address = profile.get("emailAddress")
    print(f"\nauthorised as: {address}")
    if address and not address.endswith("yu.edu"):
        print("WARNING: that is not the school account. Delete "
              f"{token} and re-run, signing in as {who}.")

    query = course_mail_query(days=60)
    print(f"query: {query}")
    res = svc.users().messages().list(userId="me", q=query, maxResults=10).execute()
    ids = [m["id"] for m in res.get("messages", [])]
    print(f"YU messages in the last 60 days: {len(ids)}\n")
    for mid in ids:
        m = svc.users().messages().get(
            userId="me", id=mid, format="metadata",
            metadataHeaders=["From", "Subject", "Date"],
        ).execute()
        h = {x["name"]: x["value"] for x in m["payload"].get("headers", [])}
        print(f"  {h.get('Date','')[:16]}  {h.get('From','')[:38]:<38} {h.get('Subject','')[:44]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
