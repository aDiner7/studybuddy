"""Finn the dolphin moves only where it should (Ari and Codex, 2026-10-14): kept from the Ask suite when the page in
Claude was deleted (2026-11-22-the-dashboard-code-is-deleted), since studybuddy.css and studybuddy.js still carry it."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JSDOM = ROOT / "tools" / "jsrunner" / "node_modules" / "jsdom"
STATIC = ROOT / "src" / "studybuddy_server" / "static"

# studybuddy.js alone in jsdom, then the steps, each an async function body whose result is printed.
HARNESS = r"""
const { JSDOM } = require(process.argv[1]);
const fs = require("fs");
const [html, steps] = JSON.parse(fs.readFileSync(0, "utf8"));
const dom = new JSDOM(html, { url: "http://localhost/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
w.matchMedia = () => ({ matches: false });
w.Element.prototype.animate = function () { return { finished: Promise.resolve(), cancel() {}, finish() {} }; };
w.eval(fs.readFileSync(process.argv[2], "utf8"));
(async () => {
  const out = [];
  for (const s of steps) { out.push(await w.eval("(async () => {" + s + "})()")); await new Promise(r => setTimeout(r, 0)); }
  process.stdout.write(JSON.stringify(out));
})();
"""


def _run(html: str, *steps: str) -> list:
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    if not JSDOM.exists():
        pytest.skip("jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", HARNESS, str(JSDOM), str(STATIC / "studybuddy.js")],
                         input=json.dumps([html, list(steps)]), capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def test_working_beats_listening_while_the_ask_window_keeps_focus():
    # Codex, 2026-10-14: Enter keeps focus in the window, and the listening rule came later at the same
    # specificity, so it cancelled the working motion. Listening now stands down while Finn thinks.
    css = (STATIC / "studybuddy.css").read_text()
    assert ".askbox:focus-within:not(.thinking) .finn .whole" in css
    assert ".askbox:focus-within .finn .whole" not in css


def test_finn_eases_between_poses_only_for_students_who_allow_motion():
    # Codex, 2026-10-14: the pose transitions ran under reduced motion; only the keyframes were in the query.
    css = (STATIC / "studybuddy.css").read_text()
    block = css[css.index("/* Finn as a dolphin"):]
    assert "transition" not in block[:block.index("@media (prefers-reduced-motion:no-preference)")]


def test_finn_hops_when_the_student_pauses_typing_its_name():
    # Ari, 2026-10-14: on Meet Finn the dolphin answers to the name it is given.
    html = ("<form class=questions><div class=finnmeet><svg class=finn></svg></div>"
            "<input name=agent_name></form>")
    got = _run(html, "const i = document.querySelector('input[name=agent_name]'); const m = document.querySelector('.finnmeet');"
               " i.value = 'Ma'; i.dispatchEvent(new Event('input')); i.value = 'Max'; i.dispatchEvent(new Event('input'));"
               " const early = m.classList.contains('named'); await new Promise(r => setTimeout(r, 600));"
               " return [early, m.classList.contains('named')];")
    assert got[0] == [False, True]


def test_the_settings_replay_of_setup_does_not_animate_finn():
    # Codex, 2026-10-14: Settings' replay renders the same Meet Finn form; it must stay still.
    css = (STATIC / "studybuddy.css").read_text()
    block = css[css.index("/* Meeting Finn and asking it"):]
    meet_rules = [r for r in block.split("}") if ".finnmeet" in r and "animation:" in r]
    assert meet_rules and all(".wizard:not(.replay)" in r for r in meet_rules), meet_rules
