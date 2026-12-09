"""StudyBuddy onboarding sandbox: the real hosted app on localhost, nothing external.

- Throwaway Postgres (temp dir, unix socket), migrated to head.
- Google sign-in faked: every "Continue with Google" makes a fresh student.
  /auth/google?admin=1 signs in as the one admin instead, for /admin.
- Canvas faked: any well-shaped token links, with four made-up classes, each
  link a different Canvas person: one shared id made every friend the
  referrer's own Canvas user, and that earns no reward.
- Stripe faked: the checkout button lands on a local page that fires a
  *signed* webhook for a paid $15 first month at the real /stripe/webhook,
  6 s later. Production has had no Payment Link since StudyBuddy went free
  (2026-10-03), so the trial line, Subscribe and the $15 here are the
  sandbox's own, kept for the billing and referral code paths.
- Stripe's API faked too (STUDYBUDDY_STRIPE_API_KEY is a made-up key here): every customer has one
  subscription until it is cancelled, a credit always succeeds, and each call is printed.
- Agent faked: /sandbox/agent runs the real OAuth code exchange as "Claude
  (sandbox)", then a real MCP whoami call, or no call so the first-run page
  stays up. It also gives the student four classes, this week's deadlines
  (each with its Canvas link, which is how Today ties a deadline to its
  draft), staged work for two of them and three flashcards due, since no
  worker runs to fetch them.
- The directory reviewer on: a signed-out connect offers Google or /reviewer, where
  reviewer@app.studybuddy.example signs in with REVIEWER_PASSWORD to the seeded demo account.
- Paid models off: ANTHROPIC_API_KEY and TYPESAFE_API_KEY are dropped from
  the environment at start, so nothing here can bill a model.
No worker runs, so the first Canvas run stays queued. Every other outbound
dependency (Canvas token delete, Google exchange/revoke/refresh/build) refuses
and prints, so the server never calls them. Connect Google Docs still sends the
browser to Google, which rejects the fake client id and never comes back.
The fake agent calls the OAuth functions directly: the /register, /authorize
and /token routes and the MCP initialize handshake are not exercised here.
Run it from anywhere:  .venv/bin/python scripts/onboarding_sandbox.py
Needs postgresql@16 (set STUDYBUDDY_TEST_PG_BIN if initdb is not on the usual paths).
SANDBOX_PORT picks the port (default 8790).
"""
from __future__ import annotations

import re
import atexit
import base64
import hashlib
import html
import json
import os
import secrets
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import requests
import uvicorn
from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import create_engine, text

from studybuddy_server import auth, billing, crypto, db, demo, oauth
from studybuddy_server.app import Deps, create_app
from studybuddy_server.settings import ServerSettings

PORT = int(os.environ.get("SANDBOX_PORT", "8790"))
BASE = f"http://127.0.0.1:{PORT}"
_PG_HINTS = ("/opt/homebrew/opt/postgresql@16/bin", "/usr/lib/postgresql/16/bin")
WHSEC, PLINK = "whsec_sandbox", "plink_sandbox"


def pg_bin() -> Path:
    """Where initdb lives, as the server tests look for it (tests/server/conftest.py)."""
    for d in [os.environ.get("STUDYBUDDY_TEST_PG_BIN", "")] + list(_PG_HINTS):
        if d and (Path(d) / "initdb").exists():
            return Path(d)
    found = shutil.which("initdb")
    if not found:
        sys.exit("no initdb: install postgresql@16 or set STUDYBUDDY_TEST_PG_BIN")
    return Path(found).parent


