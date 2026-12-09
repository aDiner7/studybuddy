"""Google sign-in and sessions (hosted-behavior §2 rules 1 to 3).

Google: the authorization-code flow with the basic profile scopes and
`drive.file` (2026-09-25), which Google counts as non-sensitive, so the
Docs connect in the same click with no unverified-app screen. The ID token
is verified with google-auth against Google's certificates; the access
token is discarded, and the refresh token and granted scopes go to the
caller, which keeps them only when Drive was granted.

Sessions: a random 32-byte token in an HttpOnly cookie; only its SHA-256
is stored. Resolving a cookie goes through `session_student()`, the one
SECURITY DEFINER door, because no scope exists before the student is
known.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlencode

import httpx
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from sqlalchemy import Engine, text

from studybuddy_server.db import student_scope

COOKIE = "studybuddy_session"
SESSION_DAYS = 30
BASIC_SCOPES = "openid email profile"
SCOPES = BASIC_SCOPES + " https://www.googleapis.com/auth/drive.file"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    name: str | None
    refresh_token: str | None = None                  # present on a first consent only
    scopes: frozenset[str] = frozenset()              # what Google granted


Verifier = Callable[[str, str], GoogleIdentity]
"""(code, redirect_uri) -> identity. Tests inject a fake."""


class AuthError(RuntimeError):
    pass


def login_url(client_id: str, redirect_uri: str, state: str, basic: bool = False, choose: bool = True) -> str:
    """With Docs by default; `basic` is identity alone, the retry for a school
    whose admin blocks Drive and so refuses the whole request (2026-09-25).
    `choose` asks Google for its account chooser; the sign-up leaves it to Google (decision 2026-11-27)."""
    q = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": BASIC_SCOPES if basic else SCOPES,
        "state": state,
    }
    if choose:
        q["prompt"] = "select_account"
    if not basic:
        q.update({"access_type": "offline", "include_granted_scopes": "true"})
    return f"{AUTH_URL}?{urlencode(q)}"


def google_verifier(client_id: str, client_secret: str) -> Verifier:
    def verify(code: str, redirect_uri: str) -> GoogleIdentity:
        resp = httpx.post(TOKEN_URL, data={
            "code": code, "client_id": client_id, "client_secret": client_secret,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code",
        }, timeout=20)
        if resp.status_code != 200:
            raise AuthError("Google refused the sign-in code")
        body = resp.json()
        raw = body.get("id_token")
        try:
            claims = id_token.verify_oauth2_token(raw, google_requests.Request(), client_id)
        except ValueError as exc:
            raise AuthError("Google's identity token did not verify") from exc
        if not claims.get("email_verified"):
            raise AuthError("Google has not verified this email address")
        return GoogleIdentity(sub=claims["sub"], email=claims["email"], name=claims.get("name"),
                              refresh_token=body.get("refresh_token"),
                              scopes=frozenset((body.get("scope") or "").split()))
    return verify


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token(secret: str, cookie: str) -> str:
    """Bound to the session, derived rather than stored."""
    return hmac.new(secret.encode(), cookie.encode(), hashlib.sha256).hexdigest()


def csrf_ok(secret: str, cookie: str | None, submitted: str | None) -> bool:
    if not cookie or not submitted:
        return False
    return hmac.compare_digest(csrf_token(secret, cookie), submitted)


def reviewer_hash(password: str, salt: bytes | None = None) -> str:
    """The directory reviewer's password as STUDYBUDDY_REVIEWER_PASSWORD_HASH keeps it (decision 2026-11-03):
    scrypt, so the secret alone never gives the password back."""
    salt = salt or secrets.token_bytes(16)
    return f"scrypt${salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()}"


def reviewer_ok(stored: str, password: str) -> bool:
    try:
        kind, salt, _ = stored.split("$")
        return kind == "scrypt" and hmac.compare_digest(reviewer_hash(password, bytes.fromhex(salt)), stored)
    except ValueError:
        return False


def sign_in(engine: Engine, who: GoogleIdentity) -> tuple[uuid.UUID, str]:
    """Find or create the student; open a session. Returns (id, cookie value)."""
    with engine.begin() as c:
        sid = c.execute(
            text("SELECT sign_in(:sub, :email, :name)"),
            {"sub": who.sub, "email": who.email, "name": who.name},
        ).scalar_one()
    token = secrets.token_urlsafe(32)
    expires = datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)
    with student_scope(engine, sid) as c:
        c.execute(
            text("INSERT INTO sessions (token_hash, student_id, expires_at) "
                 "VALUES (:h, :s, :e)"),
            {"h": _hash(token), "s": sid, "e": expires},
        )
    return sid, token


def resolve(engine: Engine, cookie: str | None) -> uuid.UUID | None:
    if not cookie:
        return None
    with engine.connect() as c:
        return c.execute(text("SELECT session_student(:h)"), {"h": _hash(cookie)}).scalar()


def purge_expired(engine: Engine) -> int:
    """Nightly housekeeping: expired session rows, through the door."""
    with engine.begin() as c:
        return c.execute(text("SELECT purge_expired_sessions()")).scalar_one()


def sign_out(engine: Engine, cookie: str | None) -> None:
    sid = resolve(engine, cookie)
    if sid is None or cookie is None:
        return
    with student_scope(engine, sid) as c:
        c.execute(text("DELETE FROM sessions WHERE token_hash = :h"), {"h": _hash(cookie)})
