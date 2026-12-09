"""OAuth 2.1 for the connector (hosted-behavior §5): what Claude's remote
connectors need and nothing more. Public clients through dynamic
registration, the authorization-code grant with PKCE (S256 only), a
short access token and a rotating refresh token, both stored as hashes.
The consent step is a page for a signed-in student; approving it is the
one moment a student's Claude is tied to their account, and Settings can
sever it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import Engine, text

from studybuddy_server import scopes
from studybuddy_server.db import shared_scope, student_scope

AUTHORIZE_PARAMS = frozenset({"client_id", "redirect_uri", "response_type", "state",
                              "code_challenge", "code_challenge_method", "scope", "resource",
                              # A request's own `access=read` rides the press and an account switch: the grant
                              # defaults to full since 2026-11-19, so a dropped "read" would widen it (Codex P1).
                              "access"})
CODE_TTL = timedelta(minutes=10)
ACCESS_TTL = timedelta(hours=1)
REFRESH_TTL = timedelta(days=90)
# A refresh token presented again this soon after its rotation is the same
# client retrying, or two of its own requests racing, not a thief: killing
# the family for it left a student's nightly run with no connection
# (decision 2026-10-14). A later replay still kills the family.
REFRESH_GRACE = timedelta(minutes=2)


# The Mac app's fixed client (0156). Its listener takes any free port on loopback, as RFC 8252 expects
# of a native app, so its redirect is matched by shape rather than registered.
MAC_CLIENT_ID = "studybuddy-mac"
# The retired Mac app held a connector grant but was never the student's agent, so what counts agents leaves it out.
AGENT_GRANT = f"client_id <> '{MAC_CLIENT_ID}'"
MAC_REDIRECT = re.compile(r"http://127\.0\.0\.1:\d{1,5}/callback\Z")


class OAuthError(ValueError):
    """An RFC 6749 error code and a description safe to return."""

    def __init__(self, code: str, description: str) -> None:
        super().__init__(description)
        self.code, self.description = code, description


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def metadata(base_url: str) -> dict:
    return {
        "issuer": base_url,
        "authorization_endpoint": f"{base_url}/oauth/authorize",
        "token_endpoint": f"{base_url}/oauth/token",
        "registration_endpoint": f"{base_url}/oauth/register",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": ["studybuddy"],
    }


def resource_metadata(base_url: str, path: str = "/mcp") -> dict:
    return {"resource": f"{base_url}{path}", "authorization_servers": [base_url],
            "bearer_methods_supported": ["header"], "scopes_supported": ["studybuddy"]}


def _redirect_ok(uri: str) -> bool:
    # A backslash, a user part or a control character reads as one host to Python and another to a browser:
    # `https://evil.example\@claude.ai/cb` shows claude.ai on the consent page and sends the code to evil.example
    # (Codex, 2026-10-04). None of them has a place in a redirect.
    if "\\" in uri or any(ord(ch) < 33 or ord(ch) == 127 for ch in uri):
        return False
    parts = urlsplit(uri)
    if "@" in parts.netloc:
        return False
    if parts.scheme == "https" and parts.netloc and not parts.fragment:
        return True
    return parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")


def register(engine: Engine, body: dict) -> dict:
    uris = body.get("redirect_uris")
    if (not isinstance(uris, list) or not uris or len(uris) > 10
            or not all(isinstance(u, str) and len(u) <= 512 and _redirect_ok(u) for u in uris)):
        raise OAuthError("invalid_redirect_uri", "redirect_uris: up to ten https or localhost URLs")
    if body.get("token_endpoint_auth_method", "none") != "none":
        raise OAuthError("invalid_client_metadata", "only public clients are supported")
    client_id = secrets.token_urlsafe(24)
    name = str(body.get("client_name") or "")[:120]
    with shared_scope(engine) as c:
        c.execute(text(
            "INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES (:i, :n, :u)"
        ), {"i": client_id, "n": name, "u": json.dumps(uris)})
    return {"client_id": client_id, "client_name": name, "redirect_uris": uris,
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]}


@dataclass(frozen=True)
class AuthRequest:
    client_id: str
    client_name: str
    redirect_uri: str
    state: str
    code_challenge: str
    # The grant (scopes.py): "full" unless the request says "read". The page offers no choice since 2026-11-19
    # (decision: Read only only made setup fail); an explicit "read" can only narrow the student's own grant.
    access: str = "full"
    # The chat every one of the client's registered redirects belongs to (chat_of), "" for none or a mix.
    chat: str = ""


def check_authorize(engine: Engine, params: dict) -> AuthRequest:
    """Validate the authorize query before a consent page is shown. A bad
    client or redirect_uri is an error page, never a redirect."""
    client_id = params.get("client_id", "")
    with shared_scope(engine) as c:
        row = c.execute(text(
            "SELECT client_name, redirect_uris FROM oauth_clients WHERE client_id = :i"),
            {"i": client_id}).first()
    if row is None:
        raise OAuthError("invalid_client", "unknown client")
    redirect_uri = params.get("redirect_uri", "")
    mac = client_id == MAC_CLIENT_ID and MAC_REDIRECT.match(redirect_uri)
    if redirect_uri not in row.redirect_uris and not mac:
        raise OAuthError("invalid_request", "redirect_uri is not registered for this client")
    if params.get("response_type") != "code":
        raise OAuthError("unsupported_response_type", "response_type must be code")
    if params.get("code_challenge_method", "S256") != "S256" or not params.get("code_challenge"):
        raise OAuthError("invalid_request", "PKCE with S256 is required")
    return AuthRequest(client_id, row.client_name or "", redirect_uri,
                       params.get("state", ""), params["code_challenge"],
                       "read" if params.get("access") == "read" else "full", chat_of(row.redirect_uris))


PREGRANT_TTL = timedelta(minutes=2)       # Ari, 2026-11-27: two minutes, not the spec's ten
PREGRANT_CHATS = ("muse", "claude", "chatgpt")
# Each chat's own OAuth callback, as production's oauth_clients hold it (read 2026-11-27): the press skips the Connect
# page only for a code bound there, never for another page on the chat's host. ChatGPT's ends in a per-connector id.
PREGRANT_CALLBACKS = {"claude": re.compile(r"https://claude\.ai/api/mcp/auth_callback"),
                      "muse": re.compile(r"https://agent\.meta\.ai/api/hatch/oauth/callback"),
                      "chatgpt": re.compile(r"https://chatgpt\.com/connector/oauth/[A-Za-z0-9_-]+")}


def pregrant(engine: Engine, student_id: uuid.UUID, chat: str) -> None:
    """The press on StudyBuddy's page that stands in for the Connect press (decision 2026-11-27): one a student, the newest
    replacing the last in one statement (Codex pass 1), stamped with the grant generation so a revocation voids it."""
    with student_scope(engine, student_id) as c:
        c.execute(text(
            "INSERT INTO oauth_pregrants (student_id, chat, generation, expires_at) "
            "VALUES (:s, :c, (SELECT auth_generation FROM students WHERE id = :s), :e) "
            "ON CONFLICT (student_id) DO UPDATE SET chat = EXCLUDED.chat, generation = EXCLUDED.generation, "
            "created_at = now(), expires_at = EXCLUDED.expires_at, used_at = NULL"),
            {"s": student_id, "c": chat, "e": datetime.now(timezone.utc) + PREGRANT_TTL})


def spend_pregrant(engine: Engine, student_id: uuid.UUID, req: AuthRequest) -> int | None:
    """The grant generation to issue a code under with no Connect page, or None to ask. The first signed-in
    authorize after the press spends it, match or not, so a planted link cannot wait for its moment. It matches
    only when the code would go to the pressed chat: the redirect is that chat's own callback (PREGRANT_CALLBACKS),
    and every redirect the client registered is that chat's (a client with one real callback and one of its own is
    asked). A press from before a revocation is void; the code carries the press's generation, so a revocation that
    lands between this and the code still kills it at the door (Codex pass 1)."""
    with student_scope(engine, student_id) as c:
        row = c.execute(text(
            "UPDATE oauth_pregrants SET used_at = now() WHERE student_id = :s AND used_at IS NULL "
            "AND expires_at > now() AND generation = (SELECT auth_generation FROM students WHERE id = :s) "
            "RETURNING chat, generation"), {"s": student_id}).first()
    if row and row.chat == req.chat and PREGRANT_CALLBACKS[row.chat].fullmatch(req.redirect_uri):
        return row.generation
    return None


def issue_code(engine: Engine, student_id: uuid.UUID, req: AuthRequest, generation: int | None = None) -> str:
    """`generation`: the pregrant's, for a code issued on a press (spend_pregrant); else the student's current."""
    code = secrets.token_urlsafe(32)
    with student_scope(engine, student_id) as c:
        if generation is not None:
            # A press's code: under the student row's lock (revoke_all takes it too), and only while the press's
            # generation is still the student's, so a revocation in between writes nothing, scopes included
            # (Codex gate pass 2).
            now = c.execute(text("SELECT auth_generation FROM students WHERE id = :s FOR UPDATE"),
                            {"s": student_id}).scalar()
            if now != generation:
                raise OAuthError("access_denied", "the connection was revoked after the press")
        c.execute(text(
            "INSERT INTO oauth_codes (code_hash, student_id, client_id, redirect_uri, "
            "code_challenge, expires_at, generation) VALUES (:h, :s, :c, :r, :ch, :e, "
            "COALESCE(:g, (SELECT auth_generation FROM students WHERE id = :s)))"
        ), {"h": _hash(code), "s": student_id, "c": req.client_id, "r": req.redirect_uri,
            "ch": req.code_challenge, "e": datetime.now(timezone.utc) + CODE_TTL, "g": generation})
        # The consent's scope choice lands with the code (scopes.py): the
        # pair's scopes are the student's latest word, so a reconnect that
        # picks read-only narrows a wider grant, and one that picks full
        # widens a narrow one.
        scopes.record_consent(c, student_id, req.client_id, req.access)
    return code


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _lock_student(c, student_id: uuid.UUID) -> int:
    """The student row, locked for this transaction; its current grant
    generation. Every path that touches a student's tokens takes this lock
    first, so refresh and disconnect never wait on each other's rows in
    opposite order (Codex pass C)."""
    return c.execute(text("SELECT auth_generation FROM students WHERE id = :s FOR UPDATE"),
                     {"s": student_id}).scalar_one()


def _issue_tokens(c, student_id: uuid.UUID, client_id: str, family: uuid.UUID, generation: int) -> dict:
    """New tokens carry the grant generation the code or refresh token was
    checked against, and only if it is still the student's current one:
    a disconnect that landed between the check and this transaction would
    otherwise be upgraded into a live grant (Codex pass C). None are
    issued into a family that was revoked meanwhile either (pass B). The
    student row is locked for both checks, so a concurrent revoke and
    issue serialise."""
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    if _lock_student(c, student_id) != generation:
        raise OAuthError("invalid_grant", "this grant was revoked; authorise again")
    dead = c.execute(text("SELECT 1 FROM revoked_families WHERE family = :f"), {"f": family}).scalar()
    if dead:
        raise OAuthError("invalid_grant", "this grant was revoked; authorise again")
    for token, kind, ttl in ((access, "access", ACCESS_TTL), (refresh, "refresh", REFRESH_TTL)):
        c.execute(text(
            "INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at, generation) "
            "VALUES (:h, :s, :c, :k, :f, :e, :g)"
        ), {"h": _hash(token), "s": student_id, "c": client_id, "k": kind, "f": family,
            "e": now + ttl, "g": generation})
    return {"access_token": access, "token_type": "Bearer",
            "expires_in": int(ACCESS_TTL.total_seconds()), "refresh_token": refresh,
            "scope": "studybuddy"}


def exchange_code(engine: Engine, form: dict) -> dict:
    code, verifier = form.get("code", ""), form.get("code_verifier", "")
    if not code or not verifier:
        raise OAuthError("invalid_request", "code and code_verifier are required")
    with engine.connect() as c:
        sid = c.execute(text("SELECT oauth_code_student(:h)"), {"h": _hash(code)}).scalar()
    if sid is None:
        raise OAuthError("invalid_grant", "code is unknown, used or expired")
    # The code is burned in its own transaction before it is checked: a
    # failed exchange must not leave it usable for a second try.
    with student_scope(engine, sid) as c:
        row = c.execute(text(
            "UPDATE oauth_codes SET used = true WHERE code_hash = :h AND NOT used "
            "RETURNING client_id, redirect_uri, code_challenge, generation"), {"h": _hash(code)}).first()
    if row is None:
        raise OAuthError("invalid_grant", "code already used")
    if row.client_id != form.get("client_id") or row.redirect_uri != form.get("redirect_uri", ""):
        raise OAuthError("invalid_grant", "client_id or redirect_uri does not match the code")
    if not secrets.compare_digest(_s256(verifier), row.code_challenge):
        raise OAuthError("invalid_grant", "code_verifier does not match")
    with student_scope(engine, sid) as c:
        return _issue_tokens(c, sid, row.client_id, uuid.uuid4(), row.generation)


def _refresh_again(engine: Engine, token: str, form: dict) -> dict | None:
    """New tokens in the same family for a refresh token rotated within
    REFRESH_GRACE, presented by the client it was issued to; None when it
    is not one, and the caller treats it as a replay."""
    if not token:
        return None
    with engine.connect() as c:
        sid = c.execute(text("SELECT refresh_grace_student(:h, :w)"),
                        {"h": _hash(token), "w": REFRESH_GRACE}).scalar()
    if sid is None:
        return None
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT client_id, family, generation FROM connector_tokens WHERE token_hash = :h"),
                        {"h": _hash(token)}).first()
        # The client must name itself: a consumed token presented with no
        # client_id is a replay (Codex review of 7c831d0).
        if row is None or form.get("client_id") != row.client_id:
            return None
        return _issue_tokens(c, sid, row.client_id, row.family, row.generation)


def refresh(engine: Engine, form: dict) -> dict:
    token = form.get("refresh_token", "")
    with engine.connect() as c:
        sid = c.execute(text("SELECT refresh_student(:h)"), {"h": _hash(token)}).scalar() if token else None
    if sid is None:
        graced = _refresh_again(engine, token, form)
        if graced is not None:
            return graced
        # A refresh token presented after it was consumed is a theft in
        # progress on one side or the other: the whole family dies, and
        # whoever is legitimate re-authorises with a consent screen.
        with engine.begin() as c:
            family = c.execute(text("SELECT consumed_refresh_family(:h)"), {"h": _hash(token)}).scalar() if token else None
            if family is not None:
                c.execute(text("SELECT revoke_token_family(:f)"), {"f": family})
        raise OAuthError("invalid_grant", "refresh token is unknown, revoked or expired")
    with student_scope(engine, sid) as c:
        row = c.execute(text(
            "UPDATE connector_tokens SET revoked = true, rotated_at = now() WHERE token_hash = :h AND NOT revoked "
            "RETURNING client_id, family, generation"), {"h": _hash(token)}).first()
    if row is None:
        graced = _refresh_again(engine, token, form)
        if graced is not None:
            return graced
        # Two refreshes raced on one token: the loser is the replay, and the
        # family dies just as it would on a later replay. Its own
        # transaction, so the raise below cannot roll it back.
        with engine.begin() as c:
            c.execute(text("SELECT revoke_token_family(consumed_refresh_family(:h))"), {"h": _hash(token)})
        raise OAuthError("invalid_grant", "refresh token already used")
    with student_scope(engine, sid) as c:
        if form.get("client_id") and form["client_id"] != row.client_id:
            raise OAuthError("invalid_grant", "client_id does not match")
        # Student lock first, then the tokens: the same order disconnect
        # takes, so the two cannot deadlock (Codex pass C).
        _lock_student(c, sid)
        # Rotation: the old access token of this family has sixty seconds
        # left, not none (decision 2026-09-16, step 1). Muse's client sent
        # the old token a second after a successful refresh and was locked
        # out; a replay of the refresh token still kills the whole family.
        c.execute(text("UPDATE connector_tokens SET expires_at = least(expires_at, now() + interval '60 seconds') "
                       "WHERE family = :f AND kind = 'access' AND NOT revoked"), {"f": row.family})
        return _issue_tokens(c, sid, row.client_id, row.family, row.generation)


def token(engine: Engine, form: dict) -> dict:
    grant = form.get("grant_type")
    if grant == "authorization_code":
        return exchange_code(engine, form)
    if grant == "refresh_token":
        return refresh(engine, form)
    raise OAuthError("unsupported_grant_type", "grant_type must be authorization_code or refresh_token")


def bearer_student(engine: Engine, header: str | None) -> uuid.UUID | None:
    if not header or not header.lower().startswith("bearer "):
        return None
    with engine.connect() as c:
        return c.execute(text("SELECT connector_student(:h)"),
                         {"h": _hash(header[7:].strip())}).scalar()


def expired_student(engine: Engine, header: str | None) -> uuid.UUID | None:
    """The student behind a live token whose account the night expired (0179): their agent is told why, not 401."""
    if not header or not header.lower().startswith("bearer "):
        return None
    with engine.connect() as c:
        return c.execute(text("SELECT expired_connector_student(:h)"),
                         {"h": _hash(header[7:].strip())}).scalar()


def touch(engine: Engine, student_id: uuid.UUID, header: str | None) -> None:
    """Stamp the token that made this call. Its own row and no other: whoami
    used to stamp every access token the student held, so one agent's night
    made a second, silent agent look alive (2026-09-17). Any call counts, not
    whoami alone; at most one write a minute per token."""
    if not header or not header.lower().startswith("bearer "):
        return
    with student_scope(engine, student_id) as c:
        c.execute(text("UPDATE connector_tokens SET last_used = now() WHERE token_hash = :h "
                       "AND (last_used IS NULL OR last_used < now() - interval '1 minute')"),
                  {"h": _hash(header[7:].strip())})


def bearer_client(engine: Engine, student_id: uuid.UUID, header: str | None) -> dict | None:
    """The OAuth client behind a bearer, as it registered itself: the agent's
    identity for the run record (decision 2026-09-16, step 1). Read from the
    token, not from `initialize`: the server keeps no session, so the hello
    is a separate request and Muse's own client may never send one."""
    if not header or not header.lower().startswith("bearer "):
        return None
    with student_scope(engine, student_id) as c:
        row = c.execute(text(
            "SELECT t.client_id, cl.client_name, cl.redirect_uris, cs.scopes FROM connector_tokens t "
            "JOIN oauth_clients cl ON cl.client_id = t.client_id "
            "LEFT JOIN client_scopes cs ON cs.student_id = t.student_id AND cs.client_id = t.client_id "
            "WHERE t.token_hash = :h"),
            {"h": _hash(header[7:].strip())}).first()
    if not row:
        return None
    # ChatGPT by where its codes go, which the flow proved, not by the name it gave itself (Codex, 2026-10-04).
    # Every one of them: a client listing a claude.ai redirect beside chatgpt.com could take its codes at claude.ai.
    # Muse the same way (2026-10-27): in production it registers its own client, not 0044's studybuddy-muse.
    chat = chat_of(row.redirect_uris)
    # The pair's recorded scopes ride along (scopes.py): the dispatchers
    # read them off the dict, so a call costs no extra statement. None
    # means nothing recorded, which scopes.held_scopes reads as the default.
    # getattr: a row without the column (a partial/stubbed row) reads as
    # "no record", the same as a NULL.
    recorded = getattr(row, "scopes", None)
    return {"id": row.client_id, "name": row.client_name or "",
            "scopes": list(recorded) if recorded is not None else None, "chat": chat,
            **({"chatgpt": True} if chat == "chatgpt" else {}),
            **({"muse": True} if chat == "muse" else {})}


