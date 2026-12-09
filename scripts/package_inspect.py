"""Refuse a student zip that carries anything private.

Called by scripts/package.sh on the finished archive. Every inspection
error is a refusal; there is no path through here that passes on failure.

Rules, all case-insensitive on names:
- every entry lives under studybuddy/ and has no "." or ".." component;
- under studybuddy/data/ only ALLOWED_DATA may ship, and only those exact paths;
- a sensitive name anywhere in the path (env files, token or credential
  files and their backups, databases and their sidecars) is refused, with
  studybuddy/credentials.json and studybuddy/.env.example the only exemptions;
- paths are canonical: no empty component, no control characters;
- every entry is a regular file or an empty directory; symlinks and special
  files are refused, and a slash-ending entry with bytes is a file in
  disguise;
- exactly one studybuddy/credentials.json, and it is an unambiguous Desktop-app
  client: an "installed" object with non-empty string ids and Google's
  endpoints, and no competing "web" section.
"""
from __future__ import annotations

import json
import re
import sys
import zipfile

ROOT = "studybuddy/"
ALLOWED_DATA = {
    "studybuddy/data/README.md",
    "studybuddy/data/recordings/README.md",
    "studybuddy/data/yu-no-class-days.json",
}
EXEMPT = {"studybuddy/credentials.json", "studybuddy/.env.example"}
SENSITIVE = re.compile(
    r"^(\.env.*|token[^/]*\.json.*|credentials[^/]*\.json.*|[^/]*\.(db|sqlite3?)([.-].*)?)$",
    re.IGNORECASE | re.DOTALL,
)
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
S_IFMT, S_IFREG, S_IFDIR = 0o170000, 0o100000, 0o040000
AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"


def entry_mode(info: zipfile.ZipInfo) -> int:
    """Unix mode bits from the external attributes; 0 when not recorded."""
    return (info.external_attr >> 16) & 0o177777


def problems(zf: zipfile.ZipFile) -> list[str]:
    bad: list[str] = []
    creds = 0
    for info in zf.infolist():
        name = info.filename
        if not name.startswith(ROOT):
            bad.append(f"outside {ROOT}: {name}")
            continue
        if CONTROL.search(name):
            bad.append(f"control character in name: {name!r}")
            continue
        is_dir = name.endswith("/")
        parts = name[:-1].split("/") if is_dir else name.split("/")
        if any(p in ("", ".", "..") for p in parts):
            bad.append(f"non-canonical path: {name}")
            continue
        if any(SENSITIVE.match(p) for p in parts[1:]) and name not in EXEMPT:
            bad.append(f"sensitive name: {name}")
            continue
        mode = entry_mode(info)
        kind = mode & S_IFMT
        if is_dir:
            if info.file_size or info.compress_size:
                bad.append(f"directory entry with bytes: {name}")
            elif kind not in (0, S_IFDIR):
                bad.append(f"directory entry of wrong type: {name}")
            continue
        if kind not in (0, S_IFREG):
            bad.append(f"not a regular file (symlink or special): {name}")
            continue
        if name == "studybuddy/credentials.json":
            creds += 1
        if len(parts) > 1 and parts[1].lower() == "data":
            if name not in ALLOWED_DATA:
                bad.append(f"per-student data: {name}")
            continue
    if creds != 1:
        bad.append(f"expected exactly one studybuddy/credentials.json, found {creds}")
    return bad


def client_problem(client) -> str:
    """Why this JSON is not an unambiguous Desktop-app client, or ''."""
    if not isinstance(client, dict):
        return "not an object"
    if "web" in client:
        return "carries a web section, which the OAuth library prefers over installed"
    inst = client.get("installed")
    if not isinstance(inst, dict):
        return "no installed object"
    for key in ("client_id", "client_secret", "auth_uri", "token_uri"):
        if not isinstance(inst.get(key), str) or not inst[key].strip():
            return f"installed.{key} missing or empty"
    if inst["auth_uri"] != AUTH_URI or inst["token_uri"] != TOKEN_URI:
        return "installed endpoints are not Google's"
    if not inst["client_id"].endswith(".apps.googleusercontent.com"):
        return "installed.client_id is not a Google client id"
    return ""


def inspect(path: str) -> str:
    """Return a one-line summary, or raise SystemExit with the reasons."""
    with zipfile.ZipFile(path) as zf:
        if zf.testzip() is not None:
            raise SystemExit("corrupt archive")
        bad = problems(zf)
        if bad:
            raise SystemExit("refusing: " + "; ".join(bad[:10]))
        client = json.loads(zf.read("studybuddy/credentials.json"))
        count = len(zf.infolist())
    why = client_problem(client)
    if why:
        raise SystemExit(f"studybuddy/credentials.json is not a Desktop-app OAuth client: {why}")
    return f"{count} entries, one studybuddy/credentials.json, nothing private"


if __name__ == "__main__":
    print(inspect(sys.argv[1]))
