"""Connect Google and the mirror: the grant stored encrypted and revocable,
Docs written into the StudyBuddy tree and replaced in place, edits read back as
versions, the calendar synced and only StudyBuddy's families pruned, a refused
refresh marked broken with a banner."""
import base64
import json
import re
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import auth, crypto, google_mirror, nightly
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import student_scope
from studybuddy_server.settings import ServerSettings
from tests.server.test_extraction import GOOD, FakeAnthropic
from tests.server.test_ingest import FakeCanvas
from tests.server.test_nightly import _linked

KEYS = crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())


# ------------------------------------------------------------------ fakes

class _Req:
    def __init__(self, fn):
        self._fn = fn

    def execute(self):
        return self._fn()


class FakeDrive:
    """files().list/create/update/export over a dict; the tree is real."""

    def __init__(self):
        self.store = {}                 # id -> {name, mimeType, parents, body}
        self.exports = {}               # id -> text a student "edited" to
        self.n = 0

    def files(self):
        return self

    def _new(self, body, media=None):
        self.n += 1
        fid = f"f{self.n}"
        self.store[fid] = {**body, "id": fid, "body": media}
        return {"id": fid}

    def list(self, q="", **kw):
        name = q.split("name = '", 1)[1].split("'", 1)[0] if "name = '" in q else None
        parent = q.split("' in parents", 1)[0].rsplit("'", 1)[-1] if "in parents" in q else None
        found = [{"id": i, "createdTime": i} for i, f in self.store.items()
                 if (name is None or f.get("name") == name)
                 and ("folder" in q) == (f.get("mimeType", "").endswith("folder"))
                 and (parent is None or parent in (f.get("parents") or []))]
        return _Req(lambda: {"files": found})

    def create(self, body, media_body=None, fields=None):
        media = media_body._fd.getvalue().decode() if media_body is not None else None
        return _Req(lambda: self._new(body, media))

    def update(self, fileId, body=None, media_body=None, fields=None, addParents=None,
               removeParents=None):
        def go():
            f = self.store[fileId]
            if body:
                f.update(body)
            if media_body is not None:
                f["body"] = media_body._fd.getvalue().decode()
            if addParents:
                f["parents"] = [addParents]
            return {"id": fileId}
        return _Req(go)

    def get(self, fileId, fields=None, supportsAllDrives=None):
        return _Req(lambda: {"id": fileId, "parents": self.store[fileId].get("parents", [])})

    def export(self, fileId, mimeType):
        return _Req(lambda: self.exports.get(fileId, "plain " + (self.store[fileId].get("body") or "")).encode())


class FakeCalendar:
    def __init__(self):
        self.items = {}
        self.n = 0

    def events(self):
        return self

    def list(self, calendarId=None, privateExtendedProperty=None, **kw):
        if privateExtendedProperty:
            uid = privateExtendedProperty.split("=", 1)[1]
            found = [dict(id=i, **b) for i, b in self.items.items()
                     if b.get("extendedProperties", {}).get("private", {}).get("studybuddy_uid") == uid
                     or b.get("extendedProperties", {}).get("private", {}).get("canvas_agent_uid") == uid]
            return _Req(lambda: {"items": found})
        self.window = {"calendarId": calendarId, **kw}
        return _Req(lambda: {"items": [dict(id=i, **b) for i, b in self.items.items()]})

    def insert(self, calendarId, body):
        def go():
            self.n += 1
            self.items[f"e{self.n}"] = body
            return {"id": f"e{self.n}"}
        return _Req(go)

    def update(self, calendarId, eventId, body):
        def go():
            self.items[eventId] = body
            return {"id": eventId}
        return _Req(go)

    def delete(self, calendarId, eventId):
        return _Req(lambda: self.items.pop(eventId, None))


def _build_factory(drive, calendar):
    def build(api, version, credentials=None):
        return drive if api == "drive" else calendar
    return build


@pytest.fixture
def connected(owner_engine, app_engine, monkeypatch):
    """A linked student with a Google grant; credential refresh is stubbed."""
    sid = _linked(owner_engine, app_engine, KEYS)
    google_mirror.store(app_engine, KEYS, sid, "refresh-abc", "s@gmail.com")

    class Creds:
        def __init__(self, *a, **k):
            self.kw = k

        def refresh(self, request):
            pass
    monkeypatch.setattr("google.oauth2.credentials.Credentials", Creds)
    return sid


def _work(app_engine, owner_engine, sid, kind, content, title, meta=None, item_kind="notes"):
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'PHY-1021-261', 'Physics') RETURNING id"),
                           {"u": uni, "c": 990000 + uuid.uuid4().int % 9000}).scalar_one()
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, :k, :c, :h, :t, '{}', 'done') RETURNING id"),
                         {"s": sid, "k": item_kind, "c": course, "h": uuid.uuid4().hex, "t": title}).scalar_one()
        return c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                              "VALUES (:s, :i, :k, 1, :h, :c, :m) RETURNING id"),
                         {"s": sid, "i": item, "k": kind, "h": uuid.uuid4().hex, "c": content,
                          "m": json.dumps(meta or {})}).scalar_one()


# ------------------------------------------------------------------ tests

def test_the_grant_is_stored_encrypted_and_forgotten_on_disconnect(owner_engine, app_engine):
    sid = _linked(owner_engine, app_engine, KEYS)
    google_mirror.store(app_engine, KEYS, sid, "refresh-xyz", "s@gmail.com")
    with owner_engine.connect() as c:
        blob, st = c.execute(text("SELECT google_refresh, google_status FROM student_secrets WHERE student_id = :s"),
                             {"s": sid}).one()
    assert b"refresh-xyz" not in blob and st == "ok"
    assert crypto.decrypt(blob, KEYS, google_mirror.context(sid)) == b"refresh-xyz"
    with pytest.raises(crypto.CryptoError):
        crypto.decrypt(blob, KEYS, crypto.token_context(sid))
    revoked = []
    google_mirror.disconnect(app_engine, KEYS, sid, post=lambda url, data, timeout: revoked.append(data["token"]))
    assert revoked == ["refresh-xyz"] and google_mirror.status(app_engine, sid) == (None, None)


def test_exchange_needs_drive_file_and_a_refresh_token_and_says_what_was_granted():
    """Docs at sign-in (2026-09-25): each feature runs on its own permission,
    so a grant is good with drive.file alone; the granted set is returned."""
    assert google_mirror.SCOPES == [google_mirror.DOCS_SCOPE, google_mirror.CALENDAR_SCOPE], \
        "no restricted scope: students upload, nothing is pulled from Drive (2026-10-01)"
    ok = SimpleNamespace(status_code=200, json=lambda: {"refresh_token": "r", "scope": " ".join(google_mirror.SCOPES)})
    assert google_mirror.exchange("c", "s", "code", "u", post=lambda *a, **k: ok) == ("r", set(google_mirror.SCOPES))
    docs = SimpleNamespace(status_code=200, json=lambda: {"refresh_token": "r", "scope": google_mirror.DOCS_SCOPE})
    assert google_mirror.exchange("c", "s", "code", "u", post=lambda *a, **k: docs) == ("r", {google_mirror.DOCS_SCOPE})
    cal_only = SimpleNamespace(status_code=200, json=lambda: {"refresh_token": "r", "scope": google_mirror.CALENDAR_SCOPE})
    with pytest.raises(google_mirror.GoogleError, match="Drive"):
        google_mirror.exchange("c", "s", "code", "u", post=lambda *a, **k: cal_only)
    none = SimpleNamespace(status_code=200, json=lambda: {"scope": " ".join(google_mirror.SCOPES)})
    with pytest.raises(google_mirror.GoogleError, match="no refresh token"):
        google_mirror.exchange("c", "s", "code", "u", post=lambda *a, **k: none)


