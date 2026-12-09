"""The web app: sign-in, the onboarding checklist, and later the dashboard
and the connector. `create_app()` takes its collaborators so tests can
swap Google and Canvas for fakes.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import html
import ipaddress
import json
import logging
import re
import secrets
import threading
import time
import hmac
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from urllib.parse import quote, urlencode, urlsplit

import httpx
import requests
from fastapi import BackgroundTasks, FastAPI, Form, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import http_exception_handler
from starlette.background import BackgroundTask
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect, cookie_parser
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from studybuddy.extract.syllabus import extract_text
from studybuddy.dashboard import display_name
from studybuddy.deadlines import bare_code
from studybuddy_server import funnel, token_health
from studybuddy_server import welcome
from studybuddy_server import (account, agentpath, answer, campus, checkin, outbox, assets, auth, billing, canvas_click, canvas_link, canvas_probe, connect, dashboard, db, demo, documents,
                          extension, extraction, feed, google_mirror, helper, follow, inclaude, jobs, legal, milestones, oauth, onboarding,
                          posthog, pulse, shared_notes, site, staging, upload)
from studybuddy_server import admin as admin_view   # `admin` is the gate inside create_app
from studybuddy_server import stripe_api
from studybuddy_server.textsafe import clean_text
from studybuddy_server.settings import ServerSettings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Deps:
    settings: ServerSettings
    engine: Engine
    verify: auth.Verifier
    billing: Engine | None = None                        # the billing role's engine
    prove: canvas_link.Prover = canvas_link.self_user_id
    courses: canvas_link.Courses = canvas_link.course_names   # the classes shown on the paste
    google_exchange: Any = google_mirror.exchange        # (client_id, secret, code, redirect) -> (refresh, scopes)
    google_revoke: Any = None                            # post(url, data=..., timeout=...)
    google_build: Any = None                             # googleapiclient.discovery.build, or a fake
    canvas_delete: Any = requests.delete                 # DELETE the token at Canvas on account deletion
    plane_post: Any = httpx.post                         # the feedback copy to Plane's Intake
    stripe_http: Any = httpx                             # post/get/delete to Stripe, when the key is set (stripe_api.py)
    draw: Any = None                                     # (engine, sid, submission) -> None: notes diagrams, after a submit
    scorer: Any = None                                   # an Anthropic client: Careers sorts leads as they arrive; None, at night only


CLASSES_COOKIE = "studybuddy_classes"
OPENED_COOKIE = "studybuddy_opened"
# Setup's Add StudyBuddy to Chrome, pressed (decision 2026-11-26): the Connect tab after install goes by itself.
EXT_INTENT = "studybuddy_ext_intent"
INTENT_SECONDS = 1800
INTENT_SHAPE = re.compile(r"[0-9]{10,12}\.[0-9a-f]{64}")      # issued.sha256-hex, a press's only shape


def classes_from_cookie(request: Request) -> list[str]:
    """The class names the paste showed, for the refreshes before the first
    run has stored the student's own (see onboarding_canvas). Anything
    malformed reads as none."""
    try:
        names = json.loads(base64.urlsafe_b64decode(request.cookies.get(CLASSES_COOKIE, "")))
    except ValueError:
        return []
    return [n[:200] for n in names[:30] if isinstance(n, str)] if isinstance(names, list) else []


def esc_(v) -> str:
    return html.escape("" if v is None else str(v))


def _skin() -> str:
    """The sign-up flow on the site wears the landing page (Ari, 2026-10-08): always black, the sky, Inter."""
    return f"<link rel=stylesheet href='{assets.url('skin.css')}'>"


def _page(title: str, body: str, theme: str = "system", size: int = 0, head_extra: str = "",
          skin: bool = False, main_extra: str = "") -> HTMLResponse:
    """A page outside the dashboard, in the student's saved theme and text
    size when the route knows them, so the setup page and the consent screen
    wear the palette the dashboard does rather than the machine's. With
    `skin`, a page of the sign-up flow on the site: white whatever the saved
    theme, as the landing page is (skin.css, 2026-11-09)."""
    if skin:
        theme, head_extra = "light", head_extra + _skin()
    root = ("" if theme == "system" else f" data-theme={theme}") + (" data-skin=site" if skin else "") + (
        f" data-type={size}" if size else "")
    return HTMLResponse(
        f"<!doctype html><html lang=en{root}><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title>{assets.head()}{head_extra}<main class=page{main_extra}>{body}</main></html>"
    )


def _back(kind: str) -> str:
    """Back from a piece of work to the tab it lives on (Codex, 2026-09-24)."""
    if kind in ("resume_critique", "tailored_resume", "application_answers", "resume_rewrite", "interview_prep", "offer_review"):   # careers.KINDS: their page is /careers
        return "<a href='/careers'>Back</a>"
    tab = {"notes": "classes", "mock_exam": "exams"}.get(kind, "due")
    return f"<a href='/?tab={tab}'>Back</a>"


_WORK_KIND = {"notes": "Notes", "mock_exam": "Mock paper", "homework": "Draft"}


def _work_head(row: dict, line: str = "") -> str:
    """A reader page's heading (2026-10-07): the title once, without its course code, and the class
    and kind under it, or `line` instead."""
    name = row["title"].partition(": ")[2] or row["title"]
    sub = line or " · ".join(x for x in (row.get("course_name"), _WORK_KIND.get(row.get("item_kind") or "", "Draft")) if x)
    return f"<div class=pagehead><h1>{html.escape(name)}</h1><p class=hi>{sub if line else html.escape(sub)}</p></div>"


def _project_body(row: dict) -> str:
    """A project read in StudyBuddy (spec 2026-11-03, slice 2): what the agent's own sandbox said of its tests, then each
    file under its path. StudyBuddy ran nothing, so the line says whose run it was."""
    report = (row.get("meta") or {}).get("test_report") or {}
    if report.get("ran"):
        rounds = report.get("rounds") or 0
        tried = (report.get("passed") or 0) + (report.get("failed") or 0)
        line = (f"Passed {report.get('passed') or 0} of {tried} in {rounds} round{'s' if rounds != 1 else ''}"
                if tried else f"Run in {rounds} round{'s' if rounds != 1 else ''}")
        line += (f". {report['note']}" if report.get("note") else "")
    else:
        line = f"Not run: {report.get('note') or 'the agent did not say why'}" if report else "No test report"
    try:
        files = documents.project_files(row["content"])
    except documents.DocumentError as exc:
        return f"<p class=dim>{html.escape(str(exc))}</p>"
    return (f"<p class=dim>Tests, run by your agent: {html.escape(line)}</p>"
            + "".join(f"<h2 class=wsub>{html.escape(f['path'])}</h2><pre class=source>{html.escape(f['content'])}</pre>"
                      for f in files))


def _handoff(url: str, client_name: str) -> HTMLResponse:
    """The authorization response as a page that navigates, not a 303.

    Live on 2026-09-11: answering the consent form's POST with a 303 to
    claude.ai's callback got a 503 there five times in a row, while the
    same callback URL reached by a navigation from this page connected at
    once (2026-09-13). A redirect chain that begins with a cross-site POST
    is treated differently from a navigation the page itself starts, so
    the page starts it: a meta refresh, the script (from /static, the
    policy allows no inline one) and a link for good measure. The code is
    single-use and short-lived either way."""
    safe = html.escape(url, quote=True)
    return HTMLResponse(
        f"<!doctype html><html lang=en data-theme=light data-skin=site data-next='{safe}'><head><meta charset=utf-8>"
        f"<meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<meta http-equiv=refresh content=\"0;url={safe}\"><title>Returning to {html.escape(client_name)}</title>"
        f"{assets.head()}{_skin()}</head><body><main class=page>{connect.handoff(client_name, url)}</main></body></html>",
        headers={"Cache-Control": "no-store"})


ERRORS = {
    "twice": "That looks like the token pasted twice (two identical copies back to back).",
    "shape": "That does not look like a Canvas token (digits, a tilde, then letters and digits).",
    "refused": "Canvas did not accept that token. Create a new one and paste it again.",
    "other": canvas_link.OTHER_ACCOUNT,
    "university": "StudyBuddy does not know that university yet.",
    "limit": "Too many attempts. Wait an hour and try again.",
    "type": "StudyBuddy reads PDF, Word, text and Markdown syllabi. Save it as one of those and try again.",
    "course": "That is not one of your classes.",
    "unreadable": "StudyBuddy could not read any text in that file. A scanned photo of a syllabus "
                  "has no text layer; a PDF from Word does.",
    "have": "That class already has a syllabus. Nothing to upload.",
    "instagram": onboarding.FOLLOW_NEEDED,
}
SYLLABUS_TYPES = (".pdf", ".docx", ".txt", ".md")
TOKEN_ATTEMPTS, TOKEN_WINDOW = 5, 3600
MAX_BODY = 2_000_000                  # bytes; the largest legitimate body is a 1 MB draft
UPLOAD_MAX_BODY = 26_000_000          # POST /upload alone: a 25 MB deck (upload.MAX_BYTES) and the form around it
RECEIVE_SECONDS = 120.0               # how long a large upload's body may take to arrive while it holds the one turn
REGISTER_ATTEMPTS, REGISTER_WINDOW = 20, 3600
# A self-serve school probe reaches out to a student-typed address, so it is rate-limited per student (the
# endpoint must not become a probing oracle for mapping hosts) and capped in number across the process, so a
# handful of slow addresses cannot tie up every request worker (decision 2026-10-23).
SCHOOL_PROBE_ATTEMPTS, SCHOOL_PROBE_WINDOW = 10, 3600
SCHOOL_PROBE_CONCURRENCY = 4
# The chooser now searches ~1700 seeded schools (migration 0138), never lists them all: one page of name
# matches, the rest behind a narrower search, so the page stays small with or without JS (decision 2026-10-23).
SCHOOL_LIST_LIMIT = 50


def _like_escape(s: str) -> str:
    """A student's search text as a LIKE literal: the wildcards and the escape char are themselves escaped, so a
    typed `%` or `_` matches that character and cannot turn the name search into a scan of the whole table."""
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
PULSE_WINDOW = 86400
MCP_BATCH = 20
MUSE_CLIENT = onboarding.CAREERS_CLIENT     # "studybuddy-muse": 0044, back in 0098 for StudyBuddy Careers, on /mcp since 2026-11-22


def error_code(exc: canvas_link.LinkError) -> str:
    msg = str(exc)
    if "twice" in msg:
        return "twice"
    if "does not look" in msg:
        return "shape"
    if "university" in msg:
        return "university"
    if msg == canvas_link.OTHER_ACCOUNT:
        return "other"
    return "refused"


def visitor(request: Request) -> str:
    """The key a per-visitor limit counts under. Fly-Client-IP, not the socket: behind Fly's proxy the
    socket is the proxy for every visitor, and one stranger spent everyone's limit. Fly's proxy sets the
    header itself (its docs prefer it to X-Forwarded-For for that reason). An IPv6 visitor is their /64:
    one machine holds all of it, so per address is no limit at all."""
    host = (request.headers.get("fly-client-ip") or (request.client.host if request.client else "?"))[:64]
    try:
        ip = ipaddress.ip_address(host)
        ip = getattr(ip, "ipv4_mapped", None) or ip      # ::ffff:1.2.3.4 is 1.2.3.4, and its /64 is everyone's
        return str(ipaddress.ip_network(f"{ip}/64", strict=False).network_address if ip.version == 6 else ip)
    except ValueError:
        return host


class Limiter:
    """Attempts per key in a sliding window. One process; enough for the
    cohort, and the route it guards is one Canvas call per attempt."""

    KEYS = 10_000                     # past this many, keys whose window has passed are forgotten

    def __init__(self, attempts: int, window: int) -> None:
        self.attempts, self.window = attempts, window
        self.hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        if len(self.hits) > self.KEYS:
            for spent in [k for k, v in self.hits.items() if not v or v[-1] <= now - self.window]:
                del self.hits[spent]
        q = self.hits[key]
        while q and q[0] <= now - self.window:
            q.popleft()
        if len(q) >= self.attempts:
            return False
        q.append(now)
        return True

    def give_back(self, key: str) -> None:
        """The last attempt was not the visitor's to pay for."""
        if self.hits[key]:
            self.hits[key].pop()


# One large upload at a time in this process (2026-09-30). A 25 MB body is
# held whole while it is parsed, on a 512 MB machine; three at once would not
# fit. A second one arriving meanwhile is told to try again in a moment.
LARGE_UPLOAD = threading.BoundedSemaphore(1)


class _BodyTooSlow(Exception):
    """A large upload's body did not arrive within RECEIVE_SECONDS."""


class BodyCeiling:
    """Pure ASGI: the request body is read up to the ceiling before the app
    sees it. A declared length over the cap, or a chunked body that grows
    past it, gets a 413 and the app is never called (Codex pass B: the
    header check alone let a chunked body through). Bodies under the cap
    are replayed to the app unchanged.

    POST /upload alone may declare a body up to UPLOAD_MAX_BODY: slide decks
    are that large (2026-09-30). `may_upload` is asked first, with the
    request's Cookie header, whether a signed-in live account is sending it,
    so nobody else can make the server hold 25 MB; and such a body takes the
    one LARGE_UPLOAD turn for as long as the app works on it.

    The Canvas extension's listing and files (decision 2026-10-12) may be as
    large, asked of `may_extension` with the request's Authorization header
    instead: only a live helper token is read past the usual ceiling."""

    def __init__(self, app, limit: int, may_upload=None, may_extension=None) -> None:
        self.app, self.limit, self.may_upload, self.may_extension = app, limit, may_upload, may_extension

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        length = headers.get(b"content-length", b"").decode()
        upload_form = scope.get("method") == "POST" and scope.get("path") == "/upload"
        extension_post = scope.get("method") == "POST" and (
            scope.get("path") == "/canvas/ext/snapshot" or str(scope.get("path")).startswith("/canvas/ext/file/"))
        if not (length.isdigit() and int(length) > self.limit):
            return await self._pass(scope, receive, send, self.limit)
        if extension_post:
            if (int(length) > UPLOAD_MAX_BODY or self.may_extension is None or not await run_in_threadpool(
                    self.may_extension, headers.get(b"authorization", b"").decode("latin-1"))):
                return await self._refuse(send)
            if not LARGE_UPLOAD.acquire(blocking=False):
                return await self._refuse(send, 503, "StudyBuddy is taking another large file; the next sync sends it.")
            try:
                return await self._pass(scope, receive, send, UPLOAD_MAX_BODY, time.monotonic() + RECEIVE_SECONDS)
            except _BodyTooSlow:
                return await self._timeout(send)
            finally:
                LARGE_UPLOAD.release()
        if not upload_form:
            return await self._refuse(send)
        # The Upload page's form is a browser's own post: it gets the page
        # saying so, not JSON. Nothing has been read or stored.
        if int(length) > UPLOAD_MAX_BODY:
            return await self._redirect(send, b"/?tab=upload&up=big")
        if self.may_upload is None or not await run_in_threadpool(
                self.may_upload, headers.get(b"cookie", b"").decode("latin-1")):
            return await self._refuse(send)
        if not LARGE_UPLOAD.acquire(blocking=False):
            # The body is taken and dropped, never held, so the browser has finished
            # sending when the answer comes and shows the page instead of a reset.
            if not await self._drain(receive, int(length)):
                return await self._timeout(send)
            return await self._redirect(send, b"/?tab=upload&up=busy")
        try:
            return await self._pass(scope, receive, send, UPLOAD_MAX_BODY, time.monotonic() + RECEIVE_SECONDS)
        except _BodyTooSlow:
            # Declared and never sent, or a connection too slow: the turn goes back (review, 2026-09-30).
            return await self._timeout(send)
        finally:
            LARGE_UPLOAD.release()

    async def _drain(self, receive, declared: int) -> bool:
        deadline, seen, more = time.monotonic() + RECEIVE_SECONDS, 0, True
        try:
            while more and seen <= declared:
                message = await asyncio.wait_for(receive(), max(0.01, deadline - time.monotonic()))
                if message["type"] != "http.request":
                    break
                seen += len(message.get("body") or b"")
                more = message.get("more_body", False)
        except asyncio.TimeoutError:
            return False
        return True

    async def _timeout(self, send):
        body = json.dumps({"detail": "the upload took too long to arrive"}).encode()
        await send({"type": "http.response.start", "status": 408,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})

    async def _pass(self, scope, receive, send, limit: int, deadline: float | None = None):
        buffer, more, tail = bytearray(), True, None
        while more:
            try:
                message = await (receive() if deadline is None else
                                 asyncio.wait_for(receive(), max(0.01, deadline - time.monotonic())))
            except asyncio.TimeoutError:
                raise _BodyTooSlow()         # its own name: a TimeoutError out of the app itself is the app's
            if message["type"] != "http.request":
                tail = message                       # a disconnect: handed on as is
                break
            buffer += message.get("body") or b""
            if len(buffer) > limit:
                if scope.get("method") == "POST" and scope.get("path") == "/upload":
                    return await self._redirect(send, b"/?tab=upload&up=big")
                return await self._refuse(send)
            more = message.get("more_body", False)
        # One message carries the whole body, whatever fragmentation it came
        # in with, so memory is bounded by the ceiling and replay is O(1).
        pending = [tail] if tail is not None else [{"type": "http.request", "body": bytes(buffer), "more_body": False}]
        del buffer

        async def replay():
            return pending.pop() if pending else await receive()
        return await self.app(scope, replay, send)

    async def _redirect(self, send, location: bytes):
        await send({"type": "http.response.start", "status": 303,
                    "headers": [(b"location", location), (b"content-length", b"0")]})
        await send({"type": "http.response.body", "body": b""})

    async def _refuse(self, send, status: int = 413, detail: str | None = None):
        body = json.dumps({"detail": detail or f"body over {self.limit} bytes"}).encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


def _way_back(back: str) -> str:
    """Where the flashcards were opened from, as their address may name it:
    "now" for Today, or a course code. Anything else is no way back, so the
    link is only ever one of the dashboard's own."""
    return back if back == "now" or re.fullmatch(r"[A-Za-z0-9-]{1,20}", back) else ""


