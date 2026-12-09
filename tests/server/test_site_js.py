"""The landing page's next-number card (site.js) in jsdom, against a stubbed /member/next:
a number shows only while read in the last five minutes, and an outage the open page lives
through goes back to the dots (Codex, PR 116). Skipped without node or jsdom."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JSDOM = ROOT / "tools" / "jsrunner" / "node_modules" / "jsdom"
SCRIPT = ROOT / "src" / "studybuddy_server" / "static" / "site.js"

# Each step sets the next response (status, body, cache-control) and the clock, then the tab
# comes into view, which asks; the result is what the card shows after the answer.
HARNESS = r"""
const { JSDOM } = require(process.argv[1]);
const fs = require("fs");
const [html, steps] = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM(html, { url: "https://studybuddy.test/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
w.matchMedia = () => ({ matches: true });
w.IntersectionObserver = class { observe() {} unobserve() {} };
let now = 1e6, reply = null;
w.performance.now = () => now;                   // the page's clock; the wall clock is moved separately
w.fetch = () => reply === "throw" ? Promise.reject(new Error("offline"))
  : reply === "hang" ? new Promise(() => {})     // a request that never comes back
  : Promise.resolve({ status: reply[0], ok: reply[0] < 400, headers: { get: () => reply[2] },
                      json: () => Promise.resolve(reply[1]) });
w.eval(fs.readFileSync(process.argv[2], "utf8"));
(async () => {
  const out = [];
  for (const [r, at] of steps) {
    const [pat, wat] = Array.isArray(at) ? at : [at, at];     // [page clock, wall clock], or one for both
    reply = r; now = 1e6 + pat * 1000;
    w.Date.now = () => 1e12 + wat * 1000;
    w.document.dispatchEvent(new w.Event("visibilitychange"));
    await new Promise(z => setTimeout(z, 20));
    out.push(w.document.getElementById("next-no").textContent);
  }
  process.stdout.write(JSON.stringify(out), () => process.exit(0));   // the 30 s timer would keep node up
})();
"""

FRESH, KEPT = "public, max-age=30", "no-store"


def run(card: str, *steps) -> list:
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    if not JSDOM.exists():
        pytest.skip("jsdom not installed -- run npm install in tools/jsrunner")
    html = f"<header id=nav></header><div id=tilt><div class=mcard>{card}</div></div>"
    out = subprocess.run(["node", "-e", HARNESS, str(JSDOM), str(SCRIPT)], input=json.dumps([html, list(steps)]),
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_an_unavailable_answer_puts_the_dots_back_at_once():
    assert run("<span id=next-no>0007</span>",
               ([200, {"next": 8}, FRESH], 0), ([503, {"next": None}, KEPT], 30)) == ["0008", "····"]


def test_a_number_goes_after_five_minutes_of_failed_asks_and_comes_back_with_the_database():
    steps = [([200, {"next": 7}, FRESH], 0)] + [("throw", 30 * k) for k in range(1, 12)] + \
            [([200, {"next": 9}, FRESH], 400)]
    shown = run("<span id=next-no>0007</span>", *steps)
    assert shown[0] == "0007" and set(shown[1:9]) == {"0007"}      # inside five minutes: kept
    assert shown[10] == "····" and shown[-1] == "0009"              # past them: dots; then the new one


def test_a_kept_answer_never_renews_the_readings_age():
    steps = [([200, {"next": 7}, FRESH], 0)] + [([200, {"next": 7}, KEPT], 60 * k) for k in range(1, 6)]
    assert run("<span id=next-no>0007</span>", *steps)[-1] == "····"   # 300 s after the last fresh read


def test_a_request_that_never_returns_still_lets_the_number_go():
    steps = [([200, {"next": 7}, FRESH], 0)] + [("hang", 30 * k) for k in range(1, 12)]
    shown = run("<span id=next-no>0007</span>", *steps)
    assert shown[8] == "0007" and shown[10] == "····"               # gone at 300 s with every ask still out


def test_a_smaller_number_never_replaces_the_one_shown():
    assert run("<span id=next-no>0007</span>",
               ([200, {"next": 8}, FRESH], 0), ([200, {"next": 7}, FRESH], 30)) == ["0008", "0008"]


def test_a_long_sleep_ends_the_number_though_the_page_clock_stood_still():
    # A Mac asleep for an hour: the wall clock moved, performance.now() may not have.
    assert run("<span id=next-no>0007</span>",
               ([200, {"next": 7}, FRESH], 0), ("throw", [2, 3600])) == ["0007", "····"]


def test_the_wall_clock_set_back_an_hour_does_not_keep_a_number():
    steps = [([200, {"next": 7}, FRESH], 0)] + [("throw", [30 * k, 30 * k - 3600]) for k in range(1, 12)]
    shown = run("<span id=next-no>0007</span>", *steps)
    assert shown[8] == "0007" and shown[10] == "····"


def test_a_page_drawn_without_a_number_waits_for_a_fresh_one():
    assert run("<span id=next-no data-none>····</span>",
               ([200, {"next": 7}, KEPT], 0), ([200, {"next": 7}, FRESH], 30)) == ["····", "0007"]


# The hero video's frame follows the cut the browser chose at load (<source media>), never the
# width now: a phone turned sideways keeps its tall frame (Codex, PR 240).
FILM = r"""
const { JSDOM } = require(process.argv[1]);
const fs = require("fs");
let [phone, w0, h0, early] = JSON.parse(fs.readFileSync(0, "utf8"));
const html = '<header id=nav></header><video class="hero-video" poster="wide.jpg" data-poster-phone="tall.jpg"></video>';
const dom = new JSDOM(html, { url: "https://studybuddy.test/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
w.matchMedia = q => ({ matches: q.includes("max-width") ? phone : false });
w.IntersectionObserver = class { observe() {} unobserve() {} };
w.fetch = () => new Promise(() => {});
const v = w.document.querySelector(".hero-video");
const size = () => { Object.defineProperty(v, "videoWidth", { value: w0 }); Object.defineProperty(v, "videoHeight", { value: h0 });
                     Object.defineProperty(v, "readyState", { value: 1 }); };
if (early) size();                               // the metadata came before the deferred script
w.eval(fs.readFileSync(process.argv[2], "utf8"));
const seen = () => [v.classList.contains("tall"), v.getAttribute("poster")];
const out = [seen()];
phone = !phone;                                  // the viewport crosses 600px after load
if (!early) size();
v.dispatchEvent(new w.Event("loadedmetadata"));
out.push(seen());
process.stdout.write(JSON.stringify(out));
"""


def film(phone: bool, width: int, height: int, early: bool = False) -> list:
    if shutil.which("node") is None or not JSDOM.exists():
        pytest.skip("node or jsdom not installed")
    out = subprocess.run(["node", "-e", FILM, str(JSDOM), str(SCRIPT)],
                         input=json.dumps([phone, width, height, early]), capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_a_phone_keeps_the_tall_frame_and_poster_when_turned_sideways():
    assert film(True, 720, 1280) == [[True, "tall.jpg"], [True, "tall.jpg"]]


def test_a_wide_screen_keeps_the_wide_frame_when_narrowed():
    assert film(False, 1280, 720) == [[False, "wide.jpg"], [False, "wide.jpg"]]


def test_a_browser_that_ignores_source_media_gets_a_frame_that_fits_the_cut_it_chose():
    assert film(False, 720, 1280)[-1] == [True, "tall.jpg"]


def test_metadata_known_before_the_script_still_sets_the_frame():
    assert film(False, 720, 1280, early=True)[0] == [True, "tall.jpg"]
