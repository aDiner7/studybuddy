"""Connect Canvas in one click (decision 2026-10-04): a bookmark the student
drags from the setup page and presses on their own Canvas. It makes the token
with the student's own signed-in session and posts it to StudyBuddy, so nobody
copies it and no chat ever holds it. Every school that says no still gets a
path: a Canvas that will not let the page post to StudyBuddy gets the token shown
to copy, a Canvas that forbids student tokens is told so on the spot, and the
paste form stays under the button for phones and everything else."""
import json
import re
import shutil
import subprocess
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import auth, canvas_click, milestones
from studybuddy_server.app import Deps, create_app
from tests.server.test_app import _courses_ok, _fake_verify, _prove_ok, _settings, _sign_in, client  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
JSDOM = ROOT / "tools" / "jsrunner" / "node_modules" / "jsdom"
SECRET = "csrf-secret"


def _sid(client, app_engine):
    return auth.resolve(app_engine, client.cookies.get(auth.COOKIE))


def _bookmark(client, app_engine) -> str:
    """The bookmark's script for the signed-in student. The setup page no longer
    offers it (Ari, 2026-10-04), so it is made here as the page made it."""
    href = canvas_click.bookmark("http://testserver", canvas_click.code(SECRET, _sid(client, app_engine)))
    return unquote(href[len("javascript:"):])


def _code(js: str) -> str:
    return re.search(r'code = "([^"]+)"', js).group(1)


def _fresh(app_engine, migrated_db, prove=_prove_ok) -> TestClient:
    """A browser with no StudyBuddy cookie: the press comes from the Canvas tab,
    and a SameSite=Lax session cookie does not ride a cross-site POST."""
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=_fake_verify(sub=uuid.uuid4().hex), prove=prove, courses=_courses_ok)
    return TestClient(create_app(deps), follow_redirects=False)


def _press(c: TestClient, code: str, token: str = "1721~abcDEF123xyz",
           origin: str = "https://yu.instructure.com", expires: str = "2027-01-28T15:00:00Z"):
    return c.post("/canvas/click", data={"code": code, "token": token, "origin": origin, "expires": expires})


# --- The setup page ---------------------------------------------------------------------------

def test_the_canvas_step_offers_no_bookmarklet_and_no_paste(client):
    """Most students have never used a bookmarks bar (Ari, 2026-10-04); no token either since 2026-11-27."""
    _sign_in(client)
    page = client.get("/onboarding").text
    assert "action='/onboarding/canvas'" not in page
    assert "javascript:" not in page and "bookmarks bar" not in page and "canvas-click|" not in page


# --- The press, at StudyBuddy ----------------------------------------------------------------------

def test_a_press_links_canvas_without_a_studybuddy_cookie(client, app_engine, owner_engine, migrated_db):
    _sign_in(client)
    sid = _sid(client, app_engine)
    code = _code(_bookmark(client, app_engine))
    r = _press(_fresh(app_engine, migrated_db), code)
    assert r.status_code == 200 and "Canvas is connected" in r.text
    assert "1721~abcDEF123xyz" not in r.text
    with owner_engine.connect() as c:
        blob, cid, until = c.execute(text(
            "SELECT canvas_token, canvas_user_id, canvas_expires_on FROM student_secrets WHERE student_id = :s"),
            {"s": sid}).one()
        run = c.execute(text("SELECT count(*) FROM jobs WHERE student_id = :s"), {"s": sid}).scalar()
    # Canvas said when the token ends; the paste never knew, the press does.
    assert cid == 4242 and b"1721~abcDEF123xyz" not in blob and until == date(2027, 1, 28)
    assert "canvas_linked" in milestones.reached(app_engine, sid) and run >= 1


def test_a_code_works_once(client, app_engine, migrated_db):
    _sign_in(client)
    code = _code(_bookmark(client, app_engine))
    other = _fresh(app_engine, migrated_db)
    assert _press(other, code).status_code == 200
    again = _press(other, code, token="1721~zzzZZZ999")
    assert again.status_code == 403 and "fresh" in again.text


def _never(origin, token):
    raise AssertionError("Canvas must not be asked")


@pytest.mark.parametrize("bad", ["", "nonsense", "0" * 32 + ".1.abc", "0" * 32 + ".1.n.abc"])
def test_a_forged_code_is_refused_before_canvas_is_asked(app_engine, migrated_db, bad):
    r = _press(_fresh(app_engine, migrated_db, prove=_never), bad)
    assert r.status_code == 403 and "StudyBuddy for Canvas" in r.text and "paste" not in r.text   # 2026-11-27


