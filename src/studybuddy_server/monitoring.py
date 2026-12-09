"""Error reporting: Sentry, for every process, when a DSN is set."""
from __future__ import annotations

import logging
import os
import re
from typing import Any

log = logging.getLogger(__name__)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def _scrub(value: Any) -> Any:
    """Every string in the event, with email addresses replaced."""
    if isinstance(value, str):
        return _EMAIL.sub("[email]", value)
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def _before_send(event: dict, hint: dict) -> dict:
    return _scrub(event)


def init_sentry() -> bool:
    """Start Sentry if SENTRY_DSN is set. Sentry's logging integration then
    sends every ERROR log line, log.exception included, as an event.

    Sentry's defaults attach each frame's local variables and the request
    body, which here hold tokens, keys and coursework; send_default_pii does
    not remove them. Both are off, and emails are scrubbed from what is left.
    A bad DSN is logged, never raised: monitoring must not stop the night."""
    dsn = os.environ.get("SENTRY_DSN")
    if not dsn:
        return False
    import sentry_sdk
    try:
        sentry_sdk.init(dsn=dsn, send_default_pii=False, traces_sample_rate=0,
                        include_local_variables=False, max_request_body_size="never",
                        before_send=_before_send, before_send_transaction=_before_send)
    except Exception:                                 # noqa: BLE001 - a monitoring setting, not the work
        log.warning("Sentry did not start; SENTRY_DSN is not a valid DSN")
        return False
    return True


PAGE_ERROR_KEYS = ("event_id", "timestamp", "level", "platform", "sdk", "release", "environment",
                   "logentry", "message", "fingerprint")


def _page_error_only(event: dict, hint: dict) -> dict:
    """What a page error may carry, and nothing a scope added on the way:
    the request, the user, breadcrumbs, contexts and extras are all left out,
    and so are a scope's attachments, which the client sends from the hint."""
    hint.pop("attachments", None)
    out = {k: event[k] for k in PAGE_ERROR_KEYS if k in event}
    out["tags"] = {"tab": (event.get("tags") or {}).get("tab", "-")}
    return out


def _at(value: int | None) -> str:
    return "?" if value is None else str(value)


def page_error(kind: str, source: str, line: int | None, col: int | None, tab: str) -> None:
    """A script error in a student's page, as its class and place only
    (decision 2026-10-07): Sentry turns a new one into the Plane card the
    fixer reads. Never the browser's message, the student or the request
    that carried the report. Nothing happens when Sentry is off, and a
    Sentry failure is logged, never raised: the report is already kept."""
    import sentry_sdk
    try:
        with sentry_sdk.new_scope() as scope:
            scope.set_tag("tab", tab or "-")
            scope.fingerprint = ["page-error", kind, source or "-", _at(line)]
            scope.add_event_processor(_page_error_only)
            sentry_sdk.capture_message(f"Page error: {kind} at {source or 'an unknown file'}:{_at(line)}:{_at(col)}",
                                       level="error")
    except Exception:                                 # noqa: BLE001 - a monitoring call, not the work
        log.warning("a page error was not sent to Sentry")
