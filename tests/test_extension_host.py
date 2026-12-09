"""The extension names its server in four files; one script sets them all (2026-12-09, Codex pass 2 P2)."""
import importlib.util
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extensions" / "canvas"
spec = importlib.util.spec_from_file_location("set_extension_host", ROOT / "scripts" / "set_extension_host.py")
seh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seh)


def _origins(folder: Path) -> set[str]:
    found = set()
    for name in seh.FILES:
        found |= set(re.findall(r"https?://[A-Za-z0-9.-]+(?::\d+)?", (folder / name).read_text()))
    return {o for o in found if o != "https://*" and not o.endswith(".instructure.com")}   # a Canvas example, not the server


def test_every_file_names_the_same_server_as_background_js():
    assert _origins(EXT) == {seh.current(EXT)}


def test_the_script_moves_all_four_files_and_leaves_the_old_host_nowhere(tmp_path):
    copy = tmp_path / "canvas"
    shutil.copytree(EXT, copy)
    old = seh.current(copy)
    seh.set_host(copy, "https://school.example.org")
    assert seh.current(copy) == "https://school.example.org"
    assert _origins(copy) == {"https://school.example.org"}
    assert all(old not in (copy / n).read_text() for n in seh.FILES)
    seh.set_host(copy, "http://localhost:8000")           # and again, from the new host
    assert _origins(copy) == {"http://localhost:8000"}


@pytest.mark.parametrize("bad", ["school.example.org", "https://school.example.org/", "ftp://x.org",
                                 "http://school.example.org", "https://a.org/path", 'https://a.org"', "https://school.example.org:99999",
                                 "http://localhost:0", "https://a..b", "https://-a.org", "https://user@a.org", "https://a.org:",
                                 "https://school.example.org:８０", "https://school.123", "https://999.999.999.999"])
def test_a_host_that_is_not_a_bare_https_origin_is_refused(tmp_path, bad):
    copy = tmp_path / "canvas"
    shutil.copytree(EXT, copy)
    with pytest.raises(SystemExit):
        seh.set_host(copy, bad)
    assert _origins(copy) == {seh.current(EXT)}


@pytest.mark.parametrize("good", ["https://192.168.1.20:8443", "https://studybuddy.school.edu", "http://localhost:8000"])
def test_real_origins_are_taken(tmp_path, good):
    copy = tmp_path / "canvas"
    shutil.copytree(EXT, copy)
    seh.set_host(copy, good)
    assert _origins(copy) == {good}
