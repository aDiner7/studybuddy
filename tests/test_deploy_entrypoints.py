"""The deploy entry modules must exist and the image must prove it at build.

Fly's release_command and the two process commands name three modules under
`studybuddy_server`. A deploy once failed at Fly's release step with "No module
named studybuddy_server.migrate" because the built image did not contain that file.
These tests pin two guarantees:

- every module Fly runs (fly.toml's release_command and each process) exists
  under src/, so a rename cannot silently drop the file Fly reaches for; and
- the Dockerfile carries a build-time smoke check importing those modules as
  the studybuddy user, so a context missing one fails at build, not at release.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"


def _module_file(dotted: str) -> Path:
    return SRC / (dotted.replace(".", "/") + ".py")


def test_fly_entry_modules_exist():
    toml = (ROOT / "fly.toml").read_text()
    # release_command = "python -m studybuddy_server.migrate", and each process line
    # "python -m studybuddy_server.<x> ..." or "python -m uvicorn studybuddy_server.main:app".
    modules = set(re.findall(r"python -m (studybuddy_server\.\w+)", toml))
    modules.update(re.findall(r"python -m uvicorn (studybuddy_server\.\w+):", toml))
    assert "studybuddy_server.migrate" in modules  # the release_command
    for module in modules:
        assert _module_file(module).is_file(), f"{module} named in fly.toml is missing under src/"


def test_dockerfile_smoke_imports_entry_modules():
    dockerfile = (ROOT / "Dockerfile").read_text()
    check = next((l for l in dockerfile.splitlines()
                  if "python -c" in l and "studybuddy_server.migrate" in l), None)
    assert check, "Dockerfile has no build-time import check for studybuddy_server.migrate"
    for module in ("studybuddy_server.migrate", "studybuddy_server.main", "studybuddy_server.scheduler"):
        assert module in check, f"{module} not covered by the Dockerfile smoke check"
    # The check must run after USER studybuddy, so it proves the studybuddy user (who runs
    # the release_command) can import, not root.
    body = dockerfile.splitlines()
    assert body.index("USER studybuddy") < body.index(check), "smoke check must run as the studybuddy user"
