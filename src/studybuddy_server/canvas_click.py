"""Connect Canvas in one click (decision 2026-10-04).

The setup page hands the student a bookmark. Pressed on their own Canvas, its
script makes a personal access token with the student's signed-in session
(POST /api/v1/users/self/tokens, the call Canvas's own settings page makes)
and posts it to /canvas/click in a form, so nobody copies it and no chat
ever holds it. StudyBuddy's session cookie is SameSite=Lax and does not ride
that cross-site POST, so the bookmark carries a code: the student's id, when
it was made and a random nonce, signed. It works for an hour, and once: the
nonce is used up in the transaction that stores the token (canvas_click_used).

Schools differ, and each refusal has its own path, decided on the spot by
the script rather than kept in a list of schools:
- a Canvas whose page may not post a form to StudyBuddy (a form-action policy),
  or a post that never arrives, leaves the token in a box to copy and paste
  into StudyBuddy;
- a Canvas that forbids student tokens (403, status "unauthorized") says so,
  and nothing is made; a 401 asks the student to sign in again;
- a phone, or a browser the bookmark cannot run in, has the paste form,
  which stays under the button.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

from sqlalchemy import Engine, text

from studybuddy_server.canvas_link import LinkError, Linked, Prover, link_canvas
from studybuddy_server.crypto import MasterKeys
from studybuddy_server.db import student_scope

LIFE = timedelta(hours=1)

# The bookmark's script. Students must give an expiry of 120 days at most;
# a school's shorter cap shortens the token rather than refusing it.
# Every path ends in words in a box it draws on the Canvas page, never in
# silence (Codex, 2026-10-04): an outer catch, deadlines on every wait, and
# the token held in the box, selectable with a Copy button, from the moment
# Canvas makes it until StudyBuddy's page replaces this one. Canvas answers 403
# with status "unauthorized" to a signed-in student it will not let make a
# token, and 401 "unauthenticated" to one it does not know (canvas-lms
# authentication_methods.rb, render_json_unauthorized).
SCRIPT = """(async function () {
  var studybuddy = "__STUDYBUDDY__", code = "__CODE__";
  var box = document.createElement("div"), line = document.createElement("p"), shut = document.createElement("button");
  box.setAttribute("role", "status");
  box.style.cssText = "position:fixed;z-index:2147483647;top:16px;right:16px;max-width:380px;padding:16px;background:#fff;color:#111;"
    + "border:1px solid #111;border-radius:8px;font:15px/1.4 system-ui,sans-serif;box-shadow:0 4px 16px rgba(0,0,0,.2)";
  shut.type = "button"; shut.textContent = "Close"; shut.onclick = function () { box.remove(); };
  box.appendChild(line); box.appendChild(shut);
  (document.body || document.documentElement).appendChild(box);
  function say(m) { line.textContent = "StudyBuddy: " + m; }
  function keep(t, m) {
    say(m);
    if (box.querySelector("input")) return;
    var f = document.createElement("input"), b = document.createElement("button");
    f.readOnly = true; f.value = t; f.setAttribute("aria-label", "Your Canvas token");
    f.style.cssText = "display:block;width:100%;margin:8px 0;font:13px monospace";
    f.onfocus = function () { f.select(); };
    b.type = "button"; b.textContent = "Copy";
    b.onclick = function () {
      f.focus(); f.select();
      var done = function () { b.textContent = "Copied"; };
      try { navigator.clipboard.writeText(t).then(done, function () { if (document.execCommand("copy")) done(); }); }
      catch (e) { try { if (document.execCommand("copy")) done(); } catch (e2) {} }
    };
    box.insertBefore(f, shut); box.insertBefore(b, shut);
  }
  function wait(p, ms) {
    return Promise.race([p, new Promise(function (ok, no) { setTimeout(function () { no(new Error("timeout")); }, ms); })]);
  }
  try {
    say("Connecting to Canvas\\u2026");
    var head = { "Accept": "application/json", "Content-Type": "application/json" };
    try {
      var m = document.cookie.match(/(?:^|;\\s*)_csrf_token=([^;]+)/);
      if (m) head["X-CSRF-Token"] = decodeURIComponent(m[1]);
    } catch (e) {}
    var me = null;
    try { me = await wait(fetch("/api/v1/users/self", { credentials: "same-origin", headers: head }), 15000); }
    catch (e) { return say("Canvas did not answer. Open your school's Canvas in this tab, then press Connect Canvas again."); }
    if (!me.ok) return say("Open your school's Canvas in this tab, sign in, then press Connect Canvas again.");
    var r = null, body = "";
    try {
      r = await wait(fetch("/api/v1/users/self/tokens", { method: "POST", credentials: "same-origin", headers: head,
        body: JSON.stringify({ token: { purpose: "StudyBuddy", expires_at: new Date(Date.now() + 119 * 864e5).toISOString() } }) }), 20000);
      body = await wait(r.text(), 20000);
    } catch (e) {
      return say("Canvas did not answer in time, so it is not known whether it made a token. Look under Approved Integrations "
        + "in your Canvas settings, or use the paste steps on StudyBuddy's setup page.");
    }
    if (r.status === 401) return say("Canvas asked you to sign in again. Sign in to Canvas in this tab, then press Connect Canvas again.");
    if (r.status === 403 && /unauthorized/.test(body))
      return say("Your school's Canvas does not let students make access tokens, so StudyBuddy cannot connect to it. Nothing was changed.");
    if (!r.ok) return say("Canvas did not make a token (it answered " + r.status + "). Press Connect Canvas again, or use the paste steps on StudyBuddy's setup page.");
    var j = {};
    try { j = JSON.parse(body.replace(/^while\\(1\\);/, "")); } catch (e) {}
    var t = j.visible_token;
    if (!t) return say("Canvas answered without a token. Look under Approved Integrations in your Canvas settings, or use the paste steps on StudyBuddy's setup page.");
    keep(t, "Sending your token to StudyBuddy\\u2026 If this tab does not move on, copy it and paste it on StudyBuddy's setup page.");
    document.addEventListener("securitypolicyviolation", function (e) {
      if (/form-action/.test(e.violatedDirective))
        keep(t, "Your school's Canvas will not let this button send the token. Copy it and paste it on StudyBuddy's setup page.");
    });
    var f = document.createElement("form");
    f.method = "POST"; f.action = studybuddy + "/canvas/click"; f.style.display = "none";
    [["code", code], ["token", t], ["origin", location.origin], ["expires", j.expires_at || ""]].forEach(function (p) {
      var i = document.createElement("input"); i.type = "hidden"; i.name = p[0]; i.value = p[1]; f.appendChild(i);
    });
    document.body.appendChild(f);
    f.submit();
  } catch (e) {
    say("Something went wrong (" + ((e && e.message) || e) + "). Press Connect Canvas again, or use the paste steps on StudyBuddy's setup page.");
  }
})();"""


class CodeError(LinkError):
    """The button itself is wrong: forged, old, used, or not a live account's."""