def test_docs_land_in_the_tree_and_are_replaced_not_duplicated(owner_engine, app_engine, connected):
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "notes", "# Chapter 2\n\nForce.", "PHY-1021: Chapter 2",
                {"chapter": "Chapter 2", "quiz": [{"question": "q", "answer": "a"}]})
    drive, cal = FakeDrive(), FakeCalendar()
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20),
                                   build=_build_factory(drive, cal), now=datetime(2026, 9, 20, tzinfo=timezone.utc))
    assert report.uploaded == 1 and report.notes == []
    docs = [f for f in drive.store.values() if f.get("mimeType", "").endswith("document")]
    # The notes Doc and, beside it, the quiz's own Doc (decision 2026-09-02).
    assert sorted(d["name"] for d in docs) == ["PHY-1021: Chapter 2", "PHY-1021: Chapter 2 — quiz", "Physics — all lectures"]
    whole = next(f for f in drive.store.values() if f.get("name") == "Physics — all lectures")
    assert "Force." in whole["body"] and whole["parents"] == [d for d in docs if d["name"] == "PHY-1021: Chapter 2"][0]["parents"]
    with student_scope(app_engine, sid) as c:
        cd = c.execute(text("SELECT doc_id, doc_url FROM course_docs WHERE course_code = 'PHY-1021'")).one()
    assert cd.doc_id == whole["id"] and cd.doc_url.endswith(whole["id"] + "/edit")
    docs = [d for d in docs if d["name"] == "PHY-1021: Chapter 2"]
    assert "Force." in docs[0]["body"]
    quiz_doc = next(f for f in drive.store.values() if f.get("name") == "PHY-1021: Chapter 2 — quiz")
    assert "<h2>Quiz</h2>" in quiz_doc["body"] and quiz_doc["parents"] == docs[0]["parents"]
    folders = {f["id"]: f for f in drive.store.values() if f.get("mimeType", "").endswith("folder")}
    path = []
    parent = docs[0]["parents"][0]
    while parent in folders:
        path.append(folders[parent]["name"])
        parent = (folders[parent].get("parents") or ["root"])[0]
    assert path[::-1] == ["StudyBuddy", "2026 Fall", "PHY-1021", "Lectures"]   # the library's term_label
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE id = :i"), {"i": sub}).scalar_one()
    assert meta["doc_id"] == docs[0]["id"] and meta["doc_text"].startswith("plain ")
    assert meta["quiz_doc_id"] == quiz_doc["id"] and meta["quiz_doc_url"].endswith(quiz_doc["id"] + "/edit")
    again = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21),
                                  build=_build_factory(drive, cal))
    assert again.uploaded == 0 and len(drive.store) == len(drive.store)


def test_a_failed_quiz_doc_costs_nothing_and_is_made_the_next_night(owner_engine, app_engine, connected, monkeypatch):
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "notes", "# Chapter 3\n\nWork.", "PHY-1021: Chapter 3",
                {"chapter": "Chapter 3", "quiz": [{"question": "q", "answer": "a"}]})
    drive, cal = FakeDrive(), FakeCalendar()
    real = google_mirror.upload_html

    def flaky(service, title, html, file_id=""):
        if title.endswith("— quiz"):
            raise RuntimeError("quota")
        return real(service, title, html, file_id)
    monkeypatch.setattr(google_mirror, "upload_html", flaky)
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20),
                                   build=_build_factory(drive, cal), now=datetime(2026, 9, 20, tzinfo=timezone.utc))
    names = sorted(f["name"] for f in drive.store.values() if f.get("mimeType", "").endswith("document"))
    assert report.uploaded == 1 and names == ["PHY-1021: Chapter 3", "Physics — all lectures"] and any("quiz" in n for n in report.notes)
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE id = :i"), {"i": sub}).scalar_one()
    assert meta["doc_id"] and "quiz_doc_id" not in meta
    # The next night, with Google answering: the quiz Doc appears and the notes Doc is not duplicated.
    monkeypatch.setattr(google_mirror, "upload_html", real)
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21), build=_build_factory(drive, cal))
    names = sorted(f["name"] for f in drive.store.values() if f.get("mimeType", "").endswith("document"))
    assert names == ["PHY-1021: Chapter 3", "PHY-1021: Chapter 3 — quiz", "Physics — all lectures"]
    with student_scope(app_engine, sid) as c:
        meta2 = c.execute(text("SELECT meta FROM submissions WHERE id = :i"), {"i": sub}).scalar_one()
    assert meta2["doc_id"] == meta["doc_id"] and meta2["quiz_doc_id"]
    # A changed quiz replaces its Doc under the same id.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content_hash = 'h2', meta = meta || '{\"quiz\": [{\"question\": \"q2\", \"answer\": \"a2\"}]}' WHERE id = :i"), {"i": sub})
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 22), build=_build_factory(drive, cal))
    quiz_doc = next(f for f in drive.store.values() if f.get("name") == "PHY-1021: Chapter 3 — quiz")
    assert quiz_doc["id"] == meta2["quiz_doc_id"] and "q2" in quiz_doc["body"]
    assert sum(1 for f in drive.store.values() if f.get("mimeType", "").endswith("document")) == 3
    # A replacement that fails is retried the next night, even though the notes Doc's hash moved on.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content_hash = 'h3', meta = meta || '{\"quiz\": [{\"question\": \"q3\", \"answer\": \"a3\"}]}' WHERE id = :i"), {"i": sub})
    monkeypatch.setattr(google_mirror, "upload_html", flaky)
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 23), build=_build_factory(drive, cal))
    quiz_body = next(f for f in drive.store.values() if f.get("name") == "PHY-1021: Chapter 3 — quiz")["body"]
    assert quiz_body.count("<p class=brand>") == 1                       # the mark's image data can hold any text
    assert "q3" not in re.sub(r"<p class=brand>.*?</p>", "", quiz_body, flags=re.S)
    monkeypatch.setattr(google_mirror, "upload_html", real)
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 24), build=_build_factory(drive, cal))
    quiz_doc = next(f for f in drive.store.values() if f.get("name") == "PHY-1021: Chapter 3 — quiz")
    assert "q3" in quiz_doc["body"] and quiz_doc["id"] == meta2["quiz_doc_id"]
    # The course Doc: a placement that fails keeps the Doc's id, so the next night files it, never a second one.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE course_docs SET mirrored_hash = 'stale' WHERE course_code = 'PHY-1021'"))
    import studybuddy.drive as drive_mod
    orig_place = drive_mod.place

    def bad_place(service, file_id, parent):
        raise RuntimeError("no folder")
    monkeypatch.setattr(drive_mod, "place", bad_place)
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 24), build=_build_factory(drive, cal))
    assert any("all lectures" in n for n in report.notes)
    with student_scope(app_engine, sid) as c:
        kept = c.execute(text("SELECT doc_id, mirrored_hash FROM course_docs WHERE course_code = 'PHY-1021'")).one()
    assert kept.doc_id and kept.mirrored_hash == ""
    monkeypatch.setattr(drive_mod, "place", orig_place)
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 24), build=_build_factory(drive, cal))
    with student_scope(app_engine, sid) as c:
        done = c.execute(text("SELECT doc_id, mirrored_hash FROM course_docs WHERE course_code = 'PHY-1021'")).one()
    assert done.doc_id == kept.doc_id and done.mirrored_hash not in ("", "stale")
    assert sum(1 for f in drive.store.values() if f.get("name") == "Physics — all lectures") == 1
    # An edit on the site keeps the quiz Doc's identity: the next night replaces it, never a second one.
    from studybuddy_server import documents
    documents.save_edit(app_engine, sid, sub, "# Chapter 3\n\nWork, revised.")
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 25), build=_build_factory(drive, cal))
    assert sum(1 for f in drive.store.values() if f.get("mimeType", "").endswith("document")) == 3