def test_an_old_code_is_refused(app_engine):
    sid = uuid.uuid4()
    old = canvas_click.code(SECRET, sid, datetime.now(timezone.utc) - timedelta(hours=2))
    with pytest.raises(canvas_click.LinkError):
        canvas_click.read(SECRET, old)
    fresh = canvas_click.code(SECRET, sid)
    assert canvas_click.read(SECRET, fresh)[0] == sid
    # Another secret's code, or one with the student swapped, does not pass.
    with pytest.raises(canvas_click.LinkError):
        canvas_click.read("other", fresh)
    with pytest.raises(canvas_click.LinkError):
        canvas_click.read(SECRET, uuid.uuid4().hex + fresh[32:])
    with pytest.raises(canvas_click.LinkError):
        canvas_click.read(SECRET, fresh.replace(fresh.split(".")[2], "0" * 32))


def test_a_school_studybuddy_does_not_know_is_told_plainly(client, app_engine, migrated_db):
    _sign_in(client)
    code = _code(_bookmark(client, app_engine))
    r = _press(_fresh(app_engine, migrated_db, prove=_never), code, origin="https://other.instructure.com")
    assert r.status_code == 400 and "does not work with https://other.instructure.com yet" in r.text


def test_a_token_canvas_refuses_is_not_stored(client, app_engine, owner_engine, migrated_db):
    _sign_in(client)
    sid = _sid(client, app_engine)

    def refuse(origin, token):
        raise ValueError("401")
    r = _press(_fresh(app_engine, migrated_db, prove=refuse), _code(_bookmark(client, app_engine)))
    assert r.status_code == 400 and "StudyBuddy for Canvas" in r.text   # 2026-11-27; the error's own words name a paste
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM student_secrets WHERE student_id = :s AND canvas_token IS NOT NULL"),
                         {"s": sid}).scalar() == 0


# --- The press, on Canvas: the bookmark's own script in jsdom ---------------------------------

HARNESS = r"""
const { JSDOM } = require(process.argv[1]);
const fs = require("fs");
const [js, canvas] = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM("<body></body>", { url: "https://yu.instructure.com/courses", runScripts: "outside-only" });
const w = dom.window, out = { posts: [], sent: null };
w.document.cookie = "_csrf_token=" + (canvas.cookie || "abc%2Bdef%3D%3D");
w.alert = w.prompt = () => { throw new Error("no dialogs: the box says it"); };
// Deadlines run in milliseconds here, not seconds.
const later = w.setTimeout.bind(w); w.setTimeout = (f, ms) => later(f, Math.min(ms, 20));
const never = new Promise(() => {});
w.fetch = async (url, opt) => {
  opt = opt || {};
  const key = (opt.method || "GET") + " " + url;
  if (opt.method === "POST") out.posts.push([url, opt.headers["X-CSRF-Token"], JSON.parse(opt.body)]);
  if (canvas.hang === key) return never;
  const r = canvas[key] || [404, ""];
  return { ok: r[0] < 300, status: r[0], text: async () => r[1] };
};
w.HTMLFormElement.prototype.submit = function () {
  out.sent = [this.action, Object.fromEntries([...this.elements].map(i => [i.name, i.value]))];
  if (canvas.blocked) {
    const e = new w.Event("securitypolicyviolation"); e.violatedDirective = "form-action";
    later(() => w.document.dispatchEvent(e), 0);
  }
};
w.eval(js);
later(() => {
  const box = w.document.querySelector("[role=status]"), field = box && box.querySelector("input");
  out.box = box ? box.querySelector("p").textContent : null;
  out.field = field ? field.value : null;
  out.copy = !!(box && [...box.querySelectorAll("button")].some(b => b.textContent === "Copy"));
  process.stdout.write(JSON.stringify(out));
}, 300);
"""

ME = [200, '{"id": 4242}']
MADE = [200, 'while(1);{"visible_token": "1721~fromCanvas", "expires_at": "2027-01-28T15:00:00Z"}']
OK = {"GET /api/v1/users/self": ME, "POST /api/v1/users/self/tokens": MADE}


def _run(js: str, canvas: dict) -> dict:
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    if not JSDOM.exists():
        pytest.skip("jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", HARNESS, str(JSDOM)], input=json.dumps([js, canvas]),
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


@pytest.fixture
def js(client, app_engine):
    _sign_in(client)
    return _bookmark(client, app_engine)