def start_pg() -> str:
    PG = pg_bin()
    root = Path(tempfile.mkdtemp(prefix="studybuddy-sbx-"))
    sock = Path(tempfile.mkdtemp(prefix="sbx-", dir="/tmp"))
    env = {**os.environ, "LC_ALL": "C"}

    def stop() -> None:
        # Registered before initdb: a failed start still removes both dirs,
        # and pg_ctl stop on a cluster that never came up is a harmless error.
        if (root / "d" / "postmaster.pid").exists():
            subprocess.run([PG / "pg_ctl", "-D", root / "d", "-m", "immediate", "stop"], capture_output=True)
        shutil.rmtree(root, True)
        shutil.rmtree(sock, True)
    atexit.register(stop)
    subprocess.run([PG / "initdb", "-D", root / "d", "-U", "postgres", "--auth=trust", "-E", "UTF8", "--no-locale"],
                   check=True, capture_output=True, env=env)
    subprocess.run([PG / "pg_ctl", "-D", root / "d", "-w", "-l", root / "pg.log", "start",
                    "-o", f"-c listen_addresses='' -k {sock} -c fsync=off"], check=True, capture_output=True, env=env)
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={sock}", isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text("CREATE ROLE studybuddy_owner LOGIN CREATEROLE"))
        c.execute(text('CREATE DATABASE studybuddy OWNER studybuddy_owner'))
    db.migrate(f"postgresql+psycopg://studybuddy_owner@/studybuddy?host={sock}", app_password="a", billing_password="b")
    return str(sock)


ADMIN = "admin@mail.yu.edu"
REVIEWER_PASSWORD = "sandbox-reviewer"          # the sandbox's own; production's is a Fly secret


class FakeStripeApi:
    """What stripe_api.Stripe is given instead of httpx: answers as Stripe documents, and prints."""
    def __init__(self) -> None:
        self.cancelled: set[str] = set()

    @staticmethod
    def _ok(body: dict):
        from types import SimpleNamespace
        return SimpleNamespace(status_code=200, json=lambda: body)

    def post(self, url, data=None, headers=None, timeout=None):
        print(f"[sandbox] Stripe POST {urlparse(url).path} {dict(data or {})}", flush=True)
        return self._ok({"id": "cbtxn_" + secrets.token_hex(6)})

    def get(self, url, params=None, headers=None, timeout=None):
        sub = "sub_" + params["customer"].removeprefix("cus_")
        live = [] if sub in self.cancelled else [{"id": sub, "status": "active"}]
        print(f"[sandbox] Stripe GET {urlparse(url).path} {dict(params or {})} -> {len(live)} live", flush=True)
        return self._ok({"object": "list", "has_more": False, "data": live})

    def delete(self, url, headers=None, timeout=None):
        self.cancelled.add(url.rsplit("/", 1)[1])
        print(f"[sandbox] Stripe DELETE {urlparse(url).path}", flush=True)
        return self._ok({"status": "canceled"})


def verify(code: str, redirect_uri: str) -> auth.GoogleIdentity:
    if code == "sandbox-admin":
        return auth.GoogleIdentity(sub="sbx-admin", email=ADMIN, name="Sandbox Admin")
    n = code.removeprefix("sandbox-")[:6]
    return auth.GoogleIdentity(sub=f"sbx-{code}", email=f"student-{n}@mail.yu.edu", name="Sandbox Student")


def offline(name: str):
    """A dependency that would reach Canvas or Google: refuse, and say so."""
    def refuse(*args, **kwargs):
        print(f"[sandbox] refused outbound call: {name}", flush=True)
        raise RuntimeError(f"sandbox: {name} is offline")
    return refuse


PAID_KEYS = ("ANTHROPIC_API_KEY", "TYPESAFE_API_KEY")