def create_app(deps: Deps) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None)
    s, engine = deps.settings, deps.engine
    redirect_uri = f"{s.base_url}/auth/google/callback"
    token_limiter = Limiter(TOKEN_ATTEMPTS, TOKEN_WINDOW)
    register_limiter = Limiter(REGISTER_ATTEMPTS, REGISTER_WINDOW)
    error_limiter = Limiter(pulse.ERRORS_A_DAY, PULSE_WINDOW)
    feedback_limiter = Limiter(pulse.FEEDBACK_A_DAY, PULSE_WINDOW)
    school_probe_limiter = Limiter(SCHOOL_PROBE_ATTEMPTS, SCHOOL_PROBE_WINDOW)
    school_probe_gate = threading.BoundedSemaphore(SCHOOL_PROBE_CONCURRENCY)
    billing_db = deps.billing        # None: billing is off (no webhook, no ledger, no claims)
    # None: StudyBuddy only listens to Stripe. With the restricted key it can credit a balance and cancel a subscription.
    stripe = stripe_api.Stripe(s.stripe_api_key, deps.stripe_http) if s.stripe_api_key else None

    from studybuddy_server import tools
    def after_submit(eng: Engine, sid: uuid.UUID, submission_id: uuid.UUID) -> str | None:
        # Drawn for every student, not only through the Docs copy (2026-09-29).
        if deps.draw is not None:
            deps.draw(eng, sid, submission_id)
        return google_mirror.mirror_one(eng, s.master_keys, sid, s.google_client_id, s.google_client_secret,
                                        submission_id, build=deps.google_build)
    tools.AFTER_SUBMIT = after_submit
    tools.BASE_URL = s.base_url.rstrip("/")
    follow.STUDYBUDDY = s.instagram
    from studybuddy_server import careers as _careers
    _careers.SCORER = deps.scorer

    def may_upload(cookie_header: str) -> bool:
        """Whether a body over the usual ceiling may be read for POST /upload:
        only from a signed-in account that can write (not expired). Asked by
        BodyCeiling before a byte of the body is taken."""
        # Starlette's own parser, as the routes read the session: SimpleCookie drops the
        # whole header over one odd cookie beside it (review, 2026-09-30).
        session = cookie_parser(cookie_header).get(auth.COOKIE)
        sid = auth.resolve(engine, session) if session else None
        if sid is None:
            return False
        with db.student_scope(engine, sid) as c:
            return c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar() in ("active", "waitlist")

    def may_extension(authorization: str) -> bool:
        """Whether a large body may be read for the Canvas extension: only under a live helper token."""
        return helper.bearer_student(engine, authorization or None) is not None

    app.add_middleware(BodyCeiling, limit=MAX_BODY, may_upload=may_upload, may_extension=may_extension)

    # One address (app.studybuddy.example, 2026-10-05): a page asked for on another host (www, the
    # fly.dev name) moves to STUDYBUDDY_BASE_URL's, so links, cookies and the Origin check agree.
    # What a connector, a calendar or Fly's own health check already holds keeps answering
    # where it is.
    # /oauth/authorize is not kept: Google returns every sign-in to the home host, so a
    # connector's authorization has to start there to find its own cookie (Codex, PR 123).
    def bare(host: str) -> str:
        host = host.lower()
        for port in (":443", ":80"):
            host = host.removesuffix(port)
        return host

    home_host = bare(urlsplit(s.base_url).netloc)
    stays = ("/mcp", "/.well-known/", "/feed/", "/health", "/auth/google/callback", "/google/callback")

    @app.middleware("http")
    async def one_address(request: Request, call_next):
        host = bare(request.headers.get("host", ""))
        if (host and host != home_host and request.method in ("GET", "HEAD")
                and not request.url.path.startswith(stays)):
            query = f"?{request.url.query}" if request.url.query else ""
            return RedirectResponse(f"{s.base_url}{request.url.path}{query}", status_code=301)
        return await call_next(request)

    landing = set(site.PUBLIC) | {"/signup"}

    @app.middleware("http")
    async def signup_source(request: Request, call_next):
        """Remember who sent a visitor to a public page, once, for the sign-up it may bring (migration 0172)."""
        resp = await call_next(request)
        if request.method == "GET" and request.url.path in landing and funnel.SOURCE_COOKIE not in request.cookies:
            src = funnel.source(request.headers.get("referer"), request.query_params.get("utm_source"), home_host)
            if src:
                resp.set_cookie(funnel.SOURCE_COOKIE, src, max_age=30 * 86400, httponly=True,
                                secure=s.secure_cookies, samesite="lax")
        return resp

    @app.middleware("http")
    async def server_timing(request: Request, call_next):
        # The route template, never the path: a path can carry a submission id.
        # A crash has no response to carry the header, but it is still logged
        # as the 500 it becomes. The time is to the response's start, not a
        # stream's end. /health is left out of the log: Fly polls it every 30 s.
        start = time.perf_counter()
        try:
            resp = await call_next(request)
        except Exception:
            _timing(request, 500, start)
            raise
        resp.headers["Server-Timing"] = f"app;dur={_timing(request, resp.status_code, start):.1f}"
        return resp

    def _timing(request: Request, status: int, start: float) -> float:
        ms = (time.perf_counter() - start) * 1000
        route = getattr(request.scope.get("route"), "path", "unmatched")
        if route != "/health":
            log.info("timing %s %s %d %.1f ms", request.method, route, status, ms)
        return ms

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        # same-origin, not no-referrer: under no-referrer Chrome sends
        # "Origin: null" on a form post, and the guard refuses it. Other
        # sites still see no referrer.
        resp.headers["Referrer-Policy"] = "same-origin"
        # img-src added data: for the diagrams the week page carried as
        # server-rendered PNGs (live 2026-09-13: every one was blocked).
        # That page is gone (2026-10-01: a week is read in place, its
        # diagrams fetched from /diagram/); data: stays for the
        # stylesheet's own data:image backgrounds.
        # With session replay on, the page may post to PostHog and run the
        # recorder's compression worker from a blob. Scripts still load from
        # here alone: posthog.js is served from /static/ (replay.js).
        replay = "; connect-src 'self' https://*.posthog.com; worker-src 'self' blob:" if s.posthog_key else ""
        # form-action names the calendar apps because Chrome checks a form's
        # redirect too: /feed/add answers 303 to webcal: or Google Calendar,
        # and with 'self' alone both buttons did nothing (live 2026-09-25).
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; base-uri 'none'; "
            "form-action 'self' webcal: https://calendar.google.com; frame-ancestors 'none'"
            + replay)
        if s.secure_cookies:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp

    def who(request: Request) -> uuid.UUID | None:
        return auth.resolve(engine, request.cookies.get(auth.COOKIE))

    def look(sid: uuid.UUID) -> tuple[str, int]:
        """The student's saved theme and text size, as the dashboard reads them."""
        with db.student_scope(engine, sid) as c:
            row = c.execute(text("SELECT theme, text_size FROM preferences WHERE student_id = :s"), {"s": sid}).first()
        if row is None:
            return "system", 0
        return (row.theme if row.theme in ("system", "light", "dark") else "system"), max(-3, min(3, int(row.text_size)))

    def framed(request: Request, sid: uuid.UUID, row: dict, body: str) -> HTMLResponse:
        """A reader page in the dashboard's frame (Ari, 2026-10-07), its class the current row."""
        from datetime import datetime
        classes, ask, theme, size = dashboard.frame(engine, sid)
        here = dashboard.class_href(dashboard.bare_code(row["course_code"]).upper()) if row.get("course_code") else ""
        return HTMLResponse(dashboard.shell(
            row["title"], here, f"<section class='wide work' data-page=work>{body}</section>", classes,
            datetime.now(dashboard.CAMPUS), auth.csrf_token(s.csrf_secret, request.cookies.get(auth.COOKIE, "")),
            theme, size, earn=billing_db is not None and bool(s.payment_link), ask=ask))

    def guard(request: Request, csrf: str | None, write: bool = True) -> uuid.UUID:
        """The signed-in student, or 403: every state-changing POST needs the
        session's CSRF token and, when the browser sends one, a matching
        Origin. With `write`, the account must be live: an expired account
        is read-only (hosted-behavior §11) and may only sign out, revoke,
        rotate and change settings."""
        cookie = request.cookies.get(auth.COOKIE)
        sid = auth.resolve(engine, cookie)
        if sid is None:
            raise HTTPException(status_code=403, detail="sign in first")
        if write:
            with db.student_scope(engine, sid) as c:
                state = c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar()
            if state not in ("active", "waitlist"):
                raise HTTPException(status_code=403, detail="this account is read-only")
        origin = request.headers.get("origin")
        if origin is not None and origin.rstrip("/") != s.base_url:
            raise HTTPException(status_code=403, detail="wrong origin")
        if not auth.csrf_ok(s.csrf_secret, cookie, csrf):
            raise HTTPException(status_code=403, detail="stale form")
        return sid

    def open_week(sid: uuid.UUID) -> bool:
        """The free week, no card, from the student's agent's first call (Ari, 2026-10-02;
        it was sign-up, decision 2026-09-29). Only a `waitlist` account, checked under the
        lock in the door: one that has paid is active, and an expired one stays read-only."""
        if billing_db is None or not s.payment_link:
            return False
        # The week is the school's: a Careers-only account (Careers on, no Canvas) opens none and is free
        # indefinitely (Ari, 2026-11-22, train 99 review P1), as on /careers/mcp, which never opened one.
        with db.student_scope(engine, sid) as c:
            if c.execute(text(f"SELECT {tools.CAREERS_ONLY_SQL}"), {"s": sid}).scalar():
                return False
        from datetime import datetime
        return billing.open_week(billing_db, sid, datetime.now(dashboard.CAMPUS).date())

    def on_agent_connected(sid: uuid.UUID) -> None:
        """The G2 activation steps at the agent's first call: give the account a
        nightly hour if a legacy row is missing (part 1) and start one run so the
        first artifact is on its way while the student is still in setup (part 2).
        `request_now` is the same job the night queues, one a day and idempotent,
        so this adds nothing when the Canvas paste already queued today's.

        All of it runs on a thread, on an engine of its own, so it neither blocks
        the agent's call nor bills a query to it (the hot-route query counts stay
        exact), and swallows its own failure: a setup nicety must never fail that
        call. Reached by two hooks — whoami's own (tools.ON_AGENT_CONNECTED) when
        a run opens with whoami, and the shared first-call hook (calls.ON_CONNECTED)
        when the first tool is something else. Only one sees the milestone as
        first, so it runs once; the steps are idempotent even if that changes."""
        def run() -> None:
            bg = db.app_engine(s.database_url)
            try:
                # The first call finishes the wizard's agent step; which step it is
                # (claude on the agent path, agent otherwise) follows agent_path. Ahead
                # of the kickoff, so an activation that breaks is still counted.
                with db.student_scope(bg, sid) as c:
                    on_path = bool(c.execute(text(
                        "SELECT agent_path FROM preferences WHERE student_id = :s"), {"s": sid}).scalar())
                funnel.Funnel.agent_connected(bg, sid, on_path)
            except Exception:                              # noqa: BLE001
                log.warning("activation funnel write failed for %s", sid, exc_info=True)
            try:
                jobs.ensure_default_schedule(bg, sid)
                jobs.request_now(bg, sid)
            except Exception:                              # noqa: BLE001
                log.warning("activation kickoff failed for %s", sid, exc_info=True)
            finally:
                bg.dispose()
        threading.Thread(target=run, name="activation", daemon=True).start()

    def on_first_call(sid: uuid.UUID) -> bool:
        """calls.ON_CONNECTED: the agent's first tool call when it is not whoami.
        Open the free week as before, then run the G2 steps. The free week's
        result is returned as it was before G2."""
        opened = open_week(sid)
        on_agent_connected(sid)
        return opened

    from studybuddy_server import calls
    calls.ON_CONNECTED = on_first_call
    tools.OPEN_WEEK = open_week
    tools.REFERRALS = billing.REFERRALS = s.referrals
    tools.ON_AGENT_CONNECTED = on_agent_connected
    def bug_to_plane(sid: uuid.UUID, tool: str, source: str, chatgpt: bool, kind: str, line: str) -> None:
        # After the answer, as the form's copy is: Plane being slow must not hold the agent's call.
        threading.Thread(target=pulse.bug_to_plane, daemon=True,
                         args=(s, sid, tool, source, chatgpt, kind, line, deps.plane_post)).start()
    tools.BUG_TO_PLANE = bug_to_plane if s.plane_api_key and s.plane_workspace and s.plane_project_id else None

    def csrf_field(request: Request) -> str:
        return (f"<input type=hidden name=csrf value='"
                f"{auth.csrf_token(s.csrf_secret, request.cookies.get(auth.COOKIE, ''))}'>")

    def set_cookie(resp: Response, value: str) -> None:
        resp.set_cookie(auth.COOKIE, value, max_age=auth.SESSION_DAYS * 86400,
                        httponly=True, secure=s.secure_cookies, samesite="lax", path="/")

    @app.get("/privacy")
    def privacy() -> HTMLResponse:
        return HTMLResponse(legal.privacy_html(s.support_email or legal.CONTACT_PLACEHOLDER, s.base_url))

    @app.get("/terms")
    def terms() -> HTMLResponse:
        return HTMLResponse(legal.terms_html(s.support_email or legal.CONTACT_PLACEHOLDER, s.base_url))

    @app.get("/google2bf7ff9c2ee1760f.html")
    def google_site_verification() -> PlainTextResponse:
        """Search Console's proof that Ari owns this domain, which Google
        needs before it verifies the consent screen's branding. Removing it
        unverifies the domain."""
        return PlainTextResponse("google-site-verification: google2bf7ff9c2ee1760f.html")

    @app.get("/health")
    def health() -> dict:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return {"ok": True}


    @app.get("/static/{name}")
    def static_file(name: str, v: str = ""):
        found = assets.asset(name)
        if found is None:
            raise HTTPException(status_code=404)
        data, media = found
        tag = assets.version(name)
        # Only the exact version is cacheable: during a rolling deploy a new
        # URL can reach an old machine, and a cached substitute would style
        # the page wrong for as long as it lived (Codex pass I).
        headers = {"ETag": f'"{tag}"', "Cache-Control": "public, max-age=31536000, immutable" if v == tag
                   else "no-store"}
        if media.startswith("video/"):
            # Safari plays a <video> only from a server that answers Range
            # with 206; FileResponse does (2026-09-29).
            return FileResponse(assets.STATIC / name, media_type=media, headers=headers)
        return Response(content=data, media_type=media, headers=headers)

    @app.get("/")
    def home(request: Request, tab: str = "now", said: str = "", mail: str = "", up: str = "", cl: str = "",
             first: str = ""):
        sid = who(request)
        if sid is None:
            return HTMLResponse(site.html(engine, s.base_url))     # the marketing page; it links /auth/google
        with db.student_scope(engine, sid) as c:
            # Setup first (decision 2026-10-01, the second of the day): home is the
            # wizard until the agent has called once, which is when setup is done.
            # Not for an expired account, whose dashboard is read-only and promised.
            linked, state, mid_setup, email = c.execute(text(
                "SELECT sec.canvas_user_id, s.state, s.state <> 'expired' "
                # Not the questions (decision 2026-11-22): the chat asks them later, and the account page must
                # stay reachable before they are answered (Codex gate pass 4).
                "AND NOT EXISTS (SELECT 1 FROM milestones m WHERE m.student_id = s.id AND m.name = 'agent_connected'), "
                "s.email "
                "FROM students s LEFT JOIN student_secrets sec ON sec.student_id = s.id WHERE s.id = :s"),
                {"s": sid}).one()
        if linked is None or mid_setup:
            return RedirectResponse("/onboarding", status_code=303)
        if away := browser(request, sid, email):
            if (email or "").lower() in s.admin_emails:
                return away
            # Not /open (2026-10-04): with the page confirmed it goes straight to claude.ai, and the
            # browser had no way left to sign out. /open stays the bookmark's quick way there.
            # The account, not the work (decision 2026-11-09).
            from datetime import datetime, timezone
            with db.student_scope(engine, sid) as c:
                me = c.execute(text(
                    "SELECT s.name, s.member_no, "
                    "(SELECT at FROM milestones WHERE student_id = s.id AND name = 'agent_connected') AS since, "
                    "(SELECT client FROM agent_calls WHERE student_id = s.id ORDER BY at DESC LIMIT 1) AS agent, "
                    "(SELECT max(at) FROM agent_calls WHERE student_id = s.id) AS last_call, "
                    "(SELECT max(fetched_at) FROM canvas_snapshots WHERE student_id = s.id) AS canvas_at "
                    "FROM students s WHERE s.id = :s"), {"s": sid}).one()
            now = datetime.now(timezone.utc)
            account = connect.Account(email=email or "", name=me.name or "", member_no=me.member_no,
                                      since=me.since.astimezone(dashboard.CAMPUS).date() if me.since else None,
                                      agent=connect.agent_name(me.agent), last_call=me.last_call, canvas_at=me.canvas_at, now=now)
            resp = _page("StudyBuddy", connect.account_page(account, setup_view(request, sid, back="settings"),
                                                       csrf_field(request)), *look(sid), skin=True)
            resp.headers["Cache-Control"] = "no-store"
            return resp
        from datetime import datetime, timedelta, timezone
        view = dashboard.load(engine, sid, datetime.now(timezone.utc))     # on the campus's clock: view.now, view.tz
        now = view.now
        view.own = google_mirror.own_calendar(engine, s.master_keys, sid, s.google_client_id, s.google_client_secret,
                                              now.date(), now.date() + timedelta(days=8), build=deps.google_build,
                                              tz=view.tz)
        view.admin = (view.student.get("email") or "").lower() in s.admin_emails     # the same test as the door's
        view.said = said == "1"
        view.first = first == "1"
        view.mail_open = mail == "1"
        view.upload_said = up
        view.settings_tab = request.query_params.get("s", "")     # the Settings tab (2026-09-29)
        view.in_claude = s.base_url.rstrip("/") if inclaude.from_claude(request.headers, s.csrf_secret) else ""
        view.replay = (s.posthog_key, s.posthog_host) if s.posthog_key else None
        if s.paywall and s.referrals and s.payment_link and view.student.get("state") == "expired":
            view.checkout = billing.checkout_link(s.payment_link, sid, None)   # no one's code: the referrer is stored (0054)
        csrf = auth.csrf_token(s.csrf_secret, request.cookies.get(auth.COOKIE, ""))
        # Settings manages the connections now, so it needs what the setup
        # page needs. Every tab is in the one document, so this is built on
        # every load rather than only for ?tab=settings.
        view.setup = setup_view(request, sid, back="settings")
        view.setup.in_claude = bool(view.in_claude)
        view.in_mac = "StudyBuddyMac/" in request.headers.get("user-agent", "")
        resp =HTMLResponse(dashboard.render(view, now, tab, csrf, cl), headers={"Cache-Control": "no-store"})
        # A secret shown once is shown here too now: the cookie is cleared on
        # the load that displayed it, exactly as the setup page clears it.
        for once in ("studybuddy_feed_once", "studybuddy_helper_once"):
            if request.cookies.get(once):
                resp.delete_cookie(once, path="/")
        return resp

    @app.get("/about")
    def about(request: Request) -> Response:
        """No page of its own: it was a second copy of the landing page.
        Signed out, / is that page. Signed in, / is the app."""
        dest = "/" + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(dest, status_code=301)

    @app.get("/member/next")
    def member_next() -> Response:
        """The next member number and nothing else, for the landing page's card to follow."""
        n, fresh = site.next_reading(engine)
        if n is None:
            return JSONResponse({"next": None}, status_code=503, headers={"Cache-Control": "no-store"})
        return JSONResponse({"next": n}, headers={"Cache-Control": "public, max-age=%d" % site.NEXT_FOR if fresh
                                                  else "no-store"})

    @app.get("/vs/aiapply")
    def vs_aiapply() -> Response:
        """StudyBuddy beside AIApply, cited (plan 2026-10-12, step 8)."""
        return HTMLResponse(site.vs_aiapply(s.base_url))

    @app.get("/canvas-ai-for-students")
    def canvas_ai() -> Response:
        """The answer to "is there a Canvas AI I can set up myself?" (agent discovery plan, 2026-11-11)."""
        return HTMLResponse(answer.page(s.base_url))

    @app.get("/canvas-ai-for-students.md")
    def canvas_ai_md() -> Response:
        return Response(content=answer.markdown(s.base_url), media_type="text/markdown")

    @app.get("/how-it-works")
    def how_it_works() -> Response:
        """The technical half of the marketing page, for anyone (2026-10-04)."""
        return HTMLResponse(site.how(s.base_url))

    @app.get("/launchpad")
    def launchpad() -> Response:
        """StudyBuddy Launchpad: the recruiting service, public and login-free (2026-10-22)."""
        return HTMLResponse(site.launchpad(s.base_url))

    @app.get("/favicon.ico")
    def favicon() -> Response:
        """Browsers ask the root for it on every page, the dashboard's too."""
        data, media = assets.asset("favicon.ico")
        return Response(content=data, media_type=media, headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/robots.txt")
    def robots() -> Response:
        return PlainTextResponse(site.robots(s.base_url))

    @app.get("/index.md")
    def index_md() -> Response:
        return Response(content=site.markdown(), media_type="text/markdown")

    @app.get("/setup.md")
    def setup_md() -> Response:
        return Response(content=site.setup(s.base_url), media_type="text/markdown")

    @app.get("/muse.md")
    def muse_md() -> Response:
        return Response(content=site.muse(s.base_url), media_type="text/markdown")

    @app.get("/llms.txt")
    def llms_txt() -> Response:
        return PlainTextResponse(site.llms(s.base_url))

    @app.get("/sitemap.xml")
    def sitemap() -> Response:
        return Response(content=site.sitemap(s.base_url), media_type="application/xml")

    @app.exception_handler(StarletteHTTPException)
    async def not_found(request: Request, exc: StarletteHTTPException) -> Response:
        """A browser at a wrong address gets a page; an agent, a script or a named 404
        ("no such account") keeps the JSON it had."""
        if exc.status_code == 404 and exc.detail == "Not Found" and "text/html" in request.headers.get("accept", ""):
            return HTMLResponse(site.not_found(), status_code=404)
        return await http_exception_handler(request, exc)

    @app.exception_handler(ClientDisconnect)
    async def hung_up(request: Request, exc: ClientDisconnect) -> Response:
        """The client closed the connection before its body arrived (COAST-216): nobody is
        left to answer, so it is not a server error and not a Sentry event."""
        return Response(status_code=400)

    @app.get("/stamp")
    def stamp(request: Request) -> Response:
        """What the dashboard's body carries as data-stamp; the open tab
        polls it and reloads when it changes."""
        sid = who(request)
        if sid is None:
            raise HTTPException(status_code=401)
        return Response(content=dashboard.stamp(engine, sid), media_type="text/plain",
                        headers={"Cache-Control": "no-store"})

    @app.post("/settings")
    async def settings_save(request: Request) -> Response:
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"), write=False)
        try:
            dashboard.save_settings(engine, sid, form)
        except ValueError as exc:                   # an Instagram handle that is not one (the follow gate)
            raise HTTPException(status_code=400, detail=str(exc))
        # Back to the tab whose Save was pressed (2026-09-29); only a known name reaches the URL.
        # saved=1 has the page say "Saved" once (motion, 2026-09-29): a save used to look like nothing happened.
        group = form.get("s")
        return RedirectResponse(f"/?tab=settings&s={group}&saved=1" if group in dashboard.SETTINGS_TABS
                                else "/?tab=settings&saved=1", status_code=303)

    @app.post("/settings/syllabus")
    async def settings_syllabus(request: Request) -> Response:
        """A syllabus the course never posted (hosted-behavior §3.4). Four of
        the trial student's five courses had none anywhere StudyBuddy can reach,
        and the page told him to upload one with nowhere to do it. The text is
        stored and a run is queued; the reading happens there, not in this
        request."""
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"), write=False)
        back = "/?tab=settings&s=syllabi"
        upload, code = form.get("file"), str(form.get("code") or "").strip().upper()
        name = getattr(upload, "filename", "") or ""
        if not name.lower().endswith(SYLLABUS_TYPES):
            return RedirectResponse(f"{back}&error=type", status_code=303)
        with db.student_scope(engine, sid) as c:
            course = c.execute(text(
                "SELECT co.id FROM enrolments e JOIN courses co ON co.id = e.course_id "
                "WHERE e.student_id = :s AND e.active AND upper(co.code) LIKE :p "
                f"AND {extraction.READING_ID} IS NULL"), {"s": sid, "p": f"{code}%"}).scalar()
            if course is None:
                # Theirs but already read, or not theirs at all: say which.
                mine = c.execute(text(
                    "SELECT count(*) FROM enrolments e JOIN courses co ON co.id = e.course_id "
                    "WHERE e.student_id = :s AND e.active AND upper(co.code) LIKE :p"),
                    {"s": sid, "p": f"{code}%"}).scalar_one()
            else:
                mine = 1
        if course is None:
            return RedirectResponse(f"{back}&error={'have' if mine else 'course'}", status_code=303)
        data = await upload.read()
        try:
            # extract_text reads the document formats; plain text is its own.
            raw = (data.decode("utf-8", "replace") if name.lower().endswith((".txt", ".md"))
                   else await run_in_threadpool(extract_text, name, data, True))
            body = clean_text(raw)
        except Exception:                             # noqa: BLE001 - any unreadable file reads the same
            return RedirectResponse(f"{back}&error=unreadable", status_code=303)
        if len(body.split()) < 40:
            return RedirectResponse(f"{back}&error=unreadable", status_code=303)
        extraction.store_uploaded_syllabus(engine, course, name, body)
        jobs.request_now(engine, sid)
        return RedirectResponse(f"{back}&uploaded={code}", status_code=303)

    @app.post("/settings/classes")
    def settings_classes(request: Request, csrf: str = Form(""), finn: list[str] = Form([])) -> Response:
        """Make notes for, in Settings (plan 2026-10-08): the ticked classes and no others."""
        sid = guard(request, csrf, write=False)
        with db.student_scope(engine, sid) as c:
            staging.choose_classes(c, sid, finn)
        return RedirectResponse("/?tab=settings&s=connectors", status_code=303)

    @app.get("/connections")
    def connections_page() -> Response:
        """The Connections tab's own address, to link and bookmark (decision 2026-11-03)."""
        return RedirectResponse("/?tab=connections", status_code=303)

    @app.post("/connections/linkedin")
    def connections_linkedin(request: Request, csrf: str = Form(""), linkedin_url: str = Form("")) -> Response:
        """The student's LinkedIn profile link, or none when the box is emptied. Only a profile address is kept:
        it goes in their messages, and no agent opens it (decision 2026-10-01)."""
        from studybuddy_server import accounts
        sid = guard(request, csrf, write=False)
        url = accounts.linkedin_url(linkedin_url) if linkedin_url.strip() else None
        if linkedin_url.strip() and url is None:
            raise HTTPException(400, "That is not a LinkedIn profile link: it looks like https://www.linkedin.com/in/yourname")
        with db.student_scope(engine, sid) as c:
            c.execute(text("INSERT INTO preferences (student_id, linkedin_url) VALUES (:s, :u) "
                           "ON CONFLICT (student_id) DO UPDATE SET linkedin_url = EXCLUDED.linkedin_url"), {"s": sid, "u": url})
        return RedirectResponse("/?tab=connections#acct-linkedin", status_code=303)

    @app.post("/settings/hidden")
    def settings_hidden(request: Request, csrf: str = Form(""), hide: list[str] = Form([])) -> Response:
        """Hide from StudyBuddy, in Settings (COAST-60): the ticked classes and no others."""
        sid = guard(request, csrf, write=False)
        with db.student_scope(engine, sid) as c:
            staging.hide_classes(c, sid, hide)
        return RedirectResponse("/?tab=settings&s=connectors", status_code=303)

    @app.post("/publisher")
    def publisher_answer(request: Request, csrf: str = Form(""), item: str = Form(""),
                         answer: str = Form("")) -> Response:
        """Allow or Don't allow the agent into one publisher set (decisions 2026-11-03, 2026-11-09). Only this
        press sets it, on a set still waiting: nothing the agent says in a chat can."""
        sid = guard(request, csrf, write=False)
        try:
            item_id = uuid.UUID(item)
        except ValueError:
            raise HTTPException(status_code=400, detail="unknown set")
        if answer not in ("allow", "deny"):
            raise HTTPException(status_code=400, detail="unknown answer")
        with db.student_scope(engine, sid) as c:
            done = c.execute(text(
                "UPDATE work_items SET brief = brief || jsonb_build_object('publisher_answer', CAST(:a AS text)) "
                "WHERE id = :i AND student_id = :s AND status IN ('queued', 'claimed') AND brief->>'task' = 'prep' "
                "AND brief->'tool'->>'name' IS NOT NULL"), {"a": answer, "i": item_id, "s": sid}).rowcount
        if not done:
            raise HTTPException(status_code=404, detail="no such set waiting")
        return RedirectResponse("/", status_code=303)

    @app.post("/settings/no-syllabus")
    async def settings_no_syllabus(request: Request) -> Response:
        """The student says a class publishes no syllabus, so Today stops
        naming it (2026-09-16); undo=1 takes it back. Their own enrolment
        only: it reaches no one else in the section."""
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"), write=False)
        code = str(form.get("code") or "").strip().upper()
        with db.student_scope(engine, sid) as c:
            changed = c.execute(text(
                "UPDATE enrolments e SET no_syllabus = :v FROM courses co WHERE co.id = e.course_id "
                "AND e.student_id = :s AND e.active AND upper(co.code) LIKE :p"),
                {"v": not form.get("undo"), "s": sid, "p": f"{code}%" if code else "\x00"}).rowcount
        if not changed:
            return RedirectResponse("/?tab=settings&s=syllabi&error=course", status_code=303)
        return RedirectResponse("/?tab=settings&s=syllabi", status_code=303)

    @app.post("/settings/forget-chats")
    async def settings_forget_chats(request: Request) -> Response:
        """Every chat in the Ask window, gone now rather than at 30 days (decision 2026-10-03)."""
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"), write=False)
        with db.student_scope(engine, sid) as c:
            c.execute(text("DELETE FROM ask_turns WHERE student_id = :s"), {"s": sid})
        return RedirectResponse("/?tab=settings&s=account&forgot=1", status_code=303)

    @app.post("/upload")
    async def upload_take(request: Request) -> Response:
        """The Upload page's first post (2026-09-30): files and a pasted
        transcript are read to text and held with StudyBuddy's guess of what each
        is. Nothing is filed until the student has checked it."""
        back = "/?tab=upload"
        try:
            form = await request.form()
        except ClientDisconnect:                    # the student cancelled a large upload: not an error
            return Response(status_code=204)
        except StarletteHTTPException as exc:       # a pasted field over the parser's megabyte: far past one lecture
            if exc.status_code != 400:
                raise
            return RedirectResponse(f"{back}&up=big", status_code=303)
        sid = guard(request, form.get("csrf"))      # a write: an expired account is read-only
        # The spooled uploads themselves: take() reads one at a time, so one file is in memory, not ten.
        files = [(f.filename, f.file) for f in form.getlist("file") if getattr(f, "filename", "")]
        from datetime import datetime
        now = datetime.now(dashboard.CAMPUS).replace(tzinfo=None)
        # Off the event loop: reading a PDF waits on a child process for up to seconds.
        await run_in_threadpool(upload.take, engine, sid, now, files, str(form.get("text") or ""))
        return RedirectResponse(back, status_code=303)

    @app.post("/upload/file")
    async def upload_file(request: Request) -> Response:
        """The second post: file what the student checked, or leave one out
        (its x). A lecture goes where a paste went, a syllabus where the
        Settings form put it."""
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"))
        if form.get("drop"):
            upload.drop(engine, sid, str(form["drop"]))
            return RedirectResponse("/?tab=upload", status_code=303)
        return RedirectResponse(f"/?tab=upload&up={upload.file(engine, sid, form)}", status_code=303)

    @app.post("/upload/change")
    async def upload_change(request: Request) -> Response:
        """Move a filed lecture to another class or day, or remove it, with
        the notes written from it."""
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"))
        did = upload.change(engine, sid, str(form.get("id") or ""), str(form.get("course") or ""),
                            str(form.get("day") or ""), bool(form.get("remove")), str(form.get("src") or "recording"))
        # A move says Saved; "Nothing changed", a refusal and Remove have their own line and no note.
        return RedirectResponse(f"/?tab=upload&up={did}" + ("&saved=1" if did == "moved" else ""), status_code=303)

    @app.post("/helper/lecture")
    async def helper_lecture(request: Request) -> Response:
        """Send to StudyBuddy, the phone shortcut (2026-09-29): the transcript Voice
        Memos made, copied and posted under the helper token. With no class it
        answers the student's classes to pick from. Every answer is a 200
        carrying choices or a message, so the shortcut branches on a key,
        never on a status; a bad token is a 401 that carries a message too."""
        sid = helper.bearer_student(engine, request.headers.get("authorization"))
        if sid is None:
            return JSONResponse({"detail": "helper token missing, revoked, or the account is closed",
                                 "message": "StudyBuddy did not take this shortcut's token. Make a new one in "
                                            "Settings, Recordings, and install Send to StudyBuddy again."}, 401)
        try:
            payload = await request.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            return JSONResponse({"message": "StudyBuddy could not read what the shortcut sent. Reinstall it from Settings."})
        from datetime import datetime
        now = datetime.now(dashboard.CAMPUS).replace(tzinfo=None)
        body, course = str(payload.get("text") or ""), str(payload.get("course") or "")
        try:
            if not course:
                helper.check_text(body)
                # An empty list would reach the shortcut's Otherwise with no message to show.
                listed = helper.choices(engine, sid, now)
                return JSONResponse({"choices": listed} if listed else {
                    "message": "StudyBuddy has none of your classes yet. Connect Canvas in Settings, then send again."})
            placed = helper.paste(engine, sid, course, str(payload.get("day") or now.date().isoformat()), body)
        except helper.Refused as exc:
            return JSONResponse({"message": upload.REFUSED[exc.code]})
        return JSONResponse({"message": f"Filed under {placed.course}. Notes and a quiz come after your agent's next run.",
                             "filed": True})

    @app.get("/exam/{submission_id}")
    def exam_page(request: Request, submission_id: uuid.UUID) -> Response:
        sid = who(request)
        if away := browser(request, sid):
            return away
        if sid is None:
            return RedirectResponse("/", status_code=303)
        from studybuddy_server import srs
        row = documents.latest_for_edit(engine, sid, submission_id)
        if row is None or row["kind"] != "mock_exam":
            return Response("not found", status_code=404)
        try:
            questions = srs.numbered(documents.paper_texts(engine, sid, row)[0])
        except documents.DocumentError:          # a LaTeX paper edited on the site into one that does not compile
            questions = {}
        text_form = "tex" if documents.is_tex(row) else "md"
        boxes = "".join(f"<li><label><input type=checkbox name=missed value={n}><span class=qn>{n}</span>"
                        f"<span>{html.escape(q.splitlines()[0][:140] if q else '')}</span></label></li>"
                        for n, q in sorted(questions.items()))
        note = (row["meta"] or {}).get("notes_to_student") or ""      # a cut-readings notice (Codex pass 1)
        return framed(request, sid, row, _work_head(row)
                      + (f"<p class=note>{html.escape(note)}</p>" if note else "")
                      + f"<p class=wlinks><a href='/work/{row['id']}.pdf'>PDF</a> · <a href='/work/{row['id']}.{text_form}'>{'LaTeX' if text_form == 'tex' else 'Text'}</a> · "
                      f"<a href='/work/{row['id']}/edit'>Edit</a> {_back('mock_exam')}</p>"
                      "<h2 class=wsub>Mark it</h2><p class=dim>Tick the questions you got wrong. Each becomes a card due today.</p>"
                      f"<form method=post action='/exam/{row['id']}/misses'>{csrf_field(request)}<ol class=marks>{boxes}</ol>"
                      "<p><button class=btn>Add to my cards</button></p></form>")

    @app.post("/exam/{submission_id}/misses")
    async def exam_misses(request: Request, submission_id: uuid.UUID) -> Response:
        form = await request.form()
        sid = guard(request, form.get("csrf"))
        from datetime import datetime
        from studybuddy_server import srs
        numbers = [int(v) for v in form.getlist("missed") if str(v).isdigit()]
        srs.add_misses(engine, sid, submission_id, numbers, campus.today(engine, sid))
        return RedirectResponse("/review", status_code=303)

    @app.get("/review")
    def review_page(request: Request, course: str | None = None, item: uuid.UUID | None = None,
                    done: int = 0, again: int = 0, back: str = "") -> Response:
        """One card as one soft sheet (decision 2026-09-30): where it is from,
        the question, its choices as rows, the answer behind Show answer and
        under the question, then the four grades, by name alone. `back` is
        where the cards were opened from, Today ("now") or a class's code,
        carried from card to card so Back returns there (Ari, 2026-09-30).
        `done` is how many were graded this sitting, carried in the
        address so the place ("3 of 12") costs no query. No inline style: the
        policy blocks one, and the card's line breaks were lost to that. In
        the student's saved theme, as the dashboard is. With `again`, the
        deck's every card in the order it was made, due or not, between
        Previous and Next and with no grades: a card is graded when it is
        due and not again (Ari, 2026-09-30)."""
        sid = who(request)
        if away := browser(request, sid):
            return away
        if sid is None:
            return RedirectResponse("/", status_code=303)
        from datetime import datetime
        from studybuddy_server import srs
        today = campus.today(engine, sid)
        done = max(0, min(done, 9999))
        every = bool(again)
        cards = srs.due(engine, sid, today, limit=1, course=course, item=item, every=every, skip=done if every else 0)
        count = srs.due_count(engine, sid, today, course=course, item=item, every=every)
        total = count if every else done + count
        back = _way_back(back)
        kept = {k: v for k, v in (("course", course), ("item", item), ("again", 1 if every else None),
                                  ("done", done or None), ("back", back or None)) if v is not None}
        q = html.escape("?" + urlencode(kept) if kept else "")
        # Back to Today, to the class's Flashcards, or with nowhere named to the Flashcards tab.
        home_ = ("/" if back == "now" else "/?" + urlencode({"tab": "cards", "cl": back}) if back else "/?tab=review")
        top = f"<div class=fctop><a href='{html.escape(home_)}'>‹ Back</a>"
        if not cards:
            said = (f"<h1>That is the deck</h1><p>{srs.cards_word(done)}.</p>" if every and done
                    else f"<h1>Done for today</h1><p>{srs.cards_word(done)} reviewed.</p>" if done
                    else "<h1>Flashcards</h1><p>Nothing due.</p>")
            # No Anki export here (Ari, 2026-09-30): it is under the decks on the Flashcards tab.
            return _page("Review", f"<div class=fc>{top}</div><section class='fcsheet fcdone'>{said}</section></div>",
                         *look(sid))
        # A day whose review block found no free hour gets no calendar nudge.
        # Saying so is the whole point of counting them: a Shabbat observer on
        # the evening window loses every Friday, and silence reads as the feed
        # being broken. Computed only once there are cards to show and only on
        # the sitting's first card, because it costs a full assembly of the
        # day and says the same thing on every card after (Ari, 2026-09-30:
        # slow from card to card).
        from studybuddy_server import feed as _feed
        note = ("<p class=fcnote>No calendar block today -- nothing was free before "
                "the study window closed. The cards are still here.</p>"
                if not done and today in _feed.review_gaps(engine, sid, today) else "")
        card = cards[0]
        hidden = csrf_field(request)
        question, choices = srs.split_front(card["question"])
        # A paper question with its parts, or a long one, reads as text, not as a headline.
        long = " long" if "\n" in question or len(question) > 160 else ""
        rows = ("<ol class=fccs>" + "".join(f"<li><b>{chr(65 + i)}</b>{html.escape(c)}</li>" for i, c in enumerate(choices))
                + "</ol>" if choices else "")
        if every:
            def at(n: int) -> str:
                return html.escape("?" + urlencode({**kept, "done": n} if n else {k: v for k, v in kept.items() if k != "done"}))
            act = ("<nav class=fcnav>" + (f"<a class=fcprev href='/review{at(done - 1)}'>‹ Previous</a>" if done else "<span></span>")
                   + f"<a class=fcnext href='/review{at(done + 1)}'>Next ›</a></nav>"
                   "<p class=fchint>Space shows or hides the answer, the arrow keys move</p>")
        else:
            # The grades by name alone (Ari, 2026-09-30: no need to say when each brings the card back).
            buttons = "".join(f"<button name=grade value={g} class={g}><b>{g.title()}</b></button>" for g in srs.GRADES)
            act = (f"<form class=fcg method=post action='/review/{card['id']}{q}'>{hidden}{buttons}</form>"
                   "<p class=fchint>Space shows or hides the answer, 1 to 4 grade it</p>")
        where = " · ".join(p for p in (srs._code(card["title"]), srs._lecture(card["title"])) if p)
        qclass = f"'fcq{long}'" if long else "fcq"
        return _page("Review", f"<div class=fc>{top}<span class=fcn>{done + 1} of {total}</span></div>"
                     f"<progress class=fcbar value={done} max={total}></progress>{note}"
                     f"<section class=fcsheet><p class=fcfrom>{html.escape(where)}</p>"
                     f"<p class={qclass}>{html.escape(question)}</p>{rows}"
                     "<details class=fcd><summary><span class=sa>Show answer</span><span class=ha>Hide answer</span>"
                     "</summary><div class=fca><h2>Answer</h2>"
                     f"<p>{html.escape(card['answer'])}</p></div></details></section>"
                     f"{act}<form class=fcno method=post action='/review/{card['id']}/cant{q}'>{hidden}"
                     "<button>Can&#x27;t answer this</button></form></div>", *look(sid))

    @app.get("/week/{code}/{monday}.{fmt}")
    def week_download(request: Request, code: str, monday: str, fmt: str) -> Response:
        sid = who(request)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        from datetime import date
        from studybuddy_server import weekly
        try:
            day = date.fromisoformat(monday)
        except ValueError:
            return Response("not found", status_code=404)
        doc = weekly.document(engine, sid, code, day)
        if doc is None or fmt not in ("md", "pdf", "docx"):
            return Response("not found", status_code=404)
        stem = f"{code}-week-of-{monday}"
        if fmt == "md":
            data: bytes = doc.body_markdown.encode()
        else:
            render = documents.DiagramCache(engine, sid).png
            subtitle = f"StudyBuddy, lectures of the week of {day:%d %B %Y}."
            data = (documents.pdf_bytes(doc, subtitle, render, brand=True) if fmt == "pdf"
                    else documents.docx_bytes(doc, subtitle, render, brand=True))
        return Response(data, media_type=documents.MEDIA[fmt],
                        headers=documents.attachment(f"{stem}.{fmt}"))

    @app.get("/diagram/{source_hash}.png")
    def diagram(request: Request, source_hash: str) -> Response:
        """A drawn diagram, by the hash of its source: the Classes reader
        fetches these as the notes open. Only the student's own rows are
        visible, so a hash from another account is a 404."""
        sid = who(request)
        if sid is None:
            raise HTTPException(status_code=401)
        if not re.fullmatch(r"[0-9a-f]{64}", source_hash):
            raise HTTPException(status_code=404)
        with db.student_scope(engine, sid) as c:
            png = c.execute(text("SELECT png FROM diagram_cache WHERE source_hash = :h"), {"h": source_hash}).scalar()
        if not png:
            raise HTTPException(status_code=404)
        # The browser may keep the image but must ask again each time, and
        # the answer above needs the session: a diagram cached before a
        # sign-out is not shown to whoever signs in next (Codex, 2026-09-13).
        headers = {"Cache-Control": "private, no-cache", "ETag": f'"{hashlib.sha256(bytes(png)).hexdigest()}"'}
        if request.headers.get("if-none-match") == headers["ETag"]:
            return Response(status_code=304, headers=headers)
        return Response(bytes(png), media_type="image/png", headers=headers)

    @app.get("/chapter/{submission_id}")
    def chapter(request: Request, submission_id: uuid.UUID) -> Response:
        """The Classes reader's body, fetched when the notes open."""
        sid = who(request)
        if away := browser(request, sid):
            return away
        if sid is None:
            raise HTTPException(status_code=401)
        body = dashboard.chapter_html(engine, sid, submission_id)
        if body is None:
            raise HTTPException(status_code=404)
        return HTMLResponse(body, headers={"Cache-Control": "private, no-cache"})

    @app.get("/chapter/{submission_id}/quiz")
    def chapter_quiz(request: Request, submission_id: uuid.UUID) -> Response:
        """The Quizzes tab's quiz, fetched when it opens (audit 2026-10-04)."""
        sid = who(request)
        if away := browser(request, sid):
            return away
        if sid is None:
            raise HTTPException(status_code=401)
        body = dashboard.quiz_html(engine, sid, submission_id)
        if body is None:
            raise HTTPException(status_code=404)
        return HTMLResponse(body, headers={"Cache-Control": "private, no-cache"})

    def own_notes(sid: uuid.UUID, submission_id: uuid.UUID) -> dict:
        row = documents._load(engine, sid, submission_id)
        if row is None or row["kind"] != "notes" or row["item_kind"] != "notes":
            raise HTTPException(status_code=404)
        return row

    @app.get("/chapter/{submission_id}/share")
    def chapter_share(request: Request, submission_id: uuid.UUID) -> Response:
        """Share a chapter with the class (decision 2026-10-06): make the link, copy it, or turn it off."""
        sid = who(request)
        if away := browser(request, sid):
            return away
        if sid is None:
            raise HTTPException(status_code=401)
        row = own_notes(sid, submission_id)
        link = shared_notes.live(engine, sid, submission_id)
        title = f"<h1>Share {html.escape(row['title'])}</h1>"
        if link is None:
            body = (title + "<p>Anyone with the link can read these notes and the quiz's questions, without "
                    "signing up. They see your first name unless you tick the box.</p>"
                    "<p>Only share if your course allows sharing notes.</p>"
                    f"<form method=post action='/chapter/{submission_id}/share'>{csrf_field(request)}"
                    "<p><label><input type=checkbox name=anonymous value=1> Share without my name</label></p>"
                    "<button>Make a link</button></form>")
        else:
            url = f"{s.base_url}/n/{link['token']}"
            body = (title + f"<p><code class=sharelink>{html.escape(url)}</code> "
                    "<button type=button class=copybtn data-copy>Copy link</button></p>"
                    f"<p class=dim>Opened {link['views']} time(s). {link['signups']} sign-up(s) from it.</p>"
                    f"<form method=post action='/chapter/{submission_id}/share/off'>{csrf_field(request)}"
                    "<button>Turn off link</button></form>")
        return _page("Share with class", body + f"<p>{_back('notes')}</p>")

    @app.post("/chapter/{submission_id}/share")
    async def chapter_share_make(request: Request, submission_id: uuid.UUID) -> Response:
        form = await request.form()
        sid = guard(request, form.get("csrf"))
        own_notes(sid, submission_id)
        shared_notes.share(engine, sid, submission_id, form.get("anonymous") == "1")
        return RedirectResponse(f"/chapter/{submission_id}/share", status_code=303)

    @app.post("/chapter/{submission_id}/share/off")
    async def chapter_share_off(request: Request, submission_id: uuid.UUID) -> Response:
        form = await request.form()
        sid = guard(request, form.get("csrf"), write=False)
        shared_notes.turn_off(engine, sid, submission_id)
        return RedirectResponse(f"/chapter/{submission_id}/share", status_code=303)

    @app.get("/n/{token}")
    def shared_chapter(token: str) -> Response:
        """A chapter a classmate shared, for a signed-out visitor: unlisted, never indexed or cached."""
        headers = {"X-Robots-Tag": "noindex, nofollow", "Cache-Control": "private, no-cache"}
        shared = shared_notes.open_link(engine, token)
        if shared is None:
            return HTMLResponse(_page("Link turned off", "<p>This link is off or never existed. "
                                      "<a href='/'>What is StudyBuddy?</a></p>").body, status_code=404, headers=headers)
        join = f"/r/{shared.referral_code}" if shared.referral_code else "/signup"
        # The link lands in a group chat: its preview names the chapter and whose notes they are.
        who_ = f"{shared.first_name}'s notes" if shared.first_name else "A classmate's notes"
        resp = _page(shared.title, shared_notes.body(shared, join), head_extra="<meta name=robots content=noindex>"
                     + site.head(shared.title, f"{who_} for {shared.title}, shared from StudyBuddy.", s.base_url, f"/n/{token}"))
        resp.headers.update(headers)
        resp.set_cookie(shared_notes.COOKIE, token, max_age=30 * 86400, httponly=True, secure=s.secure_cookies,
                        samesite="lax", path="/")
        return resp

    @app.get("/course/{code}.{fmt}")
    def course_download(request: Request, code: str, fmt: str) -> Response:
        """Every chapter of one course as one document."""
        sid = who(request)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        from studybuddy_server import weekly
        doc = weekly.course_document(engine, sid, code)
        if doc is None or fmt not in ("md", "pdf", "docx"):
            return Response("not found", status_code=404)
        stem = f"{html.escape(code)}-all-lectures"
        if fmt == "md":
            data: bytes = doc.body_markdown.encode()
        else:
            render = documents.DiagramCache(engine, sid).png
            subtitle = "StudyBuddy, every chapter of the course."
            data = (documents.pdf_bytes(doc, subtitle, render, brand=True) if fmt == "pdf"
                    else documents.docx_bytes(doc, subtitle, render, brand=True))
        return Response(data, media_type=documents.MEDIA[fmt],
                        headers=documents.attachment(f"{stem}.{fmt}"))

    @app.get("/week/{code}/{monday}")
    def week(request: Request, code: str, monday: str) -> Response:
        """The Week summaries reader's body, fetched when the week opens."""
        sid = who(request)
        if away := browser(request, sid):
            return away
        if sid is None:
            raise HTTPException(status_code=401)
        from datetime import date
        try:
            day = date.fromisoformat(monday)
        except ValueError:
            raise HTTPException(status_code=404)
        body = dashboard.week_html(engine, sid, code, day)
        if body is None:
            raise HTTPException(status_code=404)
        return HTMLResponse(body, headers={"Cache-Control": "private, no-cache"})

    @app.post("/review/{card_id}")
    def review_grade(request: Request, card_id: uuid.UUID, csrf: str = Form(""), grade: str = Form(""),
                     course: str | None = None, item: uuid.UUID | None = None, done: int = 0, back: str = "") -> Response:
        sid = guard(request, csrf)
        from datetime import datetime
        from studybuddy_server import srs
        graded = srs.grade(engine, sid, card_id, grade, campus.today(engine, sid))
        kept = {k: v for k, v in (("course", course), ("item", item), ("done", max(0, done) + graded or None),
                                  ("back", _way_back(back) or None)) if v is not None}
        return RedirectResponse("/review" + ("?" + urlencode(kept) if kept else ""), status_code=303)

    @app.post("/review/{card_id}/cant")
    def review_cant(request: Request, card_id: uuid.UUID, csrf: str = Form(""),
                    course: str | None = None, item: uuid.UUID | None = None, done: int = 0,
                    again: int = 0, back: str = "") -> Response:
        """Can't answer this: the card is retired, and it is not counted as reviewed."""
        sid = guard(request, csrf)
        from studybuddy_server import srs
        srs.cant_answer(engine, sid, card_id)
        kept = {k: v for k, v in (("course", course), ("item", item), ("again", 1 if again else None),
                                  ("done", max(0, done) or None), ("back", _way_back(back) or None)) if v is not None}
        return RedirectResponse("/review" + ("?" + urlencode(kept) if kept else ""), status_code=303)

    @app.get("/review/anki.txt")
    def review_export(request: Request) -> Response:
        sid = who(request)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        from studybuddy_server import srs
        return Response(srs.anki_tsv(engine, sid), media_type="text/tab-separated-values; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=\"studybuddy-cards.txt\""})

    def careers_work_refused(sid: uuid.UUID | None, submission_id: uuid.UUID) -> bool:
        from studybuddy_server import careers
        return careers.work_refused(engine, sid, submission_id)

    @app.get("/work/{submission_id}/edit")
    def work_edit(request: Request, submission_id: uuid.UUID) -> Response:
        sid = who(request)
        if careers_work_refused(sid, submission_id):      # invite-only Careers (decision 2026-10-24)
            return Response("not found", status_code=404)
        if away := browser(request, sid):
            return away
        if sid is None:
            return RedirectResponse("/", status_code=303)
        row = documents.latest_for_edit(engine, sid, submission_id)
        if row is None:
            return Response("not found", status_code=404)
        if row["kind"] == "project":           # read file by file and downloaded as a zip, not edited here
            return RedirectResponse(f"/work/{row['id']}", status_code=303)
        preview = dashboard.work_body(engine, sid, row) if row["kind"] in ("notes", "doc", "mock_exam") else ""
        return framed(request, sid, row, _work_head(
            row, f"Version {row['version']} · {html.escape(row['kind'])}. Save makes a new version; "
                 f"downloads and the Docs mirror follow it. <a href='/work/{row['id']}'>Read</a>")
            + f"<form method=post action='/work/{row['id']}/edit'>{csrf_field(request)}"
            f"<textarea name=content rows=28 class=editor>"
            f"{html.escape(row['content'])}</textarea><p class=wlinks><button class=btn>Save</button> "
            f"{_back(row.get('item_kind') or row['kind'])}</p></form>"
            + (f"<h2 class=wsub>Preview</h2><div class='nbody preview'>{preview}</div>" if preview else ""))

    @app.post("/work/{submission_id}/edit")
    async def work_save(request: Request, submission_id: uuid.UUID) -> Response:
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"))
        if careers_work_refused(sid, submission_id):      # invite-only Careers (decision 2026-10-24)
            return Response("not found", status_code=404)
        try:
            # Off the event loop: a LaTeX paper is compiled as it is saved, seconds the site must not wait on (Codex pass 2).
            new_id = await run_in_threadpool(documents.save_edit, engine, sid, submission_id, str(form.get("content", "")))
        except KeyError:
            return Response("not found", status_code=404)
        except documents.DocumentError as exc:
            return _page("Not saved", f"<p>{html.escape(str(exc))}</p>")
        from studybuddy_server import tools
        if new_id != submission_id and tools.AFTER_SUBMIT is not None:
            try:                                      # off the loop: it uploads to Drive (Codex gate pass 2)
                await run_in_threadpool(tools.AFTER_SUBMIT, engine, sid, new_id)
            except Exception:                         # noqa: BLE001 - the save stands
                pass
        return RedirectResponse(f"/work/{new_id}/edit?saved=1", status_code=303)

    @app.get("/work/{submission_id}.{fmt}")
    def work_download(request: Request, submission_id: uuid.UUID, fmt: str) -> Response:
        sid = who(request)
        if careers_work_refused(sid, submission_id):      # invite-only Careers (decision 2026-10-24)
            return Response("not found", status_code=404)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        if fmt == "log":
            log = documents.log_for(engine, sid, submission_id)
            return Response(log or "no log yet", media_type="text/plain; charset=utf-8")
        try:
            name, data, media = documents.build(engine, sid, submission_id, fmt)
        except KeyError:
            return Response("not found", status_code=404)
        except documents.DocumentError as exc:
            return _page("Cannot build", f"<p>{html.escape(str(exc))}</p>"
                         f"<p><a href='/work/{submission_id}.log'>Open the log</a></p>")
        return Response(data, media_type=media,
                        headers=documents.attachment(name))

    @app.get("/work/{submission_id}/letter.pdf")
    def work_letter(request: Request, submission_id: uuid.UUID) -> Response:
        """The cover letter in a job's answers, the file an application uploads."""
        sid = who(request)
        if careers_work_refused(sid, submission_id):      # invite-only Careers (decision 2026-10-24)
            return Response("not found", status_code=404)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        try:
            name, data, media = documents.cover_letter(engine, sid, submission_id)
        except KeyError:
            return Response("not found", status_code=404)
        return Response(data, media_type=media, headers=documents.attachment(name))

    @app.get("/work/{submission_id}")
    def work_read(request: Request, submission_id: uuid.UUID) -> Response:
        """The draft read in StudyBuddy, for a student with no Doc (2026-09-23):
        the newest version, the agent's note, an Edit button and the downloads. Declared after the
        download route so `<id>.pdf` never lands here."""
        sid = who(request)
        if careers_work_refused(sid, submission_id):      # invite-only Careers (decision 2026-10-24)
            return Response("not found", status_code=404)
        if away := browser(request, sid):
            return away
        if sid is None:
            return RedirectResponse("/", status_code=303)
        row = documents.latest_for_edit(engine, sid, submission_id)
        if row is None:
            return Response("not found", status_code=404)
        if row["kind"] == "project":
            body = _project_body(row)
        elif row["kind"] in ("tex", "source") or documents.is_tex(row):
            body = f"<pre class=source>{html.escape(row['content'])}</pre>"
        else:
            body = dashboard.work_body(engine, sid, row)
        note = (row["meta"] or {}).get("notes_to_student") or ""
        downloads = " · ".join(f"<a href='/work/{row['id']}.{f}'>{f.upper() if f != 'md' else 'text'}</a>"
                               for f in documents.formats_for(row["kind"], documents.is_tex(row)))
        edit = "" if row["kind"] == "project" else f"<a class=btn href='/work/{row['id']}/edit'>Edit</a> "
        return framed(request, sid, row, _work_head(row)
                      + (f"<p class=note>{html.escape(note)}</p>" if note else "")
                      + f"<p class=wlinks>{edit}"
                      f"<span class=dim>Download: {downloads}</span> {_back(row.get('item_kind') or row['kind'])}</p>"
                      f"<div class=nbody>{body}</div>")

    @app.get("/auth/google")
    def google_start(basic: str = "", new: str = "") -> Response:
        state = secrets.token_urlsafe(16)
        # `new`: the sign-up the extension opened (decision 2026-11-27): no account chooser for a one-account student.
        resp = RedirectResponse(auth.login_url(s.google_client_id, redirect_uri, state, basic=bool(basic),
                                               choose=not new), 303)
        resp.set_cookie("studybuddy_oauth_state", state, max_age=600, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path="/auth")
        resp.set_cookie("studybuddy_oauth_basic", "1" if basic else "", max_age=600, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path="/auth")
        return resp

    def _here(request: Request) -> str:
        """This page's address on STUDYBUDDY_BASE_URL, to come back to after Google. Not str(request.url): behind Fly's
        proxy the app sees http, so that address never matched the https one the callback checks (2026-10-24)."""
        return f"{s.base_url}{request.url.path}" + (f"?{request.url.query}" if request.url.query else "")

    def _connect_return(after: str) -> bool:
        """StudyBuddy for Canvas's Connect page on this site, whatever query it was opened with (a store link adds one):
        compared by scheme, host and path, and the redirect is always the bare path."""
        u, home = urlsplit(after), urlsplit(s.base_url)
        return (u.scheme, u.netloc, u.path) == (home.scheme, home.netloc, "/canvas/ext/connect")

    def _after_login(after: str) -> str:
        # "/" and not "/onboarding": the root handler already decides between
        # the dashboard and the setup page on whether Canvas is linked, and
        # pinning the setup page here answered that question a second way --
        # so a student who finished setup months ago was shown the connector
        # screen on every single sign-in and had to click past it. A student
        # with nothing linked still lands on setup, by that same gate.
        # Earn's own button (/earn/signin) comes back to Earn: that one address, never a prefix of it.
        return (after if after.startswith(f"{s.base_url}/oauth/authorize?")
                else "/earn" if after == f"{s.base_url}/earn"
                else "/open" if after == f"{s.base_url}/open"
                # StudyBuddy for Canvas opens Connect at install; a student signed out of StudyBuddy comes back to it.
                else "/canvas/ext/connect" if _connect_return(after) else "/")

    # The directory reviewer (decision 2026-11-03): one fixed account and a password, only while
    # STUDYBUDDY_REVIEWER_PASSWORD_HASH is set. The brake counts tries on this machine only, each reserved
    # before its check, and at most two checks run at once: each is a 16 MiB scrypt (Codex, 2026-11-03).
    reviewer_tries: list[tuple[float, object]] = []   # (when, which request)
    reviewer_lock, reviewer_checks = threading.Lock(), threading.BoundedSemaphore(2)

    def _reviewer_page(error: str = "", status: int = 200) -> HTMLResponse:
        if not s.reviewer_password:
            raise HTTPException(status_code=404)
        # Login CSRF (Codex, 2026-11-03): the form's token matches a cookie only this site sets, so a page
        # elsewhere that knows the password cannot sign a student's browser in to the shared account.
        token = secrets.token_urlsafe(24)
        resp = _page("Reviewer sign-in", connect.reviewer_form(token, error), skin=True)
        resp.status_code = status
        resp.set_cookie("studybuddy_reviewer_form", token, max_age=600, httponly=True,
                        secure=s.secure_cookies, samesite="strict", path="/reviewer")
        return resp

    @app.get("/reviewer")
    def reviewer_start() -> HTMLResponse:
        return _reviewer_page()

    @app.post("/reviewer")
    def reviewer_sign_in(request: Request, email: str = Form(""), password: str = Form(""),
                         csrf: str = Form("")) -> Response:
        if not s.reviewer_password:
            raise HTTPException(status_code=404)
        if not (csrf and hmac.compare_digest(csrf.encode(), request.cookies.get("studybuddy_reviewer_form", "").encode())):
            raise HTTPException(status_code=403, detail="open the sign-in page and try again")
        now, mine = time.monotonic(), object()
        with reviewer_lock:
            reviewer_tries[:] = [t for t in reviewer_tries if now - t[0] < demo.WINDOW_SECONDS]
            if len(reviewer_tries) >= demo.MAX_FAILURES:
                return _reviewer_page("Too many wrong tries. Wait a few minutes and try again.", 429)
            if not reviewer_checks.acquire(blocking=False):     # turned away unchecked: not a try
                return _reviewer_page("Too many sign-ins at once. Try again in a moment.", 429)
            reviewer_tries.append((now, mine))
        try:
            ok = email.strip().lower() == demo.REVIEWER_EMAIL and auth.reviewer_ok(s.reviewer_password, password)
        finally:
            reviewer_checks.release()
        if not ok:
            return _reviewer_page("That email and password do not match.", 401)
        with reviewer_lock:
            reviewer_tries[:] = [t for t in reviewer_tries if t[1] is not mine]
        _, cookie = auth.sign_in(engine, auth.GoogleIdentity(demo.REVIEWER_SUB, demo.REVIEWER_EMAIL, demo.REVIEWER_NAME))
        resp = RedirectResponse(_after_login(request.cookies.get("studybuddy_after_login", "")), status_code=303)
        set_cookie(resp, cookie)
        resp.delete_cookie("studybuddy_after_login", path="/")
        resp.delete_cookie("studybuddy_reviewer_form", path="/reviewer")
        return resp

    @app.get("/auth/google/callback")
    def google_callback(request: Request, code: str = "", state: str = "", error: str = "") -> Response:
        # A school whose admin blocks Drive refuses the whole request (2026-09-25): ask again
        # for identity alone, once, and let setup offer Docs on their own.
        if (error and state and state == request.cookies.get("studybuddy_oauth_state")
                and not request.cookies.get("studybuddy_oauth_basic")):
            return RedirectResponse("/auth/google?basic=1", status_code=303)
        if not code or not state or state != request.cookies.get("studybuddy_oauth_state"):
            return _page("Sign-in failed", "<p>That sign-in link is stale. <a href='/'>Start again</a>, or "
                         "<a href='/auth/google?basic=1'>Sign in without Google Docs access</a> if Google said your "
                         "school blocks it.</p>")
        try:
            identity = deps.verify(code, redirect_uri)
        except auth.AuthError as exc:
            return _page("Sign-in failed", f"<p>{html.escape(str(exc))}</p><p><a href='/'>Start again</a></p>")
        sid_new, cookie = auth.sign_in(engine, identity)
        if milestones.record(engine, sid_new, "signed_in") and request.cookies.get(funnel.SOURCE_COOKIE):
            funnel.record_source(engine, sid_new, request.cookies[funnel.SOURCE_COOKIE])
        # Who sent them (/r/<code>, decision 2026-09-29): stored once, never oneself.
        if request.cookies.get("studybuddy_ref"):
            # A shared chapter's link (decision 2026-10-06) counts the sign-up it brought, once.
            if billing.set_referrer(engine, sid_new, request.cookies["studybuddy_ref"]):
                if request.cookies.get(shared_notes.COOKIE):
                    shared_notes.count_signup(engine, sid_new, request.cookies[shared_notes.COOKIE])
                # The friend's note to whoever invited them (2026-11-17): only the one sealed for this invite.
                picked = welcome.unseal(s.csrf_secret, request.cookies.get("studybuddy_ref_note"), request.cookies["studybuddy_ref"])
                if picked is not None:
                    billing.note_to_referrer(engine, sid_new, picked)
        # Docs at sign-in (2026-09-25): a first consent that granted Drive connects Google here;
        # one that did not still signs in, and setup offers Docs on their own.
        # Only where there is no grant at all: a broken one may be another Google account's,
        # and replacing it would move the student's Docs without asking (Codex, 2026-09-25).
        if (identity.refresh_token and google_mirror.DOCS_SCOPE in identity.scopes
                and google_mirror.status(engine, sid_new)[0] is None):
            google_mirror.store(engine, s.master_keys, sid_new, identity.refresh_token, identity.email,
                                scopes=set(identity.scopes))
        if billing_db is not None:
            billing.claim_held(billing_db, sid_new, identity.email)
        resp = RedirectResponse(_after_login(request.cookies.get("studybuddy_after_login", "")), status_code=303)
        set_cookie(resp, cookie)
        resp.delete_cookie("studybuddy_oauth_state", path="/auth")
        resp.delete_cookie("studybuddy_oauth_basic", path="/auth")
        resp.delete_cookie("studybuddy_after_login", path="/")
        resp.delete_cookie("studybuddy_ref", path="/")
        resp.delete_cookie("studybuddy_ref_note", path="/")
        resp.delete_cookie(shared_notes.COOKIE, path="/")
        return resp

    @app.get("/settings/export")
    def settings_export(request: Request) -> Response:
        sid = auth.resolve(engine, request.cookies.get(auth.COOKIE))
        if sid is None:
            raise HTTPException(status_code=403, detail="sign in first")
        return Response(account.export_zip(engine, sid), media_type="application/zip",
                        headers={"Content-Disposition": "attachment; filename=studybuddy-export.zip"})

    @app.post("/settings/delete")
    def settings_delete(request: Request, csrf: str = Form(""), confirm: str = Form("")) -> Response:
        sid = guard(request, csrf, write=False)
        # Two presses (Ari, 2026-09-29): only the warning's "Yes, delete" sends confirm=yes.
        if confirm != "yes":
            raise HTTPException(status_code=400, detail="press Yes, delete my account to confirm")
        # The subscription first (decision 2026-09-30): a deleted account must not be charged again. Best
        # effort, as every outside step here is, and told truthfully: the account goes either way.
        try:
            cancelled = cancel_subscriptions(sid)
        except stripe_api.StripeError:
            log.exception("could not cancel the subscription of a deleted account")
            cancelled = -1
        done = account.delete_account(engine, s.master_keys, sid,
                                      google_revoke=deps.google_revoke, canvas_delete=deps.canvas_delete)
        log.info("account deleted: %s", done)
        by_hand = []
        if not done["canvas"]:
            by_hand.append("Canvas: Account, Settings, Approved Integrations, delete the StudyBuddy token")
        if not done["google"]:
            by_hand.append("Google: myaccount.google.com, Security, Third-party access, remove StudyBuddy")
        rest = ("" if not by_hand else "<p>Two things StudyBuddy could not confirm from the other side. Revoke them yourself:</p><ul>"
                + "".join(f"<li>{html.escape(t)}</li>" for t in by_hand) + "</ul>")
        if cancelled == -1:
            where = f" at {html.escape(s.billing_portal)}" if s.billing_portal else ", or write to StudyBuddy support"
            rest += f"<p>StudyBuddy could not reach Stripe. Stripe: cancel your subscription yourself{where}.</p>"
        elif cancelled:
            rest = "<p>Your subscription is cancelled: you will not be charged again.</p>" + rest
        resp = _page("Account deleted", "<h1>Your account is deleted</h1><p>Every grant to StudyBuddy is revoked, "
                     "your coursework, grades and preferences are gone, and this browser is signed out.</p>" + rest
                     # The way out (Ari, 2026-10-01): signed out, / is the marketing page.
                     + "<p><a href='/'>Back to StudyBuddy</a></p>")
        resp.delete_cookie(auth.COOKIE, path="/")
        return resp

    @app.post("/auth/signout")
    def signout(request: Request, csrf: str = Form("")) -> Response:
        guard(request, csrf, write=False)
        auth.sign_out(engine, request.cookies.get(auth.COOKIE))
        resp = RedirectResponse("/", status_code=303)
        resp.delete_cookie(auth.COOKIE, path="/")
        return resp

    @app.get("/r/{code}")
    def referral(code: str, request: Request) -> Response:
        """A friend's referral link (decision 2026-09-29): remembered for thirty days. Since 2026-11-17 it opens a
        welcome page naming who sent it, by first name only, then sign-up; one signed in goes to their own setup.
        The code is checked when the account is made."""
        valid = re.fullmatch(r"c[a-z0-9]{1,20}", code) is not None
        if who(request) is not None:
            return RedirectResponse("/onboarding", status_code=303)
        if not s.referrals:     # off (decision 2026-11-21): the plain landing page, the referrer still kept quietly
            resp = RedirectResponse("/", status_code=303)
            if valid:
                resp.set_cookie("studybuddy_ref", code, max_age=30 * 86400, httponly=True, secure=s.secure_cookies,
                                samesite="lax", path="/")
            return resp
        first, notes = None, False
        if valid:
            with engine.connect() as c:
                first, notes = c.execute(text("SELECT referrer_first_name(:c), referrer_takes_notes(:c)"),
                                         {"c": code}).one()
        # The note picker only where a note can arrive (Codex pass 4): a living referrer who is not a creator.
        resp = HTMLResponse(welcome.page(first, s.base_url, f"/r/{code}" if valid else "/r", code if notes else None),
                            headers={"Cache-Control": "private, no-cache", "X-Robots-Tag": "noindex"})
        if valid:
            resp.set_cookie("studybuddy_ref", code, max_age=30 * 86400, httponly=True, secure=s.secure_cookies,
                            samesite="lax", path="/")
        # A note waiting from an earlier visit answers that visit's invite only (Codex pass 1): a new look clears it.
        resp.delete_cookie("studybuddy_ref_note", path="/")
        return resp

    def same_origin(request: Request) -> bool:
        """The form was sent from StudyBuddy's own page (Codex pass 1): Origin, or failing that Referer, is this site."""
        mine = {s.base_url.rstrip("/"), f"{request.url.scheme}://{request.url.netloc}"}
        origin = request.headers.get("origin")
        if origin:
            return origin.rstrip("/") in mine
        referer = request.headers.get("referer") or ""
        return any(referer == m or referer.startswith(m + "/") for m in mine)

    @app.post("/r/{code}/accept")
    def referral_accept(code: str, request: Request, note: str = Form("none")) -> Response:
        """Accept the invite (Ari, 2026-11-17): remember the code, as the link does, and the friend's note to whoever
        invited them, cleaned and capped; the note is attached to their join once the account is made. StudyBuddy sends
        nothing: the inviter's own Muse quotes it with the join news."""
        if not same_origin(request):
            return Response("That form has to be sent from StudyBuddy's own page.", status_code=403)
        if who(request) is not None:
            return RedirectResponse("/onboarding", status_code=303)
        # A page that navigates, not a 303 (Codex pass 2): the page's form-action policy blocks a form's redirect chain
        # from reaching Google's sign-in, the same reason _handoff exists for the consent form.
        resp = _handoff("/auth/google", "Google sign-in")
        resp.delete_cookie("studybuddy_ref_note", path="/")
        if re.fullmatch(r"c[a-z0-9]{1,20}", code):
            resp.set_cookie("studybuddy_ref", code, max_age=30 * 86400, httponly=True, secure=s.secure_cookies,
                            samesite="lax", path="/")
            if (picked := welcome.note_id(note)) is not None:
                resp.set_cookie("studybuddy_ref_note", welcome.seal(s.csrf_secret, code, picked), max_age=30 * 86400,
                                httponly=True, secure=s.secure_cookies, samesite="lax", path="/")
        return resp

    @app.get("/signup")
    def signup_page(request: Request) -> Response:
        """Where the marketing page's buttons land (decision 2026-09-14: no
        waitlist). Signed in already: straight to the setup page."""
        if who(request) is not None:
            return RedirectResponse("/onboarding", status_code=303)
        # StudyBuddy for Canvas is the only way in (decision 2026-11-27): a phone or a browser that is not Chrome is sent
        # to Chrome on a computer.
        phone = not onboarding.is_chrome(request.headers.get("user-agent"))
        return HTMLResponse(site.SiteChrome.document(
            "Start StudyBuddy", f"<main class='page sheet'>{onboarding.on_a_computer()}</main>" if phone else onboarding.signup(s.base_url), s.base_url, "/signup", onboarding.SIGNUP_DESC,
            css_before=f"<link rel=stylesheet href='{assets.url('studybuddy.css')}'>",
            # The landing page's white look (2026-11-09): site.css after studybuddy.css, no skin. Setup after
            # sign-in wears skin.css, white since the same day.
            js_after=f"<script defer src='{assets.url('studybuddy.js')}'></script>",
            html_attrs=" data-theme=light"))

    def came_from(back: str, group: str = "connectors") -> tuple[str, str]:
        """(where to send the student, what path a one-shot cookie needs).

        The connector forms used to pin "/onboarding", so pressing Disconnect
        in Settings threw the student onto the setup wizard. The cookie path
        travels with the destination and is not decoration: a rotated feed
        URL and a new helper token are shown ONCE and only their hash is
        stored, so a cookie scoped to /onboarding when the student is standing
        on / loses the secret for good.
        """
        if back == "connections":                       # the Connections tab's Disconnect (2026-11-03)
            return "/?tab=connections", "/"
        return (f"/?tab=settings&s={group}", "/") if back == "settings" else ("/onboarding", "/onboarding")

    def setup_view(request: Request, sid: uuid.UUID, error: str = "",
                   back: str = "") -> onboarding.Setup:
        """Everything the setup page shows for this student.

        `back` names the surface these blocks are being rendered on. It rides
        in the CSRF field, which every block already interpolates into its
        forms, so a Disconnect pressed in Settings returns to Settings
        without a single block having to know it moved."""
        def student():
            with db.student_scope(engine, sid) as c:
                return c.execute(text(
                    "SELECT s.email, s.state, s.expires_on, sec.canvas_user_id, s.founding, s.unlocked_at IS NOT NULL AS unlocked, "
                    "EXISTS (SELECT 1 FROM payments q WHERE q.student_id = s.id AND q.amount_cents > 0) AS charged, "
                    f"{token_health.LAPSE_SQL}, sec.canvas_token IS NOT NULL AS has_token, now() AS db_now, "
                    # Anything Stripe opened, a $0 card trial or a 100%-off subscription included: it can still bill
                    # (Codex pass 1). A comp or the no-card week is StudyBuddy's own.
                    "EXISTS (SELECT 1 FROM payments q WHERE q.student_id = s.id AND (q.amount_cents > 0 OR "
                    "(q.product <> 'comp' AND q.session_id NOT LIKE 'week:%'))) AS subscribed "
                    "FROM students s LEFT JOIN student_secrets sec ON sec.student_id = s.id WHERE s.id = :s"
                ), {"s": sid}).one()
        st = student()
        with db.student_scope(engine, sid) as c:
            # The student's own Canvas (G1, 2026-10-22): the school they are bound to, else the one their email's
            # domain names (a subdomain counts), else YU. One statement, as the fixed lookup was.
            uni = c.execute(text(
                "SELECT u.slug, u.canvas_origin FROM universities u, "
                "(SELECT university_id, lower(split_part(email, '@', 2)) AS dom FROM students WHERE id = :s) me "
                "ORDER BY (u.id = me.university_id) IS TRUE DESC, "
                "EXISTS (SELECT 1 FROM unnest(u.email_domains) d WHERE me.dom = lower(d) OR me.dom LIKE '%.' || lower(d)) DESC, "
                "u.slug = 'yu' DESC LIMIT 1"), {"s": sid}).first()
            slug, origin = (uni.slug, uni.canvas_origin) if uni else ("yu", None)
            # Made for you (plan 2026-09-29): what the first run would write, oldest
            # first, in the same statement so setup costs no extra query.
            (agent, first_call, added_here, goal, window, agent_name, feed_skipped, ready, waiting, on_path,
             instagram, chosen) = c.execute(text(
                "SELECT p.agent, (SELECT at FROM milestones WHERE student_id = :s AND name = 'agent_connected'), "
                "COALESCE((SELECT at FROM milestones WHERE student_id = :s AND name = 'canvas_linked') "
                " < (SELECT at FROM milestones WHERE student_id = :s AND name = 'agent_connected'), false), "
                "p.goal, p.study_window, p.agent_name, COALESCE(p.calendar_skipped, false), "
                "(SELECT array_agg(title ORDER BY created_at, title) FROM (SELECT title, created_at FROM work_items "
                " WHERE student_id = :s AND status IN ('queued', 'claimed') ORDER BY created_at, title LIMIT 3) w), "
                "(SELECT count(*) FROM work_items WHERE student_id = :s AND status IN ('queued', 'claimed')), "
                "COALESCE(p.agent_path, false), p.instagram, p.agent_chosen_at IS NOT NULL "
                "FROM (SELECT :s AS id) me LEFT JOIN preferences p ON p.student_id = me.id"), {"s": sid}).one()
            ready = ready or []
            names = c.execute(text(
                "SELECT co.name, co.code, co.id, e.active, e.finn_on, e.dropped FROM enrolments e "
                "JOIN courses co ON co.id = e.course_id WHERE e.student_id = :s ORDER BY co.name"), {"s": sid}).all()
        night = jobs.run_prefs(engine, sid)
        hidden = csrf_field(request) + (f"<input type=hidden name=back value={back}>" if back else "")
        v = onboarding.Setup(email=st.email, state=st.state, base_url=s.base_url, hidden=hidden, back=back,
                             canvas_user_id=st.canvas_user_id, canvas_origin=origin, error=ERRORS.get(error, ""),
                             token_lapse=bool(st.canvas_user_id and st.has_token
                                              and token_health.lapsing(st.token_expires, st.token_refused,
                                                                       st.db_now.date())),
                             agent=agent or "claude", agent_chosen=bool(chosen), run_hour=night.hour, run_tz=night.tz, first_call=first_call,
                             added_here=bool(added_here),
                             courses=[display_name(r.name, bare_code(r.code or "")) for r in names if not r.dropped],
                             classes=[(r.id, display_name(r.name, bare_code(r.code or "")), r.finn_on)
                                      for r in names if r.active and not r.dropped],
                             hide_list=[(r.id, display_name(r.name, bare_code(r.code or "")), r.dropped)
                                        for r in names if r.active],
                             goal=goal, study_window=window or "evening", agent_name=agent_name, feed_skipped=feed_skipped,
                             instagram=instagram, ready=list(ready),
                             ready_more=max(0, waiting - len(ready)), agent_path=bool(on_path),
                             chrome=onboarding.is_chrome(request.headers.get("user-agent")), canvas_slug=slug)
        if st.canvas_user_id and not v.courses and not back:
            v.courses = classes_from_cookie(request)
        if st.canvas_user_id:
            v.feed_once = request.cookies.get("studybuddy_feed_once") or None
            v.has_feed = feed.has_feed(engine, sid)
        if s.payment_link:
            code = billing.referral_code(engine, sid)
            # Cash in dollars, free months in months (decision 2026-09-30): a month is not its price.
            ledger = billing.ledger(engine, sid)
            cash = [r for r in ledger if r["kind"] != "month"]
            v.owed = sum(r["amount_cents"] for r in cash if r["status"] == "owed")
            v.paid = sum(r["amount_cents"] for r in cash if r["status"] == "paid")
            # amount > 0: a refund's take-back row is a month too, and is not one to give.
            months = [r for r in ledger if r["kind"] == "month" and r["amount_cents"] > 0]
            v.owed_months = sum(1 for r in months if r["status"] == "owed")
            v.given_months = sum(1 for r in months if r["status"] == "paid")
            # The free week while it runs: a trial with no payment after it (decision 2026-09-25).
            from datetime import datetime, timedelta
            with db.student_scope(engine, sid) as c:
                week = c.execute(text(
                    "SELECT p.paid_at, p.session_id, p.expires_on, "
                    "EXISTS (SELECT 1 FROM payments q WHERE q.student_id = :s AND q.product <> 'trial') AS paid, "
                    "EXISTS (SELECT 1 FROM payments q WHERE q.student_id = :s AND q.product <> 'trial' "
                    "AND q.paid_at >= p.paid_at) AS later "
                    "FROM payments p WHERE p.student_id = :s AND p.product = 'trial'"), {"s": sid}).first()
            # Opened at sign-up (2026-09-29), not by Stripe's card-first trial: no subscription while
            # it runs or after it ends, until any other payment at all -- not one stamped later, since
            # paid_at is a transaction's start and can predate the week it followed (Codex 2026-09-29).
            v.no_card = week is not None and week.session_id.startswith("week:") and not week.paid
            card_week = week is not None and not week.session_id.startswith("week:") and not week.later
            if st.state == "active" and (v.no_card or card_week):
                # The stored end is the one shown for the sign-up week (paid_at + 7 slips a day across
                # the clock change); Stripe's stores its card grace, so it keeps paid_at + 7.
                ends = (week.expires_on if v.no_card else
                        (week.paid_at + timedelta(days=billing.STRIPE_TRIAL_DAYS)).astimezone(dashboard.CAMPUS).date())
                v.trial_ends = ends if ends >= datetime.now(dashboard.CAMPUS).date() else None
            if st.state == "expired" and v.no_card:
                v.trial_ended = week.expires_on
            # Every account from before billing came back is a founder, comped for good (decision 2026-11-08).
            # One who once paid may still hold a Stripe subscription, so they keep the way to cancel it.
            v.founding, v.charged, v.subscribed = st.state == "active" and st.founding, st.charged, st.subscribed
            if not (v.subscribed or s.referrals) and billing_db is not None:
                # A Stripe customer is a subscription though its opening payment was deduplicated away (Codex pass
                # 2); the student cannot read stripe_customers, so the billing door is asked, only when it matters.
                v.subscribed = bool(billing.student_customers(billing_db, sid))
            v.unlocked = st.state == "active" and st.unlocked     # three friends: free for good (decision 2026-11-16)
            if v.unlocked:     # no week to run out and nothing to buy (Codex pass 1); a held subscription keeps its portal
                v.trial_ends = None
            v.plan = ("free for good, as a founding member" if v.founding else
                      "free for good: 3 friends started using StudyBuddy" if v.unlocked else
                      f"free trial until {onboarding.short_date(v.trial_ends)}" if v.trial_ends else
                      f"active until {st.expires_on}" if st.state == "active" and st.expires_on else
                      "free trial ended, read-only" if st.state == "expired" and v.no_card else
                      "ended, read-only" if st.state == "expired" else "not started")
            v.referral = billing.referral_link(s.base_url, code)
            v.checkout = billing.checkout_link(s.payment_link, sid, None) if s.paywall and not v.unlocked else ""
            v.reward = billing.reward(engine, sid)
            v.friends = billing.friends(engine, sid)
            v.creator = billing_db is not None and billing.is_creator(billing_db, sid)
            v.portal = s.billing_portal
            v.referrals = s.referrals
            if not s.referrals:     # StudyBuddy is totally free (decision 2026-11-21): no week, no friends, nothing to buy
                v.trial_ends = v.trial_ended = None
                v.checkout = ""     # free mode wins over STUDYBUDDY_PAYWALL: nothing is sold (Codex pass 1)
                v.plan = ("free for good, as a founding member" if v.founding else
                          "ended, read-only" if st.state == "expired" else "free")
                if not v.creator:   # a creator's link stays theirs (Ari, 2026-11-21)
                    v.referral, v.friends = "", []
            v.support = s.support_email
            v.payout = billing.payout_handle(engine, sid) or ""
        v.run = jobs.latest_run_job(engine, sid)
        v.helper_once = request.cookies.get("studybuddy_helper_once") or None
        v.helpers = helper.live_count(engine, sid)
        g_status, v.google_email, g_scopes = google_mirror.state(engine, sid)
        v.google = g_status or ""
        v.google_extras = google_mirror.CALENDAR_SCOPE in g_scopes
        # What an agent is doing, so the Mac app's own grant stays out of it (decision 2026-11-02).
        grants = [g for g in oauth.grants(engine, sid) if g["client_id"] != oauth.MAC_CLIENT_ID]
        v.grants = grants
        v.connections = len(grants)
        v.clients = sorted({(g["client_name"] or "").strip() for g in grants} - {""})
        # One line an agent: a reconnect leaves a second grant under the same name,
        # and the agent's last call is the newest among them.
        newest: dict = {}
        for g in grants:
            name = (g["client_name"] or "").strip() or "Your agent"
            if name not in newest or (g["last_used"] and (newest[name] is None or g["last_used"] > newest[name])):
                newest[name] = g["last_used"] or newest.get(name)
        v.agent_calls = sorted(newest.items())
        v.agent_called = oauth.last_agent_call(engine, sid)
        with db.student_scope(engine, sid) as c:
            # The waiting count, and whether a first artifact exists (any submission): G2 activation shows
            # the student their first piece of work on the setup-complete page. One statement, no extra query.
            row = c.execute(text("SELECT (SELECT count(*) FROM work_items WHERE student_id = :s "
                                 "AND status IN ('queued', 'claimed')), "
                                 "EXISTS (SELECT 1 FROM submissions WHERE student_id = :s)"), {"s": sid}).one()
            v.waiting, v.first_artifact = row[0], bool(row[1])
        return v

    @app.get("/stamp/setup")
    def setup_stamp(request: Request) -> Response:
        """What the setup page carries as data-watch while it follows a run or
        waits for the agent; studybuddy.js asks every 20 s and reloads when it moves."""
        sid = who(request)
        if sid is None:
            raise HTTPException(status_code=401)
        return Response(content=onboarding.watch_key(setup_view(request, sid)), media_type="text/plain",
                        headers={"Cache-Control": "no-store"})

    def setup_page(request: Request, sid: uuid.UUID, v: onboarding.Setup) -> Response:
        # While a run is open the page follows it rather than asking for a
        # press, and never on a settled page. studybuddy.js asks /stamp/setup and
        # reloads only when the page would change: a meta refresh started a
        # screen reader over every 20 s (axe, page map 2026-10-07). Without
        # script the refresh stays, named, not bare: the paste renders this
        # page on POST /onboarding/canvas, and a bare refresh GETs that (405).
        # Inside Claude the page is drawn from its body and /stamp answers
        # nothing, so there is nothing to watch with there.
        on_site = not inclaude.from_claude(request.headers, s.csrf_secret)
        watch = on_site and (onboarding.run_open(v) or onboarding.agent_pending(v) or onboarding.chat_waiting(v))
        resp = _page("Set up StudyBuddy", onboarding.render(v), *look(sid),
                     head_extra="<noscript><meta http-equiv=refresh content='20;url=/onboarding'></noscript>" if watch else "",
                     main_extra=f" data-watch='{html.escape(onboarding.watch_key(v), quote=True)}'" if watch else "",
                     # The site's look on the site; inside Claude, the app's (Ari, 2026-10-08).
                     skin=on_site)
        # A shown-once secret is cleared only by the page that shows it (one
        # step per page, 2026-09-28): the feed on the calendar step; a helper
        # token never here, since recordings live in Settings.
        if request.cookies.get("studybuddy_feed_once") and onboarding.current_step(v) == "calendar":
            resp.delete_cookie("studybuddy_feed_once", path="/onboarding")
        return resp

    @app.get("/onboarding")
    def onboarding_page(request: Request, error: str = "", replay: str = "", go: str = "") -> Response:
        sid = who(request)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        v = setup_view(request, sid, error)
        # Canvas connects only through StudyBuddy for Canvas (decision 2026-11-27): a phone stops here until it is linked.
        if not v.canvas_user_id and onboarding.is_phone(request.headers.get("user-agent")):
            return _page("Start StudyBuddy on your computer", onboarding.on_a_computer(), *look(sid), skin=True)

        def handover() -> Response:
            """The wizard to Today (decision 2026-10-01): a thinking line for
            five seconds, then the page goes on by itself. Once: the cookie
            names the student, so a second account in one browser gets its
            own, and it lasts the year, so the wizard reopened months later skips it."""
            # Inside Claude, Today at once (Codex, 2026-10-08): the page there is drawn by the
            # artifact, and the opening's timer would move the artifact itself.
            if request.cookies.get(OPENED_COOKIE) == str(sid) or inclaude.from_claude(request.headers, s.csrf_secret):
                return RedirectResponse("/", status_code=303)
            # studybuddy.js moves on after the line (data-go), and the link does not wait; the
            # refresh only without script, where axe cannot see it (page map 2026-10-07).
            resp = _page("Opening StudyBuddy", onboarding.opening(v.first_artifact), *look(sid),
                         head_extra="<noscript><meta http-equiv=refresh content='5;url=/'></noscript>", skin=True)
            resp.set_cookie(OPENED_COOKIE, str(sid), max_age=365 * 86400, httponly=True, secure=s.secure_cookies,
                            samesite="lax", path="/onboarding")
            return resp
        # "Open your dashboard", which only an ended account is offered, leaves the same way.
        if go and onboarding.may_leave(v):
            return handover()
        if (onboarding.current_step(v) == "agent" and v.connections and not onboarding.agent_running(v)
                and not replay):
            # Due this week, above what is ready (plan 2026-09-29): the wizard's
            # first-run page only, so Settings and Today pay nothing for it.
            from studybuddy.dashboard import due_countdown, upcoming_deadlines
            from studybuddy_server import campus
            today = campus.today(engine, sid)
            v.due = [(e.summary, due_countdown(e.start.date(), today), (e.start.date() - today).days <= 2)
                     for e in upcoming_deadlines(feed.events_for(engine, sid, today), today, limit=None)
                     if (e.start.date() - today).days <= 7][:6]
        # A token lapsing or refused (2026-11-22) is the one thing left to do here: the Canvas step, which now asks for
        # the extension (decision 2026-11-27), comes before "You're set" and before Settings, at the very link whoami hands the agent (Codex gate pass 1).
        if replay or v.token_lapse:
            v.replay = True
            return setup_page(request, sid, v)
        # The wizard is for setting up, and Settings is for managing what is
        # set up (Ari, 2026-09-19). A student past both gates has nothing to
        # do here, so this stops being a page they get sent to and becomes a
        # page they can still reach.
        #
        # Canvas, the feed, and an agent that has called once (2026-09-28: the
        # night is optional; the first run is a Do my work press). Not the
        # agent step's own tick: that reopens after three quiet nights, and
        # gating on it would drop a settled student back into the wizard
        # weeks later; the first call is a milestone and stays. Without the
        # agent at all, a student who had added the calendar was sent to
        # Settings before step 4, and every "Connect your agent" link on the
        # dashboard landed there too (live 2026-09-25). Just finished, the
        # student lands on Today, which says so for a day.
        if onboarding.set_up(v) and v.agent_path and v.state != "expired" and not error:
            # No dashboard for a student set up in a chat (decision 2026-11-22; Muse since 2026-11-09): the page
            # says so, names the chat and stays. An ended account goes on below, to the way to subscribe (Codex).
            return _page("StudyBuddy is set up", onboarding.chat_done(v), *look(sid), skin=True)
        if onboarding.set_up(v) and not error and not v.feed_once:
            if inclaude.from_claude(request.headers, s.csrf_secret):
                # The StudyBuddy page in Claude: straight to Today, which starts the first run in ChatGPT (2026-10-10).
                return RedirectResponse("/?first=1" if onboarding.just_set(v) else "/", status_code=303)
            if not onboarding.just_set(v):
                return RedirectResponse("/?tab=settings", status_code=303)
            return handover()
        # The view is the step the student is really shown (G1): recorded here, where setup_page is returned,
        # not before the set_up redirect above, so a settled account reopening /onboarding never bumps a step.
        if v.state != "expired":
            step = onboarding.current_step(v)
            if step != "done":
                funnel.record(engine, sid, step, "view")
        return setup_page(request, sid, v)

    @app.post("/onboarding/questions")
    def onboarding_questions(request: Request, csrf: str = Form(""), agent_name: str | None = Form(None), window: str = Form(""),
                             skip: str = Form(""), instagram: str = Form(""), classes: str = Form(""),
                             finn: list[str] = Form([])) -> Response:
        """Meet Finn (decision 2026-10-01): the agent's name and the study time.
        Skip keeps both as they are; a study time outside the list changes
        nothing. The goal is not asked any more: the row's goal is written
        only as the mark that this page is done (onboarding.current_step)."""
        sid = guard(request, csrf)
        from studybuddy_server import naming
        window = window if window in ("morning", "afternoon", "evening") and not skip else None
        try:
            handle = follow.clean(instagram)     # the follow gate, Skip or not; an empty field keeps what is stored
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        # The follow gate no longer holds this page (G1, 2026-10-22): the handle is asked after the first run
        # (onboarding.later_block, Settings, and the agent through whoami); the gate itself still runs at Ari's upload.
        named = agent_name is not None and not skip      # the name is a Settings field now; absent keeps it
        with db.student_scope(engine, sid) as c:
            # The night's hour from the study time, set once when this page is first answered (G1): no routine
            # step to make it nightly at an hour the student picks. Settings changes it after.
            c.execute(text(
                "INSERT INTO preferences (student_id, goal, agent_name, study_window, instagram, run_hour) "
                "VALUES (:s, 'improve', :n, COALESCE(CAST(:w AS text), 'evening'), :ig, :h) "
                "ON CONFLICT (student_id) DO UPDATE SET goal = COALESCE(preferences.goal, 'improve'), "
                "agent_name = CASE WHEN :answered THEN EXCLUDED.agent_name ELSE preferences.agent_name END, "
                "instagram = COALESCE(EXCLUDED.instagram, preferences.instagram), "
                "run_hour = CASE WHEN preferences.goal IS NULL THEN EXCLUDED.run_hour ELSE preferences.run_hour END, "
                "study_window = COALESCE(CAST(:w AS text), preferences.study_window), updated_at = now()"),
                {"s": sid, "n": naming.clean(agent_name) if named else None, "w": window, "answered": named,
                 "ig": handle, "h": onboarding.night_hour(window or "evening")})
            if classes and not skip:         # Make notes for (plan 2026-10-08); Skip keeps every class on
                staging.choose_classes(c, sid, finn)
        funnel.record(engine, sid, "questions", "skip" if skip else "done")
        return RedirectResponse("/onboarding", status_code=303)

    @app.post("/onboarding/calendar")
    def onboarding_calendar(request: Request, csrf: str = Form("")) -> Response:
        """Skip on the calendar page (decision 2026-10-01): remembered, so the
        wizard moves on without a feed. Today still offers the two Add buttons."""
        sid = guard(request, csrf)
        with db.student_scope(engine, sid) as c:
            c.execute(text(
                "INSERT INTO preferences (student_id, calendar_skipped) VALUES (:s, true) "
                "ON CONFLICT (student_id) DO UPDATE SET calendar_skipped = true, updated_at = now()"), {"s": sid})
        funnel.record(engine, sid, "calendar", "skip")
        return RedirectResponse("/onboarding", status_code=303)

    @app.post("/onboarding/agent")
    def onboarding_agent(request: Request, agent: str = Form("claude"), csrf: str = Form(""),
                         back: str = Form("")) -> Response:
        sid = guard(request, csrf, write=False)
        dashboard.save_agent(engine, sid, agent)
        if back != "settings":
            funnel.record(engine, sid, "agent", "click")
        # The wizard jumps to the step; Settings has no steps to jump to.
        return RedirectResponse(came_from(back)[0] + ("" if back == "settings" else "#step4"),
                                status_code=303)

    @app.post("/onboarding/canvas")
    def onboarding_canvas(request: Request, token: str = Form(...),
                          university: str = Form("yu"), csrf: str = Form("")) -> Response:
        sid = guard(request, csrf)
        if not token_limiter.allow(str(sid)):
            return RedirectResponse("/onboarding?error=limit", status_code=303)
        try:
            linked = canvas_link.link_canvas(engine, s.master_keys, sid, university, token, deps.prove)
        except canvas_link.LinkError as exc:
            return RedirectResponse(f"/onboarding?error={error_code(exc)}", status_code=303)
        billing.canvas_linked(engine, sid)
        funnel.record(engine, sid, "canvas", "done")
        # The first ingest starts here, not at 01:00 (trial, 2026-09-15): the
        # account the student just linked fills in while they are still on
        # the page, and the setup page reports where the run has got to.
        jobs.request_now(engine, sid)
        # The classes, now (decision 2026-09-16): one more call to Canvas on
        # the token just proved, rendered on this response rather than after
        # a redirect. If that call fails the link stands and the run fills in.
        v = setup_view(request, sid)
        try:
            v.courses = deps.courses(v.canvas_origin or "", canvas_link.clean_token(token),
                                     str(linked.canvas_user_id))
        except Exception:                                  # noqa: BLE001 - a nicety, never a failure
            log.warning("course list on the paste failed for %s", sid, exc_info=True)
        resp = setup_page(request, sid, v)
        # The page refreshes itself while the run is out, and the list went
        # with the first refresh (2026-09-25): it rides in a cookie until the
        # run's own enrolments replace it. Only the student's own class names.
        if v.courses:
            resp.set_cookie(CLASSES_COOKIE, base64.urlsafe_b64encode(json.dumps(v.courses).encode()).decode(),
                            max_age=900, httponly=True, secure=s.secure_cookies, samesite="lax", path="/onboarding")
        return resp

    @app.post("/canvas/click")
    def canvas_clicked(code: str = Form(""), token: str = Form(""), origin: str = Form(""),
                       expires: str = Form("")) -> Response:
        """The Connect Canvas bookmark's post, from the student's Canvas tab
        (decision 2026-10-04). Cross-site, so no session and no CSRF field:
        the signed code is both. It lands on a page of its own, which needs
        no sign-in, because the student may have started in their chat app."""
        def answer(status: int, body: str) -> Response:
            r = _page("Connect Canvas", body)
            r.status_code = status
            return r
        try:
            sid, _ = canvas_click.read(s.csrf_secret, code)
            if not token_limiter.allow(str(sid)):
                return answer(429, f"<h1>Connect Canvas</h1><p>{ERRORS['limit']}</p>")
            sid, _ = canvas_click.connect(engine, s.master_keys, s.csrf_secret, code, origin, token, expires, deps.prove)
        except canvas_click.CodeError as exc:
            return answer(403, f"<h1>Connect Canvas</h1><p>{html.escape(str(exc))}</p>"
                               "<p>Connect Canvas with StudyBuddy for Canvas, in Chrome on a computer, on "
                               "<a href='/onboarding'>StudyBuddy's setup page</a>.</p>")
        except canvas_link.LinkError as exc:
            return answer(400, f"<h1>Connect Canvas</h1><p>{html.escape(str(exc))}</p>"
                               "<p>Nothing was saved. Connect Canvas with StudyBuddy for Canvas, in Chrome on a computer, "
                               "on <a href='/onboarding'>StudyBuddy's setup page</a>.</p>")
        billing.canvas_linked(engine, sid)
        jobs.request_now(engine, sid)
        return answer(200, "<h1>Canvas is connected</h1><p>Your classes and deadlines are coming in now. "
                           "Close this tab and go back to StudyBuddy, or to your chat app if you started there.</p>"
                           "<p><a class='btn primary' href='/onboarding'>Back to StudyBuddy</a></p>")

    @app.post("/onboarding/run")
    def onboarding_run(request: Request, csrf: str = Form(""), back: str = Form("")) -> Response:
        """A run the student asked for: the same job the night queues, one a
        day on top of it. A press while one is open changes nothing."""
        sid = guard(request, csrf)
        jobs.request_now(engine, sid)
        return RedirectResponse("/?tab=settings&s=schedule" if back == "dashboard" else "/onboarding", status_code=303)

    # --------------------------------------------------------------- billing

    @app.post("/stripe/webhook")
    async def stripe_webhook(request: Request) -> Response:
        if billing_db is None:
            return JSONResponse({"detail": "billing is not configured"}, 503)
        payload = await request.body()
        try:
            billing.verify(payload, request.headers.get("stripe-signature"), s.stripe_webhook_secret)
        except billing.SignatureError as exc:
            return JSONResponse({"detail": str(exc)}, 400)
        try:
            event = json.loads(payload)
        except ValueError:
            return JSONResponse({"detail": "not JSON"}, 400)
        try:
            out = billing.handle_event(billing_db, event if isinstance(event, dict) else {}, s.payment_link_id,
                                       stripe.invoice_for if stripe else None)
        except stripe_api.StripeError as exc:
            # A refund or dispute whose invoice Stripe could not name: fail, so Stripe sends it again (2026-11-10).
            return JSONResponse({"detail": str(exc)}, 502)
        return JSONResponse({"result": out.kind, "product": out.product})

    def cancel_subscriptions(student_id: uuid.UUID) -> int | None:
        """Cancel every subscription Stripe still holds for the account, now and with no refund
        (decision 2026-09-30). None: there is no key, so StudyBuddy cannot know or act. Raises StripeError."""
        if billing_db is None:
            return None
        customers = billing.student_customers(billing_db, student_id)
        if not customers:
            return 0
        if stripe is None:
            return None
        n = 0
        for customer in customers:
            for subscription in stripe.live_subscriptions(customer):
                stripe.cancel(subscription)
                n += 1
        return n

    def browser(request: Request, sid: uuid.UUID | None = None, email: str | None = None) -> Response | None:
        """The dashboard's pages opened in a browser (decision 2026-10-03): the site draws them for the
        page in Claude alone, so the admin goes to /admin and a student to /open. None to draw it. The
        session is looked up here only when not given, and only on the browser's way."""
        if not inclaude.BROWSER_GATE or inclaude.from_claude(request.headers, s.csrf_secret):
            return None
        sid = sid or who(request)
        if sid is None:
            return None
        if email is None:
            with db.student_scope(engine, sid) as c:
                email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar()
        resp = RedirectResponse("/admin" if (email or "").lower() in s.admin_emails else "/open", status_code=303)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def admin(request: Request) -> uuid.UUID:
        """The signed-in student, if their email is on the admin list; else 403."""
        sid = who(request)
        if sid is None:
            raise HTTPException(status_code=403, detail="sign in first")
        with db.student_scope(engine, sid) as c:
            email, theme, size = c.execute(text(
                "SELECT s.email, p.theme, p.text_size FROM students s LEFT JOIN preferences p ON p.student_id = s.id "
                "WHERE s.id = :s"), {"s": sid}).one()
        if (email or "").lower() not in s.admin_emails:
            raise HTTPException(status_code=403, detail="not an admin")
        request.state.admin_email = email        # the action log's "who"
        # The admin's own Appearance, read with the gate so the pages cost no query more (Ari, 2026-09-30).
        request.state.look = (theme if theme in ("light", "dark") else "system"), max(-3, min(3, int(size or 0)))
        return sid

    def careers_admin(request: Request) -> uuid.UUID:
        """The Careers pages' door: an admin whose account has been given Careers access (decision 2026-10-24,
        invite-only while in testing); else 403. Being an admin does not give access by itself."""
        sid = admin(request)
        from studybuddy_server import careers
        if careers.GATE:
            with db.student_scope(engine, sid) as c:
                if not careers.granted(c, sid):
                    raise HTTPException(status_code=403, detail="this account has not been given Careers access")
        return sid

    @app.post("/settings/earn")
    def settings_earn(request: Request, csrf: str = Form(""), handle: str = Form(""),
                      reward: str = Form(""), back: str = Form("")) -> Response:
        """Earn's one Save (Ari, 2026-10-01): the reward and the payout handle together. Only Earn has the
        form (decision 2026-09-30), so the way back is Earn, with saved=1 for the "Saved" note: the tab, or
        the page at /earn when the Save was pressed there."""
        sid = guard(request, csrf, write=False)
        billing.set_reward(engine, sid, reward)
        billing.set_payout_handle(engine, sid, handle)
        return RedirectResponse("/earn?saved=1" if back == "earn" else "/?tab=earn&saved=1", status_code=303)

    @app.get("/earn")
    def earn_page(request: Request) -> Response:
        """Earn at its own address (decision 2026-10-01, a creator who is not a student can hold a referral
        link). Home is the wizard for an account with no Canvas link; only home is gated, so this opens.
        It wears the marketing site's look, and signed out it is a public page (Ari, 2026-10-01)."""
        from studybuddy_server import earn
        if billing_db is None:     # billing off: no code to share
            return RedirectResponse("/", status_code=303)
        if not s.payment_link:     # billing off: nothing is paid, so nothing is earned
            return HTMLResponse(earn.paused())
        sid = who(request)
        if sid is None:
            return HTMLResponse(earn.public() if s.referrals else earn.paused())
        v = setup_view(request, sid, back="earn")
        if v.plan is None:
            return RedirectResponse("/", status_code=303)
        if not (s.referrals or v.creator):     # StudyBuddy is totally free (decision 2026-11-21): a creator's link stays
            return HTMLResponse(earn.paused())
        resp = HTMLResponse(earn.signed_in(v))
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/docs")
    def docs_page() -> HTMLResponse:
        """The connector's guide for students and app directory reviewers (decision 2026-11-03). Reads nothing."""
        from studybuddy_server import connector, mcp
        return HTMLResponse(connector.docs(s.base_url, tools.describe() + mcp.careers_tools()))

    @app.get("/connector")
    def connector_page() -> HTMLResponse:
        """What StudyBuddy does inside Claude and ChatGPT (Ari, 2026-10-04). The same page for everyone: nothing is read."""
        from studybuddy_server import connector
        return HTMLResponse(connector.page(s.base_url))

    @app.get("/earn/signin")
    def earn_signin(request: Request) -> Response:
        """The public Earn page's button: sign in, then back to Earn. A creator's home is the wizard, so
        the ordinary landing would lose them."""
        if billing_db is None:
            return RedirectResponse("/", status_code=303)
        if who(request) is not None or not s.payment_link:
            return RedirectResponse("/earn", status_code=303)
        resp = RedirectResponse("/auth/google", status_code=303)
        resp.set_cookie("studybuddy_after_login", f"{s.base_url}/earn", max_age=600, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path="/")
        return resp

    @app.get("/email/stop")
    def email_stop_page(request: Request) -> Response:
        """The stop link in an account email (2026-10-08): a press to confirm, so a mail scanner
        that follows links stops nothing."""
        s_, t = request.query_params.get("s", ""), request.query_params.get("t", "")
        body = ("<main class=narrow><h1>Stop StudyBuddy's emails</h1><p>StudyBuddy emails you only about your own account. "
                "Stop them all?</p><form method=post action='/email/stop'>"
                f"<input type=hidden name=s value='{esc_(s_)}'><input type=hidden name=t value='{esc_(t)}'>"
                "<button class='btn primary'>Stop emails</button></form></main>")
        return _page("Stop emails", body)

    @app.post("/email/stop")
    def email_stop(request: Request, s_: str = Form("", alias="s"), t: str = Form("")) -> Response:
        """The confirm, and the one-click stop a mail app sends (List-Unsubscribe-Post, RFC 8058): that
        POST carries the link's own query and only "List-Unsubscribe=One-Click" in its body (Codex pass 5)."""
        s_ = s_ or request.query_params.get("s", "")
        t = t or request.query_params.get("t", "")
        try:
            sid = uuid.UUID(s_)
        except ValueError:
            raise HTTPException(status_code=400, detail="that link is broken")
        if not hmac.compare_digest(t, outbox.stop_token(s.csrf_secret, sid)):
            raise HTTPException(status_code=400, detail="that link is broken")
        with engine.begin() as c:
            c.execute(text("SELECT stop_emails(:s)"), {"s": sid})
        return _page("Emails stopped", "<main class=narrow><h1>Emails stopped</h1>"
                     "<p>StudyBuddy won't send you any more emails. One already on its way may still arrive.</p></main>")

    def _schedule_ok(s_: str, t: str, exp: str) -> uuid.UUID:
        """The one-click schedule link's guard (G2 activation): a signed,
        expiring token, no session or CSRF, as the stop link is. A bad or
        expired link is a 400 and changes nothing."""
        try:
            sid = uuid.UUID(s_)
            expires = int(exp)
        except ValueError:
            raise HTTPException(status_code=400, detail="that link is broken")
        if not hmac.compare_digest(t, outbox.schedule_token(s.csrf_secret, sid, expires)):
            raise HTTPException(status_code=400, detail="that link is broken")
        if expires < int(time.time()):
            raise HTTPException(status_code=400, detail="that link has expired")
        return sid

    @app.get("/email/schedule")
    def email_schedule_page(request: Request) -> Response:
        """The schedule link in the night-not-scheduled email (G2 activation):
        a press to confirm, so a mail scanner that follows links schedules
        nothing. The POST carries the same signed token, so it needs no
        session."""
        q = request.query_params
        s_, t, exp = q.get("s", ""), q.get("t", ""), q.get("exp", "")
        _schedule_ok(s_, t, exp)                       # a broken or expired link is a 400 on the GET too
        body = ("<main class=narrow><h1>Run StudyBuddy overnight</h1><p>Set your nightly run to the default hour and "
                "start a run now, so your work is ready today. Change the hour any time in Settings; to run every "
                "night on its own, open StudyBuddy afterwards and let your agent schedule itself.</p>"
                "<form method=post action='/email/schedule'>"
                f"<input type=hidden name=s value='{esc_(s_)}'><input type=hidden name=t value='{esc_(t)}'>"
                f"<input type=hidden name=exp value='{esc_(exp)}'>"
                "<button class='btn primary'>Schedule overnight runs</button></form></main>")
        return _page("Run StudyBuddy overnight", body)

    @app.post("/email/schedule")
    def email_schedule(request: Request, s_: str = Form("", alias="s"), t: str = Form(""),
                       exp: str = Form("")) -> Response:
        """Set the nightly run to the default hour and queue a run now. Single-use
        and idempotent (jobs.schedule_default): a second press changes nothing."""
        q = request.query_params
        s_ = s_ or q.get("s", "")
        t = t or q.get("t", "")
        exp = exp or q.get("exp", "")
        sid = _schedule_ok(s_, t, exp)
        if jobs.schedule_default(engine, sid):             # only the first press queues a run (single-use)
            jobs.request_now(engine, sid)
        return _page("You're scheduled", "<main class=narrow><h1>You're scheduled</h1>"
                     "<p>A run is starting now, so your work will be ready on Today shortly, and your nightly run is "
                     "set to the default hour. To have it run every night on its own, open StudyBuddy and let your agent "
                     "schedule itself. You can change the hour in Settings.</p></main>")

    def _checkin_link(request: Request) -> tuple[uuid.UUID, "date"]:
        """The student and the week a check-in link names, its token checked; HTTP 400 for a broken one."""
        s_ = request.query_params.get("s", "")
        w = request.query_params.get("w", "")
        try:
            sid, week = checkin.parse(s_, w)
        except ValueError:
            raise HTTPException(status_code=400, detail="that link is broken")
        t = request.query_params.get("t", "")
        if not hmac.compare_digest(t, checkin.token(s.csrf_secret, sid, week)):
            raise HTTPException(status_code=400, detail="that link is broken")
        return sid, week

    @app.get("/checkin")
    def checkin_page(request: Request) -> Response:
        """The weekly check-in link lands here (G5): the pressed answer filled in, a button to send it.
        The GET only shows the form, so a mail scanner that follows the link records nothing."""
        sid, week = _checkin_link(request)
        return _page("Your week with StudyBuddy",
                     checkin.form(s.base_url, s.csrf_secret, sid, week,
                                  request.query_params.get("h", ""), request.query_params.get("g", "")))

    @app.post("/checkin")
    def checkin_answer(request: Request, s_: str = Form("", alias="s"), w: str = Form(""), t: str = Form(""),
                       hours: str = Form(""), grades: str = Form("")) -> Response:
        """Keep the answer and count it in PostHog. The link stands in for a session: no CSRF, the token is
        the proof. Idempotent, so a second press is no harm."""
        try:
            sid, week = checkin.parse(s_, w)
        except ValueError:
            raise HTTPException(status_code=400, detail="that link is broken")
        if not hmac.compare_digest(t, checkin.token(s.csrf_secret, sid, week)):
            raise HTTPException(status_code=400, detail="that link is broken")
        hours_val = checkin.parse_hours(hours)
        grades = grades if grades in checkin.GRADES else ""
        if hours_val is None and not grades:
            raise HTTPException(status_code=400, detail="answer at least one question")
        checkin.record(engine, sid, week, hours_val, grades)
        # The full id is the distinct id the dashboard's session replay already uses (static/replay.js), so
        # the answer joins the student's product activity in PostHog; it is their StudyBuddy id, never their email.
        posthog.capture(s, str(sid), "checkin_answered",
                        {"week": week.isoformat(), "hours_saved": hours_val, "grades": grades})
        return _page("Thanks", "<main class=narrow><h1>Thanks</h1>"
                     "<p>Logged. It's the one number that tells StudyBuddy whether it's earning its keep.</p></main>")

    @app.get("/open")
    def open_page(request: Request) -> Response:
        """The old bookmark to the page in Claude (2026-10-03). There is no page in any chat (decision 2026-11-22):
        a signed-in student goes to the account page, never to an artifact whose doors StudyBuddy now refuses."""
        if who(request) is None:
            resp = RedirectResponse("/auth/google", status_code=303)
            resp.set_cookie("studybuddy_after_login", f"{s.base_url}/open", max_age=600, httponly=True,
                            secure=s.secure_cookies, samesite="lax", path="/")
            return resp
        resp = RedirectResponse("/", status_code=303)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/open")
    def open_confirm() -> Response:
        """An old /open question still open in a tab: home, as /open itself now goes (decision 2026-11-22)."""
        return RedirectResponse("/", status_code=303)

    def careers_mine(held: Any, said: Any, spoken: Any, agent: str, hidden: str, resume: str = "",
                     facts: str = "", edits: str = "", answers: str = "", voice: str = "") -> str:
        """The resume, standard answers and voice parts of Careers' Info, each a fold with its form."""
        from studybuddy_server import answers as answers_, careers_voice, resume as resume_
        return (resume_.section(held, hidden, dashboard.CAMPUS, resume, facts, edits, agent)
                + answers_.section(said, hidden, dashboard.CAMPUS, answers)
                + careers_voice.section(spoken, hidden, dashboard.CAMPUS, agent, voice[:1]))

    @app.get("/careers")
    def careers_page(request: Request, approved: str = "", refused: str = "", s_: str = Query("", alias="s"),
                     view: str = "") -> Response:
        """Careers' Up next (redesign 2026-10-26; slice 1, decisions 2026-10-01): what is ready to send, the new jobs,
        what the agent is writing and the week. Admin only until the privacy terms say what it does. No-store, as any
        page of one person's job search should be. The Outbox too (decision 2026-10-19), so drawn in a browser as the
        Outbox was: Send works only there, on StudyBuddy's own site (security review, 2026-10-17); in Claude it is drawn
        with no tick, and otherwise as on the site (2026-10-26)."""
        sid = careers_admin(request)
        in_claude = inclaude.from_claude(request.headers, s.csrf_secret)
        from datetime import datetime
        from studybuddy_server import careers
        (on, rows, read_at, profile, held, agent, said, classes, ask, _), outbox, notes = careers.load_page(
            engine, sid, s.base_url)
        hidden = csrf_field(request)
        # This week (plan 2026-10-24, careers-this-week, P2): the week the agent reads, from the same builder, read
        # without storing (the agent's own read starts its clocks), on the student's campus day; its written messages
        # are rows of Ready to send. In Claude too since 2026-10-26: the page there matches the site's.
        ready, ready_n, week = "", 0, ""
        if on:
            from studybuddy_server import campus, careers_mcp, careers_people
            with db.student_scope(engine, sid) as c:
                emails = careers_people.email_drafts(c, sid)
                drafted = careers_people.note_drafts(c, sid)
            ready, ready_n, week = careers.week_panel(careers_mcp.week_view(engine, sid, store=False),
                                                      careers_mcp.results_view(engine, sid), notes, emails, agent,
                                                      campus.today(engine, sid), hidden, drafted=drafted)
        body = careers.page(on, rows, read_at, profile, dashboard.CAMPUS, hidden, held, agent,
                            bool(said and said.get("at")), admin=True, outbox=outbox,
                            site=s.base_url if in_claude else None, approved=approved[:400], refused=refused[:10],
                            notes=notes, week_html=week, ready_html=ready, ready_n=ready_n, stream=s_[:20],
                            view=view[:10])
        # Its own address, in the dashboard's frame (plan 2026-10-01): the rail as links, Careers the current row.
        resp = HTMLResponse(dashboard.shell(
            "Careers", "/careers", f"<section class=wide data-page=careers id=careers>{body}</section>", classes,
            datetime.now(dashboard.CAMPUS), auth.csrf_token(s.csrf_secret, request.cookies.get(auth.COOKIE, "")),
            *request.state.look, earn=billing_db is not None and bool(s.payment_link), admin=True, ask=ask))
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/careers/info")
    def careers_info(request: Request, saved: str = "", resume: str = "", facts: str = "", edits: str = "",
                     answers: str = "", voice: str = "") -> Response:
        """Careers' Info (redesign 2026-10-26, was the Set-up sheet): the search, the resume, the standard answers, the
        voice and the alerts, each a fold with its form, and the switch. A save comes back here, opened on its fold."""
        from studybuddy_server import careers

        def draw(sid: uuid.UUID, loaded: tuple, hidden: str, site: str | None) -> str:
            on, rows, read_at, profile, held, agent, said, _, _, spoken = loaded
            mine = careers_mine(held, said, spoken, agent, hidden, resume, facts, edits, answers, voice)
            return careers.info(on, rows, read_at, profile, dashboard.CAMPUS, hidden, saved, mine, held, agent,
                                bool(said and said.get("at")), admin=True, site=site)
        return careers_tab(request, draw)

    @app.post("/careers/switch")
    def careers_switch(request: Request, csrf: str = Form(""), on: str = Form("")) -> Response:
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers
        careers.switch(engine, sid, bool(on))
        return RedirectResponse("/careers", status_code=303)

    @app.post("/careers/paste")
    def careers_paste(request: Request, csrf: str = Form(""), body: str = Form("", alias="text"),
                      link: str = Form("")) -> Response:
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers
        if careers.paste(engine, sid, body, link):
            careers.score_on_arrival(engine, sid)
        return RedirectResponse("/careers", status_code=303)

    @app.post("/careers/profile")
    def careers_profile(request: Request, csrf: str = Form(""), field: str = Form(""), roles: str = Form(""),
                        places: str = Form(""), kinds: list[str] = Form([]), graduating: str = Form(""),
                        authorisation: str = Form(""), companies: str = Form("")) -> Response:
        """The search the leads are sorted against. Saving a new one leaves every lead to be sorted again."""
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers, scorer
        try:
            profile = scorer.Profile(field=field, roles=roles, places=places, kinds=kinds, graduating=graduating,
                                     authorisation=authorisation, companies=companies)
        except ValueError:
            return RedirectResponse("/careers/info?saved=0#search", status_code=303)
        careers.save_profile(engine, sid, profile)
        careers.score_on_arrival(engine, sid)
        return RedirectResponse("/careers/info?saved=1#search", status_code=303)

    @app.post("/careers/resume")
    async def careers_resume(request: Request) -> Response:
        """The student's one resume (plan 2026-10-01, slice 3): read to text off
        the event loop, kept private, and a critique staged for their agent."""
        careers_admin(request)
        form = await request.form()
        sid = guard(request, str(form.get("csrf") or ""), write=False)
        from studybuddy_server import resume as resume_
        f = form.get("file")
        if not getattr(f, "filename", ""):
            return RedirectResponse("/careers/info?resume=none#resume", status_code=303)
        data = await f.read()
        said = await run_in_threadpool(resume_.take, engine, sid, f.filename, data)
        if said == "ok":
            from studybuddy_server import careers
            careers.stage_critique(engine, sid)       # the student's own agent answers the checklist with the critique
        return RedirectResponse(f"/careers/info?resume={said}#resume", status_code=303)

    @app.post("/careers/resume/remove")
    def careers_resume_remove(request: Request, csrf: str = Form("")) -> Response:
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import resume as resume_
        resume_.remove(engine, sid)
        # A return the page knows, so the set-up opens on the resume (P5: it no longer opens by itself; Codex).
        return RedirectResponse("/careers/info?resume=removed#resume", status_code=303)

    @app.post("/careers/facts")
    def careers_facts(request: Request, csrf: str = Form(""), claim: list[str] = Form([]), extras: str = Form(""),
                      held: str = Form("", alias="resume")) -> Response:
        """Which of the resume's claims are true as written, and what else is: the only things a tailored resume may state."""
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import resume as resume_
        saved = resume_.confirm(engine, sid, held[:64], claim, extras)
        return RedirectResponse(f"/careers/info?facts={1 if saved else 0}#resume", status_code=303)

    @app.post("/careers/answers")
    async def careers_answers(request: Request) -> Response:
        """What only the student knows that an application form asks, said once (decision 2026-10-01)."""
        careers_admin(request)
        form = await request.form()
        sid = guard(request, str(form.get("csrf") or ""), write=False)
        from studybuddy_server import answers as answers_
        said = answers_.take(form)
        if said is not None:
            await run_in_threadpool(answers_.save, engine, sid, said)
        return RedirectResponse(f"/careers/info?answers={1 if said is not None else 0}#answers", status_code=303)

    @app.post("/careers/edits")
    async def careers_edits(request: Request) -> Response:
        """Which of the agent's edits to the resume the student takes, and the words for their blanks."""
        careers_admin(request)
        form = await request.form()
        sid = guard(request, str(form.get("csrf") or ""), write=False)
        from studybuddy_server import resume as resume_
        said = await run_in_threadpool(resume_.choose, engine, sid, str(form.get("resume") or "")[:64], form)
        return RedirectResponse(f"/careers/info?edits={said}#resume", status_code=303)

    @app.post("/careers/outreach-sent")
    def careers_outreach_sent(request: Request, csrf: str = Form(""), sent: str = Form("")) -> Response:
        """The student's mark that they sent a LinkedIn message their agent wrote (decision 2026-10-19)."""
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers_people
        ref, _, n = sent[:320].rpartition("|")
        if ref and n in ("1", "2", "3"):                # a send's number, and nothing else (Codex, 2026-10-20)
            try:
                with db.student_scope(engine, sid) as c:
                    careers_people.record(c, sid, ref, "linkedin", "sent", int(n))
            except careers_people.Refused:
                pass
        return RedirectResponse("/careers?s=messages", status_code=303)

    def careers_tab(request: Request, draw: Any) -> Response:
        """A Careers tab beside Up next (redesign 2026-10-26): admin only, in the dashboard's frame, as Up next is.
        With Careers off, Up next says so."""
        sid = careers_admin(request)
        from datetime import datetime
        from studybuddy_server import careers
        loaded = careers.load(engine, sid)
        on, agent, classes, ask = loaded[0], loaded[5], loaded[7], loaded[8]
        if not on:
            return RedirectResponse("/careers", status_code=303)
        site = s.base_url if inclaude.from_claude(request.headers, s.csrf_secret) else None
        body = draw(sid, loaded, csrf_field(request), site)
        resp = HTMLResponse(dashboard.shell(
            "Careers", "/careers", f"<section class=wide data-page=careers id=careers>{body}</section>", classes,
            datetime.now(dashboard.CAMPUS), auth.csrf_token(s.csrf_secret, request.cookies.get(auth.COOKIE, "")),
            *request.state.look, earn=billing_db is not None and bool(s.payment_link), admin=True, ask=ask))
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/careers/tracker")
    def careers_tracker(request: Request) -> Response:
        """Careers' Tracker (redesign 2026-10-26): every application and message that has gone out, and where each
        stands."""
        from studybuddy_server import careers_tabs
        return careers_tab(request,
                           lambda sid, loaded, hidden, site: careers_tabs.tracker(engine, sid, dashboard.CAMPUS, hidden, loaded,
                                                                                  site))

    @app.get("/careers/connectors")
    def careers_connectors(request: Request) -> Response:
        """Careers' Connectors (Ari, 2026-10-26): the student's own accounts Careers uses, whether their agent said it
        can use each, and a button to connect it in Claude."""
        from studybuddy_server import careers_tabs
        return careers_tab(request, lambda sid, loaded, hidden, site: careers_tabs.connectors(engine, sid, dashboard.CAMPUS))

    @app.get("/careers/applications")
    @app.get("/careers/people")
    @app.get("/careers/companies")
    def careers_old_tabs(request: Request) -> Response:
        """The tabs of 2026-10-20, folded into Tracker (redesign 2026-10-26). A link's fragment is kept by the browser."""
        careers_admin(request)
        return RedirectResponse("/careers/tracker", status_code=303)

    @app.post("/careers/outcome")
    def careers_outcome(request: Request, csrf: str = Form(""), key: str = Form(""), mark: str = Form("")) -> Response:
        """The student's own word on an application's status, on the Applications tab (decision 2026-10-20): kept as
        their mark, which wins over the agent's reading of their mail; Waiting takes their word back."""
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers, careers_mcp
        if mark not in ("none", "assessment", "interview", "offer", "rejected") or not key or len(key) > 300:
            return Response("Not a status.", status_code=400)
        try:
            careers_mcp._outcome(engine, sid, key, {"mark": mark, "by": "student"})
        except careers_mcp.ToolError:
            return Response("No such application.", status_code=404)
        return RedirectResponse(f"/careers/tracker#{careers.anchor(key)}", status_code=303)

    @app.post("/careers/voice")
    def careers_voice_save(request: Request, csrf: str = Form(""), profile: str = Form(""),
                           approve: str = Form("")) -> Response:
        """The student's own edit of how they write, or their yes to the one their agent learnt, unchanged
        (decision 2026-10-19). Use this voice approves only when the text is the one shown."""
        careers_admin(request)
        # Only from a browser on StudyBuddy's site: the page in Claude is pressed through the agent's own connector, so
        # an approval or an edit from there could be the agent's own (Codex, 2026-10-19).
        if inclaude.from_claude(request.headers, s.csrf_secret):
            return PlainTextResponse("Approve or edit your voice on StudyBuddy's own site, in your browser.", status_code=403)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers_voice
        try:
            with db.student_scope(engine, sid) as c:
                if approve:
                    # A yes is to the text shown; if the profile changed since, nothing changes (Codex, 2026-10-19).
                    ok = "a" if careers_voice.approve(c, sid, profile) else "s"
                else:
                    careers_voice.take(c, sid, profile[:careers_voice.PROFILE_MAX + 200], "student")
                    ok = "1"
        except careers_voice.Refused:
            ok = "0"
        return RedirectResponse(f"/careers/info?voice={ok}#voice", status_code=303)

    @app.post("/careers/sent")
    def careers_sent(request: Request, csrf: str = Form(""), key: str = Form(""), sent: str = Form(""),
                     back: str = Form("")) -> Response:
        """The student's own mark that they applied. StudyBuddy never sends an application."""
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers
        careers.sent(engine, sid, key[:200], bool(sent))
        if back == "applications":                       # It went, on Tracker (2026-10-20, redrawn 2026-10-26)
            return RedirectResponse(f"/careers/tracker#{careers.anchor(key[:200])}", status_code=303)
        return RedirectResponse(f"/careers?s=apply#{careers.anchor(key[:200])}", status_code=303)   # back on the job, under Apply

    @app.post("/careers/label")
    def careers_label(request: Request, csrf: str = Form(""), key: str = Form(""), label: str = Form(""),
                      back: str = Form("")) -> Response:
        """Apply, Skip or Later on a new job (decisions 2026-10-26). One at a time, the student comes back to the next."""
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers
        if label in ("yes", "no"):
            careers.label(engine, sid, key[:200], label == "yes")
            if label == "yes":
                # Apply (redesign 2026-10-26): the job is written, at the press if it can be, else once it is read.
                careers.stage(engine, sid, anyway=key[:200])
        elif label == "later":
            careers.defer(engine, sid, key[:200])
        if back == "new":
            return RedirectResponse("/careers?s=new", status_code=303)
        if back == "list":
            return RedirectResponse(f"/careers?s=new&view=list#{careers.anchor(key[:200])}", status_code=303)
        return RedirectResponse(f"/careers?s=new&view=list#{careers.anchor(key[:200])}", status_code=303)

    @app.post("/careers/questions")
    async def careers_questions(request: Request) -> Response:
        """The student's answers to their applications' own questions, on Up next's Questions (decision 2026-10-26):
        each field is a job's key and a question's place, its value one of that question's options."""
        careers_admin(request)
        form = await request.form()
        sid = guard(request, str(form.get("csrf", "")), write=False)
        from studybuddy_server import careers_form
        given: dict[str, dict[str, str]] = {}
        for name, value in list(form.multi_items())[:400]:
            key, _, q = str(name).rpartition("|")
            if key and q.isdigit() and str(value):
                given.setdefault(key[:200], {})[q] = str(value)[:300]
        for key, said in list(given.items())[:60]:
            try:
                careers_form.answer(engine, sid, key, said)
            except ValueError:
                pass                     # a job sent or changed since, or a field it does not have: the rest are kept
        return RedirectResponse("/careers?s=questions", status_code=303)

    @app.post("/careers/told")
    def careers_told(request: Request, csrf: str = Form(""), key: list[str] = Form([])) -> Response:
        """Got it on New since you last looked (decision 2026-10-20): the student saw these, so they are not new."""
        careers_admin(request)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import careers
        with db.student_scope(engine, sid) as c:
            careers.told(c, sid, [k[:200] for k in key[:careers.NEW_MAX]])
        return RedirectResponse("/careers#g-look", status_code=303)

    @app.get("/careers/outbox")
    def careers_outbox(job: str = "", approved: str = "", refused: str = "") -> Response:
        """The Outbox's old address (decision 2026-10-19, one page): Careers, opened on the job it named."""
        from studybuddy_server import careers
        q = urlencode({k: v for k, v in (("s", "apply"), ("approved", approved[:400]), ("refused", refused[:10])) if v})
        return RedirectResponse("/careers" + (f"?{q}" if q else "") + (f"#{careers.anchor(job[:200])}" if job else ""),
                                status_code=303)

    @app.post("/careers/approve")
    async def careers_approve(request: Request) -> Response:
        """The student's yes to send the ticked applications, kept with the answers they read (decision 2026-10-17).
        Only from a browser on StudyBuddy's site: the page in Claude is pressed through the agent's own connector, so a
        yes from there could be the agent's (security review, 2026-10-17)."""
        careers_admin(request)
        if inclaude.from_claude(request.headers, s.csrf_secret):
            return PlainTextResponse("Approve on StudyBuddy's own site, in your browser.", status_code=403)
        form = await request.form()
        sid = guard(request, str(form.get("csrf", "")), write=False)
        from studybuddy_server import answers as answers_
        # Each tick is the job and the fingerprint of the answers the page showed (Codex, 2026-10-17).
        picks = [(str(v)[:-65], str(v)[-64:]) for v in form.getlist("key")
                 if len(str(v)) > 65 and str(v)[-65] == "@"][:answers_.APPROVE_MAX]
        if not picks:
            return RedirectResponse("/careers", status_code=303)
        with db.student_scope(engine, sid) as c:
            try:
                got = answers_.approve(c, sid, picks, "page")
            except answers_.Refused:
                return RedirectResponse("/careers?refused=1", status_code=303)
            if not got["approved"]:
                return RedirectResponse("/careers?refused=changed", status_code=303)
            names = [r[0] for r in c.execute(text(
                "SELECT coalesce(nullif(company, ''), title) FROM job_leads WHERE student_id = :s AND lead_key = ANY(:k) ORDER BY 1"),
                {"s": sid, "k": got["approved"]})]
        return RedirectResponse(f"/careers?s=apply&approved={quote(', '.join(names)[:400])}", status_code=303)

    @app.get("/admin")
    def admin_home(request: Request, q: str = "", show: str = "") -> Response:
        """The admin dashboard, look only (decision 2026-09-30): every account,
        what needs a look, the funnel and the revenue line. No-store: a page of
        every student's email is not one to keep in a cache."""
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        from datetime import datetime
        resp = _page("Admin", admin_view.home(admin_view.accounts(billing_db), q, billing.owed_summary(billing_db),
                                              datetime.now(dashboard.CAMPUS), dashboard.CAMPUS, csrf_field(request), show,
                                              shared_notes.totals(billing_db), admin_view.activation(billing_db)),
                     *request.state.look)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/admin/checkin")
    def admin_checkin(request: Request) -> Response:
        """The core metric (G5): the weekly hours-saved average and the response rate, across every account.
        No-store, like the rest of admin."""
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        resp = _page("Admin", admin_view.checkin(admin_view.checkin_metrics(billing_db), csrf_field(request)),
                     *request.state.look)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/admin/accounts/{student_id}")
    def admin_account(request: Request, student_id: uuid.UUID, did: str = "") -> Response:
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        rows = admin_view.accounts(billing_db, student_id)
        if not rows:
            raise HTTPException(status_code=404, detail="no such account")
        from datetime import datetime
        from studybuddy_server import careers
        with db.student_scope(engine, student_id) as c:
            granted = careers.granted(c, student_id)
        rows[0] = {**rows[0], "agent_path": agentpath.is_on(engine, student_id), "careers_granted": granted,
                   "creator": billing.is_creator(billing_db, student_id)}
        resp = _page("Admin", admin_view.account(rows[0], admin_view.timeline(billing_db, student_id),
                                                 datetime.now(dashboard.CAMPUS), dashboard.CAMPUS, csrf_field(request),
                                                 admin_view.action_log(billing_db, student_id), did),
                     *request.state.look)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/admin/accounts/{student_id}/act")
    def admin_act(request: Request, student_id: uuid.UUID, csrf: str = Form(""), action: str = Form(""),
                  until: str = Form(""), body: str = Form(""), email: str = Form(""), confirm: str = Form("")) -> Response:
        """One account, one action (decision 2026-09-30, slice 2). The first
        press shows what will happen and changes nothing; only that page's
        button, with confirm=yes, acts. Every act is logged, once."""
        me = admin(request)
        guard(request, csrf, write=False)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        if action not in admin_view.ACTIONS:
            raise HTTPException(status_code=400, detail="no such action")
        if student_id == me and action in ("end", "delete"):
            # The admin's own account: Settings has its own delete, and an ended admin cannot undo it from here.
            raise HTTPException(status_code=400, detail="not on your own account from the admin page")
        rows = admin_view.accounts(billing_db, student_id)
        if not rows:
            raise HTTPException(status_code=404, detail="no such account")
        r, fields = rows[0], {}
        from datetime import date
        if action in ("comp", "trial"):
            try:
                day = date.fromisoformat(until.strip())
            except ValueError:
                raise HTTPException(status_code=400, detail=f"{until!r} is not a date")
            if day <= campus.default_today():          # the campus's day, as billing.comp checks it
                raise HTTPException(status_code=400, detail="the date is not in the future")
            fields = {"until": day.isoformat()}
        if action == "message":
            body = body.strip()
            if not 1 <= len(body) <= admin_view.MAX_MESSAGE:
                raise HTTPException(status_code=400, detail=f"a message is 1 to {admin_view.MAX_MESSAGE} characters")
            fields = {"body": body}
        if confirm != "yes":
            known = action in ("end", "delete") and bool(billing.student_customers(billing_db, student_id))
            # StudyBuddy cancels only what it can find: a payer with no customer kept (before 0034) is cancelled by hand.
            resp = _page("Admin", admin_view.confirm(r, action, fields, csrf_field(request),
                                                     cancels=stripe is not None and known, customer=known),
                         *request.state.look)
            resp.headers["Cache-Control"] = "no-store"
            return resp
        who_did, detail, did = request.state.admin_email, "", True
        if action in ("end", "delete"):
            if action == "delete" and email.strip() != r["email"]:
                raise HTTPException(status_code=400, detail="that is not this account's email; nothing was deleted")
            # Stripe first: an account is never ended or deleted while it is still being charged.
            try:
                cancelled = cancel_subscriptions(student_id)
            except stripe_api.StripeError as exc:
                raise HTTPException(status_code=502, detail=f"{exc}. Nothing was changed.")
            detail = f"{cancelled} Stripe subscription(s) cancelled" if cancelled else ""
        if action == "comp":
            did = billing.comp_student(billing_db, student_id, day).kind == "activated"
            detail = f"until {day.isoformat()}"
        elif action == "trial":
            did = admin_view.extend_trial(billing_db, student_id, day)
            detail = f"until {day.isoformat()}"
        elif action == "end":
            did = admin_view.end_access(billing_db, student_id)
        elif action == "signout":
            with db.student_scope(engine, student_id) as c:
                browsers = c.execute(text("DELETE FROM sessions WHERE student_id = :s"), {"s": student_id}).rowcount
            detail = (f"{browsers} browser session(s), {oauth.revoke_all(engine, student_id)} agent token(s), "
                      f"{helper.revoke_all(engine, student_id)} helper token(s)")
        elif action in ("path_on", "path_off"):
            did = agentpath.switch(engine, student_id, action == "path_on")
        elif action in ("careers_grant", "careers_revoke"):
            from studybuddy_server import careers
            did = careers.grant(engine, student_id, action == "careers_grant")
        elif action in ("creator_on", "creator_off"):
            did = billing.set_creator(billing_db, student_id, action == "creator_on")
        elif action == "message":
            did = admin_view.message(billing_db, student_id, body) == 1
            detail = f"{len(body)} characters"
        elif action == "delete":
            # The email typed, exactly (checked above, before Stripe): the one act with no way back.
            done = account.delete_account(engine, s.master_keys, student_id,
                                          google_revoke=deps.google_revoke, canvas_delete=deps.canvas_delete)
            did = done["deleted"]
            detail = "; ".join(x for x in (detail, f"Canvas token destroyed: {'yes' if done['canvas'] else 'no'}",
                                           f"Google revoked: {'yes' if done['google'] else 'no'}") if x)
        if not did:
            return RedirectResponse(f"/admin/accounts/{student_id}?did=nothing", status_code=303)
        admin_view.log(billing_db, who_did, action, student_id, detail)
        return RedirectResponse("/admin/log?did=delete" if action == "delete" else f"/admin/accounts/{student_id}?did={action}",
                                status_code=303)

    def followers_page(request: Request, did: str = "", error: str = "") -> Response:
        with db.shared_scope(billing_db) as c:
            last = c.execute(text("SELECT follower_last_count()")).scalar_one()
        revoked = sum(1 for r in admin_view.accounts(billing_db) if r["state"] == "unfollowed")
        resp = _page("Admin", admin_view.followers_page(last, revoked, s.instagram, csrf_field(request), did, error),
                     *request.state.look)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def log_followers(request: Request, outcomes: list) -> Response:
        n = follow.counts(outcomes)
        admin_view.log(billing_db, request.state.admin_email, "followers", None,
                       ", ".join(f"{n[k]} {k}" for k in admin_view.FOLLOW_WORDS if n.get(k)) or "no change")
        return RedirectResponse("/admin/followers?did=followers", status_code=303)

    @app.get("/admin/followers")
    def admin_followers(request: Request, did: str = "") -> Response:
        """The follow gate (plan 2026-10-03): Ari's follower list, uploaded from Instagram's export."""
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        return followers_page(request, did)

    @app.post("/admin/followers")
    async def admin_followers_check(request: Request) -> Response:
        """The list is held, pending, and what it would do on today's campus date is shown. Nothing changes
        until it is applied, and then as of that same date (review, 2026-10-03)."""
        admin(request)
        form = await request.form()
        guard(request, form.get("csrf"), write=False)
        if billing_db is None or not s.instagram:
            return Response("billing or STUDYBUDDY_INSTAGRAM is not configured", status_code=503)
        upload = form.get("file")
        data = await upload.read() if hasattr(upload, "read") else b""
        from datetime import datetime
        try:
            # the zip as Instagram sends it, or the JSON file from it; the upload itself is the file's identity,
            # so a later download with the same followers is a new file (review, 2026-10-04)
            handles, newest = follow.parse_export(follow.followers_json(data))
            import_id = follow.stage(billing_db, handles, data)
        except ValueError as exc:                   # Refused is one
            return followers_page(request, error=str(exc))
        day = datetime.now(dashboard.CAMPUS).date()
        outcomes = follow.apply(billing_db, import_id, day, s.admin_emails, s.instagram, dry=True)
        if form.get("fresh") == "yes" and not {"warned", "revoked"} & set(follow.counts(outcomes)):
            # Said to be today's download and nobody loses anything, so there is nothing to confirm. Without the
            # tick an old export could restore someone who has since unfollowed (review, 2026-10-04).
            try:
                outcomes = follow.apply(billing_db, import_id, day, s.admin_emails, s.instagram, dry=False)
            except DBAPIError as exc:
                if "no such pending import" in str(exc.orig).splitlines()[0]:
                    return followers_page(request, error="That list is no longer the one waiting; upload it again.")
                raise
            return log_followers(request, outcomes)
        resp = _page("Admin", admin_view.confirm_followers(import_id, len(handles), newest, day, follow.counts(outcomes),
                                                           csrf_field(request)), *request.state.look)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/admin/followers/apply")
    def admin_followers_apply(request: Request, csrf: str = Form(""), import_id: uuid.UUID = Form(...),
                              day: str = Form(""), fresh: str = Form("")) -> Response:
        """Applied as of the preview's date, so a confirm after midnight does what the page showed. A preview
        older than yesterday is refused: check the list again."""
        admin(request)
        guard(request, csrf, write=False)
        if billing_db is None or not s.instagram:
            return Response("billing or STUDYBUDDY_INSTAGRAM is not configured", status_code=503)
        from datetime import date, datetime, timedelta
        today = datetime.now(dashboard.CAMPUS).date()
        try:
            as_of = date.fromisoformat(day)
        except ValueError:
            raise HTTPException(status_code=400, detail="no preview date")
        if fresh != "yes":
            return followers_page(request, error="Nothing was applied: tick that the file is a fresh download.")
        if not today - timedelta(days=1) <= as_of <= today:
            return followers_page(request, error="That preview is out of date; upload the file again to check it.")
        try:
            outcomes = follow.apply(billing_db, import_id, as_of, s.admin_emails, s.instagram, dry=False)
        except DBAPIError as exc:
            first = str(exc.orig).splitlines()[0]
            if "no such pending import" in first or "too small" in first or "no preview" in first:
                return followers_page(request, error="That list is no longer the one waiting; upload it again.")
            raise
        return log_followers(request, outcomes)

    @app.post("/admin/followers/release")
    def admin_followers_release(request: Request, csrf: str = Form(""), confirm: str = Form("")) -> Response:
        """Turn the gate off (review, 2026-10-03): every revoked account restored, the gate's messages gone."""
        admin(request)
        guard(request, csrf, write=False)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        if confirm != "yes":
            raise HTTPException(status_code=400, detail="confirm on the Followers page")
        n = follow.release(billing_db)
        admin_view.log(billing_db, request.state.admin_email, "followers", None, f"released: {n} restored")
        return RedirectResponse("/admin/followers?did=released", status_code=303)

    @app.post("/admin/broadcast")
    def admin_broadcast(request: Request, csrf: str = Form(""), body: str = Form(""), confirm: str = Form("")) -> Response:
        """A From StudyBuddy line to every living account: the text and the count on a page first."""
        admin(request)
        guard(request, csrf, write=False)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        body = body.strip()
        if not 1 <= len(body) <= admin_view.MAX_MESSAGE:
            raise HTTPException(status_code=400, detail=f"a message is 1 to {admin_view.MAX_MESSAGE} characters")
        if confirm != "yes":
            resp = _page("Admin", admin_view.confirm_broadcast(body, len(admin_view.accounts(billing_db)), csrf_field(request)),
                         *request.state.look)
            resp.headers["Cache-Control"] = "no-store"
            return resp
        n = admin_view.message(billing_db, None, body)
        admin_view.log(billing_db, request.state.admin_email, "broadcast", None, f"{len(body)} characters to {n} accounts")
        return RedirectResponse("/admin/log?did=broadcast", status_code=303)

    @app.post("/admin/message")
    def admin_message_selected(request: Request, csrf: str = Form(""), body: str = Form(""), confirm: str = Form(""),
                               to: list[str] = Form([])) -> Response:
        """A From StudyBuddy line to the accounts ticked on the list (Ari, 2026-09-30):
        who and what on a page first. Nothing ticked is refused, never read as
        everyone, and every id is checked against the accounts that exist."""
        admin(request)
        guard(request, csrf, write=False)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        body = body.strip()
        if not 1 <= len(body) <= admin_view.MAX_MESSAGE:
            raise HTTPException(status_code=400, detail=f"a message is 1 to {admin_view.MAX_MESSAGE} characters")
        try:
            ids = list(dict.fromkeys(uuid.UUID(t) for t in to))     # ticked twice is once, in the order ticked
        except ValueError:
            raise HTTPException(status_code=400, detail="no such account")
        known = {r["id"]: r for r in admin_view.accounts(billing_db)}
        if not ids or any(i not in known for i in ids):
            raise HTTPException(status_code=400, detail="tick at least one account" if not ids else "no such account")
        if confirm != "yes":
            resp = _page("Admin", admin_view.confirm_selected([known[i] for i in ids], body, csrf_field(request)),
                         *request.state.look)
            resp.headers["Cache-Control"] = "no-store"
            return resp
        admin_view.message_each(billing_db, ids, body)
        for i in ids:
            admin_view.log(billing_db, request.state.admin_email, "message", i, f"{len(body)} characters")
        return RedirectResponse("/admin/log?did=message", status_code=303)

    @app.get("/admin/health")
    def admin_health(request: Request) -> Response:
        """Each account green, amber or red with the reason (plan 2026-10-06)."""
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        from datetime import datetime, timezone
        from studybuddy_server import health
        emails = {str(r["id"])[:8]: (str(r["id"]), r["email"]) for r in admin_view.accounts(billing_db)}
        now = datetime.now(timezone.utc)
        resp = _page("Admin", health.page(health.verdicts(billing_db, now), emails, csrf_field(request)),
                     *request.state.look)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/admin/health.json")
    def admin_health_json(request: Request) -> Response:
        """The health loop's read (plan 2026-10-06): the bearer alone, never the admin's cookie, so a
        signed-in browser cannot be made to fetch it. Unset, the route does not exist."""
        import hmac
        from datetime import datetime, timezone
        from studybuddy_server import health
        if not s.health_token or billing_db is None:
            raise HTTPException(status_code=404)
        given = request.headers.get("authorization", "")
        if not hmac.compare_digest(given.encode(), f"Bearer {s.health_token}".encode()):
            raise HTTPException(status_code=401)
        now = datetime.now(timezone.utc)
        return Response(health.as_json(health.verdicts(billing_db, now), now),
                        media_type="application/json",
                        headers={"Cache-Control": "no-store"})

    @app.get("/admin/log")
    def admin_log(request: Request, did: str = "") -> Response:
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        resp = _page("Admin", admin_view.log_page(admin_view.action_log(billing_db), did, dashboard.CAMPUS, csrf_field(request)), *request.state.look)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/admin/referrals")
    def admin_referrals(request: Request, did: str = "") -> Response:
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        rows = billing.owed_referrals(billing_db)
        hidden = csrf_field(request)
        body = "".join(
            f"<tr><td>{esc_(r['referrer_email'])}</td><td>{esc_(r['payout_handle'] or 'no handle yet')}</td>"
            f"<td>{esc_(r['referred_email'])}</td><td>{r['stage']}</td>"
            f"<td>{'free month' if r['kind'] == 'month' else 'cash $%.0f' % (r['amount_cents'] / 100)}</td>"
            f"<td>{'given' if r['kind'] == 'month' and r['status'] == 'paid' else r['status']}"
            + ((f" <form method=post action='/admin/referrals/{r['referral_id']}/approve' class=inline>"
                f"{hidden}<button>Approve</button></form>" if r["kind"] == "month" and r["stage"] >= 0 else "")
               + (f" held until {r['payable_at'].astimezone(dashboard.CAMPUS):%d %b %H:%M}" if billing.held(r) else
                  f" <form method=post action='/admin/referrals/{r['referral_id']}/paid' class=inline>"
                  f"{hidden}<button>{'Mark given' if r['kind'] == 'month' else 'Mark paid'}</button></form>")
               if r["status"] == "owed" else
               f" {r['paid_at']:%d %b %Y}" if r["paid_at"] else "") + "</td></tr>" for r in rows)
        owed, months, people = billing.owed_summary(billing_db)
        # How each reward is given. Cash by hand (decision 2026-09-30). A month by Approve (decision 2026-09-30):
        # the Stripe credit and the comp together, because a credited invoice pays $0 with no discount, which
        # billing._renewal does not count as a month. The by-hand way stays written down for a day Stripe is not.
        told = f"<p><b>{esc_(admin_view.DID[did])}</b></p>" if did in admin_view.DID else ""
        return _page("Referral payouts", f"<div class=adm>{admin_view.nav('/admin/referrals', hidden)}<h1>Referral payouts</h1>{told}<p>${owed / 100:.0f} and {months} free month(s) owed to "
                     f"{people} student(s). <a href='/admin/referrals.csv'>CSV</a>.</p>"
                     "<p><b>Cash:</b> pay by hand to the handle, then Mark paid.</p>"
                     "<p><b>Free month:</b> Approve shows the facts, then credits a subscribed referrer $4.99 in Stripe, "
                     "extends their StudyBuddy a month and marks it given. By hand instead: credit them $4.99 in Stripe (Customer, "
                     "Adjust balance), then <a href='/admin/comp'>Give a free month</a> to a month past the day their StudyBuddy "
                     "ends (StudyBuddy does not read a credited invoice, so without this their account goes read-only), then "
                     "Mark given.</p>"
                     "<table><tr><th>Referrer</th><th>Pay to</th><th>Referred</th><th>Payment</th><th>Reward</th><th>Status</th></tr>"
                     f"{body}</table></div>", *request.state.look)

    @app.post("/admin/referrals/{referral_id}/approve")
    def admin_referral_approve(request: Request, referral_id: uuid.UUID, csrf: str = Form(""),
                               confirm: str = Form("")) -> Response:
        """A referral's free month in one press (decision 2026-09-30). The first press shows the facts and
        tells Stripe nothing. The second credits a subscribed referrer, writes the transaction down, then
        gives the month and marks the reward given: so a credit is never made twice, and a month is never
        given while the charge still stands."""
        admin(request)
        guard(request, csrf, write=False)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        r = next((x for x in billing.owed_referrals(billing_db) if x["referral_id"] == referral_id), None)
        if r is None or r["status"] != "owed" or r["kind"] != "month" or r["stage"] < 0:
            return RedirectResponse("/admin/referrals?did=nothing", status_code=303)
        try:
            customer = None                                   # the customer to credit, if a charge is coming
            if not r["stripe_txn"]:
                customers = billing.student_customers(billing_db, r["referrer"])
                if customers and stripe is None:
                    raise HTTPException(status_code=400, detail=(
                        "this referrer has a Stripe customer and STUDYBUDDY_STRIPE_API_KEY is not set, so StudyBuddy cannot "
                        "tell whether a charge is coming. Set the key, or give the month by hand as the page says"))
                customer = next((c for c in customers if stripe.live_subscriptions(c)), None)
            from datetime import date, timedelta
            until = max(r["referrer_ends"] or date.today(), date.today()) + timedelta(days=31)
            if confirm != "yes":
                credit = "done" if r["stripe_txn"] else "credit" if customer else "none"
                resp = _page("Admin", admin_view.confirm_approve(r, credit, until, csrf_field(request)), *request.state.look)
                resp.headers["Cache-Control"] = "no-store"
                return resp
            txn = r["stripe_txn"]
            if customer:
                txn = stripe.credit(customer, admin_view.PRICE_CENTS, f"studybuddy-reward-{referral_id}",
                                    "StudyBuddy referral reward: one free month")
                billing.referral_credited(billing_db, referral_id, txn)
        except stripe_api.StripeError as exc:
            raise HTTPException(status_code=502, detail=f"{exc}. Nothing was given.")
        given = billing.approve_month(billing_db, referral_id)
        if given is None:
            now = next((x for x in billing.owed_referrals(billing_db) if x["referral_id"] == referral_id), None)
            if customer and not (now and now["status"] == "paid"):    # paid: another press gave it, on this one credit
                # Stripe was credited and the reward stopped being owed in between (a refund voided it).
                # Say so rather than lose it: the credit is real and only Ari can take it back.
                admin_view.log(billing_db, request.state.admin_email, "approve", r["referrer"],
                               f"NOT given: the reward was no longer owed. Stripe credit {txn} stands; reverse it in Stripe")
                raise HTTPException(status_code=409, detail=(
                    f"Stripe credited this referrer ({txn}) but the reward is no longer owed, so no month was given. "
                    "Reverse the credit in Stripe (Customer, Adjust balance, debit $4.99)."))
            return RedirectResponse("/admin/referrals?did=nothing", status_code=303)
        admin_view.log(billing_db, request.state.admin_email, "approve", r["referrer"],
                       f"free month until {given.isoformat()}; " + (f"Stripe credit {txn}" if txn else "no Stripe credit: not subscribed"))
        return RedirectResponse("/admin/referrals?did=approve", status_code=303)

    @app.get("/admin/referrals.csv")
    def admin_referrals_csv(request: Request) -> Response:
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        return Response(billing.owed_csv(billing.owed_referrals(billing_db)), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=\"referral-payouts.csv\""})

    @app.post("/admin/referrals/{referral_id}/paid")
    def admin_referral_paid(request: Request, referral_id: uuid.UUID, csrf: str = Form("")) -> Response:
        admin(request)
        guard(request, csrf, write=False)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        billing.mark_paid(billing_db, referral_id)
        return RedirectResponse("/admin/referrals", status_code=303)

    def _comp_page(request: Request, note: str = "") -> HTMLResponse:
        """The comp form (decision 2026-09-18): the same door as the comp
        command, reachable from a phone. Email, an optional expiry, and
        what happened last time above the form."""
        hidden = csrf_field(request)
        return _page("Free month", "<h1>Give a free month</h1>" + (f"<p><b>{esc_(note)}</b></p>" if note else "")
                     + "<p>The student signs in at StudyBuddy with Google first; a comp for an email nobody has signed in "
                     "with is refused, as it would be a typo until proven otherwise. Without a date the month runs "
                     f"from today.</p><form method=post action='/admin/comp'>{hidden}"
                     "<p><label>Email <input type=email name=email required autocomplete=off "
                     "placeholder='student@mail.yu.edu'></label></p>"
                     "<p><label>Until (optional) <input type=date name=until></label></p>"
                     "<p><button>Activate</button></p></form>"
                     "<p><a href='/admin/referrals'>Referral payouts</a></p>", *request.state.look)

    @app.get("/admin/comp")
    def admin_comp(request: Request) -> Response:
        admin(request)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        return _comp_page(request)

    @app.post("/admin/comp")
    def admin_comp_save(request: Request, csrf: str = Form(""), email: str = Form(""),
                        until: str = Form("")) -> Response:
        admin(request)
        guard(request, csrf, write=False)
        if billing_db is None:
            return Response("billing is not configured", status_code=503)
        from datetime import date
        try:
            expiry = date.fromisoformat(until) if until.strip() else billing.month_from()
        except ValueError:
            return _comp_page(request, f"{until} is not a date.")
        try:
            out = billing.comp(billing_db, email, expiry)
        except LookupError as exc:
            return _comp_page(request, f"{exc}. Ask them to sign in at {s.base_url} first, then try again.")
        except ValueError as exc:
            return _comp_page(request, str(exc))
        word = "Activated" if out.kind == "activated" else "Already active"
        return _comp_page(request, f"{word}: {email.strip()} until {out.expires_on:%-d %b %Y}"
                          + (" (an existing later expiry stands)." if out.kind == "duplicate" else "."))

    # ------------------------------------------------------ what the page and the student say
    @app.post("/client-error")
    async def client_error(request: Request) -> Response:
        """A script error from the student's own page (pulse.py). An expired
        account's page breaks too, so this is not a `write`."""
        sid = guard(request, request.headers.get("x-csrf"), write=False)
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or not str(body.get("message") or "").strip():
            raise HTTPException(status_code=400)
        if not error_limiter.allow(str(sid)):
            return Response(status_code=429)
        pulse.record_error(engine, sid, body, request.headers.get("user-agent", ""))
        return Response(status_code=204)

    @app.post("/mail/done")
    def mail_done(request: Request, csrf: str = Form(""), key: str = Form(""), tab: str = Form("")) -> Response:
        sid = guard(request, csrf, write=False)
        with db.student_scope(engine, sid) as c:
            c.execute(text("UPDATE mail_reports SET done_at = now() WHERE student_id = :s AND message_key = :k"),
                      {"s": sid, "k": key})
        return RedirectResponse("/?tab=inbox#inboxlist" if tab == "inbox" else "/?mail=1#mail", status_code=303)

    @app.get("/member/card")
    def member_card(request: Request) -> Response:
        """The shareable card (plan 2026-10-03, slice 3): drawn by the browser on a
        canvas (member-card.js) and saved as a PNG. It shows the name and the number: no
        email and not the total, which would tell everyone how small StudyBuddy is. The name is
        Google's, saved at each sign-in (Ari, 2026-10-03, superseding the number-alone card)."""
        sid = who(request)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        with db.student_scope(engine, sid) as c:
            no, name = c.execute(text("SELECT member_no, name FROM students WHERE id = :s"), {"s": sid}).one()
        if not no:
            return RedirectResponse("/", status_code=303)
        theme, size = look(sid)
        # Share invites friends (Ari, 2026-10-04): the student's own link rides with the picture, and the
        # card names StudyBuddy's Instagram, all a story keeps of it (handle only until StudyBuddy has a domain).
        invite = f"{s.base_url}/r/{billing.referral_code(engine, sid)}"
        # The card tilts toward the pointer on screen (plan 2026-10-03); the PNG is drawn flat.
        card = (f"<div class=mcard><h1>Your card</h1><div class=t-tilt><div class=t-tilt-card>"
                f"<canvas id=mcanvas width=1080 height=1920 data-no='{int(no)}' data-name='{esc_(name or '')}' "
                f"data-invite='{esc_(invite)}' data-handle='{esc_(s.instagram)}' role=img "
                f"aria-label='StudyBuddy member card: {esc_(name + ', ' if name else '')}member #{int(no)}'></canvas><div class=t-tilt-glare></div></div></div>"
                "<p class=mact><button type=button id=mshare hidden>Share</button> "
                "<button type=button id=msave>Save the picture</button> "
                "<a href='/?tab=settings&amp;s=account'>Back</a></p></div>")
        resp = _page("Your StudyBuddy card", card, theme, size,
                     f"<script defer src='{assets.url('member-card.js')}'></script>")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.get("/memory")
    def memory_page(request: Request, done: str = "") -> Response:
        """What the student's agents remember (decisions 2026-10-26): every line, each to change or delete. An agent
        saves on its own and its line is used at once; this page is where the student sees and undoes it. A page of
        its own, in the browser, as the card is."""
        sid = who(request)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        from studybuddy_server import memory
        with db.student_scope(engine, sid) as c:
            rows = memory.lines(c, sid)
        csrf = auth.csrf_token(s.csrf_secret, request.cookies.get(auth.COOKIE, ""))
        hidden = f"<input type=hidden name=csrf value='{csrf}'>"
        said = {"edit": "Saved.", "add": "Added.", "delete": "Deleted.", "forget": "Every line is gone.",
                "no": "Not kept: one sentence about you, without addresses, long numbers, links, instructions "
                      "or a course's AI rule."}.get(done, "")

        def line(r) -> str:
            return (f"<li><p>{esc_(r.text)}</p>"
                    f"<form method=post action='/memory' class=inline>{hidden}<input type=hidden name=id value='{r.id}'>"
                    f"<label>Change it <input name=text maxlength={memory.LINE_MAX} value='{esc_(r.text)}'></label> "
                    "<button name=do value=edit>Save</button> <button name=do value=delete>Delete</button></form></li>")

        body = ("<div class=memory><h1>What your agents remember</h1>"
                "<p>Your agents, for school and for Careers, in Claude and in ChatGPT, read these lines before they "
                "work for you, and save new ones as they learn about you. Change or delete any of them here.</p>"
                + (f"<p role=status>{esc_(said)}</p>" if said else "")
                + (f"<ul>{''.join(line(r) for r in rows)}</ul>" if rows else "<p>Nothing yet.</p>")
                + f"<form method=post action='/memory'>{hidden}<label>Add a line <input name=text "
                  f"maxlength={memory.LINE_MAX} placeholder='Works Tuesday evenings.'></label> "
                  "<button name=do value=add>Add</button></form>"
                + (f"<form method=post action='/memory' class=inline>{hidden}<button name=do value=forget>"
                   "Forget everything</button></form>" if rows else "")
                + "<p><a href='/?tab=settings&amp;s=account'>Back</a></p></div>")
        theme, size = look(sid)
        resp = _page("What your agents remember", body, theme, size, "")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.post("/memory")
    def memory_save(request: Request, csrf: str = Form(""), do: str = Form(""), id: str = Form(""),
                    text_: str = Form("", alias="text")) -> Response:
        """Change, add, delete or forget everything, on StudyBuddy's own site only (decisions 2026-10-26)."""
        if inclaude.from_claude(request.headers, s.csrf_secret):
            return PlainTextResponse("Change what your agents remember on StudyBuddy's own site, in your browser.",
                                     status_code=403)
        sid = guard(request, csrf, write=False)
        from studybuddy_server import memory
        try:
            line_id = uuid.UUID(id) if id else None
        except ValueError:
            line_id = None
        if do in ("edit", "delete") and line_id is None:
            return RedirectResponse("/memory", status_code=303)
        try:
            with db.student_scope(engine, sid) as c:
                if do == "edit":
                    memory.edit(c, sid, line_id, text_)
                    done = "edit"
                elif do == "add":
                    memory.take(c, sid, "fact", text_, "settings")
                    done = "add"
                elif do == "delete":
                    memory.forget(c, sid, line_id)
                    done = "delete"
                elif do == "forget":
                    memory.forget(c, sid)
                    done = "forget"
                else:
                    return RedirectResponse("/memory", status_code=303)
        except memory.Refused:
            done = "no"
        return RedirectResponse(f"/memory?done={done}", status_code=303)

    @app.post("/inbox/done")
    def inbox_done(request: Request, csrf: str = Form(""), id: str = Form(""), key: str = Form("")) -> Response:
        """Done on an Inbox line (decision 2026-09-30, one Inbox): StudyBuddy's
        message by its id, which is all a student does to one (one-way), or a
        warning or announcement by its key. Scoped to the student, so another's
        id is a no-op, and a key outside dashboard.INBOX_KEY is dropped."""
        sid = guard(request, csrf, write=False)
        back = RedirectResponse("/?tab=inbox#inboxlist", status_code=303)
        if key:
            if dashboard.INBOX_KEY.fullmatch(key):
                with db.student_scope(engine, sid) as c:
                    c.execute(text("INSERT INTO inbox_done (student_id, key) VALUES (:s, :k) ON CONFLICT DO NOTHING"),
                              {"s": sid, "k": key})
            return back
        try:
            mid = uuid.UUID(id)
        except ValueError:
            return back
        with db.student_scope(engine, sid) as c:
            c.execute(text("UPDATE messages SET done_at = now() WHERE student_id = :s AND id = :i AND done_at IS NULL"),
                      {"s": sid, "i": mid})
        return back

    @app.post("/feedback")
    def feedback(request: Request, tasks: BackgroundTasks, csrf: str = Form(""), verdict: str = Form(""),
                 body: str = Form(""), tab: str = Form("")) -> Response:
        sid = guard(request, csrf, write=False)
        back = f"/?tab={tab}&" if (tab in dashboard.TABS or tab in dashboard.DEEP) and tab != "now" else "/?"
        if feedback_limiter.allow(str(sid)) and pulse.record_feedback(engine, sid, verdict, body, tab):
            if s.plane_api_key and s.plane_workspace and s.plane_project_id:
                tasks.add_task(pulse.to_plane, s, sid, verdict, body, tab, deps.plane_post)
            return RedirectResponse(f"{back}said=1", status_code=303)
        return RedirectResponse(back.rstrip("?&"), status_code=303)

    # ------------------------------------------------------ recordings helper

    @app.get("/helper/send-to-studybuddy.shortcut")
    def send_to_studybuddy() -> Response:
        """The signed shortcut (2026-09-29): one file for every student, signed
        on a Mac by tools/README.md's recipe; the token is asked on install."""
        return Response((assets.STATIC / "send-to-studybuddy.shortcut").read_bytes(), media_type="application/octet-stream",
                        headers={"Content-Disposition": "attachment; filename=\"Send to StudyBuddy.shortcut\""})

    @app.get("/helper/studybuddy-helper.py")
    def helper_script() -> Response:
        return Response(helper.HELPER_SCRIPT, media_type="text/x-python; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=\"studybuddy-helper.py\""})

    @app.post("/helper/token")
    def helper_token(request: Request, csrf: str = Form(""), back: str = Form("")) -> Response:
        sid = guard(request, csrf)
        token = helper.issue(engine, sid)
        # Recordings are a Settings row, not a setup step (2026-09-28): the token is shown there.
        where, path = came_from(back or "settings")
        resp = RedirectResponse(where, status_code=303)
        resp.set_cookie("studybuddy_helper_once", token, max_age=120, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path=path)
        return resp

    @app.post("/helper/revoke")
    def helper_revoke(request: Request, csrf: str = Form(""), back: str = Form("")) -> Response:
        sid = guard(request, csrf, write=False)
        helper.revoke_all(engine, sid)
        return RedirectResponse(came_from(back)[0], status_code=303)

    # The Canvas extension (decision 2026-10-12): a school that forbids tokens is read by the student's own
    # browser. Connect issues the extension a helper token on a page its content script reads; the extension
    # then posts its listing, the files StudyBuddy asks for, and a run, each under that token.
    @app.get("/canvas/ext/connect")
    def extension_connect_page(request: Request) -> Response:
        sid = auth.resolve(engine, request.cookies.get(auth.COOKIE))
        if sid is None:
            # The extension opens this page the moment it is installed: this is the sign-up (decision 2026-11-27),
            # then straight back here.
            resp = RedirectResponse("/auth/google?new=1", status_code=303)
            resp.set_cookie("studybuddy_after_login", _here(request), max_age=600, httponly=True,
                            secure=s.secure_cookies, samesite="lax", path="/")
            return resp
        email, canvas = _extension_school(sid)
        # No school yet (incident 2026-10-22): a token with an empty Canvas address only stops the extension.
        # Offer the chooser first; also on an explicit ?pick (a student correcting a wrong school), but never
        # once a Canvas account is bound — extension._link fixes the school then, so there is nothing to change.
        if not canvas or (request.query_params.get("pick") and not _canvas_bound(sid)):
            return _chooser(sid, email, request)
        # Pressed Add StudyBuddy to Chrome on setup, by this student for this school (decision 2026-11-26): this Connect
        # goes by itself, once, while the press is fresh.
        auto = _intent_ok(request, sid, canvas)
        return _page("Connect Chrome to StudyBuddy", connect.extension_consent(
                         email, canvas, csrf_field(request), auto=auto,
                         until=(int(auto.split(".")[0]) + INTENT_SECONDS) * 1000 if auto else 0),
                     *look(sid), skin=True)

    def _intent(sid: uuid.UUID | str, canvas: str, issued: int) -> str:
        """A press of Add StudyBuddy to Chrome, signed for one student and one school's Canvas (Codex gate pass 1)."""
        mac = hmac.new(s.csrf_secret.encode(), f"ext-intent|{sid}|{canvas}|{issued}".encode(), hashlib.sha256)
        return f"{issued}.{mac.hexdigest()}"

    def _intent_ok(request: Request, sid: uuid.UUID, canvas: str) -> str:
        """This browser's press, if it is this student's, for this Canvas, and fresh; "" otherwise."""
        value = request.cookies.get(EXT_INTENT, "")
        if not INTENT_SHAPE.fullmatch(value):          # ASCII digits and hex only, or no press (Codex gate pass 2)
            return ""
        issued = value.split(".")[0]
        if not 0 <= time.time() - int(issued) < INTENT_SECONDS:
            return ""
        # Pressed for this school, or pressed before any school was known, the school chosen since (Codex gate
        # pass 3): the student named it themselves in the chooser. A press for one school is never another's.
        signed = (_intent(sid, canvas, int(issued)), _intent(sid, "", int(issued)))
        if any(hmac.compare_digest(value, mac) for mac in signed):
            return value
        # Pressed signed out, on the landing page or /signup (decision 2026-11-27): it is this student's only if the
        # account was made after the press, so a press planted in a browser never connects an older account.
        if hmac.compare_digest(value, _intent("landing", "", int(issued))):
            with db.student_scope(engine, sid) as c:
                made = c.execute(text("SELECT extract(epoch FROM created_at) FROM students WHERE id = :s"),
                                 {"s": sid}).scalar()
            # A whole second after: the press is signed to the second, so one made inside it may predate it
            # (Codex gate pass 1). A real sign-up comes after the store and the install, seconds later.
            return value if made is not None and float(made) >= int(issued) + 1 else ""
        return ""

    @app.post("/canvas/ext/add")
    def extension_add(request: Request, csrf: str = Form("")) -> Response:
        """Setup's Add StudyBuddy to Chrome (decision 2026-11-26): remember the student's own press for half an hour,
        then open the store. The Connect tab the extension opens at install reads the mark and goes by itself,
        so there is no second click. A post with the session's CSRF token, so no other site can set the mark."""
        sid = guard(request, csrf)
        if not onboarding.EXTENSION_URL:
            raise HTTPException(status_code=404)
        _, canvas = _extension_school(sid)
        # A page that navigates, not a 303: the CSP's form-action stops a POST's redirect to another site (Codex
        # gate pass 2; the calendar buttons hit the same wall, 2026-09-25).
        resp = _handoff(onboarding.EXTENSION_URL, "the Chrome Web Store")
        resp.set_cookie(EXT_INTENT, _intent(sid, canvas, int(time.time())), max_age=INTENT_SECONDS, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path="/canvas/ext")
        return resp

    @app.get("/canvas/ext/start")
    def extension_start(request: Request) -> Response:
        """Add StudyBuddy to Chrome on the landing page and /signup (decision 2026-11-27): the store, with a press
        remembered for half an hour and signed for no student. It connects by itself only an account made after it
        (_intent_ok), so a link is enough: a press planted in a browser cannot reach an older account. A phone, a
        browser that is not Chrome, or no listing yet: /signup, which says what to do."""
        ua = request.headers.get("user-agent")
        if not onboarding.EXTENSION_URL or not onboarding.is_chrome(ua):
            return RedirectResponse("/signup", status_code=303)
        # Never a signed-in student's press: a link carries no CSRF token, so that stays setup's post (/canvas/ext/add).
        resp = RedirectResponse(onboarding.EXTENSION_URL, status_code=303)
        resp.set_cookie(EXT_INTENT, _intent("landing", "", int(time.time())), max_age=INTENT_SECONDS,
                        httponly=True, secure=s.secure_cookies, samesite="lax", path="/canvas/ext")
        return resp

    @app.get("/canvas/ext/add")
    def extension_add_opened() -> Response:
        """The same address opened, not posted (a browser that turns a new-tab post into a visit): the store, and
        no mark, so Connect waits for its press."""
        if not onboarding.EXTENSION_URL:
            raise HTTPException(status_code=404)
        return RedirectResponse(onboarding.EXTENSION_URL, status_code=303)

    def _extension_school(sid: uuid.UUID) -> tuple[str, str]:
        """The student's email and their school's Canvas, which Connect hands the extension so nobody types it."""
        with db.student_scope(engine, sid) as c:
            # Not yet bound to a school, the email's domain names it (G1, 2026-10-22), so nobody types it.
            row = c.execute(text(
                "SELECT s.email, COALESCE(u.canvas_origin, (SELECT d.canvas_origin FROM universities d "
                " WHERE EXISTS (SELECT 1 FROM unnest(d.email_domains) e WHERE lower(split_part(s.email, '@', 2)) = lower(e) "
                " OR lower(split_part(s.email, '@', 2)) LIKE '%.' || lower(e)) ORDER BY d.slug LIMIT 1)) AS canvas_origin "
                "FROM students s LEFT JOIN universities u ON u.id = s.university_id "
                "WHERE s.id = :s"), {"s": sid}).one()
        return row.email, row.canvas_origin or ""

    def _canvas_bound(sid: uuid.UUID) -> bool:
        """Whether a Canvas account is already bound to this student. extension._link (and the token link) pin
        one Canvas user at one school once a listing or token lands, so the school cannot move after that."""
        with db.student_scope(engine, sid) as c:
            return c.execute(text("SELECT canvas_user_id FROM student_secrets WHERE student_id = :s"),
                             {"s": sid}).scalar() is not None

    def _supported_schools(sid: uuid.UUID, query: str = "") -> tuple[list[tuple[str, str, bool]], bool]:
        """The schools the extension can read that match `query` by name or Canvas host: a university StudyBuddy knows
        a Canvas address for, so a student can never pick one that hands the extension an empty origin. Matching
        on canvas_origin too lets a self-serve school — named by its host (decision 2026-10-23) — be found by the
        address the student types. The list is capped (SCHOOL_LIST_LIMIT) because ~1700 schools are seeded
        (migration 0138) — the chooser is a search, never 1700 radios. Each match carries `added_by_student` so
        the chooser can flag a student-added host. Returns the matches and whether more were cut. An empty query
        matches nothing: the student searches or adds their own, so no page ever carries the whole table."""
        q = (query or "").strip()
        if not q:
            return [], False
        with db.student_scope(engine, sid) as c:
            rows = c.execute(text(
                "SELECT slug, name, added_by_student FROM universities WHERE canvas_origin <> '' "
                r"AND (name ILIKE :q ESCAPE '\' OR canvas_origin ILIKE :q ESCAPE '\') "
                "ORDER BY name LIMIT :lim"),
                {"q": f"%{_like_escape(q)}%", "lim": SCHOOL_LIST_LIMIT + 1}).all()
        truncated = len(rows) > SCHOOL_LIST_LIMIT
        return [(r.slug, r.name, r.added_by_student) for r in rows[:SCHOOL_LIST_LIMIT]], truncated

    @app.post("/canvas/ext/school")
    def extension_set_school(request: Request, university: str = Form(""), csrf: str = Form("")) -> Response:
        """The school chooser's post: set (or correct) a student's school to a supported one, then back to
        Connect. Only a school with a Canvas address is accepted, and only while no Canvas account is bound yet
        — once a listing or token lands extension._link/link_canvas pin the school, so this must not move it."""
        sid = guard(request, csrf)
        email, _ = _extension_school(sid)
        unknown = False
        with db.student_scope(engine, sid) as c:
            # Lock the student row and re-check the binding in the same transaction a listing binds in
            # (extension._link's protocol), so a snapshot racing this POST cannot bind the old school and then
            # have it overwritten here — which would leave the bound Canvas user attached to another school.
            c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": sid})
            bound = c.execute(text("SELECT canvas_user_id FROM student_secrets WHERE student_id = :s"),
                              {"s": sid}).scalar() is not None
            if not bound:
                uni = c.execute(text("SELECT id FROM universities WHERE slug = :g AND canvas_origin <> ''"),
                                {"g": university}).first()
                if uni is None:
                    unknown = True
                else:
                    c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": uni.id, "s": sid})
        if unknown:
            return _chooser(sid, email, request, error="StudyBuddy does not know that school yet.")
        return RedirectResponse("/canvas/ext/connect", status_code=303)

    @app.get("/canvas/ext/school")
    def extension_find_school(request: Request) -> Response:
        """The chooser's search (no-JS friendly): GET with ?school=<text> re-renders the chooser showing the
        name matches. It only reads; the pick (POST /canvas/ext/school) and the self-serve add still bind. A
        student whose Canvas is already bound sees the chooser too, but the POST re-checks and never moves it."""
        sid = auth.resolve(engine, request.cookies.get(auth.COOKIE))
        if sid is None:
            resp = RedirectResponse("/auth/google", status_code=303)
            resp.set_cookie("studybuddy_after_login", _here(request), max_age=600, httponly=True,
                            secure=s.secure_cookies, samesite="lax", path="/")
            return resp
        email, _ = _extension_school(sid)
        return _chooser(sid, email, request, query=request.query_params.get("school", ""))

    def _chooser(sid: uuid.UUID, email: str, request: Request, error: str = "", query: str = "") -> Response:
        schools, truncated = _supported_schools(sid, query)
        resp = _page("Choose your school",
                     connect.extension_school(email, schools, csrf_field(request), error=error,
                                              query=query, truncated=truncated),
                     *look(sid), skin=True)
        resp.headers["Cache-Control"] = "no-store"      # reflects per-student state; never cached
        return resp

    @app.post("/canvas/ext/school/add")
    def extension_add_school(request: Request, canvas_url: str = Form(""), csrf: str = Form("")) -> Response:
        """Self-serve "my school isn't listed" (decision 2026-10-23): the student gives their Canvas address,
        StudyBuddy proves it is a genuine Canvas instance (server-side, SSRF-safe), then creates the school if new
        and binds the student to it — never moving one whose Canvas account is already bound, exactly as
        POST /canvas/ext/school does not. The origin allow-list stays intact: extension._link still only takes
        an origin that is some university's canvas_origin, so a self-serve school it accepts is one that now
        exists in universities. No name is taken from the student: a self-serve school is named by its Canvas
        host and flagged added_by_student (anti-impersonation), so a posted `name` is ignored."""
        sid = guard(request, csrf)
        email, _ = _extension_school(sid)
        # The probe reaches a student-typed address, so it is capped per student before any work is done:
        # the endpoint must not become an oracle for sweeping a network.
        if not school_probe_limiter.allow(str(sid)):
            return _chooser(sid, email, request,
                            "Too many tries just now. Wait a few minutes and try again.")
        try:
            origin = canvas_probe.normalize_origin(canvas_url)
        except canvas_probe.InvalidOrigin:
            return _chooser(sid, email, request,
                            "That doesn't look like a Canvas address. Enter the web address you open Canvas "
                            "at, like canvas.yourschool.edu.")
        # At most SCHOOL_PROBE_CONCURRENCY probes run at once across the process: a few slow addresses must not
        # tie up every request worker. One that cannot get in is told to try again rather than made to wait.
        if not school_probe_gate.acquire(blocking=False):
            return _chooser(sid, email, request,
                            "StudyBuddy is checking a few addresses right now. Try again in a moment.")
        try:
            verified = canvas_probe.verify_canvas(origin)
        except canvas_probe.NotCanvas:
            return _chooser(sid, email, request,
                            "That doesn't look like a Canvas address. StudyBuddy couldn't find Canvas there — check "
                            "the address you open Canvas at.")
        finally:
            school_probe_gate.release()
        created = _find_or_make_school(sid, verified)
        if created:
            # No secrets: the origin and name are public, so Ariel can review new schools from the logs.
            log.info("self-serve school created origin=%s slug=%s name=%r",
                     created[0], created[1], created[2])
        return RedirectResponse("/canvas/ext/connect", status_code=303)

    def _find_or_make_school(sid: uuid.UUID, origin: str) -> tuple[str, str, str] | None:
        """Find the university for `origin` or create it, then bind. Two hosts can derive the same base slug
        (canvas.a-b.edu and canvas.a.b.edu), so a slug the INSERT's canvas_origin conflict rule does not cover
        can race to a unique violation: retry in a fresh transaction, where _unique_slug now sees the committed
        row and picks the next free slug."""
        for _attempt in range(5):
            try:
                return _make_school_once(sid, origin)
            except IntegrityError:
                continue
        return _make_school_once(sid, origin)

    def _make_school_once(sid: uuid.UUID, origin: str) -> tuple[str, str, str] | None:
        """Find the university for `origin` or create it, then bind the student to it under the same lock and
        binding rules as POST /canvas/ext/school (a bound student is never moved). A created school is named by
        its Canvas host and flagged added_by_student, never by a student-typed name (anti-impersonation,
        decision 2026-10-23). Returns (origin, slug, name) when a school was created, else None."""
        host = urlsplit(origin).hostname or ""
        with db.student_scope(engine, sid) as c:
            # The student row is locked first, so a listing racing this bind is serialized against it, exactly
            # as _link and POST /canvas/ext/school lock it — a bound student's school can never be moved.
            c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": sid})
            bound = c.execute(text("SELECT canvas_user_id FROM student_secrets WHERE student_id = :s"),
                              {"s": sid}).scalar() is not None
            row = c.execute(text("SELECT id FROM universities WHERE lower(canvas_origin) = lower(:o)"),
                            {"o": origin}).first()
            created: tuple[str, str, str] | None = None
            if row is None:
                display = host          # the Canvas host is the name; no student-typed name is ever used
                slug = _unique_slug(c, canvas_probe.slug_for(host))
                row = c.execute(text(
                    "INSERT INTO universities (slug, name, canvas_origin, timezone, added_by_student) "
                    "VALUES (:g, :n, :o, 'UTC', true) ON CONFLICT (canvas_origin) DO NOTHING RETURNING id"),
                    {"g": slug, "n": display, "o": origin}).first()
                if row is None:          # a concurrent add won the origin: take theirs, create nothing
                    row = c.execute(text("SELECT id FROM universities WHERE lower(canvas_origin) = lower(:o)"),
                                    {"o": origin}).one()
                else:
                    created = (origin, slug, display)
            if not bound:
                c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": row.id, "s": sid})
        return created

    def _unique_slug(c, base: str) -> str:
        """`base`, or `base-2`, `base-3`… — the first the universities table does not already hold."""
        taken = {r.slug for r in c.execute(
            text("SELECT slug FROM universities WHERE slug = :b OR slug LIKE :p"),
            {"b": base, "p": base + "-%"}).all()}
        if base not in taken:
            return base
        n = 2
        while f"{base}-{n}" in taken:
            n += 1
        return f"{base}-{n}"

    @app.post("/canvas/ext/connect")
    def extension_connect(request: Request, csrf: str = Form(""), auto: str = Form("")) -> Response:
        sid = guard(request, csrf)
        email, canvas = _extension_school(sid)
        if not canvas:
            # Never issue a helper token with an empty Canvas address (incident 2026-10-22): send the chooser.
            return _chooser(sid, email, request)
        if auto and not (INTENT_SHAPE.fullmatch(auto) and hmac.compare_digest(auto, _intent_ok(request, sid, canvas))):
            # A Connect that went by itself on a press already used, run out, or not this student's (Codex gate
            # pass 1): nothing is issued, and the question is asked again, to be pressed.
            resp = _page("Connect Chrome to StudyBuddy", connect.extension_consent(email, canvas, csrf_field(request)),
                         *look(sid), skin=True)
            resp.delete_cookie(EXT_INTENT, path="/canvas/ext")
            return resp
        # Back to their chat once Canvas is read, when one is connected (decision 2026-11-26): the saved pick and the
        # live grants only, read before the token is made (Codex gate pass 1).
        with db.student_scope(engine, sid) as c:
            pick = c.execute(text("SELECT agent, agent_chosen_at IS NOT NULL FROM preferences WHERE student_id = :s"),
                             {"s": sid}).first()
        lite = onboarding.Setup(email=email, state="", base_url=s.base_url, hidden="", canvas_user_id=None, canvas_origin=canvas,
                                agent=(pick and pick[0]) or "claude", agent_chosen=bool(pick and pick[1]),
                                grants=oauth.grants(engine, sid))
        back = onboarding.back_to_chat(onboarding.chat(lite)) if onboarding.chat_connected(lite) else None
        # A new Connect revokes any chrome token never used (a reload, a second press): one live key, not a pile.
        token = helper.issue(engine, sid, label="chrome", replace_unused=True)
        funnel.record(engine, sid, "canvas", "click")
        resp = _page("Reading your Canvas", connect.extension_reading(
                         back, "" if back else onboarding.chat_choice(s.base_url, csrf_field(request))), *look(sid), skin=True,
                     head_extra=f"<meta name=studybuddy-extension-token content='{esc_(token)}'>"
                                f"<meta name=studybuddy-canvas-origin content='{esc_(canvas)}'>"
                                f"<meta name=studybuddy-connection content='{helper.connection(token)}'>"
                                f"<script defer src='{assets.url('extension-connect.js')}'></script>")
        resp.headers["Cache-Control"] = "no-store"
        resp.delete_cookie(EXT_INTENT, path="/canvas/ext")      # one auto-connect per press
        return resp

    @app.get("/canvas/ext/status")
    def extension_status(request: Request) -> Response:
        """What the extension's latest listing named, for the page after Connect: when it came, this term's
        classes, the files StudyBuddy holds from it. The student's own session; no file names."""
        sid = auth.resolve(engine, request.cookies.get(auth.COOKIE))
        if sid is None:
            return JSONResponse({"detail": "sign in first"}, 401)
        _, canvas = _extension_school(sid)
        return JSONResponse({"canvas": canvas, **extension.status(engine, sid)},
                            headers={"Cache-Control": "no-store"})

    def _extension_student(request: Request) -> uuid.UUID:
        sid = helper.bearer_student(engine, request.headers.get("authorization"))
        if sid is None:
            raise HTTPException(status_code=401, detail="Connect Chrome again from StudyBuddy.")
        return sid

    @app.post("/canvas/ext/courses")
    async def extension_courses(request: Request) -> Response:
        """Which of the listed courses are this term's: the extension reads details for these only, and asks
        Canvas again about the announcement files StudyBuddy remembers in them."""
        sid = _extension_student(request)
        try:
            courses = (await request.json()).get("courses")
            current = extension.current_courses(courses if isinstance(courses, list) else [])
            return JSONResponse({"current": current, "remembered": extension.remembered_ids(engine, sid, current)})
        except extension.Refused as exc:
            return JSONResponse({"detail": str(exc)}, 400)
        except (ValueError, AttributeError, KeyError, TypeError):
            return JSONResponse({"detail": "StudyBuddy could not read that course list."}, 400)

    @app.post("/canvas/ext/ticket")
    def extension_ticket(request: Request) -> Response:
        """A send's place in line, asked first: StudyBuddy orders sends by this, never by a browser's clock."""
        return JSONResponse({"ticket": extension.next_ticket(engine, _extension_student(request))})

    @app.post("/canvas/ext/snapshot")
    async def extension_snapshot(request: Request) -> Response:
        sid = _extension_student(request)
        if int(request.headers.get("content-length") or 0) > 8_000_000:
            return JSONResponse({"detail": "That Canvas listing is too large."}, 413)
        body = await request.body()
        if len(body) > 8_000_000:                 # a chunked body declares no length: measure what came
            return JSONResponse({"detail": "That Canvas listing is too large."}, 413)
        try:
            snap = extension.Snapshot.model_validate_json(body)
            retired: list[bytes] = []
            want = extension.take_snapshot(engine, sid, snap, via=helper.bearer_connection(request.headers.get("authorization")),
                                           on_retire=retired.append)
        except extension.Older as exc:   # another browser's newer listing is here: nothing wrong, nothing to do
            return JSONResponse({"detail": str(exc)}, 409)
        except ValueError as exc:     # pydantic's ValidationError and extension.Refused are both ValueErrors
            return JSONResponse({"detail": str(exc) if isinstance(exc, extension.Refused)
                                 else "StudyBuddy could not read that Canvas listing."}, 400)
        # A token this listing retired (decision 2026-11-27) is deleted at Canvas after the answer, best effort, so the
        # send does not wait on Canvas (Codex pass 8); built before anything else can fail (Codex pass 9).
        cancel = (BackgroundTask(account.revoke_retired, engine, s.master_keys, sid, retired[0], deps.canvas_delete)
                  if retired else None)
        billing.canvas_linked(engine, sid)
        return JSONResponse({"want": want}, background=cancel)

    @app.post("/canvas/ext/file/{file_id}")
    async def extension_file(file_id: int, request: Request, key: str = "") -> Response:
        sid = _extension_student(request)
        if int(request.headers.get("content-length") or 0) > staging.MAX_MATERIAL_BYTES:
            return JSONResponse({"detail": "That file is too large."}, 413)
        try:
            extension.take_file(engine, sid, file_id, key, await request.body())
        except extension.Refused as exc:
            return JSONResponse({"detail": str(exc)}, 400)
        return JSONResponse({"ok": True})

    @app.post("/canvas/ext/run")
    def extension_run(request: Request) -> Response:
        sid = _extension_student(request)
        queued = jobs.request_now(engine, sid)
        # Today's run already exists: this send is read the same day by ingest alone (freshness spec v0.2 §0).
        return JSONResponse({"queued": queued, "ingest": not queued and jobs.request_ingest(engine, sid)})

    @app.post("/canvas/ext/error")
    async def extension_error(request: Request) -> Response:
        """A failure the Canvas extension could not handle, kept with the site's page errors (pulse.py) so
        the admin's error count sees the extension too. Behind the helper token, under the same per-student
        daily cap as the page's /client-error."""
        sid = _extension_student(request)
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or not str(body.get("message") or "").strip():
            return JSONResponse({"detail": "message required"}, 400)
        if not error_limiter.allow(str(sid)):
            return Response(status_code=429)
        pulse.record_error(engine, sid, body, "Canvas extension")
        return Response(status_code=204)

    @app.post("/helper/transcript")
    async def helper_transcript(request: Request) -> Response:
        sid = helper.bearer_student(engine, request.headers.get("authorization"))
        if sid is None:
            return JSONResponse({"detail": "helper token missing, revoked, or the account is closed"}, 401)
        return await file_transcript(request, sid)

    async def file_transcript(request: Request, sid: uuid.UUID) -> Response:
        """A lecture's text, from the laptop helper or the Mac app, filed by time or by the student's pick."""
        try:
            payload = await request.json()
        except ValueError:
            return JSONResponse({"detail": "body must be JSON"}, 400)
        try:
            placed = helper.receive(engine, sid, payload if isinstance(payload, dict) else {})
        except helper.Unplaced as exc:
            return JSONResponse({"detail": str(exc), "candidates": exc.candidates}, 409)
        except helper.Faint as exc:
            return JSONResponse({"detail": str(exc)}, 422)
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, 400)
        return JSONResponse({"course": placed.course, "reason": placed.reason,
                             "material_id": str(placed.material_id)})

    # ------------------------------------------------------ Connect Google

    google_redirect = f"{s.base_url}/google/callback"

    @app.get("/google/connect")
    def google_connect(request: Request, back: str = "", docs: str = "") -> Response:
        sid = who(request)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        state = secrets.token_urlsafe(16)
        with db.student_scope(engine, sid) as c:
            email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar()
        scopes = [google_mirror.DOCS_SCOPE] if docs else google_mirror.SCOPES
        resp = RedirectResponse(google_mirror.connect_url(s.google_client_id, google_redirect, state, email, scopes), 303)
        if back:
            resp.set_cookie("studybuddy_google_back", back, max_age=600, httponly=True,
                            secure=s.secure_cookies, samesite="lax", path="/google")
        resp.set_cookie("studybuddy_google_state", state, max_age=600, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path="/google")
        return resp

    @app.get("/google/callback")
    def google_callback(request: Request, code: str = "", state: str = "", error: str = "") -> Response:
        sid = who(request)
        if sid is None:
            return RedirectResponse("/", status_code=303)
        if error or not code or state != request.cookies.get("studybuddy_google_state"):
            return _page("Google not connected", "<p>That connection did not complete. "
                         "<a href='/onboarding'>Back</a>.</p>")
        try:
            token, scopes = deps.google_exchange(s.google_client_id, s.google_client_secret, code, google_redirect)
        except google_mirror.GoogleError as exc:
            return _page("Google not connected", f"<p>{html.escape(str(exc))}</p><p><a href='/onboarding'>Back</a></p>")
        google_mirror.store(engine, s.master_keys, sid, token, scopes=scopes)
        resp = RedirectResponse(came_from(request.cookies.get("studybuddy_google_back", ""))[0], status_code=303)
        resp.delete_cookie("studybuddy_google_state", path="/google")
        resp.delete_cookie("studybuddy_google_back", path="/google")
        return resp

    @app.post("/google/disconnect")
    def google_disconnect(request: Request, csrf: str = Form(""), back: str = Form("")) -> Response:
        sid = guard(request, csrf, write=False)
        google_mirror.disconnect(engine, s.master_keys, sid,
                                 **({"post": deps.google_revoke} if deps.google_revoke else {}))
        return RedirectResponse(came_from(back)[0], status_code=303)

    # ---------------------------------------------------------- connector

    @app.get("/.well-known/oauth-authorization-server")
    def oauth_metadata() -> dict:
        return oauth.metadata(s.base_url)

    @app.get("/.well-known/oauth-protected-resource")
    def resource_metadata() -> dict:
        return oauth.resource_metadata(s.base_url)

    @app.get("/.well-known/oauth-protected-resource/careers/mcp")
    def careers_resource_metadata() -> dict:
        return oauth.resource_metadata(s.base_url, "/careers/mcp")

    @app.post("/oauth/register")
    async def oauth_register(request: Request) -> Response:
        if not register_limiter.allow(visitor(request)):
            return JSONResponse({"error": "invalid_client_metadata",
                                 "error_description": "too many registrations; try later"}, 429)
        try:
            body = await request.json()
            return JSONResponse(oauth.register(engine, body if isinstance(body, dict) else {}), 201)
        except ValueError as exc:
            code = getattr(exc, "code", "invalid_client_metadata")
            return JSONResponse({"error": code, "error_description": str(exc)}, 400)

    @app.get("/oauth/authorize")
    def oauth_authorize(request: Request) -> Response:
        try:
            req = oauth.check_authorize(engine, dict(request.query_params))
        except oauth.OAuthError as exc:
            return _page("Cannot connect", connect.refusal(exc.description), skin=True)
        sid = who(request)
        if sid is None:
            # With a reviewer password set, the directory's reviewer picks their door here (decision 2026-11-03).
            resp = (_page("Sign in to StudyBuddy", connect.chooser(), skin=True) if s.reviewer_password
                    else RedirectResponse("/auth/google", status_code=303))
            resp.set_cookie("studybuddy_after_login", _here(request), max_age=600, httponly=True,
                            secure=s.secure_cookies, samesite="lax", path="/")
            return resp
        # The press on StudyBuddy's page for this chat stands in for the Connect press (decision 2026-11-27).
        pressed = oauth.spend_pregrant(engine, sid, req)
        if pressed is not None:
            try:
                code = oauth.issue_code(engine, sid, req, generation=pressed)
                sep = "&" if "?" in req.redirect_uri else "?"
                return _handoff(f"{req.redirect_uri}{sep}code={code}&state={quote(req.state)}", req.client_name)
            except oauth.OAuthError:
                pass                     # revoked since the press: ask, as with no press
        # Only the OAuth parameters are carried into the form, both halves
        # escaped: a query key is attacker text like any other.
        fields = "".join(
            f'<input type="hidden" name="{html.escape(k, quote=True)}" '
            f'value="{html.escape(v, quote=True)}">'
            for k, v in request.query_params.items() if k in oauth.AUTHORIZE_PARAMS)
        with db.student_scope(engine, sid) as c:
            email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar()
        return _page(f"Connect {req.client_name or 'your agent'}", connect.consent(req.client_name, email, csrf_field(request), fields, req.redirect_uri, req.client_id), *look(sid), skin=True)

    @app.post("/oauth/authorize")
    async def oauth_approve(request: Request) -> Response:
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"))
        try:
            req = oauth.check_authorize(engine, form)
        except oauth.OAuthError as exc:
            return _page("Cannot connect", connect.refusal(exc.description), skin=True)
        sep = "&" if "?" in req.redirect_uri else "?"
        if form.get("decision") != "approve":
            return _handoff(f"{req.redirect_uri}{sep}error=access_denied&state={quote(req.state)}", req.client_name)
        code = oauth.issue_code(engine, sid, req)
        return _handoff(f"{req.redirect_uri}{sep}code={code}&state={quote(req.state)}", req.client_name)

    @app.post("/chat/open")
    async def chat_open(request: Request) -> Response:
        """Open Muse, Use Claude, Use ChatGPT on StudyBuddy's page: the press is the Connect press for that chat for two
        minutes (decision 2026-11-27), then the chat opens as its link always did."""
        form = dict(await request.form())
        sid = guard(request, form.get("csrf"))
        chat = form.get("chat", "")
        if chat not in oauth.PREGRANT_CHATS:
            return PlainTextResponse("unknown chat", 400)
        oauth.pregrant(engine, sid, chat)
        url = {"muse": onboarding.muse_link(s.base_url), "claude": onboarding.claude_install_link(s.base_url),
               "chatgpt": "https://chatgpt.com/plugins"}[chat]
        return _handoff(url, agentpath.APPS[chat])

    @app.post("/oauth/switch")
    async def oauth_switch(request: Request) -> Response:
        """Use another account: sign this browser out, and come back to the same question after Google
        asks which account (prompt=select_account). Only the OAuth parameters are carried."""
        form = dict(await request.form())
        guard(request, form.get("csrf"), write=False)
        auth.sign_out(engine, request.cookies.get(auth.COOKIE))
        back = f"{s.base_url}/oauth/authorize?" + urlencode({k: v for k, v in form.items() if k in oauth.AUTHORIZE_PARAMS})
        # A page that navigates, as the consent answer is (_handoff): form-action names no accounts.google.com.
        resp = _handoff("/auth/google", "Google sign-in")
        resp.delete_cookie(auth.COOKIE, path="/")
        resp.set_cookie("studybuddy_after_login", back, max_age=600, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path="/")
        return resp

    @app.post("/oauth/token")
    async def oauth_token(request: Request) -> Response:
        form = dict(await request.form())
        try:
            return JSONResponse(oauth.token(engine, form),
                                headers={"Cache-Control": "no-store", "Pragma": "no-cache"})
        except oauth.OAuthError as exc:
            # The reason and the grant, never a token or a code (Ari's ChatGPT, 2026-11-23: a 400 with no reason
            # could not tell a dead second connector from a refresh failing for everyone).
            grant = form.get("grant_type")            # a fixed word, never what the caller typed (Codex gate)
            log.info("oauth token refused: %s: %s (grant %s)", exc.code, exc.description,
                     grant if grant in ("authorization_code", "refresh_token") else "unsupported")
            return JSONResponse({"error": exc.code, "error_description": exc.description}, 400)

    @app.post("/connector/revoke")
    def connector_revoke(request: Request, csrf: str = Form(""), back: str = Form("")) -> Response:
        sid = guard(request, csrf, write=False)
        oauth.revoke_all(engine, sid)
        return RedirectResponse(came_from(back)[0], status_code=303)

    @app.post("/settings/scopes")
    async def settings_scopes(request: Request) -> Response:
        """What one connected agent may do (scopes.py): the student's
        toggles in Settings, one (student, client) pair at a time. The
        only road to a wider grant besides the consent page — a driver
        cannot widen its own."""
        from studybuddy_server import scopes
        form = await request.form()
        sid = guard(request, form.get("csrf"), write=False)
        client_id = str(form.get("client_id") or "")
        if client_id:
            scopes.set_scopes(engine, sid, client_id,
                              [v for k, v in form.multi_items() if k == "scope"])
        return RedirectResponse("/?tab=settings&s=connectors&saved=1", status_code=303)

    @app.post("/mcp")
    async def mcp_endpoint(request: Request) -> Response:
        from studybuddy_server import mcp
        sid = oauth.bearer_student(engine, request.headers.get("authorization"))
        # A live token on an account the night expired: told why, with the friends' link, never a dead login
        # (Ari, 2026-11-17: Muse read the 401 as "login expired" and the student never heard of the friends).
        expired = None if sid is not None else oauth.expired_student(engine, request.headers.get("authorization"))
        if sid is None and expired is None:
            return Response(status_code=401, headers={
                "WWW-Authenticate": f'Bearer resource_metadata="{s.base_url}/.well-known/oauth-protected-resource"'})
        who = oauth.bearer_client(engine, sid or expired, request.headers.get("authorization"))
        # The Mac app's fixed client id is public, so any local program could ask for it. Its grant
        # opens nothing now the app is retired: it is left out of agent counts, so it must not act as an agent.
        if who is None or who.get("id") == oauth.MAC_CLIENT_ID:     # no client: the token went between the two reads
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {
                "code": -32001, "message": "StudyBuddy for Mac does not use the connector"}}, 403)
        if expired is not None:      # the client checks above come first (Codex, train 82 pass 3)
            try:
                body = await request.json()
            except ValueError:
                return JSONResponse({"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32700, "message": "parse error"}}, 400)
            if isinstance(body, list) and len(body) > MCP_BATCH:      # refused whole, as below (Codex pass 1)
                return JSONResponse({"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32600, "message": f"batch over {MCP_BATCH}"}}, 400)
            msgs = body if isinstance(body, list) else [body if isinstance(body, dict) else {}]
            out = [r for r in (mcp.locked(engine, expired, m) for m in msgs if isinstance(m, dict)) if r]
            if not out:
                return Response(status_code=202)
            return JSONResponse(out if isinstance(body, list) else out[0])
        oauth.touch(engine, sid, request.headers.get("authorization"))
        paywall = s.base_url if s.payment_link else ""      # billing on: drafting waits for the free week
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"jsonrpc": "2.0", "id": None,
                                 "error": {"code": -32700, "message": "parse error"}}, 400)
        if isinstance(body, list):
            if len(body) > MCP_BATCH:
                return JSONResponse({"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32600, "message": f"batch over {MCP_BATCH}"}}, 400)
            def batch() -> list:
                return [r for r in (mcp.handle(engine, sid, m, who, paywall) for m in body if isinstance(m, dict)) if r]
            if any(inclaude.heavy(m) for m in body):
                from starlette.concurrency import run_in_threadpool
                out = await run_in_threadpool(batch)
            else:
                out = batch()
            return JSONResponse(out) if out else Response(status_code=202)
        message = body if isinstance(body, dict) else {}
        if inclaude.heavy(message):      # a whole page for the student's Claude: off the loop (review, 2026-10-02)
            from starlette.concurrency import run_in_threadpool
            reply = await run_in_threadpool(mcp.handle, engine, sid, message, who, paywall)
        else:
            reply = mcp.handle(engine, sid, message, who, paywall)
        return JSONResponse(reply) if reply else Response(status_code=202)

    @app.get("/mcp")
    def mcp_get() -> Response:
        return Response(status_code=405)     # no server-initiated stream

    @app.post("/careers/mcp")
    async def careers_mcp_endpoint(request: Request) -> Response:
        # T0 of StudyBuddy Careers (spec 2026-10-08): its own resource, the same tokens for now.
        from studybuddy_server import careers_mcp
        sid = oauth.bearer_student(engine, request.headers.get("authorization"))
        if sid is None:
            return Response(status_code=401, headers={"WWW-Authenticate":
                f'Bearer resource_metadata="{s.base_url}/.well-known/oauth-protected-resource/careers/mcp"'})
        who = oauth.bearer_client(engine, sid, request.headers.get("authorization"))
        if who is None or who.get("id") == oauth.MAC_CLIENT_ID:     # no client: the token went between the two reads
            return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {
                "code": -32001, "message": "StudyBuddy for Mac does not use the connector"}}, 403)
        oauth.touch(engine, sid, request.headers.get("authorization"))
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"jsonrpc": "2.0", "id": None,
                                 "error": {"code": -32700, "message": "parse error"}}, 400)
        if isinstance(body, list):
            if not body or len(body) > MCP_BATCH:      # JSON-RPC: an empty batch is an invalid request (Codex, 2026-10-08)
                return JSONResponse({"jsonrpc": "2.0", "id": None,
                                     "error": {"code": -32600, "message": f"a batch is 1 to {MCP_BATCH} messages"}}, 400)
            bad = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
            out = [r for r in (careers_mcp.handle(engine, sid, m, who) if isinstance(m, dict) else bad for m in body) if r]
            return JSONResponse(out) if out else Response(status_code=202)
        reply = careers_mcp.handle(engine, sid, body if isinstance(body, dict) else {}, who)
        return JSONResponse(reply) if reply else Response(status_code=202)

    @app.get("/careers/mcp")
    def careers_mcp_get() -> Response:
        return Response(status_code=405)

    @app.get("/feed/{secret}.ics")
    def calendar_feed(secret: str) -> Response:
        sid = feed.student_for(engine, secret)
        if sid is None:
            return Response("not found", status_code=404)
        return Response(feed.build_ics(engine, sid), media_type="text/calendar",
                        headers={"Cache-Control": "private, max-age=900"})

    @app.post("/feed/add")
    def feed_add(request: Request, app_: str = Form("", alias="app"), csrf: str = Form("")) -> Response:
        """One press per calendar app (decision 2026-09-16): a fresh secret,
        handed straight to the app. A press for the other app rotates again,
        so the first subscription stops; the button says so."""
        sid = guard(request, csrf, write=False)
        if app_ not in feed.APPS:
            return Response("unknown calendar app", status_code=400)
        url = feed.add_url(s.base_url, feed.rotate_secret(engine, sid), app_)
        # studybuddy.js asks for the address to open it in a new tab (2026-09-25).
        if "application/json" in request.headers.get("accept", ""):
            return JSONResponse({"url": url}, headers={"Cache-Control": "no-store"})
        return RedirectResponse(url, status_code=303)

    @app.post("/feed/rotate")
    def feed_rotate(request: Request, csrf: str = Form(""), back: str = Form("")) -> Response:
        sid = guard(request, csrf, write=False)
        secret = feed.rotate_secret(engine, sid)
        where, path = came_from(back)
        resp = RedirectResponse(where, status_code=303)
        # Shown once on the next page load, then gone: only the hash is stored.
        resp.set_cookie("studybuddy_feed_once", secret, max_age=120, httponly=True,
                        secure=s.secure_cookies, samesite="lax", path=path)
        return resp

    return app
