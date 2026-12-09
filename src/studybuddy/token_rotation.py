"""Renew the Canvas personal access token before it expires.

Canvas caps a student's token at 120 days and requires an expiry, and an
expired token cannot mint its successor. So the daily sweep runs this first:
find our own token in the account's token list, and when it has seven days or
fewer left, create a new one, prove it works, swap it into .env, and delete
the old one. Any failure leaves .env untouched and the sweep carries on with
the old token. See decisions/2026-09-05-coast-renews-its-own-canvas-token.md.

Token values never reach stdout or a log.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import requests

from studybuddy.config import Settings

ROTATE_WITHIN_DAYS = 7
# Canvas's own ceiling is 120 days, but an instance can set a lower one:
# Yeshiva's refuses "more than 90 days in the future" (probed 2026-09-05,
# HTTP 400 at 91 and 119, 200 at 90). One day under the cap keeps a
# clock-skewed server from refusing the request.
NEW_TOKEN_DAYS = 89

# http(method, url, token, json) -> (status_code, parsed body or None)
Http = Callable[[str, str, str, Any], tuple[int, Any]]


class TokenRotationError(RuntimeError):
    """Rotation cannot proceed safely. The message never contains a token."""


def requests_http(method: str, url: str, token: str, json: Any = None) -> tuple[int, Any]:
    resp = requests.request(
        method, url, json=json, timeout=30,
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/json+canvas-string-ids"},
    )
    try:
        body = resp.json() if resp.content else None
    except ValueError:
        body = None
    return resp.status_code, body


def find_own_token(listing: list[dict], current_token: str) -> dict:
    """The listing shows only a prefix of each token (``1721~2chQZ...``).

    Exactly one active entry must match ours; otherwise refuse, because a
    wrong pick would delete a token that is not ours.
    """
    matches = []
    for entry in listing:
        if entry.get("workflow_state", "active") != "active":
            continue
        hint = str(entry.get("visible_token") or "").removesuffix("...")
        if hint and current_token.startswith(hint):
            matches.append(entry)
    if len(matches) != 1:
        raise TokenRotationError(
            f"{len(matches)} active tokens match the one in .env; need exactly one"
        )
    return matches[0]


def needs_rotation(expires_at: str | None, now: datetime,
                   threshold_days: int = ROTATE_WITHIN_DAYS) -> bool:
    if not expires_at:
        return False
    expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    return expiry - now <= timedelta(days=threshold_days)


def rewrite_env_token(env_path: Path, new_token: str) -> None:
    """Replace the CANVAS_TOKEN line (or append one), atomically, mode 600."""
    text = env_path.read_text() if env_path.exists() else ""
    line = "CANVAS_TOKEN=" + new_token
    text, n = re.subn(r"^CANVAS_TOKEN=.*$", lambda _: line, text, flags=re.M)
    if not n:
        text = text.rstrip("\n") + "\n" + line + "\n"
    fd, tmp = tempfile.mkstemp(dir=env_path.parent, prefix=".env.")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, env_path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_status(path: Path | None, now: datetime, expires_at: str | None,
                 error: str | None, unreachable: str | None = None) -> None:
    """What the dashboard reads: when we last looked, when the token dies,
    why renewal failed if it did, and whether Canvas could be reached at all.
    Never the token itself."""
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"checked_at": now.isoformat(), "expires_at": expires_at,
                                "error": error, "unreachable": unreachable},
                               indent=1) + "\n")


def prior_expiry(path: Path | None) -> str | None:
    """The expiry the last sweep recorded, so an offline sweep does not
    forget when the token dies."""
    try:
        return json.loads(path.read_text()).get("expires_at") if path else None
    except (OSError, ValueError):
        return None


def rotate(http: Http, settings: Settings, env_path: Path,
           now: datetime | None = None, out: Callable[[str], None] = print,
           status_path: Path | None = None) -> int:
    """Exit code 0 when nothing needed doing or the swap landed, 1 otherwise."""
    now = now or datetime.now(timezone.utc)
    base = settings.canvas_base_url.rstrip("/")
    old = settings.canvas_token
    expires_at: str | None = None
    try:
        status, listing = http("GET", f"{base}/api/v1/users/self/user_generated_tokens", old, None)
        if status != 200 or not isinstance(listing, list):
            raise TokenRotationError(f"token list returned {status}")
        mine = find_own_token(listing, old)
        expires_at = mine.get("expires_at")
        if not needs_rotation(expires_at, now):
            out(f"canvas token expires {expires_at[:10]}")
            write_status(status_path, now, expires_at, None)
            return 0

        expiry = (now + timedelta(days=NEW_TOKEN_DAYS)).isoformat()
        status, made = http(
            "POST", f"{base}/api/v1/users/self/tokens", old,
            {"token": {"purpose": f"StudyBuddy, rotated on {now:%Y-%m-%d}", "expires_at": expiry}},
        )
        if status != 200 or not isinstance(made, dict) or not made.get("visible_token"):
            raise TokenRotationError(f"token create returned {status}")
        new = str(made["visible_token"])
        new_id = made.get("id")

        status, _ = http("GET", f"{base}/api/v1/users/self", new, None)
        if status != 200:
            http("DELETE", f"{base}/api/v1/users/self/tokens/{new_id}", old, None)
            raise TokenRotationError(f"new token failed verification ({status}); it was deleted")

        rewrite_env_token(env_path, new)
        out(f"canvas token renewed; the new one expires {expiry[:10]}")
        write_status(status_path, now, expiry, None)
        old_expires, expires_at = expires_at, expiry

        status, _ = http("DELETE", f"{base}/api/v1/users/self/tokens/{mine.get('id')}", new, None)
        if status != 200:
            out(f"WARNING: old canvas token could not be deleted ({status}); "
                f"it expires on its own on {str(old_expires)[:10]}")
        return 0
    except (requests.ConnectionError, requests.Timeout) as exc:
        # DNS, the network, or a Canvas that hangs: not the token. Nothing
        # here means it is dead.
        reason = f"{type(exc).__name__}: {exc}"
        out(f"WARNING: canvas unreachable, token not checked: {reason}")
        write_status(status_path, now, expires_at or prior_expiry(status_path), None,
                     unreachable=reason)
        return 1
    except Exception as exc:  # noqa: BLE001 - report, never crash the sweep
        reason = f"{type(exc).__name__}: {exc}"
        out(f"WARNING: canvas token rotation failed: {reason}")
        write_status(status_path, now, expires_at, reason)
        return 1
