"""Make the virtualenv, install the dependencies, and copy .env.example to .env.

    python scripts/bootstrap.py          # any Python 3.11 or newer
    py -3.12 scripts/bootstrap.py        # Windows, if `python` is older

Not interactive. Run it again any time: a venv that already exists is reused.
"""
from __future__ import annotations

import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.platform import IS_WINDOWS, install_hint, venv_python  # noqa: E402


def main() -> int:
    if sys.version_info < (3, 11):
        print(f"Python {sys.version.split()[0]} is too old; StudyBuddy needs 3.11 or newer.\n"
              f"  install one: {install_hint('python')}", file=sys.stderr)
        return 1
    print(f"Using {sys.executable} ({sys.version.split()[0]})")
    py = venv_python(ROOT)
    if not py.exists():
        subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "--upgrade", "pip"], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")], check=True)
    env = ROOT / ".env"
    if not env.exists():
        shutil.copy(ROOT / ".env.example", env)
        if not IS_WINDOWS:
            env.chmod(stat.S_IRUSR | stat.S_IWUSR)
    print()
    print("Done. Next:")
    print("  python scripts/set_canvas_token.py     # Canvas token, typed blind")
    print("  python scripts/connect_google.py       # two Google sign-ins")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
