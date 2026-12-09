"""The zip inspector refuses every bypass Codex found on 2026-09-05."""
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import package_inspect  # noqa: E402

GOOD_INSTALLED = {
    "client_id": "123-abc.apps.googleusercontent.com",
    "client_secret": "GOCSPX-y",
    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
    "token_uri": "https://oauth2.googleapis.com/token",
}
CLIENT = json.dumps({"installed": GOOD_INSTALLED})


def make_zip(entries: dict[str, bytes]) -> zipfile.ZipFile:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    buf.seek(0)
    return zipfile.ZipFile(buf)


def clean() -> dict[str, bytes]:
    return {
        "studybuddy/README.md": b"hi",
        "studybuddy/.env.example": b"CANVAS_TOKEN=",
        "studybuddy/credentials.json": CLIENT.encode(),
        "studybuddy/data/README.md": b"",
        "studybuddy/data/recordings/": b"",
        "studybuddy/data/recordings/README.md": b"",
        "studybuddy/data/yu-no-class-days.json": b"[]",
        "studybuddy/scripts/package.sh": b"#!",
    }


def test_clean_archive_passes():
    assert package_inspect.problems(make_zip(clean())) == []


@pytest.mark.parametrize("name", [
    "studybuddy/token.json",
    "studybuddy/TOKEN.JSON",
    "studybuddy/token-school.json",
    "studybuddy/token.json.bak",
    "studybuddy/token.json/private.txt",
    "studybuddy/.env",
    "studybuddy/.env.bak",
    "studybuddy/.ENV",
    "studybuddy/private.db",
    "studybuddy/private.db-wal",
    "studybuddy/studybuddy.sqlite3",
    "studybuddy/src/credentials.json",
    "studybuddy/src/credentials-old.json",
    "studybuddy/data/profile.md",
    "studybuddy/DATA/profile.md",
    "studybuddy/data/extracts/X.json",
    "studybuddy/data/cache/dashboard.html",
    "studybuddy/docs/../data/profile.md",
    "studybuddy/./token.json",
    "studybuddy//data/profile.md",
    "studybuddy/token.json\nbackup",
    "studybuddy/private.db.bak",
    "studybuddy/token.json/",
    "other/README.md",
    "README.md",
])
def test_private_or_malformed_entry_is_refused(name):
    entries = clean()
    entries[name] = b"secret"
    bad = package_inspect.problems(make_zip(entries))
    assert bad, name
    assert any(name in b or repr(name) in b for b in bad), (name, bad)


def test_directory_entry_with_bytes_is_refused():
    entries = clean()
    entries["studybuddy/data/private.json/"] = b"payload"
    bad = package_inspect.problems(make_zip(entries))
    assert any("directory entry with bytes" in b for b in bad), bad


def test_symlink_under_allowlisted_name_is_refused():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in clean().items():
            if name != "studybuddy/data/README.md":
                zf.writestr(name, data)
        info = zipfile.ZipInfo("studybuddy/data/README.md")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, b"../../.env")
    buf.seek(0)
    bad = package_inspect.problems(zipfile.ZipFile(buf))
    assert any("not a regular file" in b for b in bad), bad


@pytest.mark.parametrize("client, why", [
    ({"installed": GOOD_INSTALLED, "web": {"client_id": "w"}}, "web section"),
    ({"installed": {"client_id": None}}, "missing or empty"),
    ({"installed": {**GOOD_INSTALLED, "client_secret": ""}}, "missing or empty"),
    ({"installed": {**GOOD_INSTALLED, "token_uri": "https://evil.example/token"}}, "not Google"),
    ({"installed": {**GOOD_INSTALLED, "client_id": "x"}}, "not a Google client id"),
    ({"web": GOOD_INSTALLED}, "web section"),
    ([], "not an object"),
])
def test_ambiguous_or_malformed_client_is_refused(client, why):
    assert why in package_inspect.client_problem(client)


def test_good_client_passes():
    assert package_inspect.client_problem({"installed": GOOD_INSTALLED}) == ""


def test_exactly_one_client_required():
    entries = clean()
    del entries["studybuddy/credentials.json"]
    assert any("exactly one" in b for b in package_inspect.problems(make_zip(entries)))


def test_inspect_rejects_non_desktop_client(tmp_path):
    entries = clean()
    entries["studybuddy/credentials.json"] = json.dumps({"web": {"client_id": "x"}}).encode()
    p = tmp_path / "t.zip"
    with zipfile.ZipFile(p, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    with pytest.raises(SystemExit, match="Desktop-app"):
        package_inspect.inspect(str(p))
