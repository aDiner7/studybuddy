"""StudyBuddy's own Reacher (decision 2026-10-19, Careers checks a guessed address with its own Reacher; plan T1): a
separate Fly app that no one outside Fly's private network can reach, on a pinned image, capped by Reacher's own
throttle, and answering only a caller that holds the shared secret."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "deploy" / "reacher" / "fly.toml"


def _app() -> dict:
    return tomllib.loads(APP.read_text())


def test_reacher_has_no_public_door():
    """G2: no [[services]] and no [http_service], so Fly's proxy never routes the internet to it; the web app reaches
    it at studybuddy-reacher.internal on the private network alone."""
    app = _app()
    assert app["app"] == "studybuddy-reacher"
    assert "services" not in app and "http_service" not in app


DIGEST = "sha256:6f05f02980c9bebe894d3fc7d312bf569a39063ad3b789bd510631884c7a8153"     # v0.11.8, the T0 spike's


def test_reacher_runs_the_pinned_image():
    """The exact image the spike ran, by digest (Codex, PR 295): a tag can move, and a malformed pin would pass a
    prefix check."""
    assert _app()["build"]["image"] == f"reacherhq/backend:v0.11.8@{DIGEST}"


def test_reacher_paces_itself_and_says_who_is_asking():
    """Reacher's throttle is pacing only, never the cap (Codex, PR 295): it is counted in memory per machine, reset
    on a restart, and admits concurrent checks before counting them. StudyBuddy's own counts under its lock are the cap.
    Its HELO and sender name StudyBuddy, and it listens on the private network's IPv6."""
    env = _app()["env"]
    assert env["RCH__THROTTLE__MAX_REQUESTS_PER_DAY"] == "200"
    assert env["RCH__THROTTLE__MAX_REQUESTS_PER_MINUTE"] == "10"
    assert env["RCH__HELLO_NAME"] == "app.studybuddy.example" and env["RCH__FROM_EMAIL"].endswith("@app.studybuddy.example")
    assert env["RCH__HTTP_HOST"] == "::"


def test_the_shared_secret_is_never_in_the_file():
    """RCH__HEADER_SECRET is a Fly secret on both apps (docs/reacher.md), never written down."""
    assert "RCH__HEADER_SECRET" not in APP.read_text() and "x-reacher-secret" not in APP.read_text().lower()


def test_the_runbook_says_how_to_deploy_check_and_stop_it():
    book = (ROOT / "docs" / "reacher.md").read_text()
    for step in ("fly deploy --config deploy/reacher/fly.toml", "fly secrets import -a studybuddy-reacher --stage",
                 "fly secrets import -a studybuddy-school --stage", "fly ips list -a studybuddy-reacher",
                 "fly scale count 0 -a studybuddy-reacher", "AGPL-3.0", "pacing", "not measured"):
        assert step in book, step


def test_the_runbook_never_puts_the_secret_on_a_command_line():
    """Codex, PR 295: `fly secrets set NAME=value` puts the value in the process list, a pasted value lands in shell
    history, and `$STUDYBUDDY_REACHER_SECRET` in a local double-quoted -C expands on the laptop."""
    book = (ROOT / "docs" / "reacher.md").read_text()
    assert "secrets set" not in book and "<the same value>" not in book
    assert "$STUDYBUDDY_REACHER_SECRET" not in book and "MIT" not in book