def main() -> None:
    for key in PAID_KEYS:                       # a key in the shell that started this never reaches a model
        os.environ.pop(key, None)
    # uvicorn re-raises SIGTERM after shutting down, and closing the terminal
    # sends SIGHUP; either default action kills the process before atexit
    # stops Postgres, so exit normally instead. Set before Postgres starts.
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: sys.exit(0))
    sock = start_pg()
    app_eng = db.app_engine(f"postgresql+psycopg://studybuddy_app_login@/studybuddy?host={sock}")
    bill_eng = db.billing_engine(f"postgresql+psycopg://studybuddy_billing_login@/studybuddy?host={sock}")
    s = ServerSettings(database_url="sandbox", base_url=BASE, google_client_id="sbx", google_client_secret="sbx",
                       master_keys=crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode()),
                       csrf_secret="sbx", secure_cookies=False, stripe_webhook_secret=WHSEC,
                       payment_link=f"{BASE}/sandbox/stripe", payment_link_id=PLINK,
                       billing_portal=f"{BASE}/sandbox/portal", admin_emails=(ADMIN,),
                       stripe_api_key="rk_sandbox_not_a_key", reviewer_password=auth.reviewer_hash(REVIEWER_PASSWORD))
    app = create_app(Deps(settings=s, engine=app_eng, billing=bill_eng, verify=verify,
                          prove=lambda origin, token: str(secrets.randbelow(10 ** 9)),
                          courses=lambda o, t, u: ["Physics I", "Talmud", "Intro to Economics", "Writing 1010"],
                          canvas_delete=offline("Canvas token delete"), stripe_http=FakeStripeApi(),
                          google_exchange=offline("Google code exchange"), google_revoke=offline("Google revoke"),
                          google_build=offline("Google API build")))

    @app.middleware("http")
    async def no_google(request: Request, call_next):
        """Sign-in would leave for accounts.google.com: come straight back as a new student.
        Only /auth/google: the Docs connect is a different flow and stays unfaked."""
        resp = await call_next(request)
        loc = resp.headers.get("location", "")
        if request.url.path == "/auth/google" and loc.startswith("https://accounts.google.com"):
            state = parse_qs(urlparse(loc).query).get("state", [""])[0]
            who = "admin" if request.query_params.get("admin") else secrets.token_hex(4)
            resp.headers["location"] = f"/auth/google/callback?code=sandbox-{who}&state={state}"
        return resp

    @app.middleware("http")
    async def prefill(request: Request, call_next):
        """No extension in the sandbox: the Canvas step gains a sandbox-only Connect that posts a fake token to the
        unoffered POST /onboarding/canvas (decision 2026-11-27), and the agent step links the fake agent, so every
        page is a button press away."""
        resp = await call_next(request)
        if not request.url.path.startswith("/onboarding") or "text/html" not in resp.headers.get("content-type", ""):
            return resp
        body = b"".join([chunk async for chunk in resp.body_iterator]).decode()
        csrf = re.search(r"name=csrf value='([^']+)'", body)
        if csrf and "<h2>Connect Canvas</h2>" in body:
            body = body.replace("<h2>Connect Canvas</h2>", "<h2>Connect Canvas</h2><form method=post action='/onboarding/canvas' "
                                f"style='color:#b45309'><input type=hidden name=csrf value='{csrf.group(1)}'>"
                                "<input type=hidden name=token value='1234~sandboxtoken'>"
                                "<input type=hidden name=university value='yu'>Sandbox: "
                                "<button class=primary>Connect</button> (no extension here)</form>", 1)
        if "id=step4" in body and "/sandbox/agent" not in body:
            body = body.replace("<ol class=steps>", "<p style='color:#b45309'>Sandbox: <a href='/sandbox/agent'>connect a "
                                "fake agent</a> instead of a real one.</p><ol class=steps>", 1)
        headers = {k: v for k, v in resp.headers.items() if k.lower() != "content-length"}
        return HTMLResponse(body, status_code=resp.status_code, headers=headers)

    def page(title: str, body: str) -> HTMLResponse:
        return HTMLResponse(f"<!doctype html><title>{title}</title><body style='font:16px system-ui;max-width:560px;"
                            f"margin:60px auto'><p style='color:#b45309'>SANDBOX</p><h1>{title}</h1>{body}</body>")

    @app.get("/sandbox/stripe")
    def fake_checkout(client_reference_id: str = "") -> HTMLResponse:
        return page("Stripe checkout (fake)",
                    "<p>$15/month. Card 4242 4242 4242 4242.</p>"
                    f"<form method=post><input type=hidden name=ref value='{html.escape(client_reference_id, quote=True)}'>"
                    "<button>Subscribe</button></form>")

    @app.post("/sandbox/stripe")
    def fake_pay(ref: str = Form("")) -> RedirectResponse:
        event = {"id": "evt_" + secrets.token_hex(6), "type": "checkout.session.completed", "data": {"object": {
            "id": "cs_" + secrets.token_hex(8), "payment_link": PLINK, "mode": "subscription",
            "payment_status": "paid", "amount_total": 1500, "amount_subtotal": 1500, "currency": "usd",
            "total_details": {"amount_discount": 0}, "client_reference_id": ref, "customer": "cus_" + secrets.token_hex(6),
            "invoice": "in_" + secrets.token_hex(8),       # a subscription checkout names its first invoice (0170)
            "customer_details": {"email": "card@example.com"}}}}

        def later():
            time.sleep(6)                                  # Stripe's webhook is not instant: see the waiting state
            body = json.dumps(event).encode()
            r = requests.post(f"{BASE}/stripe/webhook", data=body,
                              headers={"stripe-signature": billing.sign(body, WHSEC), "content-type": "application/json"})
            print("[sandbox] webhook ->", r.status_code, r.text, flush=True)
        threading.Thread(target=later, daemon=True).start()
        return RedirectResponse("/onboarding", status_code=303)

    @app.get("/sandbox/portal")
    def fake_portal() -> HTMLResponse:
        return page("Stripe portal (fake)", "<p>Cancel would happen here.</p><p><a href='/onboarding'>Back</a></p>")

    @app.get("/sandbox/agent")
    def fake_agent_page() -> HTMLResponse:
        return page("Simulate the agent", "<p>Runs the real OAuth exchange for the signed-in student, as if their "
                    "Claude connected, and gives them four classes, this week's deadlines and staged work.</p>"
                    "<form method=post><input type=hidden name=call value=''><button>Connect the agent, no call yet "
                    "(shows the first-run page)</button></form><p></p>"
                    "<form method=post><input type=hidden name=call value=1><button>Connect the agent and call whoami "
                    "(finishes setup)</button></form><p></p>"
                    # Muse is told apart by its redirect host (oauth.is_muse), so this client carries Muse's.
                    "<form method=post><input type=hidden name=call value=1><input type=hidden name=muse value=1>"
                    "<button>Connect Muse and call whoami (a new student's setup)</button></form>"
                    "<p><a href='/onboarding'>Back to setup</a></p>")

    owner = create_engine(f"postgresql+psycopg://postgres@/studybuddy?host={sock}")
    demo.seed_reviewer(owner)

    def seed(sid) -> None:
        """What a night's worker would have fetched: classes, deadlines, staged work."""
        with owner.begin() as c:
            if c.execute(text("SELECT count(*) FROM work_items WHERE student_id = :s"), {"s": sid}).scalar():
                return
            uni = c.execute(text("SELECT id FROM universities WHERE slug = 'yu'")).scalar()
            demo.seed(c, sid, uni, "https://yu.instructure.com",
                      ((91001, "PHY 1021", "Physics I"), (91002, "ECO 1010", "Intro to Economics"),
                       (91003, "WRI 1010", "Writing 1010"), (91004, "TAL 1101", "Talmud")))

    @app.post("/sandbox/agent")
    def fake_agent(request: Request, call: str = Form(""), muse: str = Form("")) -> RedirectResponse:
        sid = auth.resolve(app_eng, request.cookies.get(auth.COOKIE))
        if sid is None:
            return RedirectResponse("/", status_code=303)
        seed(sid)
        cb = "https://agent.meta.ai/api/hatch/oauth/callback" if muse else "http://localhost/cb"
        client = oauth.register(app_eng, {"client_name": "Muse (sandbox)" if muse else "Claude (sandbox)",
                                          "redirect_uris": [cb]})
        verifier = secrets.token_urlsafe(40)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        req = oauth.check_authorize(app_eng, {"client_id": client["client_id"], "redirect_uri": cb,
                                              "response_type": "code", "code_challenge": challenge})
        code = oauth.issue_code(app_eng, sid, req)
        tok = oauth.exchange_code(app_eng, {"code": code, "code_verifier": verifier,
                                            "client_id": client["client_id"], "redirect_uri": cb})
        if not call:
            return RedirectResponse("/onboarding", status_code=303)
        r = requests.post(f"{BASE}/mcp", headers={"authorization": f"Bearer {tok['access_token']}"},
                          json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                "params": {"name": "whoami", "arguments": {}}})
        print("[sandbox] whoami ->", r.status_code, r.text[:300], flush=True)
        return RedirectResponse("/onboarding", status_code=303)

    print(f"\n  StudyBuddy sandbox: {BASE}/signup   (agent: {BASE}/sandbox/agent, admin: {BASE}/auth/google?admin=1)\n",
          flush=True)
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