def _mac(secret: str, sid: uuid.UUID, stamp: int, nonce: str) -> str:
    return hmac.new(secret.encode(), f"canvas-click|{sid.hex}|{stamp}|{nonce}".encode(), hashlib.sha256).hexdigest()


def code(secret: str, sid: uuid.UUID, now: datetime | None = None) -> str:
    stamp, nonce = int((now or datetime.now(timezone.utc)).timestamp()), secrets.token_hex(16)
    return f"{sid.hex}.{stamp}.{nonce}.{_mac(secret, sid, stamp, nonce)}"


def read(secret: str, value: str, now: datetime | None = None) -> tuple[uuid.UUID, str]:
    """(student, the code's nonce), or CodeError."""
    try:
        hexid, stamp, nonce, mac = value.split(".")
        sid, made = uuid.UUID(hex=hexid), int(stamp)
    except ValueError:
        raise CodeError("That button is not one StudyBuddy made.") from None
    if not hmac.compare_digest(mac.encode(), _mac(secret, sid, made, nonce).encode()):
        raise CodeError("That button is not one StudyBuddy made.")
    issued = datetime.fromtimestamp(made, timezone.utc)
    if (now or datetime.now(timezone.utc)) - issued > LIFE:
        raise CodeError("That button is more than an hour old. Get a fresh one from StudyBuddy's setup page.")
    return sid, nonce


def bookmark(base_url: str, value: str) -> str:
    js = SCRIPT.replace("__STUDYBUDDY__", base_url.rstrip("/")).replace("__CODE__", value)
    return "javascript:" + quote(js, safe="")


def _expiry(value: str) -> date | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def connect(engine: Engine, keys: MasterKeys, secret: str, value: str, origin: str, token: str,
            expires: str, prove: Prover) -> tuple[uuid.UUID, Linked]:
    """Check the code, then link exactly as a paste does, against the Canvas
    StudyBuddy has on file for the school the press came from. The origin only
    picks the school; the token is still proved on that school's own Canvas."""
    sid, nonce = read(secret, value)
    with student_scope(engine, sid) as c:
        state = c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar()
        used = c.execute(text("SELECT 1 FROM canvas_click_used WHERE student_id = :s AND nonce = :n"),
                         {"s": sid, "n": nonce}).scalar()
        slug = c.execute(text("SELECT slug FROM universities WHERE lower(canvas_origin) = lower(:o)"),
                         {"o": origin.rstrip("/")}).scalar()
    if state not in ("active", "waitlist"):
        raise CodeError("That button is not one StudyBuddy made.")
    if used:
        raise CodeError("That button has been used. Get a fresh one from StudyBuddy's setup page.")
    if slug is None:
        # Named back only as a bare https origin: the field is the sender's, and
        # anything else in it is not repeated on the page (Codex, 2026-10-04).
        shown = origin if re.fullmatch(r"https://[a-z0-9.-]+(:[0-9]+)?", origin or "") else "that Canvas"
        raise LinkError(f"StudyBuddy does not work with {shown} yet.")
    return sid, link_canvas(engine, keys, sid, slug, token, prove, expires_on=_expiry(expires), nonce=nonce)