def mac_lock(c, student_id: uuid.UUID) -> None:
    """Giving and ending the Mac window's session take turns per student, to the end of the transaction."""
    c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:s, 0))"), {"s": f"mac-session:{student_id}"})


CHAT_HOSTS = {"agent.meta.ai": "muse", "chatgpt.com": "chatgpt", "claude.ai": "claude", "claude.com": "claude"}


def chat_of(uris: list | None) -> str:
    """Which chat a client is: "muse", "chatgpt" or "claude" when every one of its redirects is that chat's, by
    where its codes go, never the name it gave itself (Codex, 2026-10-04); "" for one StudyBuddy cannot place (an
    old or new host, localhost, or a mix), which setup counts for whichever chat was picked. The one rule."""
    uris = list(uris) if isinstance(uris, list) else []
    if not uris or not all(isinstance(u, str) and _redirect_ok(u) and urlsplit(u).scheme == "https" for u in uris):
        return ""
    chats = {CHAT_HOSTS.get(urlsplit(u).netloc, "") for u in uris}
    return chats.pop() if len(chats) == 1 else ""


def is_chatgpt(uris: list) -> bool:
    return chat_of(uris) == "chatgpt"


def is_muse(uris: list) -> bool:
    return chat_of(uris) == "muse"


def grants(engine: Engine, student_id: uuid.UUID) -> list[dict]:
    """What Settings shows: one row per live grant (family)."""
    with student_scope(engine, student_id) as c:
        return [dict(r) for r in c.execute(text(
            # The stamp lands on access rows and this groups the refresh row, so the
            # last use is read across the grant's family (2026-09-17: it was always empty).
            # client_scopes rides along for Settings' per-agent scope form
            # (scopes.py): scopes is null when nothing is recorded for the pair.
            # A family is one client's, and a pair has one scopes row, so
            # grouping by it splits nothing.
            "SELECT t.family, t.client_id, cl.client_name, cl.redirect_uris, cs.scopes, min(t.created_at) AS since, "
            "(SELECT max(a.last_used) FROM connector_tokens a WHERE a.family = t.family) AS last_used "
            "FROM connector_tokens t JOIN oauth_clients cl ON cl.client_id = t.client_id "
            "LEFT JOIN client_scopes cs ON cs.student_id = t.student_id AND cs.client_id = t.client_id "
            "WHERE t.student_id = :s AND NOT t.revoked AND t.kind = 'refresh' AND t.expires_at > now() "
            "GROUP BY t.family, t.client_id, cl.client_name, cl.redirect_uris, cs.scopes ORDER BY since"), {"s": student_id}).mappings()]


