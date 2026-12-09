"""Server-side PostHog events (G5 metric work).

The dashboard's session replay is set up on the page (app.py, static/replay.js).
This is the one place StudyBuddy fires an event from the server, so the hours-saved
check-in is counted where the rest of the product analytics live. With no
STUDYBUDDY_POSTHOG_KEY nothing is sent, so tests and local runs capture nothing,
the same way the Plane copy and Resend do. A failure is logged with its kind
and status, never the key and never a word the student wrote.

The distinct id the caller passes is the student's StudyBuddy id, the same handle the
dashboard's session replay identifies them by (static/replay.js), so an event
joins the student's product activity in PostHog; it is never their email. (The
Plane copies cut it to eight, decision 2026-09-28, but PostHog already holds the
full id from replay, so the check-in event matches that to join rather than fork
a second person.)
"""
from __future__ import annotations

import logging

import httpx

log = logging.getLogger(__name__)
TIMEOUT = 5


def capture(settings, distinct_id: str, event: str, properties: dict | None = None, post=httpx.post) -> None:
    key = getattr(settings, "posthog_key", "") or ""
    if not key:
        return
    host = (getattr(settings, "posthog_host", "") or "https://us.i.posthog.com").rstrip("/")
    try:
        r = post(f"{host}/capture/",
                 json={"api_key": key, "event": event, "distinct_id": distinct_id,
                       "properties": {**(properties or {}), "$lib": "studybuddy-server"}},
                 timeout=TIMEOUT)
        if r.status_code >= 300:
            log.warning("PostHog refused an event: HTTP %s", r.status_code)
    except Exception as e:                            # noqa: BLE001 - a bad host is InvalidURL, not HTTPError
        log.warning("could not send a PostHog event: %s", type(e).__name__)