def test_an_edit_in_the_doc_becomes_a_new_version(owner_engine, app_engine, connected):
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "doc", "# Essay\n\nFirst draft.", "PHY-1021: Essay")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    doc_id = next(i for i, f in drive.store.items() if f.get("mimeType", "").endswith("document"))
    drive.exports[doc_id] = "Essay\n\nFirst draft, sharpened by the student."
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21),
                                   build=_build_factory(drive, cal))
    assert report.read_back == 1
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT version, content, meta FROM submissions ORDER BY version")).all()
    assert [r.version for r in rows] == [1, 2] and "sharpened" in rows[1].content
    assert rows[1].meta["edited_in_docs"] is True and rows[1].meta["doc_id"] == doc_id
    third = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 22),
                                  build=_build_factory(drive, cal))
    assert third.read_back == 0 and third.uploaded == 0, "the read-back version is already mirrored"


def test_coasts_mark_on_a_notes_doc_is_never_read_back_as_the_students_words(owner_engine, app_engine, connected):
    """The mark is how the Doc looks, not what the student wrote (Codex, 2026-11-14): an edit read back keeps
    their words without it, so a download draws one mark, not two."""
    from studybuddy_server import documents
    sid = connected
    _work(app_engine, owner_engine, sid, "notes", "# Chapter 3\n\nWork.", "PHY-1021: Chapter 3")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "PHY-1021: Chapter 3")
    drive.exports[doc_id] = "\ufeff\ufffc\nChapter 3\nStudyBuddy, 20 September 2026.\n\nWork, sharpened."
    assert google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21),
                                 build=_build_factory(drive, cal)).read_back == 1
    with student_scope(app_engine, sid) as c:
        sub, content = c.execute(text("SELECT id, content FROM submissions ORDER BY version DESC LIMIT 1")).one()
    assert content.startswith("Chapter 3") and "sharpened" in content
    page = pymupdf.open(stream=documents.build(app_engine, sid, sub, "pdf")[1], filetype="pdf")[0]
    assert len(page.get_images()) == 1 and all(ln.strip() != "StudyBuddy" for ln in page.get_text().splitlines())


def test_a_plain_docs_own_studybuddy_line_is_kept_on_read_back(owner_engine, app_engine, connected):
    """Codex branding pass 1, P1: only a Doc StudyBuddy marked loses its first line; a homework essay titled StudyBuddy keeps it."""
    sid = connected
    _work(app_engine, owner_engine, sid, "doc", "# StudyBuddy\n\nErosion.", "PHY-1021: Essay", item_kind="homework")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "PHY-1021: Essay")
    assert "class=brand" not in drive.store[doc_id]["body"]
    drive.exports[doc_id] = "StudyBuddy\nErosion, rewritten."
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21), build=_build_factory(drive, cal))
    with student_scope(app_engine, sid) as c:
        content = c.execute(text("SELECT content FROM submissions ORDER BY version DESC LIMIT 1")).scalar_one()
    assert content == "StudyBuddy\nErosion, rewritten."


def test_homework_handed_in_as_notes_gets_no_mark_on_its_quiz_or_in_the_packs(owner_engine, app_engine, connected):
    """Codex branding pass 1, P2: the quiz Doc and the course pack follow the same rule as the chapter."""
    from studybuddy_server import weekly
    sid = connected
    _work(app_engine, owner_engine, sid, "notes", "# Set 3\n\nWork.", "PHY-1021: Set 3",
          {"quiz": [{"question": "q", "answer": "a"}]}, item_kind="homework")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    bodies = {f.get("name"): f.get("body") or "" for f in drive.store.values()}
    assert "class=brand" not in bodies["PHY-1021: Set 3"] and "class=brand" not in bodies["PHY-1021: Set 3 — quiz"]
    assert weekly.course_document(app_engine, sid, "PHY-1021") is None


def test_the_calendar_gets_the_feed_and_only_studybuddy_families_are_pruned(owner_engine, app_engine, connected):
    sid = connected
    ingest_fake = FakeCanvas()
    from studybuddy_server import ingest
    ingest.ingest(app_engine, sid, ingest_fake)
    drive, cal = FakeDrive(), FakeCalendar()
    cal.items["hand"] = {"summary": "Dentist", "start": {"dateTime": "2026-09-25T10:00:00-04:00"},
                         "end": {"dateTime": "2026-09-25T11:00:00-04:00"}}
    cal.items["stale"] = {"summary": "Study: PHY-1021 — old", "start": {"dateTime": "2026-09-25T20:00:00-04:00"},
                          "end": {"dateTime": "2026-09-25T21:00:00-04:00"},
                          "extendedProperties": {"private": {"canvas_agent_uid": "canvas-agent-study-phy-1021-20260925t2000",
                                                             "canvas_agent": "1"}}}
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20),
                                   build=_build_factory(drive, cal), now=datetime(2026, 9, 20, tzinfo=timezone.utc))
    assert report.calendar["inserted"] >= 1 and "hand" in cal.items
    assert report.notes == []


def test_a_refused_refresh_marks_the_grant_broken_and_the_dashboard_says_so(owner_engine, app_engine, connected,
                                                                             monkeypatch):
    sid = connected
    from google.auth.exceptions import RefreshError

    class Broken:
        def __init__(self, *a, **k):
            pass

        def refresh(self, request):
            raise RefreshError("invalid_grant")
    monkeypatch.setattr("google.oauth2.credentials.Credentials", Broken)
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20),
                                   build=_build_factory(FakeDrive(), FakeCalendar()))
    assert any("reconnect Google" in n for n in report.notes)
    assert google_mirror.status(app_engine, sid)[0] == "broken"
    from studybuddy_server import dashboard
    now = datetime(2026, 9, 20, 9, 0)
    page = dashboard.render(dashboard.load(app_engine, sid, now), now, "now", "c")
    assert "Reconnect Google" in page


def test_the_night_carries_the_mirror_and_never_dies_on_it(owner_engine, app_engine, connected, monkeypatch):
    sid = connected
    api = FakeAnthropic(GOOD)
    monkeypatch.setattr("studybuddy_server.extraction.fetch_syllabus_text", lambda canvas, cid: None)
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api, today=date(2026, 9, 20), keys=KEYS,
                          google=("cid", "sec"), build=_build_factory(FakeDrive(), FakeCalendar()))
    assert r.status == "ok" and any(n.startswith("Google:") for n in r.notes)