def last_agent_call(engine: Engine, student_id: uuid.UUID) -> datetime | None:
    """When any agent of the student's last called StudyBuddy. Read across every
    token: the stamp lands on access tokens, so a grant's refresh row, which
    `grants` reads, never carries one (found 2026-09-17)."""
    with student_scope(engine, student_id) as c:
        return c.execute(text("SELECT max(last_used) FROM connector_tokens WHERE student_id = :s"),
                         {"s": student_id}).scalar()


def revoke_all(engine: Engine, student_id: uuid.UUID) -> int:
    """Every token, every code not yet exchanged, and the grant generation
    itself: a code or token minted from the old generation, in whatever
    transaction it lands, is refused by the doors."""
    with student_scope(engine, student_id) as c:
        mac_lock(c, student_id)
        c.execute(text("DELETE FROM sessions WHERE student_id = :s AND mac"), {"s": student_id})
        c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": student_id})
        c.execute(text("UPDATE students SET auth_generation = auth_generation + 1 WHERE id = :s"), {"s": student_id})
        c.execute(text("UPDATE oauth_codes SET used = true WHERE student_id = :s AND NOT used"), {"s": student_id})
        c.execute(text("DELETE FROM oauth_pregrants WHERE student_id = :s"), {"s": student_id})   # Codex pass 1
        # Student row (above), then token rows, then the families row: the
        # order revoke_token_family takes on a replay, so the two cannot
        # deadlock (in-house audit, Codex pass D).
        count = c.execute(text(
            "UPDATE connector_tokens SET revoked = true WHERE student_id = :s AND NOT revoked"),
            {"s": student_id}).rowcount
        c.execute(text(
            "INSERT INTO revoked_families (family, student_id) SELECT DISTINCT family, student_id "
            "FROM connector_tokens WHERE student_id = :s ON CONFLICT DO NOTHING"), {"s": student_id})
        return count
