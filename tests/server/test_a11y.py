"""Two findings of the 2026-10-07 page map (axe), approved by Ari 2026-10-08.

Faint text: labels people read were in --faint, 3.3:1 on the light ground and
4.0:1 on the dark, under AA's 4.5:1. They moved to --dim; --faint stays for
marks and for text nobody needs.

Meta refresh: the setup page reloaded itself every 20 s while a run was open
or the agent had not called, and the handover every 5 s; axe rates that
critical, since a screen reader starts the page over at each reload. studybuddy.js
now asks /stamp/setup and reloads only when the page would change; a
<noscript> refresh is the fallback. The OAuth handoff's 0 s refresh stays."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from sqlalchemy import text

from studybuddy_server import inclaude
from studybuddy_server.db import student_scope
from tests.server.test_app import _csrf, _sign_in, client  # noqa: F401
from tests.server.test_onboarding import _link, _sid

STATIC = Path(__file__).resolve().parents[2] / "src" / "studybuddy_server" / "static"


# --- contrast -----------------------------------------------------------------

def _tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", block))


def _rgba(value: str) -> tuple[float, float, float, float]:
    if value.startswith("#"):
        value = value if len(value) == 7 else "#" + "".join(ch * 2 for ch in value[1:])
        return int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16), 1.0
    r, g, b, a = (float(x) for x in re.fullmatch(r"rgba\(([^)]+)\)", value)[1].split(","))
    return r, g, b, a


def _ratio(fg: str, ground: str) -> float:
    def lum(rgb):
        c = [x / 255 for x in rgb]
        c = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c]
        return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]
    *f, a = _rgba(fg)
    g = _rgba(ground)[:3]
    mixed = [f[i] * a + g[i] * (1 - a) for i in range(3)]
    hi, lo = sorted((lum(mixed), lum(g)), reverse=True)
    return (hi + .05) / (lo + .05)


def _color(css: str, selector: str) -> str:
    """The colour token of the rule that opens with exactly this selector."""
    m = re.search(r"(?:^[ \t]*|\})" + re.escape(selector) + r"\{([^}]*)\}", css, re.M)
    assert m, selector
    return re.search(r"(?<![-\w])color:var\(--([\w-]+)\)", m[1])[1]


def test_the_labels_people_read_meet_aa_in_both_themes():
    css = (STATIC / "studybuddy.css").read_text()
    light = _tokens(css[css.index(":root{"):css.index("}", css.index(":root{"))])
    dark = _tokens(css[css.index(':root[data-theme="dark"]{'):])
    for selector in (".tk", ".rail .rclsh", ".foot", "main.page .fchint"):
        token = _color(css, selector)
        for theme in (light, dark):
            ratio = _ratio(theme[token], theme["ground"])
            assert ratio >= 4.5, f"{selector} in --{token}: {ratio:.2f}:1"


def test_the_setup_footer_on_the_site_meets_aa():
    """The site skin forces the dark theme, and its tokens lost to the app's
    :root[data-theme="dark"] (0,2,0 against html[data-skin=site]'s 0,1,1), so
    the footer drew in the app's --faint whatever skin.css said. A selector of
    the same weight, loaded after studybuddy.css, wins."""
    skin = (STATIC / "skin.css").read_text()
    assert ":root[data-skin=site]{" in skin and "\nhtml[data-skin=site]{" not in skin
    tokens = _tokens(skin[skin.index(":root[data-skin=site]{"):])
    assert ".setup .foot,html[data-skin=site] .connect .foot{color:var(--faint)}" in skin
    assert _ratio(tokens["faint"], tokens["ground"]) >= 4.5


# --- the setup page follows a run without reloading itself --------------------

def _refreshes(page: str) -> list[str]:
    """Every meta refresh the page carries outside a <noscript>."""
    return re.findall(r"<meta http-equiv=refresh[^>]*>", re.sub(r"<noscript>.*?</noscript>", "", page, flags=re.S))


def _watch(page: str) -> str | None:
    m = re.search(r"<main class=page data-watch='([^']*)'>", page)
    return m[1] if m else None


def test_the_setup_page_watches_an_open_run_without_a_meta_refresh(client, app_engine):
    _sign_in(client)
    assert client.get("/stamp/setup").status_code == 200      # nothing open yet: a key all the same
    _link(client)                                              # the paste queues the first run
    page = client.get("/onboarding").text
    assert "Your first run is queued" in page
    assert _refreshes(page) == [], "a screen reader starts the page over at each reload"
    assert "<noscript><meta http-equiv=refresh content='20;url=/onboarding'></noscript>" in page
    key = _watch(page)
    assert key and client.get("/stamp/setup").text == key
    stamp = client.get("/stamp/setup")
    assert stamp.headers["content-type"].startswith("text/plain") and stamp.headers["cache-control"] == "no-store"

    # Running: the page would change, so the key does.
    sid = _sid(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE jobs SET status = 'running' WHERE student_id = :s"), {"s": sid})
    assert client.get("/stamp/setup").text != key
    # Finished: nothing left to follow, so no key and no fallback either.
    with student_scope(app_engine, sid) as c:
        run = c.execute(text("INSERT INTO runs (student_id, kind, finished_at, status) "
                             "VALUES (:s, 'nightly', '2026-09-15 14:20+00', 'ok') RETURNING id"), {"s": sid}).scalar_one()
        c.execute(text("UPDATE jobs SET status = 'done', run_id = :r WHERE student_id = :s"), {"r": run, "s": sid})
    # Run done, chat picked: the page keeps watching for the chat's first call (decision 2026-11-22), with a
    # refresh only without script.
    from studybuddy_server import dashboard
    dashboard.save_agent(app_engine, sid, "claude")
    page = client.get("/onboarding").text
    assert "Your last run finished" in page and _watch(page) == "claude|done|0|0|0|" and _refreshes(page) == []


def test_the_page_after_the_paste_watches_too(client):
    """The paste answers on POST /onboarding/canvas: the fallback names its
    page, since a bare refresh GETs the POST's URL (405, live 2026-09-25)."""
    _sign_in(client)
    r = client.post("/onboarding/canvas", data={"token": "1234~abcDEF", "university": "yu", "csrf": _csrf(client)})
    assert r.status_code == 200 and _refreshes(r.text) == [] and _watch(r.text)
    assert "<noscript><meta http-equiv=refresh content='20;url=/onboarding'></noscript>" in r.text


def test_setup_in_claude_carries_no_watch(client):
    """Inside Claude the page is drawn from its body, and /stamp answers
    nothing there: nothing to watch with, as before."""
    _sign_in(client)
    _link(client)
    page = client.get("/onboarding", headers={inclaude.HEADER: inclaude.proof("csrf-secret")}).text
    assert "Your first run is queued" in page and _watch(page) is None and _refreshes(page) == []


def test_stamp_setup_needs_a_session(client):
    assert client.get("/stamp/setup").status_code == 401


# --- studybuddy.js -----------------------------------------------------------------

JSDOM = STATIC.parents[2] / "tools" / "jsrunner" / "node_modules" / "jsdom"
HARNESS = r"""
// Where the page went: jsdom does not navigate, so its navigate is swapped, before jsdom binds it, for a log.
const went = [];
require(process.argv[1] + "/lib/jsdom/living/window/navigation.js").navigate =
  (win, u, flags) => went.push((flags.reloadTriggered ? "reload " : "") +
    require(require.resolve("whatwg-url", { paths: [process.argv[1]] })).serializeURL(u));
const { JSDOM } = require(process.argv[1]);
const fs = require("fs");
const [html, url, answers, steps] = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM(html, { url, runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
w.matchMedia = () => ({ matches: false });
w.__asked = [];
w.__delay = 0;
w.fetch = async u => { w.__asked.push(u); await new Promise(r => setTimeout(r, w.__delay));
                       return { ok: true, text: async () => answers.shift() }; };
w.__ticks = [];
w.setInterval = (f, ms) => { w.__ticks.push([f, ms]); return 1; };
w.eval(fs.readFileSync(process.argv[2], "utf8"));
(async () => {
  const out = [];
  for (const s of steps) { out.push(await w.eval("(async () => {" + s + "})()")); await new Promise(r => setTimeout(r, 0)); }
  process.stdout.write(JSON.stringify({ out, asked: w.__asked, went }));
})();
"""
TICK = "const t = __ticks.find(t => t[1] === 20000); t[0](); await new Promise(r => setTimeout(r, 0)); return 1;"


def _js(html: str, url: str, answers: list[str], *steps: str) -> dict:
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    if not JSDOM.exists():
        pytest.skip("jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", HARNESS, str(JSDOM), str(STATIC / "studybuddy.js")],
                         input=json.dumps([html, url, answers, list(steps)]),
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


SETUP = "<main class=page data-watch='canvas|queued|0|0'><p>Your first run is queued.</p><input id=f></main>"


def test_the_page_reloads_only_when_its_key_moves():
    got = _js(SETUP, "http://localhost/onboarding", ["canvas|queued|0|0", "canvas|running|0|0"], TICK, TICK)
    assert got["asked"] == ["/stamp/setup", "/stamp/setup"]
    assert got["went"] == ["reload http://localhost/onboarding"], "one reload, on the second answer"


def test_the_page_after_the_paste_goes_to_the_setup_page():
    got = _js(SETUP, "http://localhost/onboarding/canvas", ["questions|queued|0|0"], TICK)
    assert got["went"] == ["http://localhost/onboarding"] and got["asked"] == ["/stamp/setup"]


def test_a_field_with_focus_is_never_reloaded_away():
    got = _js(SETUP, "http://localhost/onboarding", ["canvas|running|0|0"],
              "document.getElementById('f').focus(); return 1;", TICK)
    assert got["asked"] == [] and got["went"] == []


def test_a_field_focused_while_the_answer_is_on_its_way_is_not_lost():
    """Codex, 2026-10-08: focus was looked at before the ask, not after the answer."""
    got = _js(SETUP, "http://localhost/onboarding", ["canvas|running|0|0"],
              "__delay = 50; " + TICK, "document.getElementById('f').focus(); await new Promise(r => setTimeout(r, 100)); return 1;")
    assert got["asked"] == ["/stamp/setup"] and got["went"] == []


def test_a_tab_hidden_while_the_answer_is_on_its_way_does_not_reload():
    got = _js(SETUP, "http://localhost/onboarding", ["canvas|running|0|0"],
              "__delay = 50; " + TICK,
              "Object.defineProperty(document, 'hidden', { get: () => true }); await new Promise(r => setTimeout(r, 100)); return 1;")
    assert got["asked"] == ["/stamp/setup"] and got["went"] == []


def test_the_key_moves_when_the_connection_does():
    """Codex, 2026-10-08: revoking the agent left step, run and agent_running as
    they were, and the page kept the connected agent's steps."""
    from studybuddy_server import onboarding
    v = onboarding.Setup(email="a@b.c", state="active", base_url="", hidden="", canvas_user_id=1, canvas_origin=None,
                         has_feed=True, goal="maintain", connections=1, clients=["Claude"])
    one = onboarding.watch_key(v)
    v.connections, v.clients = 0, []
    assert onboarding.watch_key(v) != one
    v.connections, v.clients = 2, ["ChatGPT", "Claude"]
    assert onboarding.watch_key(v) != one


def test_the_handover_inside_claude_goes_straight_to_today(client, app_engine, owner_engine):
    """Codex, 2026-10-08: an ended account's Open your dashboard drew the
    opening inside Claude, whose timer would move the artifact itself."""
    _sign_in(client)
    _link(client)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": _sid(client, app_engine)})
    claude = {inclaude.HEADER: inclaude.proof("csrf-secret")}
    r = client.get("/onboarding?go=1", headers=claude)
    assert r.status_code == 303 and r.headers["location"] == "/"
    r = client.get("/onboarding?go=1")                      # on the site, the opening as before
    assert r.status_code == 200 and "data-go='/'" in r.text


def test_a_tab_coming_back_into_view_asks_at_once():
    """A hidden tab skips its ticks; back in view it asks without waiting for the next."""
    got = _js(SETUP, "http://localhost/onboarding", ["canvas|running|0|0"],
              "document.dispatchEvent(new Event('visibilitychange')); await new Promise(r => setTimeout(r, 0)); return 1;")
    assert got["asked"] == ["/stamp/setup"] and got["went"] == ["reload http://localhost/onboarding"]


def test_a_page_with_no_key_asks_nothing():
    got = _js("<main class=page><p>Done.</p></main>", "http://localhost/onboarding", [], "return __ticks.length;")
    assert got["asked"] == [] and got["out"] == [0], "no poll started"


# --- the handover -------------------------------------------------------------

def test_the_handover_moves_on_by_script_with_a_link():
    """The thinking line, then Today: by script after five seconds, with a link
    that does not wait. The route's own head is checked in test_onboarding."""
    from studybuddy_server import onboarding
    page = onboarding.opening()
    assert "data-go='/'" in page and "<a href='/'>Open StudyBuddy</a>" in page


def test_the_handover_leaves_after_five_seconds():
    got = _js("<div class=opening data-go='/'><p class=t-think role=status data-lines='a|b'>"
              "<span class=t-think-text data-text='x'>x</span></p><a href='/'>Open StudyBuddy</a></div>",
              "http://localhost/onboarding", [],
              "await new Promise(r => setTimeout(r, 5200)); return 1;")
    assert got["went"] == ["http://localhost/"]
