"""Save a Canvas access token into .env without it ever appearing on screen,
then prove it works by listing the courses Canvas returns for it.

    python scripts/set_canvas_token.py

Opens the Canvas settings page, reads the token with echo off, checks its
shape, proves it against Canvas, and only then writes the CANVAS_TOKEN line
(replacing an old one). A token that fails the shape check or the Canvas
check never reaches .env, so a working token is never overwritten by a
broken one. Run it again to replace a token.

Was scripts/set_canvas_token.sh until 2026-09-07; Python so it runs on Windows.
"""
from __future__ import annotations

import getpass
import os
import re
import stat
import subprocess
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.platform import IS_WINDOWS, venv_python  # noqa: E402

ENV = ROOT / ".env"
# A Canvas personal token is <digits>~<letters and digits>, exactly once.
SHAPE = re.compile(r"^[0-9]+~[A-Za-z0-9]+$")


def inside_venv() -> None:
    """Re-run this script with the venv's interpreter if it was started with
    another one. `python scripts/<name>.py` is what the docs say to type, and
    that python has none of StudyBuddy's dependencies; the old .sh files always ran
    .venv/bin/python. The child inherits the terminal, so a blind prompt works."""
    py = venv_python(ROOT)
    if Path(sys.executable).resolve() == py.resolve():
        return
    if not py.exists():
        print("no .venv -- run python scripts/bootstrap.py first", file=sys.stderr)
        raise SystemExit(1)
    raise SystemExit(subprocess.call([str(py), *sys.argv], cwd=ROOT,
                                     env={**os.environ, "PYTHONUTF8": "1"}))


def env_value(key: str) -> str:
    if not ENV.exists():
        return ""
    for line in ENV.read_text().splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1].strip()
    return ""


def set_env_line(key: str, value: str) -> None:
    s = ENV.read_text() if ENV.exists() else ""
    line = f"{key}={value}"
    s, n = re.subn(rf"^{re.escape(key)}=.*$", lambda _: line, s, flags=re.M)
    if not n:
        s = s.rstrip("\n") + "\n" + line + "\n"
    ENV.write_text(s)
    if not IS_WINDOWS:
        ENV.chmod(stat.S_IRUSR | stat.S_IWUSR)


def token_problem(token: str) -> str:
    """Why this is not a token, or "" when it is."""
    if SHAPE.match(token):
        return ""
    # The blind prompt shows nothing, so a second paste lands silently on the
    # end of the first; that is the case this check exists for.
    half = len(token) // 2
    if len(token) % 2 == 0 and token[:half] == token[half:] and SHAPE.match(token[:half]):
        return "That looks like the token pasted twice (two identical copies back to back)."
    return "That does not look like a Canvas token (digits, a tilde, then letters and digits)."


def main() -> int:
    inside_venv()
    os.chdir(ROOT)
    if not ENV.exists():
        ENV.write_text((ROOT / ".env.example").read_text())
        if not IS_WINDOWS:
            ENV.chmod(stat.S_IRUSR | stat.S_IWUSR)
    base = env_value("CANVAS_BASE_URL") or "https://yu.instructure.com"
    py = venv_python(ROOT)

    print(f"Opening {base}/profile/settings in your browser.\n"
          '  1. Scroll to "Approved Integrations".\n'
          '  2. Click "+ New Access Token". Purpose: StudyBuddy. Pick the latest expiry Canvas\n'
          "     offers (Yeshiva's instance has shown 90 days; Canvas allows up to 120).\n"
          "     StudyBuddy renews the token itself a week before it lapses; if that ever\n"
          "     fails, run this script again with a new token.\n"
          '  3. Click "Generate Token", then copy the token it shows.')
    if not webbrowser.open(f"{base}/profile/settings"):
        print("  (open that address by hand)")
    token = re.sub(r"[\s\"']", "", getpass.getpass("\nPaste the token here and press Enter (nothing will be shown): "))
    if not token:
        print("Nothing entered. Run this again.", file=sys.stderr)
        return 1
    problem = token_problem(token)
    if problem:
        print(problem, file=sys.stderr)
        print("Nothing was saved; .env is unchanged. Copy the token once and run this again.", file=sys.stderr)
        return 1

    # Prove the token before saving it, and learn whose it is. The licence is
    # signed to a Canvas user ID, so this step runs before any licence exists.
    print("Checking it against Canvas before saving...\n")
    from studybuddy.canvas_client import self_user_id
    try:
        canvas_id = self_user_id(base, token)
    except Exception as exc:                          # noqa: BLE001
        print(f"could not read the account behind this token: {exc}", file=sys.stderr)
        print("Canvas rejected that token. .env is unchanged. Generate a new one and run this again.",
              file=sys.stderr)
        return 1
    print(f"Your Canvas ID is {canvas_id}.\n"
          "  Send that number in reply to your purchase email. Your licence is signed\n"
          "  to it, and StudyBuddy refuses to run on any other Canvas account.\n")

    # With a licence in place, the full smoke test runs too. CANVAS_TOKEN in
    # the environment wins over the line in .env, so a rejected token leaves
    # the previous one in place.
    if not env_value("STUDYBUDDY_LICENCE"):
        print("No licence yet, so the course listing waits for it; the token is saved now.")
    else:
        done = subprocess.run([str(py), "-m", "studybuddy.canvas_client"], cwd=ROOT,
                              env={**os.environ, "CANVAS_TOKEN": token, "PYTHONPATH": "src", "PYTHONUTF8": "1"})
        print()
        if done.returncode != 0:
            kept = "; the previous token is still there" if env_value("CANVAS_TOKEN") else ""
            print(f"Canvas rejected that token. .env is unchanged{kept}.", file=sys.stderr)
            print("Generate a new one and run this again.", file=sys.stderr)
            return 1

    set_env_line("CANVAS_TOKEN", token)
    print("Saved to .env. Canvas is connected; those are the courses Canvas knows about.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