def test_connect_routes_store_and_disconnect_revokes(owner_engine, app_engine, migrated_db, monkeypatch):
    # Settings is the dashboard, which reads the student's own calendar from Google;
    # stubbed, or the fake grant's refresh fails and reads as expired.
    monkeypatch.setattr(google_mirror, "own_calendar", lambda *a, **k: [])
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    settings = ServerSettings(database_url=migrated_db["app"], base_url="http://testserver",
                              google_client_id="gcid", google_client_secret="gsec",
                              master_keys=crypto.MasterKeys.from_env(raw), csrf_secret="csrf-secret",
                              secure_cookies=False)
    revoked = []
    deps = Deps(settings=settings, engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "g@y.edu", "G"),
                prove=lambda o, t: "4242",
                google_exchange=lambda cid, sec, code, uri: ("refresh-from-google", set(google_mirror.SCOPES)) if code == "ok" else
                (_ for _ in ()).throw(google_mirror.GoogleError("Google refused the connection code")),
                google_revoke=lambda url, data, timeout: revoked.append(data["token"]))
    client = TestClient(create_app(deps), follow_redirects=False)
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    from studybuddy_server.canvas_link import link_canvas
    link_canvas(app_engine, settings.master_keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    from tests.server.test_dashboard import _past_setup
    _past_setup(app_engine, sid)
    assert "Connect Google" in client.get("/?tab=settings").text      # an option: Settings, not the wizard
    r = client.get("/google/connect")
    assert r.status_code == 303 and "access_type=offline" in r.headers["location"] and "prompt=consent" in r.headers["location"]
    assert "drive.file" in r.headers["location"] and "calendar.events" in r.headers["location"] and "gmail" not in r.headers["location"]
    state = client.cookies.get("studybuddy_google_state")
    assert client.get("/google/callback?code=ok&state=forged").status_code == 200
    assert google_mirror.status(app_engine, sid) == (None, None)
    r = client.get(f"/google/callback?code=ok&state={state}")
    assert r.status_code == 303 and google_mirror.status(app_engine, sid)[0] == "ok"
    assert "Google connected" in client.get("/?tab=settings").text
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post("/google/disconnect", data={}).status_code == 403
    assert client.post("/google/disconnect", data={"csrf": csrf}).status_code == 303
    assert revoked == ["refresh-from-google"] and google_mirror.status(app_engine, sid) == (None, None)


def test_a_submit_mirrors_at_once_and_a_google_failure_never_fails_the_submit(owner_engine, app_engine,
                                                                               migrated_db, monkeypatch):
    from tests.server.test_connector import _connect, _sign_in, _tool, _settings as _conn_settings
    from studybuddy_server import tools
    drive, cal = FakeDrive(), FakeCalendar()
    settings = _conn_settings(migrated_db["app"])
    deps = Deps(settings=settings, engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "m@y.edu", "M"),
                google_build=_build_factory(drive, cal))
    client = TestClient(create_app(deps), follow_redirects=False)
    _sign_in(client)
    _, tok = _connect(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    google_mirror.store(app_engine, settings.master_keys, sid, "refresh-abc", "m@gmail.com")

    class Creds:
        def __init__(self, *a, **k):
            pass

        def refresh(self, request):
            pass
    monkeypatch.setattr("google.oauth2.credentials.Credentials", Creds)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'PHY-1021-261', 'Physics') RETURNING id"),
                           {"u": uni, "c": 980000 + uuid.uuid4().int % 9000}).scalar_one()
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                              "VALUES (:s, 'homework', :c, :h, 'PHY-1021: HW 1', '{}') RETURNING id"),
                         {"s": sid, "c": course, "h": uuid.uuid4().hex}).scalar_one()
    out, err = _tool(client, tok["access_token"], "submit_draft",
                     {"id": str(item), "kind": "doc", "content": "# HW 1\n\nDone."})
    assert not err and out["doc_url"].startswith("https://docs.google.com/document/d/")
    # And the agent is told what the link is (Ari, 2026-11-23: the chat or their Drive), under the name a paper's has.
    assert out["drive"] == out["doc_url"] and "Google Drive" in out["drive_said"]
    docs = [f for f in drive.store.values() if f.get("mimeType", "").endswith("document")]
    assert len(docs) == 1 and docs[0]["name"] == "PHY-1021: HW 1"
    # Google down: the submit still lands, the URL is null, the night will retry.
    def broken_build(api, version, credentials=None):
        raise RuntimeError("drive is down")
    deps2 = Deps(**{**deps.__dict__, "google_build": broken_build})
    client2 = TestClient(create_app(deps2), follow_redirects=False)
    out, err = _tool(client2, tok["access_token"], "submit_draft",
                     {"id": str(item), "kind": "doc", "content": "# HW 1\n\nDone, again."})
    assert not err and out["version"] == 2 and out["doc_url"] is None and "drive" not in out and "drive_said" not in out
    tools.AFTER_SUBMIT = None


# ------------------------------------------- the student's own calendar

def test_the_students_own_events_are_read_and_coasts_and_all_day_ones_are_not():
    """student U's Zoom meeting was on his Google Calendar and not on the dashboard
    (2026-09-16): StudyBuddy only ever wrote to the calendar. Now Today reads the
    primary calendar back, in campus time, skipping StudyBuddy's own blocks."""
    from zoneinfo import ZoneInfo
    cal = FakeCalendar()
    cal.items["zoom"] = {"summary": " Advising on Zoom ", "start": {"dateTime": "2026-09-25T14:00:00Z"},
                         "end": {"dateTime": "2026-09-25T14:30:00Z"}, "hangoutLink": "https://yu.zoom.us/j/1"}
    cal.items["studybuddy"] = {"summary": "PHY-1021", "start": {"dateTime": "2026-09-25T10:00:00-04:00"},
                          "end": {"dateTime": "2026-09-25T11:15:00-04:00"},
                          "extendedProperties": {"private": {"canvas_agent_uid": "canvas-agent-x"}}}
    cal.items["day"] = {"summary": "Birthday", "start": {"date": "2026-09-25"}, "end": {"date": "2026-09-26"}}
    cal.items["gone"] = {"summary": "Cancelled", "status": "cancelled", "start": {"dateTime": "2026-09-25T15:00:00Z"},
                         "end": {"dateTime": "2026-09-25T16:00:00Z"}}
    cal.items["no"] = {"summary": "Declined", "start": {"dateTime": "2026-09-25T17:00:00Z"},
                       "end": {"dateTime": "2026-09-25T18:00:00Z"},
                       "attendees": [{"email": "x@y", "responseStatus": "accepted"},
                                     {"email": "me@y", "self": True, "responseStatus": "declined"}]}
    cal.items["bare"] = {"summary": "Bare stamp", "start": {"dateTime": "2026-09-25T20:00:00", "timeZone": "Europe/London"},
                         "end": {"dateTime": "2026-09-25T21:00:00", "timeZone": "Europe/London"}}
    got = google_mirror.own_events(cal, date(2026, 9, 25), date(2026, 9, 26), ZoneInfo("America/New_York"))
    assert [e.summary for e in got] == ["Advising on Zoom", "Bare stamp"]
    assert got[1].start == datetime(2026, 9, 25, 15, 0)      # 20:00 London is 15:00 New York
    e = got[0]
    assert e.uid == "own-zoom" and e.start == datetime(2026, 9, 25, 10, 0) and e.end == datetime(2026, 9, 25, 10, 30)
    assert e.location == "https://yu.zoom.us/j/1"
    assert cal.window["timeMin"].startswith("2026-09-25T00:00:00-04:00") and cal.window["singleEvents"] is True


def test_the_runners_copies_of_coasts_events_are_not_the_students_own():
    """Ari's Today (2026-10-19) led with "Your calendar — JTH-1022 — Prayer
    Seminar", a hidden class, and showed every class twice: the student's
    Claude copies StudyBuddy's events to Google with a studybuddy:<uid> line
    (claude-runner.js), and those copies read back as the student's own.
    A marked copy is StudyBuddy's; an event titled with a course code but not
    marked is the student's and stays."""
    from zoneinfo import ZoneInfo
    cal = FakeCalendar()
    cal.items["copy"] = {"summary": "JTH-1022 — Prayer Seminar", "start": {"dateTime": "2026-09-25T09:00:00-04:00"},
                         "end": {"dateTime": "2026-09-25T09:50:00-04:00"},
                         "description": "Attendance required.\n\nstudybuddy:c0123456789abcdef01234567"}
    cal.items["bare"] = {"summary": "ECO-1010 — Principles", "start": {"dateTime": "2026-09-25T10:00:00-04:00"},
                         "end": {"dateTime": "2026-09-25T11:15:00-04:00"},
                         "description": "Room B807<br><br>studybuddy:cfedcba9876543210fedcba98"}   # as Google may return it
    cal.items["mine"] = {"summary": "PHY-1021 office hours", "start": {"dateTime": "2026-09-25T12:00:00-04:00"},
                         "end": {"dateTime": "2026-09-25T12:30:00-04:00"}, "description": "ask about studybuddy:lab"}
    got = google_mirror.own_events(cal, date(2026, 9, 25), date(2026, 9, 25), ZoneInfo("America/New_York"))
    assert [e.summary for e in got] == ["PHY-1021 office hours"]


