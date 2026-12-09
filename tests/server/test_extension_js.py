"""StudyBuddy for Canvas's send state (extensions/canvas/background.js), run in node against a fake chrome and
fetch: two accounts connecting back to back never mix, two presses join one send, a send replaced after going
silent writes nothing when its hung request returns, and a clock set back never freezes sends (Codex pass 5).
Skipped without node."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_send_races_codex_found_stay_closed():
    out = subprocess.run(["node", str(ROOT / "tests" / "extension" / "send_races.cjs"),
                          str(ROOT / "extensions" / "canvas" / "background.js")],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all scenarios pass" in out.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_the_schools_canvas_is_granted_at_connect_not_at_install():
    out = subprocess.run(["node", str(ROOT / "tests" / "extension" / "grant.cjs"),
                          str(ROOT / "extensions" / "canvas" / "background.js")],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all scenarios pass" in out.stdout


def test_install_asks_for_studybuddy_alone():
    """Broad Canvas hosts at install send a listing to the Web Store's manual review (2026-10-24): the only
    required host is StudyBuddy's own, and the student's school is asked for at Connect."""
    import json
    ext = ROOT / "extensions" / "canvas"
    manifest = json.loads((ext / "manifest.json").read_text())
    assert manifest["host_permissions"] == ["https://app.studybuddy.example/*"]
    assert manifest["optional_host_permissions"] == ["https://*/*"]
    assert (ext / "grant.html").exists() and (ext / "grant.js").exists()


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_send_reports_how_far_along_it_is():
    out = subprocess.run(["node", str(ROOT / "tests" / "extension" / "progress.cjs"),
                          str(ROOT / "extensions" / "canvas" / "background.js")],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all scenarios pass" in out.stdout


def test_the_popup_has_a_progress_bar():
    html = (ROOT / "extensions" / "canvas" / "popup.html").read_text()
    assert 'role="progressbar"' in html and 'aria-valuemax="100"' in html


def test_the_connect_page_follows_only_a_live_send_and_each_send_starts_its_own_bar():
    """Codex review 2026-10-24: a step left by a stopped worker never holds the page busy, a send that goes
    silent lets go of the bar after ten minutes, and a resend never starts at the last send's height. Runs the
    real connect.js and extension-connect.js in jsdom against the server's reading page."""
    from studybuddy_server import connect
    jsdom = ROOT / "tools" / "jsrunner" / "node_modules" / "jsdom"
    if shutil.which("node") is None or not jsdom.exists():
        pytest.skip("node or jsdom not installed")
    out = subprocess.run(["node", str(ROOT / "tests" / "extension" / "connect_progress.cjs"), str(jsdom),
                          str(ROOT / "extensions" / "canvas" / "connect.js"),
                          str(ROOT / "src" / "studybuddy_server" / "static" / "extension-connect.js")],
                         input=connect.extension_reading(), capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all scenarios pass" in out.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_files_posted_on_announcements_are_in_the_listing():
    out = subprocess.run(["node", str(ROOT / "tests" / "extension" / "announcements.cjs"),
                          str(ROOT / "extensions" / "canvas" / "background.js")],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "all scenarios pass" in out.stdout


def test_after_connect_a_chat_student_is_offered_their_chat_and_only_a_setup_student_is_moved_on():
    """Train 111 folds the walk's fix (2026-11-27) into chat-first (2026-11-26): a student whose chat is connected gets
    Back to <chat>, a new tab only on their press, never a page that leaves by itself; a student with no chat yet goes
    on to setup's chat step by itself."""
    from studybuddy_server import connect
    chat = connect.extension_reading(("Muse", "https://muse.ai/?prompt=Set%20me%20up"))
    assert "Back to Muse</a>" in chat and "data-go" not in chat
    setup = connect.extension_reading()
    assert "<a class='btn primary' href='/onboarding' data-go>Continue</a>" in setup
