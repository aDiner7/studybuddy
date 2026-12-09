"""The setup page's Copy buttons in studybuddy.js, run in jsdom. A browser that
refuses the clipboard (the page not focused, or the permission denied)
rejected writeText with NotAllowedError, nothing caught it, and the page's
error reporter sent it to Sentry (STUDYBUDDY-SERVER-7, 2026-10-10). A refusal is
caught and the text is selected, so the student can copy it by hand.
Skipped without node or jsdom; `npm install` in tools/jsrunner enables it."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
JSDOM = ROOT / "tools" / "jsrunner" / "node_modules" / "jsdom"
SCRIPT = ROOT / "src" / "studybuddy_server" / "static" / "studybuddy.js"

HARNESS = r"""
const { JSDOM } = require(process.argv[1]);
const fs = require("fs");
const html = '<footer class="foot"><input name="csrf" value="t"></footer>'
  + '<div><code>studybuddy-token-words</code><button data-copy>Copy</button></div>';
const dom = new JSDOM(html, { url: "http://localhost/", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window, doc = w.document;
w.matchMedia = () => ({ matches: false });
const posted = [];
w.fetch = (url, init) => { posted.push([url, init && init.body]); return Promise.resolve({}); };
Object.defineProperty(w.navigator, "clipboard", { value: { writeText: () => {
  const e = new Error("Write permission denied."); e.name = "NotAllowedError"; return Promise.reject(e);
} } });
// jsdom has no unhandledrejection event; node's stands in for it.
process.on("unhandledRejection", (r) => {
  const ev = new w.Event("unhandledrejection"); ev.reason = r; w.dispatchEvent(ev);
});
w.eval(fs.readFileSync(process.argv[2], "utf8"));
doc.querySelector("button[data-copy]").click();
setTimeout(() => {
  process.stdout.write(JSON.stringify({ posted, selected: String(w.getSelection()) }));
}, 50);
"""


def test_a_refused_clipboard_is_not_reported_and_selects_the_text():
    if shutil.which("node") is None:
        pytest.skip("node not installed")
    if not JSDOM.exists():
        pytest.skip("jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", HARNESS, str(JSDOM), str(SCRIPT)],
                         capture_output=True, text=True, timeout=30, check=True)
    got = json.loads(out.stdout)
    assert got["posted"] == []
    assert got["selected"] == "studybuddy-token-words"
