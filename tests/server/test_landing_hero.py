"""The landing hero (Claude chat, 2026-11-24) and the stylesheet it shares with the referral welcome page.
Codex pass 1 on feat/landing-simplify: Pause and Reduce Motion must stop everything, a file in flight included,
and the pruning of landing.css must keep every class the welcome page's server-built HTML still uses."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "src" / "studybuddy_server" / "static"
JSDOM = ROOT / "tools" / "jsrunner" / "node_modules" / "jsdom"


def test_every_invite_class_the_welcome_page_builds_has_its_rule():
    built = set(re.findall(r"class=\\?[\"'](invite-[\w-]+)", (ROOT / "src" / "studybuddy_server" / "welcome.py").read_text()))
    css = (STATIC / "landing.css").read_text()
    assert built and [c for c in sorted(built) if f".{c}" not in css] == []


def test_pause_holds_every_running_animation_in_the_hero():
    css = (STATIC / "landing.css").read_text()
    held = re.search(r"([^{}]*)\{animation-play-state:paused!important\}", css)
    assert held, "one pause rule that wins over each animation's shorthand"
    for sel in (".hc-held .lit .hc-wave i", ".hc-held .hc-dots i", ".hc-held .hc-card", ".hc-held .hc-pop"):
        assert sel in held.group(1), sel


HARNESS = r"""
const {JSDOM} = require(process.argv[1]); let src = ''; process.stdin.on('data', d => src += d);
process.stdin.on('end', () => {
  const [hero, js] = JSON.parse(src);
  const make = () => {
    const w = new JSDOM('<html class="js"><body>' + hero + '</body></html>', {runScripts: 'outside-only', pretendToBeVisual: true}).window;
    Object.defineProperty(w.HTMLElement.prototype, 'offsetWidth', {get() { return 100; }});
    const reduce = {matches: false, fns: [], addEventListener(_, f) { this.fns.push(f); }, addListener(f) { this.fns.push(f); }};
    w.matchMedia = q => q.includes('reduce') ? reduce : {matches: false, addEventListener() {}, addListener() {}};
    w.IntersectionObserver = class { constructor(fn) { w.__io = fn; fn([{isIntersecting: true}]); } observe() {} };
    const q = []; w.setTimeout = fn => { q.push(fn); return q.length; };
    w.eval(js);
    const step = n => { for (let i = 0; i < n && q.length; i++) q.shift()(); };
    const d = w.document, kids = () => d.getElementById('ar-swap').children.length;
    return {w, d, q, step, kids, reduce};
  };
  const out = {};
  // Pause while a file is in flight: nothing lands, the thread stays as it was
  let r = make(); let i = 0;
  while (!r.d.querySelector('.hc-fly') && i++ < 400) r.step(1);
  out.flew = !!r.d.querySelector('.hc-fly');
  r.d.getElementById('ar-pause').click();
  const atPause = r.kids(); r.step(300);
  out.pausedFlight = [atPause, r.kids(), !!r.d.querySelector('.hc-fly')];
  // Reduce Motion switched on after load: the preview stops where it is
  r = make(); r.step(40);
  const before = r.kids(); r.reduce.matches = true; r.reduce.fns.forEach(f => f({matches: true}));
  r.step(300);
  out.reduced = [before, r.kids(), r.d.getElementById('ar-stage').classList.contains('hc-held'),
                 r.d.querySelectorAll('#ar-swap .hc-pop').length];
  // Play pressed while Reduce Motion is still on: what arrives then is never given an entrance it cannot finish
  r.d.getElementById('ar-pause').click(); r.step(120);
  out.playedCalm = [r.kids() > before, r.d.querySelectorAll('#ar-swap .hc-pop').length];
  // Off screen, the animations freeze too, and come back with the phone; an arrived message drops its entrance
  r = make(); r.step(40);
  const stage = r.d.getElementById('ar-stage');
  r.w.__io([{isIntersecting: false}]); const away = stage.classList.contains('hc-held');
  r.w.__io([{isIntersecting: true}]); const back = stage.classList.contains('hc-held');
  const pop = r.d.querySelector('#ar-swap .hc-pop');
  if (pop) pop.dispatchEvent(new r.w.Event('animationend', {bubbles: true}));
  out.offscreen = [away, back, !!pop, pop ? pop.classList.contains('hc-pop') : null];
  console.log(JSON.stringify(out));
});"""


def test_pause_and_reduce_motion_stop_the_chat_a_file_in_flight_included():
    if shutil.which("node") is None or not JSDOM.exists():
        pytest.skip("node and jsdom needed -- run npm install in tools/jsrunner")
    html = (STATIC / "site.html").read_text()
    hero = re.search(r'(?s)<section class="gh st-hero".*?</section>', html).group(0)
    js = "var studybuddyLate=false;" + re.search(r"(?s)/\* The hero's phone.*?\n\}\)\(\);\n",
                                         (STATIC / "landing.js").read_text()).group(0)
    run = subprocess.run(["node", "-e", HARNESS, str(JSDOM)], input=json.dumps([hero, js]),
                         capture_output=True, text=True, timeout=30, check=True)
    got = json.loads(run.stdout.strip().splitlines()[-1])
    assert got["flew"]
    at_pause, after, still_flying = got["pausedFlight"]
    assert after == at_pause and still_flying, "Pause holds the file in the air and adds nothing"
    before, later, held, entering = got["reduced"]
    assert later == before and held, "Reduce Motion stops the chat where it is"
    # Codex pass 3: an entrance Reduce Motion cut short never ends, so it is retired at once, not left to reappear
    # paused at its invisible first frame when motion comes back
    assert entering == 0
    # Codex pass 4: and messages added while Reduce Motion is on (after Play) never carry one either
    assert got["playedCalm"] == [True, 0]
    # Codex pass 2: off screen freezes the animations as Pause does; a message that has arrived keeps no paused
    # entrance that would leave it invisible after Reduce Motion is switched off again
    assert got["offscreen"] == [True, False, True, False]
