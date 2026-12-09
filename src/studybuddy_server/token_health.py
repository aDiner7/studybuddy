"""Nightly step 1 (hosted-behavior §4): Canvas token health.

The same rule as the local build's token_rotation: read our own token's
expiry from the account's token list, and with seven days or fewer left
mint a successor for 89 days, prove it, swap it, delete the old one. Here
the swap is the encrypted column rather than .env, and the proof also
checks the new token answers /users/self with the account's own Canvas
user id. Any failure leaves the stored token untouched and is reported
as a note; token values never reach a log or a run row.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import Engine, text

from studybuddy.token_rotation import (NEW_TOKEN_DAYS, Http, TokenRotationError, find_own_token,
                                  needs_rotation, requests_http)
from studybuddy_server.crypto import MasterKeys, decrypt, encrypt, token_context
from studybuddy_server.db import student_scope


# Canvas names its lifetime cap in a refusal: "more than 90 days in the future" (Yeshiva, probed 2026-09-05; see
# studybuddy.token_rotation.NEW_TOKEN_DAYS). Only that wording earns a second ask; any other refusal is reported as is.
CAP = re.compile(r"more than (\d+) days")
TOKEN_SHAPE = re.compile(r"\d+~\w+")


def refusal(body) -> str:
    """Canvas's reason for a refused request, from whichever error shape it sent, for a run note: never a token,
    never long. "" when the body says nothing readable."""
    if not isinstance(body, dict):
        return ""
    errors, said = body.get("errors"), []
    if isinstance(errors, dict):
        errors = [e for v in errors.values() for e in (v if isinstance(v, list) else [v])]
    for e in errors if isinstance(errors, list) else []:
        said.append(e.get("message") if isinstance(e, dict) else e)
    if not said and body.get("message"):
        said.append(body["message"])
    text_ = "; ".join(str(m).strip() for m in said if m)
    return TOKEN_SHAPE.sub("[token]", text_)[:160]


def _create(http: Http, base: str, old: str, now: datetime, days: int) -> tuple[int, object]:
    expiry = (now + timedelta(days=days)).isoformat()
    return http("POST", f"{base}/api/v1/users/self/tokens", old,
                {"token": {"purpose": f"StudyBuddy, rotated on {now:%Y-%m-%d}", "expires_at": expiry}})


# A token about to lapse, or one Canvas refused since it was stored (2026-11-22: YU refused renewals, tokens lapsed
# and nobody was told). Two columns for a statement bound to :s, so whoami and the setup page add no query. A run
# counts when it finished after the token was stored (canvas_token_at, 0188), so one that renewed and was then
# refused counts, and a Google reconnect hides nothing (Codex gate pass 1).
LAPSE_SQL = ("(SELECT canvas_expires_on FROM student_secrets WHERE student_id = :s) AS token_expires, "
             "COALESCE((SELECT r.error LIKE 'CanvasAuthError%' FROM runs r WHERE r.student_id = :s "
             # Only a good night or a refusal says anything about the token: a timeout after a refusal clears
             # nothing (Codex gate pass 3).
             "AND r.kind <> 'connector' AND (r.status = 'ok' OR r.error LIKE 'CanvasAuthError%') AND r.finished_at > "
             "(SELECT coalesce(canvas_token_at, '-infinity') FROM student_secrets WHERE student_id = :s) "
             "ORDER BY r.finished_at DESC LIMIT 1), false) AS token_refused")
# Renewal tries from 7 days out (studybuddy.token_rotation.ROTATE_WITHIN_DAYS); the student is told only after it has had at
# least one night to try, so a token renewal is about to replace is never sent their way (train 98 review).
LAPSE_DAYS = 5


def lapsing(expires_on, refused: bool, today) -> bool:
    return bool(refused) or (expires_on is not None and (expires_on - today).days <= LAPSE_DAYS)


@dataclass(frozen=True)
class TokenStatus:
    expires_on: str | None       # ISO date, when Canvas told us
    renewed: bool
    note: str | None = None      # what the student sees on the Now tab


def check_and_renew(engine: Engine, keys: MasterKeys, student_id: uuid.UUID,
                    http: Http = requests_http, now: datetime | None = None) -> TokenStatus:
    now = now or datetime.now(timezone.utc)
    with student_scope(engine, student_id) as c:
        row = c.execute(text(
            "SELECT sec.canvas_token, sec.canvas_user_id, u.canvas_origin "
            "FROM student_secrets sec JOIN students s ON s.id = sec.student_id "
            "JOIN universities u ON u.id = s.university_id WHERE sec.student_id = :s"
        ), {"s": student_id}).first()
    if row is None or row.canvas_token is None:
        return TokenStatus(None, False, "no Canvas token on the account")
    old = decrypt(row.canvas_token, keys, token_context(student_id)).decode()
    base = row.canvas_origin.rstrip("/")

    try:
        status, listing = http("GET", f"{base}/api/v1/users/self/user_generated_tokens", old, None)
        if status != 200 or not isinstance(listing, list):
            why = refusal(listing)
            raise TokenRotationError(f"token list returned {status}" + (f": {why}" if why else ""))
        mine = find_own_token(listing, old)
        expires_at = mine.get("expires_at")
        expires_on = str(expires_at)[:10] if expires_at else None
        _record_expiry(engine, student_id, expires_on)
        if not needs_rotation(expires_at, now):
            return TokenStatus(expires_on, False)

        days = NEW_TOKEN_DAYS
        status, made = _create(http, base, old, now, days)
        # A school can lower its cap (YU refused 89 days from 2026-10-24): ask once more just under the one it names.
        cap = CAP.search(refusal(made)) if status == 400 else None
        if cap and 1 < int(cap.group(1)) <= days:
            days = int(cap.group(1)) - 1
            status, made = _create(http, base, old, now, days)
        if status != 200 or not isinstance(made, dict) or not made.get("visible_token"):
            why = refusal(made)
            raise TokenRotationError(f"token create returned {status}" + (f": {why}" if why else ""))
        expiry = (now + timedelta(days=days)).isoformat()
        new, new_id = str(made["visible_token"]), made.get("id")

        status, who = http("GET", f"{base}/api/v1/users/self", new, None)
        answered = str(who.get("id")) if isinstance(who, dict) else None
        if status != 200 or answered != str(row.canvas_user_id):
            http("DELETE", f"{base}/api/v1/users/self/tokens/{new_id}", old, None)
            raise TokenRotationError(
                f"new token failed verification ({status}, user {answered}); it was deleted")

        with student_scope(engine, student_id) as c:
            # Only over the token this renewal read (Codex pass 8): the extension may have retired it meanwhile
            # (decision 2026-11-27), and a renewal must never bring it back.
            wrote = c.execute(text(
                "UPDATE student_secrets SET canvas_token = :t, canvas_expires_on = :e, "
                "updated_at = now(), canvas_token_at = now() WHERE student_id = :s AND canvas_token = :old"
            ), {"t": encrypt(new.encode(), keys, token_context(student_id)),
                "e": expiry[:10], "s": student_id, "old": row.canvas_token}).rowcount
        if not wrote:
            http("DELETE", f"{base}/api/v1/users/self/tokens/{new_id}", new, None)
            return TokenStatus(None, False, "Canvas token retired during renewal; the new one was deleted")
        status, _ = http("DELETE", f"{base}/api/v1/users/self/tokens/{mine.get('id')}", new, None)
        note = None if status == 200 else (
            f"old Canvas token could not be deleted ({status}); it expires on its own on {expires_on}")
        return TokenStatus(expiry[:10], True, note)
    except TokenRotationError as exc:
        return TokenStatus(None, False, f"Canvas token check failed: {exc}")
    except Exception as exc:                          # noqa: BLE001 - network, never a token
        return TokenStatus(None, False, f"Canvas unreachable, token not checked: {type(exc).__name__}")


def _record_expiry(engine: Engine, student_id: uuid.UUID, expires_on: str | None) -> None:
    with student_scope(engine, student_id) as c:
        c.execute(text("UPDATE student_secrets SET canvas_expires_on = :e WHERE student_id = :s "
                       "AND canvas_token IS NOT NULL"),          # not for a retired token (Codex pass 8)
                  {"e": expires_on, "s": student_id})
