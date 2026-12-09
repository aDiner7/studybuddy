"""What Ari's from-scratch ChatGPT walkthrough of 2026-10-10 and 11 found (00-inbox/2026-10-10-chatgpt-
onboarding-walkthrough.md): the account read as waitlisted on a free product, the schedule was offered in
every reply, one refused item ended a whole run, "connect them for me" was answered with directions, Copy
did nothing in the page inside ChatGPT, step 2 opened on Claude's steps for everyone, its numbering went
back to 1, and the page kept showing the queue as it was before the run."""
import json
import shutil
import subprocess

import pytest

from studybuddy_server import assets, mcp, tools
from tests.server.test_dashboard import _csrf, client  # noqa: F401
from tests.server.test_onboarding_in_claude import _fresh

TOKEN = "1~abcdefghijklmnopqrstuvwxyz"


def test_a_free_account_is_not_called_waitlisted(client, app_engine):
    """Billing off (no Payment Link), the account a student just made reads as active to their agent."""
    sid = _fresh(client, app_engine)
    assert tools.call(app_engine, sid, "whoami", {})["account"] == "active"


def test_the_schedule_is_offered_once_a_conversation():
    for app in ("claude", "chatgpt"):
        told = mcp.instructions(False, True, app)
        assert "once in a conversation" in told and "already offered" in told


def test_one_refused_item_does_not_end_the_run():
    told = mcp.instructions(False, True, "chatgpt")
    assert "When StudyBuddy refuses an item" in told and "never end the run over one item" in told


def test_step_two_opens_on_muse_the_recommended_chat(client, app_engine):
    """Ari, 2026-11-24: Muse is the default and tagged recommended (it adds StudyBuddy from one message); a student
    still switches to ChatGPT or Claude in the menu. Supersedes 2026-11-22's "none picked for them"."""
    _fresh(client, app_engine)
    client.post("/onboarding/canvas", data={"token": TOKEN, "csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "data-agent-none" not in page and "Choose…" not in page
    assert "<option value=muse selected>Muse (recommended)</option>" in page
    assert "<div class=agent data-agent=muse>" in page
    for app in ("chatgpt", "claude"):
        assert f"<div class=agent data-agent={app} hidden>" in page, app


def test_step_two_is_two_numbered_steps():
    """Since 2026-11-24 (Ari) each chat's step is one list of two items; only the legacy agent step still starts a
    list at 3, so the start=4 and start=5 counters are gone (Codex gate pass 4 P3)."""
    css = (assets.STATIC / "studybuddy.css").read_text()
    assert '.wizard ol.how[start="3"]{counter-reset:how 2}' in css
    assert 'start="4"' not in css and 'start="5"' not in css


JSDOM = assets.STATIC.parents[2] / "tools" / "jsrunner" / "node_modules" / "jsdom"
_COPY = r"""
const { JSDOM } = require(process.argv[1]);
const js = require("fs").readFileSync(process.argv[2], "utf8");
const dom = new JSDOM("<p><code>https://app.studybuddy.example/mcp</code><button data-copy>Copy</button></p>",
  { url: "https://app.studybuddy.example/onboarding", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
w.navigator.clipboard = { writeText: () => Promise.reject(new w.DOMException("Write permission denied.", "NotAllowedError")) };
w.document.execCommand = cmd => { const t = w.document.querySelector("textarea"); w.__copied = cmd === "copy" && t ? t.value : null; return true; };
w.eval(js);
w.document.querySelector("button[data-copy]").click();
setTimeout(() => process.stdout.write(JSON.stringify({copied: w.__copied || null,
  label: w.document.querySelector("button").textContent})), 50);
"""


def test_copy_works_where_the_clipboard_is_refused():
    """The page inside ChatGPT may not write the clipboard (two page errors, 2026-10-10): copy the way the
    other Copy buttons do, inside the click."""
    if shutil.which("node") is None or not JSDOM.exists():
        pytest.skip("node or jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", _COPY, str(JSDOM), str(assets.STATIC / "studybuddy.js")],
                         capture_output=True, text=True, timeout=60, check=True)
    got = json.loads(out.stdout)
    assert got["copied"] == "https://app.studybuddy.example/mcp"


def test_an_app_picked_in_settings_counts_as_chosen(client, app_engine):
    """Codex, 2026-10-11: Settings saved the app but not that it was chosen, so step 2 still showed neither."""
    _fresh(client, app_engine)
    client.post("/onboarding/canvas", data={"token": TOKEN, "csrf": _csrf(client)})
    client.post("/settings", data={"agent": "chatgpt", "csrf": _csrf(client)})
    page = client.get("/onboarding").text
    assert "Choose…" not in page and "<div class=agent data-agent=chatgpt>" in page




_REFUSED = r"""
const { JSDOM } = require(process.argv[1]);
const js = require("fs").readFileSync(process.argv[2], "utf8");
const dom = new JSDOM("<p><a href='https://chatgpt.com/plugins' target=_blank data-copies='https://app.studybuddy.example/mcp'>Open</a></p>",
  { url: "https://app.studybuddy.example/onboarding", runScripts: "outside-only", pretendToBeVisual: true });
const w = dom.window;
w.document.execCommand = () => false;            // the copy refused, and no async clipboard either
w.eval(js);
const a = w.document.querySelector("a");
const first = new w.MouseEvent("click", { bubbles: true, cancelable: true });
a.dispatchEvent(first);
const shown = w.document.querySelector(".copyhand code");
const second = new w.MouseEvent("click", { bubbles: true, cancelable: true });
a.dispatchEvent(second);
process.stdout.write(JSON.stringify({ firstStopped: first.defaultPrevented, shown: shown ? shown.textContent : null,
  secondStopped: second.defaultPrevented, boxes: w.document.querySelectorAll(".copyhand").length }));
"""


def test_a_refused_copy_shows_the_address_before_the_link_opens():
    """Codex gate pass 4 P2 (2026-11-24): with no copy box on the step, a refused clipboard left a student in ChatGPT
    with nothing to paste. The first press then shows the address to copy by hand and stays; the next one opens."""
    if shutil.which("node") is None or not JSDOM.exists():
        pytest.skip("node or jsdom not installed -- run npm install in tools/jsrunner")
    out = subprocess.run(["node", "-e", _REFUSED, str(JSDOM), str(assets.STATIC / "studybuddy.js")],
                         capture_output=True, text=True, timeout=60, check=True)
    got = json.loads(out.stdout)
    assert got == {"firstStopped": True, "shown": "https://app.studybuddy.example/mcp", "secondStopped": False, "boxes": 1}