def test_own_calendar_is_empty_without_a_grant_and_on_a_google_failure_and_cached_between(owner_engine, app_engine, connected):
    sid = connected
    cal = FakeCalendar()
    cal.items["zoom"] = {"summary": "Zoom", "start": {"dateTime": "2026-09-25T14:00:00Z"},
                         "end": {"dateTime": "2026-09-25T14:30:00Z"}}
    t0 = datetime(2026, 9, 25, 12, tzinfo=timezone.utc)
    got = google_mirror.own_calendar(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 25), date(2026, 10, 3),
                                     build=_build_factory(FakeDrive(), cal), now=t0)
    assert [e.summary for e in got] == ["Zoom"]
    # Ten minutes of cache: the page does not go to Google on every load.
    cal.items.clear()
    assert google_mirror.own_calendar(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 25), date(2026, 10, 3),
                                      build=_build_factory(FakeDrive(), cal), now=t0 + timedelta(minutes=9)) == got
    assert google_mirror.own_calendar(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 25), date(2026, 10, 3),
                                      build=_build_factory(FakeDrive(), cal), now=t0 + timedelta(minutes=11)) == []

    def broken(*a, **k):
        raise RuntimeError("Google is down")
    assert google_mirror.own_calendar(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 25), date(2026, 10, 3),
                                      build=broken, now=t0 + timedelta(hours=1)) == []
    google_mirror.disconnect(app_engine, KEYS, sid, post=lambda *a, **k: SimpleNamespace(status_code=200))
    assert google_mirror.own_calendar(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 25), date(2026, 10, 3),
                                      build=_build_factory(FakeDrive(), cal), now=t0 + timedelta(hours=2)) == []
    # A reconnect answers on the next load, not after the cached empty answer ages out.
    cal.items["zoom"] = {"summary": "Zoom again", "start": {"dateTime": "2026-09-25T14:00:00Z"},
                         "end": {"dateTime": "2026-09-25T14:30:00Z"}}
    google_mirror.store(app_engine, KEYS, sid, "refresh-new", "s@gmail.com")
    assert [e.summary for e in google_mirror.own_calendar(
        app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 25), date(2026, 10, 3),
        build=_build_factory(FakeDrive(), cal), now=t0 + timedelta(hours=2, minutes=1))] == ["Zoom again"]


def test_a_doc_edit_keeps_the_lecture_tag_the_week_and_the_summary(owner_engine, app_engine, connected):
    """The read-back copied a short list of meta keys and dropped the rest:
    one Docs edit took a lecture note's tag, and with it the mock papers'
    lean on it, plus an imported note's week and summary (2026-09-17)."""
    sid = connected
    _work(app_engine, owner_engine, sid, "notes", "# Lecture\n\nAs said in class.", "PHY-1021: Lecture of 15 September 2026",
          {"chapter": "Lecture of 15 September 2026", "from_lecture": True, "week": "2026-09-14", "summary": "Said in class."})
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    with student_scope(app_engine, sid) as c:
        doc_id = c.execute(text("SELECT meta->>'doc_id' FROM submissions")).scalar_one()
    drive.exports[doc_id] = "Lecture\n\nAs said in class, and tidied by the student."
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21), build=_build_factory(drive, cal))
    assert report.read_back == 1
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE version = 2")).scalar_one()
    assert meta["from_lecture"] is True and meta["week"] == "2026-09-14" and meta["summary"] == "Said in class."


def test_the_mirror_remembers_the_folders_it_files_into(owner_engine, app_engine, connected):
    """A link to the student's work needs the folders' ids, which the mirror
    resolved by name every night and threw away."""
    from studybuddy.drive import folder_url
    sid = connected
    _work(app_engine, owner_engine, sid, "notes", "# Chapter 2\n\nForce.", "PHY-1021: Chapter 2",
          {"chapter": "Chapter 2", "quiz": [{"question": "q", "answer": "a"}]})
    drive, cal = FakeDrive(), FakeCalendar()
    for _ in range(2):                                # the second night finds the same folders, not new ones
        google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20),
                              build=_build_factory(drive, cal), now=datetime(2026, 9, 20, tzinfo=timezone.utc))
    with student_scope(app_engine, sid) as c:
        rows = dict(c.execute(text("SELECT scope, folder_id FROM drive_folders WHERE student_id = :s"), {"s": sid}).all())
    by_name = {f["name"]: fid for fid, f in drive.store.items() if f.get("mimeType", "").endswith("folder")}
    assert rows == {"root": by_name["StudyBuddy"], "term": by_name["2026 Fall"], "PHY-1021": by_name["PHY-1021"]}
    assert [f["name"] for f in drive.store.values() if f.get("mimeType", "").endswith("folder")].count("PHY-1021") == 1
    assert folder_url(rows["root"]).startswith("https://drive.google.com/drive/folders/")


# ------------------------------------------- Docs at sign-in (2026-09-25)

def _signin_client(migrated_db, app_engine, identity):
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    settings = ServerSettings(database_url=migrated_db["app"], base_url="http://testserver",
                              google_client_id="gcid", google_client_secret="gsec",
                              master_keys=crypto.MasterKeys.from_env(raw), csrf_secret="csrf-secret",
                              secure_cookies=False)
    client = TestClient(create_app(Deps(settings=settings, engine=app_engine, verify=lambda code, uri: identity,
                                        prove=lambda o, t: "4242")), follow_redirects=False)
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    return client, auth.resolve(app_engine, client.cookies.get(auth.COOKIE)), settings


def test_sign_in_asks_for_docs_with_offline_access_and_nothing_sensitive():
    url = auth.login_url("cid", "http://x/cb", "st")
    assert "drive.file" in url and "access_type=offline" in url and "include_granted_scopes=true" in url
    assert "calendar" not in url and "drive.readonly" not in url and "gmail" not in url


def test_a_sign_in_that_grants_docs_connects_google(migrated_db, app_engine):
    who = auth.GoogleIdentity(uuid.uuid4().hex, "d@y.edu", "D", refresh_token="refresh-signin",
                              scopes=frozenset({"openid", "email", google_mirror.DOCS_SCOPE}))
    client, sid, settings = _signin_client(migrated_db, app_engine, who)
    assert google_mirror.status(app_engine, sid) == ("ok", "d@y.edu")
    assert google_mirror.granted(app_engine, sid) == {google_mirror.DOCS_SCOPE}
    assert google_mirror._refresh_token(app_engine, settings.master_keys, sid) == "refresh-signin"


def test_a_sign_in_without_docs_still_signs_in_and_stores_nothing(migrated_db, app_engine):
    who = auth.GoogleIdentity(uuid.uuid4().hex, "n@y.edu", "N", refresh_token="refresh-x",
                              scopes=frozenset({"openid", "email"}))
    client, sid, _ = _signin_client(migrated_db, app_engine, who)
    assert sid is not None and google_mirror.status(app_engine, sid) == (None, None)


def test_a_docs_only_grant_mirrors_docs_and_never_touches_the_calendar(owner_engine, app_engine, connected):
    sid = connected
    google_mirror.store(app_engine, KEYS, sid, "refresh-docs", "s@gmail.com", scopes={google_mirror.DOCS_SCOPE})
    _work(app_engine, owner_engine, sid, "doc", "# Draft", "PHY-1021: Problem set 2")
    drive, cal = FakeDrive(), FakeCalendar()
    asked = []

    def build(api, version, credentials=None):
        asked.append(api)
        return drive if api == "drive" else cal
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=build,
                                   now=datetime(2026, 9, 20, tzinfo=timezone.utc))
    assert report.uploaded >= 1 and report.notes == [] and report.calendar == {}
    assert "calendar" not in asked and cal.items == {}
    assert google_mirror.own_calendar(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 25), date(2026, 10, 3),
                                      build=build, now=datetime(2026, 9, 25, tzinfo=timezone.utc)) == []
    assert "calendar" not in asked


def test_a_refresh_never_asks_for_more_than_was_granted(owner_engine, app_engine, connected, monkeypatch):
    seen = []

    class Creds:
        def __init__(self, *a, **k):
            seen.append(k.get("scopes"))

        def refresh(self, request):
            pass
    monkeypatch.setattr("google.oauth2.credentials.Credentials", Creds)
    google_mirror.store(app_engine, KEYS, connected, "refresh-docs", "s@gmail.com", scopes={google_mirror.DOCS_SCOPE})
    google_mirror.services(app_engine, KEYS, connected, "cid", "sec", build=_build_factory(FakeDrive(), FakeCalendar()))
    assert seen == [None], "a scope list on refresh is invalid_scope for a narrower grant"


