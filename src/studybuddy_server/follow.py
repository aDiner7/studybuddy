"""The follow gate (plan 00-inbox/2026-10-03-follow-gate-plan.md, migration 0086).

Access is kept while the student's Instagram handle is in Ari's follower
list. No API hands out a follower list (docs/follow-gate-findings.md), so
the list is Instagram's own export, `followers_1.json`, uploaded by Ari on
the admin page. A student not on it is warned with a date seven days on;
one still missing at an upload after that date goes read-only; one who
follows again is restored at the next upload.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile
from collections import Counter
from datetime import date, datetime, timezone

from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from studybuddy_server.db import shared_scope

HANDLE = re.compile(r"^[a-z0-9._]{1,30}$")
STUDYBUDDY = ""          # StudyBuddy's own handle, from ServerSettings.instagram at start-up; empty, no page asks to follow
FOLLOWERS_FILE = re.compile(r"(^|/)followers_\d+\.json$")
ZIP_LIMIT = 20_000_000      # bytes of follower JSON; a real export is far smaller, so more is the wrong file or a bomb


class Refused(ValueError):
    """An upload refused as most likely the wrong file: too small, or applied before."""


def clean(raw: str | None) -> str | None:
    """A handle as stored: lowercase, no `@`, no profile URL. Empty is None; anything else not a handle raises."""
    h = (raw or "").strip()
    h = re.sub(r"^(https?://)?(www\.)?instagram\.com/(_u/)?", "", h, flags=re.I).strip("/").lstrip("@").lower()
    if not h:
        return None
    if not HANDLE.match(h):
        raise ValueError(f"{raw!r} is not an Instagram handle")
    return h


def followers_json(data: bytes) -> bytes:
    """The followers file out of the zip Instagram hands over, so it can be uploaded as downloaded. A large
    account's export splits followers into followers_1.json, followers_2.json, ...: they are joined into one
    list. Anything not a zip is passed through as the JSON file itself."""
    if not data.startswith(b"PK"):
        return data
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = sorted(n for n in z.namelist() if FOLLOWERS_FILE.search(n))
            if not names:
                raise ValueError("no followers_1.json in that zip; download it again with format JSON, not HTML")
            joined, size = [], 0
            for n in names:
                with z.open(n) as f:
                    part = f.read(ZIP_LIMIT - size + 1)
                size += len(part)
                if size > ZIP_LIMIT:
                    raise ValueError("the followers file in that zip is too big to be Instagram's export")
                doc = json.loads(part)
                joined += doc["relationships_followers"] if isinstance(doc, dict) and set(doc) == {"relationships_followers"} else doc
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError, TypeError):
        raise ValueError("that zip could not be read; upload the zip Instagram sent, or followers_1.json from it")
    return json.dumps(joined).encode()


def parse_export(data: bytes) -> tuple[set[str], datetime | None]:
    """Every handle in an Instagram followers export, and when the newest of them followed. The file is
    followers_1.json: a list of followers, or (newer exports) {"relationships_followers": [...]}. Anything
    else, the following list above all, is refused: it would count the wrong people (review, 2026-10-03).
    Each follower is a `string_list_data` entry with the handle as `value`, or only in `href`."""
    try:
        doc = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("that is not a JSON file; choose followers_1.json from the export")
    if isinstance(doc, dict) and set(doc) == {"relationships_followers"}:
        doc = doc["relationships_followers"]
    if not isinstance(doc, list):
        raise ValueError("that is not the followers file; choose followers_1.json, not following.json")
    found, newest = set(), None
    for item in doc:
        for entry in (item.get("string_list_data") or []) if isinstance(item, dict) else []:
            for raw in (entry.get("value"), entry.get("href")):
                try:
                    h = clean(raw) if isinstance(raw, str) else None
                except ValueError:
                    h = None
                if h:
                    found.add(h)
                    if isinstance(entry.get("timestamp"), int):
                        at = datetime.fromtimestamp(entry["timestamp"], timezone.utc)
                        newest = at if newest is None or at > newest else newest
                    break
    if not found:
        raise ValueError("no followers found in that file; choose followers_1.json from the export")
    return found, newest


def texts(studybuddy_handle: str) -> dict[str, str]:
    """The three Inbox messages; {date} is the student's deadline."""
    at = f"@{studybuddy_handle} on Instagram (instagram.com/{studybuddy_handle})"
    return {
        "warn": f"StudyBuddy is free for students who follow {at}, and we can't see your handle among our followers. "
                "Follow us, and check the handle in Settings is yours, by {date}, or your access will be revoked "
                "after that date.",
        "revoke": f"Your StudyBuddy access is paused because your Instagram handle isn't among the followers of {at}. "
                  "Your notes stay here to read. Follow us, and check the handle in Settings, and access comes back "
                  "at our next follower check.",
        "restore": "Thanks for following. Your StudyBuddy access is back.",
    }


def stage(billing_db: Engine, handles: set[str], data: bytes) -> uuid.UUID:
    """Hold an uploaded list, pending. Refused (Refused) when under half the last list applied, or when
    this very file was applied before."""
    try:
        with shared_scope(billing_db) as c:
            return c.execute(text("SELECT follower_import(:h, :x)"),
                             {"h": sorted(handles), "x": hashlib.sha256(data).hexdigest()}).scalar_one()
    except DBAPIError as exc:
        first = str(exc.orig).splitlines()[0]
        if "too small" in first:
            raise Refused(f"{first}; it is most likely the wrong file, so nothing was changed")
        if "already applied" in first:
            raise Refused(first)
        raise


def apply(billing_db: Engine, import_id: uuid.UUID, today: date, exempt: tuple[str, ...], studybuddy_handle: str,
          dry: bool) -> list[tuple[uuid.UUID, str]]:
    """Each account the list changes, and how: warned, revoked, restored or cleared. With `dry`, no account
    changes and the outcomes are kept as the preview; without it, only what the preview showed is done."""
    t = texts(studybuddy_handle)
    with shared_scope(billing_db) as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT student_id, outcome FROM follow_apply(:i, :d, :x, :dry, :w, :r, :s)"),
            {"i": import_id, "d": today, "x": [e.lower() for e in exempt], "dry": dry,
             "w": t["warn"], "r": t["revoke"], "s": t["restore"]}).all()]


def counts(outcomes: list[tuple[uuid.UUID, str]]) -> Counter:
    return Counter(o for _, o in outcomes)


def release(billing_db: Engine) -> int:
    """Turn the gate off: every revoked account is active again and the gate's messages are taken down."""
    with shared_scope(billing_db) as c:
        return c.execute(text("SELECT follow_release()")).scalar_one()