def test_on_canvas_the_bookmark_makes_a_token_and_posts_it_to_studybuddy(js):
    out = _run(js, OK)
    (url, csrf, body), = out["posts"]
    assert csrf == "abc+def==" and body["token"]["purpose"] == "StudyBuddy"
    # Students must give an expiry, 120 days at most; a school's shorter cap shortens it.
    days = (datetime.fromisoformat(body["token"]["expires_at"].replace("Z", "+00:00")) - datetime.now(timezone.utc)).days
    assert 115 <= days < 120
    action, fields = out["sent"]
    assert action.endswith("/canvas/click") and fields["token"] == "1721~fromCanvas"
    assert fields["code"] == _code(js) and fields["origin"] == "https://yu.instructure.com"
    assert fields["expires"] == "2027-01-28T15:00:00Z"
    # StudyBuddy slow or the post lost (Codex, 2026-10-04): the token is already in the box to copy.
    assert "Sending your token to StudyBuddy" in out["box"] and out["field"] == "1721~fromCanvas" and out["copy"]


def test_a_canvas_that_will_not_let_it_post_keeps_the_token_to_copy(js):
    out = _run(js, {**OK, "blocked": True})
    assert "will not let this button send" in out["box"] and out["field"] == "1721~fromCanvas" and out["copy"]


def test_a_canvas_that_forbids_student_tokens_says_so(js):
    out = _run(js, {"GET /api/v1/users/self": ME, "POST /api/v1/users/self/tokens":
                    [403, '{"status": "unauthorized", "errors": [{"message": "user not authorized to perform that action"}]}']})
    assert out["sent"] is None and out["field"] is None
    assert "does not let students make access tokens" in out["box"]


def test_a_401_asks_for_sign_in_not_a_school_ban(js):
    out = _run(js, {"GET /api/v1/users/self": ME, "POST /api/v1/users/self/tokens":
                    [401, '{"status": "unauthenticated"}']})
    assert "sign in again" in out["box"] and "does not let" not in out["box"] and out["sent"] is None


def test_any_other_refusal_is_retryable_not_a_ban(js):
    out = _run(js, {"GET /api/v1/users/self": ME, "POST /api/v1/users/self/tokens": [500, "oops"]})
    assert "answered 500" in out["box"] and "does not let" not in out["box"]


def test_off_canvas_or_signed_out_it_asks_for_canvas_first(js):
    out = _run(js, {"GET /api/v1/users/self": [401, "{}"]})
    assert out["posts"] == [] and out["sent"] is None and "sign in" in out["box"]


def test_a_malformed_csrf_cookie_does_not_stop_it(js):
    out = _run(js, {**OK, "cookie": "%ZZ"})
    assert out["sent"] is not None


def test_a_canvas_that_never_answers_says_so(js):
    out = _run(js, {**OK, "hang": "GET /api/v1/users/self"})
    assert "did not answer" in out["box"] and out["posts"] == []


def test_a_token_request_that_never_answers_is_not_called_a_failure(js):
    out = _run(js, {**OK, "hang": "POST /api/v1/users/self/tokens"})
    assert "not known whether it made a token" in out["box"] and out["sent"] is None


# --- Codex's partial notes, 2026-10-04 --------------------------------------------------------

def test_the_one_use_check_is_part_of_the_write(client, app_engine, owner_engine, migrated_db):
    """Two presses of one code racing past the read: the write itself refuses
    the second, so the first token stands (the check is not a separate read)."""
    from studybuddy_server import canvas_link
    from studybuddy_server.app import Deps  # noqa: F401
    _sign_in(client)
    sid = _sid(client, app_engine)
    keys = _settings(migrated_db["app"]).master_keys
    canvas_link.link_canvas(app_engine, keys, sid, "yu", "1721~first", _prove_ok, nonce="n1")
    with pytest.raises(canvas_link.LinkError):
        canvas_link.link_canvas(app_engine, keys, sid, "yu", "1721~second", _prove_ok, nonce="n1")
    with owner_engine.connect() as c:
        n = c.execute(text("SELECT count(*) FROM student_secrets WHERE student_id = :s"), {"s": sid}).scalar()
    assert n == 1
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM canvas_click_used WHERE student_id = :s"), {"s": sid}).scalar() == 1


def test_two_codes_made_in_one_second_differ():
    sid, now = uuid.uuid4(), datetime.now(timezone.utc)
    assert canvas_click.code(SECRET, sid, now) != canvas_click.code(SECRET, sid, now)


def test_an_unknown_origin_is_not_repeated_unless_it_is_a_bare_origin(client, app_engine, migrated_db):
    _sign_in(client)
    r = _press(_fresh(app_engine, migrated_db, prove=_never), _code(_bookmark(client, app_engine)), origin="1721~secret<b>")
    assert r.status_code == 400 and "1721~secret" not in r.text and "that Canvas" in r.text