def test_setup_offers_calendar_as_an_extra_once_docs_are_connected(migrated_db, app_engine, monkeypatch):
    # Settings is the dashboard, which reads the student's own calendar from Google;
    # stubbed, or the fake grant's refresh fails and reads as expired.
    monkeypatch.setattr(google_mirror, "own_calendar", lambda *a, **k: [])
    who = auth.GoogleIdentity(uuid.uuid4().hex, "e@y.edu", "E", refresh_token="refresh-e",
                              scopes=frozenset({"openid", "email", google_mirror.DOCS_SCOPE}))
    client, sid, settings = _signin_client(migrated_db, app_engine, who)
    from studybuddy_server.canvas_link import link_canvas
    link_canvas(app_engine, settings.master_keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    from tests.server.test_dashboard import _past_setup
    _past_setup(app_engine, sid)
    page = client.get("/?tab=settings").text
    assert "Google Docs connected" in page and "Also write to Google Calendar" in page
    r = client.get("/google/connect")
    assert "calendar.events" in r.headers["location"] and "drive.readonly" not in r.headers["location"]
    r = client.get("/google/connect?docs=1")
    assert "drive.file" in r.headers["location"] and "calendar" not in r.headers["location"]


def test_a_school_that_blocks_drive_still_lets_the_student_sign_in(migrated_db, app_engine):
    """Codex 2026-09-25: a Workspace that blocks Drive answers the whole
    authorization with admin_policy_enforced; the sign-in asks again for
    identity only instead of dead-ending."""
    who = auth.GoogleIdentity(uuid.uuid4().hex, "b@y.edu", "B")
    client, _, _ = _signin_client(migrated_db, app_engine, who)
    client.cookies.clear()
    first = client.get("/auth/google")
    assert "drive.file" in first.headers["location"]
    state = client.cookies.get("studybuddy_oauth_state")
    r = client.get(f"/auth/google/callback?error=admin_policy_enforced&state={state}")
    assert r.status_code == 303 and r.headers["location"] == "/auth/google?basic=1"
    again = client.get("/auth/google?basic=1")
    assert "drive" not in again.headers["location"] and "offline" not in again.headers["location"]
    state = client.cookies.get("studybuddy_oauth_state")
    r = client.get(f"/auth/google/callback?error=admin_policy_enforced&state={state}")
    assert r.status_code == 200 and "Sign-in failed" in r.text, "identity-only refused too: no loop"


def test_sign_in_never_replaces_an_existing_grant_even_a_broken_one(migrated_db, app_engine):
    """Codex 2026-09-25: a broken grant for another Google account was replaced
    by the sign-in account's Docs-only grant, silently."""
    sub = uuid.uuid4().hex
    who = auth.GoogleIdentity(sub, "a@y.edu", "A")
    client, sid, settings = _signin_client(migrated_db, app_engine, who)
    google_mirror.store(app_engine, settings.master_keys, sid, "refresh-personal", "b@gmail.com")
    google_mirror._mark(app_engine, sid, "broken")
    again = auth.GoogleIdentity(sub, "a@y.edu", "A", refresh_token="refresh-school",
                                scopes=frozenset({"openid", google_mirror.DOCS_SCOPE}))
    client2, sid2, _ = _signin_client(migrated_db, app_engine, again)
    assert sid2 == sid and google_mirror.status(app_engine, sid) == ("broken", "b@gmail.com")
    assert google_mirror._refresh_token(app_engine, settings.master_keys, sid) == "refresh-personal"


def test_a_calendar_grant_is_the_whole_extra_and_an_old_read_grant_is_not_kept(migrated_db, app_engine, monkeypatch):
    # Settings is the dashboard, which reads the student's own calendar from Google;
    # stubbed, or the fake grant's refresh fails and reads as expired.
    monkeypatch.setattr(google_mirror, "own_calendar", lambda *a, **k: [])
    who = auth.GoogleIdentity(uuid.uuid4().hex, "p@y.edu", "P")
    client, sid, settings = _signin_client(migrated_db, app_engine, who)
    from studybuddy_server.canvas_link import link_canvas
    link_canvas(app_engine, settings.master_keys, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    from tests.server.test_dashboard import _past_setup
    _past_setup(app_engine, sid)
    google_mirror.store(app_engine, settings.master_keys, sid, "r", "p@y.edu", scopes={google_mirror.DOCS_SCOPE})
    page = client.get("/?tab=settings").text
    assert "Also write to Google Calendar</a>" in page and "recordings</a>" not in page
    # Google hands back what an earlier consent granted (include_granted_scopes);
    # the read scope StudyBuddy no longer asks for is not recorded.
    old = "https://www.googleapis.com/auth/drive.readonly"
    google_mirror.store(app_engine, settings.master_keys, sid, "r", "p@y.edu",
                        scopes={google_mirror.DOCS_SCOPE, google_mirror.CALENDAR_SCOPE, old})
    assert google_mirror.granted(app_engine, sid) == {google_mirror.DOCS_SCOPE, google_mirror.CALENDAR_SCOPE}
    page = client.get("/?tab=settings").text
    assert "<h2>Google connected" in page and "Also write to Google Calendar" not in page


def test_the_privacy_page_says_what_calendar_reads_and_that_a_token_is_kept():
    from studybuddy_server import legal
    page = legal.privacy_html()
    assert "reads the events already in your primary calendar" in page
    assert "refresh token" in page and "Disconnect" in page


def test_a_student_stopped_by_googles_own_error_page_has_a_way_in(migrated_db, app_engine):
    """Codex second pass: Google can show admin_policy_enforced on its own page
    and never return, so the retry above never runs. The sign-up page and the
    failure page both offer sign-in without Docs."""
    from studybuddy_server import onboarding
    assert "href='/auth/google?basic=1'>Sign in without it</a>" in onboarding.signup("https://x")
    who = auth.GoogleIdentity(uuid.uuid4().hex, "f@y.edu", "F")
    client, _, _ = _signin_client(migrated_db, app_engine, who)
    client.cookies.clear()
    client.get("/auth/google?basic=1")
    state = client.cookies.get("studybuddy_oauth_state")
    r = client.get(f"/auth/google/callback?error=access_denied&state={state}")
    assert "Sign-in failed" in r.text
    r = client.get("/auth/google/callback?code=x&state=stale")
    assert "href='/auth/google?basic=1'>Sign in without Google Docs access</a>" in r.text


def test_the_privacy_page_does_not_overstate_retention_or_revocation():
    from studybuddy_server import legal
    page = legal.privacy_html()
    assert "never stored" not in page and "only in the server's memory" in page
    assert "asks Google to revoke it" in page
    assert "revokes its access" not in page and "Google access revoked" not in page, "revocation is best effort"


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")


def test_a_marked_notes_own_studybuddy_title_survives_the_mark_being_deleted(owner_engine, app_engine, connected):
    """Codex train 75, P1: the student deletes the mark and keeps their own first line "StudyBuddy"."""
    sid = connected
    _work(app_engine, owner_engine, sid, "notes", "# StudyBuddy\n\nErosion.", "GEO-1010: StudyBuddy")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "GEO-1010: StudyBuddy")
    drive.exports[doc_id] = "StudyBuddy\nErosion, in my words."
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21), build=_build_factory(drive, cal))
    with student_scope(app_engine, sid) as c:
        content = c.execute(text("SELECT content FROM submissions ORDER BY version DESC LIMIT 1")).scalar_one()
    assert content == "StudyBuddy\nErosion, in my words."


