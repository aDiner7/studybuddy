"""The member card's script (member-card.js) in jsdom, with a canvas stubbed:
Share where the phone can share a picture, Save otherwise, and the card shown
as a picture a long press saves inside Claude, where a download may not land
(Ari, 2026-10-04). Skipped without node or jsdom, like test_motion_js."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JSDOM = ROOT / "tools" / "jsrunner" / "node_modules" / "jsdom"
SCRIPT = ROOT / "src" / "studybuddy_server" / "static" / "member-card.js"

HARNESS = r"""
const { JSDOM } = require(process.argv[1]);
const fs = require("fs");
const [html, setup, steps] = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM(html, { url: "https://claude.ai/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
w.matchMedia = () => ({ matches: true });
w.__text = [];
const g = new Proxy({}, { get(t, k) {
  if (k === "measureText") return () => ({ width: 10 });
  if (k === "getImageData") return () => ({ data: new Uint8ClampedArray(8) });
  if (k === "fillText") return (s) => w.__text.push(s);
  if (k in t) return t[k];
  return () => ({ addColorStop() {} });
}, set(t, k, v) { t[k] = v; return true; } });
w.HTMLCanvasElement.prototype.getContext = () => g;
w.HTMLCanvasElement.prototype.toBlob = function (cb) { cb(new w.Blob(["png"], { type: "image/png" })); };
w.HTMLCanvasElement.prototype.toDataURL = () => "data:image/png;base64,card";
w.URL.createObjectURL = () => "blob:card";
w.URL.revokeObjectURL = () => {};
w.eval(setup);
const script = fs.readFileSync(process.argv[2], "utf8");
w.__run = () => w.eval(script);          // the page in Claude runs the script again on every page it draws
w.__run();
(async () => {
  const out = [];
  for (const s of steps) { await new Promise(r => setTimeout(r, 20)); out.push(await w.eval("(async () => {" + s + "})()")); }
  process.stdout.write(JSON.stringify(out));
})();
"""

CARD = ("<div class=mcard><div class=t-tilt><div class=t-tilt-card><canvas id=mcanvas width=1080 height=1920 "
        "data-no='7' data-name='Dee' data-invite='https://studybuddy.test/r/cabc' "
        "data-handle='studybuddy.school' role=img aria-label='StudyBuddy member card: Dee, member #7'></canvas>"
        "<div class=t-tilt-glare></div></div></div>"
        "<p class=mact><button type=button id=mshare hidden>Share</button> "
        "<button type=button id=msave>Save the picture</button></p></div>")


def run(setup: str, *steps: str) -> list:
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    if not JSDOM.exists():
        pytest.skip("jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", HARNESS, str(JSDOM), str(SCRIPT)], input=json.dumps([CARD, setup, list(steps)]),
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def test_share_sends_the_picture_and_the_invite_where_the_phone_can():
    got = run("navigator.canShare = d => !!(d.files && d.files.length); navigator.share = async d => { window.__shared = d; };",
              "return document.getElementById('mshare').hidden",
              "document.getElementById('mshare').click(); await new Promise(r => setTimeout(r, 20));"
              " const d = window.__shared; return [d.files[0].name, d.files[0].type, d.text];")
    assert got[0] is False, "Share shows"
    assert got[1] == ["studybuddy-member-7.png", "image/png", "I'm member #7 on StudyBuddy. Join me: https://studybuddy.test/r/cabc"]


def test_without_a_share_sheet_save_stays_and_share_stays_hidden():
    got = run("", "return document.getElementById('mshare').hidden")
    assert got == [True]


def test_a_refused_share_falls_back_to_save():
    got = run("navigator.canShare = () => true; navigator.share = async () => { throw new DOMException('no', 'NotAllowedError'); };"
              " HTMLAnchorElement.prototype.click = function () { window.__saved = this.download; };",
              "document.getElementById('mshare').click(); await new Promise(r => setTimeout(r, 20)); return window.__saved;")
    assert got == ["studybuddy-member-7.png"]


def test_the_card_is_a_picture_a_long_press_saves_and_names_studybuddy():
    got = run("", "const i = document.getElementById('mimg'), c = document.getElementById('mcanvas'); i.onload();"
                  " return [i && i.src, i && i.alt, c.hidden, __text];")
    src, alt, hidden, drawn = got[0]
    assert src == "data:image/png;base64,card" and alt == "StudyBuddy member card: Dee, member #7" and hidden is True, "shown: the canvas goes"
    assert "@studybuddy.school" in drawn and not any("studybuddy.test" in t for t in drawn), "the handle, no address" and "#7" in drawn and "Dee" in drawn


def test_a_picture_the_page_will_not_show_leaves_the_canvas():
    got = run("", "document.getElementById('mimg').onerror();"
                  " return [!!document.getElementById('mimg'), document.getElementById('mcanvas').hidden];")
    assert got == [[False, False]]


def test_a_late_drawing_never_reaches_the_next_page():
    """Codex, 2026-10-04: the page in Claude draws a new body and runs the script again; a card still
    waiting on its fonts must not put its picture or its Share on the page that replaced it."""
    second = CARD.replace("data-no='7'", "data-no='8'")
    got = run("let go; window.__fonts = new Promise(r => { go = r; }); window.__go = () => go();"
              " document.fonts = { load: () => window.__fonts };"
              " navigator.canShare = () => true;"
              " navigator.share = async d => { (window.__shared = window.__shared || []).push(d.files[0].name); };",
              f"document.body.innerHTML = {second!r}; __run(); __go(); await new Promise(r => setTimeout(r, 20));"
              " document.getElementById('mimg').onload();"
              " const n = document.querySelectorAll('#mimg').length;"
              " document.getElementById('mshare').click(); await new Promise(r => setTimeout(r, 20));"
              " return [n, window.__shared];")
    assert got == [[1, ["studybuddy-member-8.png"]]], "one Share, with this page's card"