def test_a_read_back_that_a_newer_version_overtook_writes_nothing(owner_engine, app_engine, connected, monkeypatch):
    """Codex train 75, P1: an edit lands while the Doc is being exported; the read-back must not write over it."""
    from studybuddy_server import documents
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "notes", "# Ch 4\n\nWork.", "PHY-1021: Ch 4")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "PHY-1021: Ch 4")
    drive.exports[doc_id] = "Ch 4\nWork, edited in Docs."
    real = google_mirror._export_text

    def slow_export(d, file_id):
        documents.save_edit(app_engine, sid, sub, "# Ch 4\n\nWork, edited on the site.")
        monkeypatch.setattr(google_mirror, "_export_text", real)
        return real(d, file_id)
    monkeypatch.setattr(google_mirror, "_export_text", slow_export)
    report = google_mirror.MirrorReport()
    google_mirror.read_back(app_engine, sid, drive, report)
    assert report.read_back == 0 and any("newer version" in n for n in report.notes)
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT version, content FROM submissions ORDER BY version")).all()
    assert [r.version for r in rows] == [1, 2] and "on the site" in rows[-1].content


def test_study_docs_made_before_the_mark_take_it_once(owner_engine, app_engine, connected):
    """Codex train 75, P2: an existing notes Doc and its course pack are made once more with the mark."""
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "notes", "# Ch 5\n\nWork.", "PHY-1021: Ch 5")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "PHY-1021: Ch 5")
    # As the Doc and pack were before the mark: plain, no doc_marked, the pack's old hash.
    drive.store[doc_id]["body"] = "plain"
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = (meta - 'doc_marked') || '{\"doc_text\": \"plain plain\"}' "
                       "WHERE id = :i"), {"i": sub})
        c.execute(text("UPDATE course_docs SET mirrored_hash = 'old'"))
    pack = next(i for i, f in drive.store.items() if f.get("name") == "Physics — all lectures")
    drive.store[pack]["body"] = "plain"
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21),
                                   build=_build_factory(drive, cal))
    assert "<p class=brand>" in drive.store[doc_id]["body"] and "<p class=brand>" in drive.store[pack]["body"]
    again = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 22),
                                  build=_build_factory(drive, cal))
    assert again.uploaded == 0 and report.read_back == 0


def test_a_doc_the_read_back_could_not_take_is_not_written_over_that_night(owner_engine, app_engine, connected,
                                                                         monkeypatch):
    """Codex train 75 pass 2, P1: a skipped read-back (a newer version came first, or the export failed) must not
    be followed by the mirror replacing the Doc and losing the student's edit there."""
    from studybuddy_server import documents
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "notes", "# Ch 6\n\nWork.", "PHY-1021: Ch 6")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "PHY-1021: Ch 6")
    drive.exports[doc_id] = "Ch 6\nWork, edited in Docs."
    before = drive.store[doc_id]["body"]
    real = google_mirror._export_text

    def slow_export(d, file_id):
        if file_id == doc_id:
            documents.save_edit(app_engine, sid, sub, "# Ch 6\n\nWork, edited on the site.")
        return real(d, file_id)
    monkeypatch.setattr(google_mirror, "_export_text", slow_export)
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21), build=_build_factory(drive, cal))
    assert drive.store[doc_id]["body"] == before, "the student's Doc edit is still there to be read"

    def broken_export(d, file_id):
        raise RuntimeError("export failed")
    monkeypatch.setattr(google_mirror, "_export_text", broken_export)
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 22), build=_build_factory(drive, cal))
    assert drive.store[doc_id]["body"] == before


def test_a_version_made_while_its_doc_uploads_takes_the_uploaded_baseline(owner_engine, app_engine, connected,
                                                                        monkeypatch):
    """Codex train 75 pass 2, P1: a revision saved during the upload must not later read StudyBuddy's own upload as a
    student edit."""
    from studybuddy_server import documents
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "notes", "# Ch 7\n\nA.", "PHY-1021: Ch 7")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    documents.save_edit(app_engine, sid, sub, "# Ch 7\n\nB.")
    real = google_mirror.upload_html
    once = []

    def upload_then_edit(drive_, title, html, file_id=""):
        got = real(drive_, title, html, file_id)
        if title == "PHY-1021: Ch 7" and not once:
            once.append(1)
            documents.save_edit(app_engine, sid, sub, "# Ch 7\n\nC.")
        return got
    monkeypatch.setattr(google_mirror, "upload_html", upload_then_edit)
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 21), build=_build_factory(drive, cal))
    monkeypatch.setattr(google_mirror, "upload_html", real)
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 22),
                                   build=_build_factory(drive, cal))
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT version, content FROM submissions ORDER BY version")).all()
    assert report.read_back == 0 and [r.version for r in rows] == [1, 2, 3] and rows[-1].content.endswith("C.")
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "PHY-1021: Ch 7")
    assert "C." in drive.store[doc_id]["body"]


def test_an_old_snapshot_never_uploads_over_a_newer_version(owner_engine, app_engine, connected):
    """Codex train 75 pass 3, P1: the nightly loop read version 2 before a site edit made and uploaded version 3;
    reaching its old row, it must not put version 2 back into the Doc."""
    from studybuddy_server import documents
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "notes", "# Ch 8\n\nA.", "PHY-1021: Ch 8")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    documents.save_edit(app_engine, sid, sub, "# Ch 8\n\nB.")
    stale = next(r for r in google_mirror._latest(app_engine, sid) if r["title"] == "PHY-1021: Ch 8")
    v3 = documents.save_edit(app_engine, sid, sub, "# Ch 8\n\nC.")
    google_mirror._mirror_row(app_engine, sid, drive, date(2026, 9, 21),
                              next(r for r in google_mirror._latest(app_engine, sid) if r["id"] == v3),
                              google_mirror.MirrorReport())
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "PHY-1021: Ch 8")
    report = google_mirror.MirrorReport()
    assert google_mirror._mirror_row(app_engine, sid, drive, date(2026, 9, 21), stale, report) is None
    assert "C." in drive.store[doc_id]["body"] and "B." not in drive.store[doc_id]["body"]
    again = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 22),
                                  build=_build_factory(drive, cal))
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions")).scalar_one() == 3
    assert again.read_back == 0 and "C." in drive.store[doc_id]["body"]


def test_a_daytime_upload_leaves_a_doc_the_student_edited(owner_engine, app_engine, connected):
    """Codex train 75 pass 3, P2: a site edit's upload must not replace a Doc holding an edit not yet read back;
    the next night's read-back keeps the student's Doc words."""
    from studybuddy_server import documents
    sid = connected
    sub = _work(app_engine, owner_engine, sid, "notes", "# Ch 9\n\nA.", "PHY-1021: Ch 9")
    drive, cal = FakeDrive(), FakeCalendar()
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 20), build=_build_factory(drive, cal))
    doc_id = next(i for i, f in drive.store.items() if f.get("name") == "PHY-1021: Ch 9")
    drive.exports[doc_id] = "Ch 9\nA, edited in Docs."
    before = drive.store[doc_id]["body"]
    v2 = documents.save_edit(app_engine, sid, sub, "# Ch 9\n\nA, edited on the site.")
    report = google_mirror.MirrorReport()
    row = next(r for r in google_mirror._latest(app_engine, sid) if r["id"] == v2)
    assert google_mirror._mirror_row(app_engine, sid, drive, date(2026, 9, 21), row, report) is None
    assert drive.store[doc_id]["body"] == before and any("edited there" in n for n in report.notes)
    google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 9, 22), build=_build_factory(drive, cal))
    with student_scope(app_engine, sid) as c:
        newest = c.execute(text("SELECT content FROM submissions ORDER BY version DESC LIMIT 1")).scalar_one()
    assert "edited in Docs" in newest


# ------------------------------------------- a LaTeX paper's PDF in Drive

TEX = "\\documentclass{article}\n\\begin{document}\nQ1\n\\end{document}\n"


def _paper(app_engine, owner_engine, sid, pdf=b"%PDF-1.4 paper one"):
    from studybuddy_server import documents
    sub = _work(app_engine, owner_engine, sid, "mock_exam", TEX, "PHY-1021: Drill: Force 1", {"answer_key": TEX},
                item_kind="mock_exam")
    documents.keep_paper_pdf(app_engine, sid, sub, pdf)
    return sub


def test_a_latex_papers_pdf_reaches_drive_at_once_and_is_never_a_doc(owner_engine, app_engine, connected):
    """Ari, 2026-11-23: a student reaches everything in the chat or their Drive. Claude's drill came back as a link
    to StudyBuddy's site, which a signed-out student cannot open. Still a PDF, never a Doc, and never read back
    (Ari, 2026-11-17)."""
    sid, drive = connected, FakeDrive()
    sub = _paper(app_engine, owner_engine, sid)
    build = _build_factory(drive, FakeCalendar())
    url = google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", sub, build=build, today=date(2026, 11, 23))
    (pdf,) = [f for f in drive.store.values() if f.get("mimeType") == "application/pdf"]
    assert url == f"https://drive.google.com/file/d/{pdf['id']}/view"
    assert pdf["name"] == "PHY-1021: Drill: Force 1.pdf" and pdf["body"] == "%PDF-1.4 paper one"
    assert not [f for f in drive.store.values() if f.get("mimeType", "").endswith("document")]
    folders = {f["id"]: f["name"] for f in drive.store.values() if f.get("mimeType", "").endswith("folder")}
    assert folders[pdf["parents"][0]] == "Mock exams"
    # Asked again, it is the same file and nothing is uploaded; the night uploads and reads back nothing of it.
    files = len(drive.store)
    assert google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", sub, build=build) == url
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 11, 24), build=build)
    assert len(drive.store) == files and report.read_back == 0 and report.notes == []


def test_a_revised_paper_replaces_its_pdf_and_the_night_sends_one_a_submit_missed(owner_engine, app_engine, connected):
    from studybuddy_server import documents
    sid, drive = connected, FakeDrive()
    sub = _paper(app_engine, owner_engine, sid)
    build = _build_factory(drive, FakeCalendar())
    # Google was down at the submit: the night sends it.
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 11, 23), build=build)
    (pdf,) = [f for f in drive.store.values() if f.get("mimeType") == "application/pdf"]
    assert report.uploaded == 1
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT item_id FROM submissions WHERE id = :i"), {"i": sub}).scalar_one()
        new = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                             "VALUES (:s, :i, 'mock_exam', 2, :h, :c, '{}') RETURNING id"),
                        {"s": sid, "i": item, "h": uuid.uuid4().hex, "c": TEX + "% harder\n"}).scalar_one()
    documents.keep_paper_pdf(app_engine, sid, new, b"%PDF-1.4 paper two")
    url = google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", new, build=build)
    assert url.endswith(f"/{pdf['id']}/view") and drive.store[pdf["id"]]["body"] == "%PDF-1.4 paper two"
    assert len([f for f in drive.store.values() if f.get("mimeType") == "application/pdf"]) == 1


def test_a_replace_drive_refuses_for_no_reason_makes_no_second_pdf(owner_engine, app_engine, connected, monkeypatch):
    """A network failure on the replace is the night's to retry: a new file would leave the student's link on the
    old paper."""
    from studybuddy_server import documents
    sid, drive = connected, FakeDrive()
    sub = _paper(app_engine, owner_engine, sid)
    build = _build_factory(drive, FakeCalendar())
    google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", sub, build=build)
    with student_scope(app_engine, sid) as c:
        new = c.execute(text(
            "INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
            "SELECT student_id, item_id, kind, 2, :h, content, '{}' FROM submissions WHERE id = :n RETURNING id"),
            {"n": sub, "h": uuid.uuid4().hex}).scalar_one()
    documents.keep_paper_pdf(app_engine, sid, new, b"%PDF-1.4 paper two")
    real = drive.update

    def flaky(fileId, body=None, media_body=None, **kw):
        if media_body is not None:
            return _Req(lambda: (_ for _ in ()).throw(TimeoutError("drive timed out")))
        return real(fileId, body=body, media_body=media_body, **kw)
    monkeypatch.setattr(drive, "update", flaky)
    assert google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", new, build=build) is None
    assert len([f for f in drive.store.values() if f.get("mimeType") == "application/pdf"]) == 1
    monkeypatch.setattr(drive, "update", real)
    report = google_mirror.nightly(app_engine, KEYS, sid, "cid", "sec", date(2026, 11, 24), build=build)
    (pdf,) = [f for f in drive.store.values() if f.get("mimeType") == "application/pdf"]
    assert report.uploaded == 1 and pdf["body"] == "%PDF-1.4 paper two"


def test_a_paper_with_no_pdf_kept_yet_is_not_sent_and_fails_nothing(owner_engine, app_engine, connected):
    sid, drive = connected, FakeDrive()
    sub = _work(app_engine, owner_engine, sid, "mock_exam", TEX, "PHY-1021: Drill: Force 2", item_kind="mock_exam")
    assert google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", sub,
                                    build=_build_factory(drive, FakeCalendar())) is None
    assert not drive.store, "no folder is looked up or made for a paper with nothing to send (Codex gate pass 2)"


def test_an_older_versions_pdf_never_lands_over_a_newer_one(owner_engine, app_engine, connected):
    """Codex gate pass 1 P2: the night read v1, the student revised to v2 and its copy went first, and v1's upload
    then replaced it while v2 stayed marked as sent. Checked under the item's lock: only the newest is sent."""
    from studybuddy_server import documents
    sid, drive = connected, FakeDrive()
    sub = _paper(app_engine, owner_engine, sid)
    (old,) = [r for r in google_mirror._latest(app_engine, sid, papers=True) if r["id"] == sub]
    with student_scope(app_engine, sid) as c:
        new = c.execute(text(
            "INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
            "SELECT student_id, item_id, kind, 2, :h, content, '{}' FROM submissions WHERE id = :n RETURNING id"),
            {"n": sub, "h": uuid.uuid4().hex}).scalar_one()
    documents.keep_paper_pdf(app_engine, sid, new, b"%PDF-1.4 paper two")
    build = _build_factory(drive, FakeCalendar())
    url = google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", new, build=build)
    report = google_mirror.MirrorReport()
    assert google_mirror._mirror_paper(app_engine, sid, drive, date(2026, 11, 23), old, report) is None
    (pdf,) = [f for f in drive.store.values() if f.get("mimeType") == "application/pdf"]
    assert url.endswith(f"/{pdf['id']}/view") and pdf["body"] == "%PDF-1.4 paper two" and report.uploaded == 0


def test_a_new_pdf_is_made_in_its_folder_so_a_failed_move_orphans_nothing(owner_engine, app_engine, connected,
                                                                          monkeypatch):
    """Codex gate pass 1 P2: made in Drive's root and moved after, a file whose move failed was never recorded,
    and the next try made another."""
    import studybuddy.drive
    sid, drive = connected, FakeDrive()
    sub = _paper(app_engine, owner_engine, sid)
    monkeypatch.setattr(studybuddy.drive, "place", lambda *a, **k: (_ for _ in ()).throw(TimeoutError("drive timed out")))
    url = google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", sub, build=_build_factory(drive, FakeCalendar()))
    (pdf,) = [f for f in drive.store.values() if f.get("mimeType") == "application/pdf"]
    folders = {f["id"]: f["name"] for f in drive.store.values() if f.get("mimeType", "").endswith("folder")}
    assert url.endswith(f"/{pdf['id']}/view") and folders[pdf["parents"][0]] == "Mock exams"


def test_a_paper_another_upload_holds_is_left_to_it_and_nothing_waits(owner_engine, app_engine, connected):
    """Codex gate pass 2 P2: waiting on the item's lock, a Save on the site sat on the server's one loop until
    another upload's Drive call ended. A second upload of the same item gives way at once; the night sends it."""
    sid, drive = connected, FakeDrive()
    sub = _paper(app_engine, owner_engine, sid)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT item_id FROM submissions WHERE id = :i"), {"i": sub}).scalar_one()
    build = _build_factory(drive, FakeCalendar())
    with owner_engine.begin() as held:
        held.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"paper-pdf:{item}"})
        assert google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", sub, build=build) is None
        assert not [f for f in drive.store.values() if f.get("mimeType") == "application/pdf"]
    assert google_mirror.mirror_one(app_engine, KEYS, sid, "cid", "sec", sub, build=build)
