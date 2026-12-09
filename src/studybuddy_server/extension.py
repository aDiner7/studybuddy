"""The Canvas extension's server side (decision 2026-10-12).

Some schools forbid student access tokens. For them a Chrome extension
reads Canvas with the student's own sign-in, in their own browser, and
posts what it read: the listing first (`take_snapshot`), which answers the
files StudyBuddy has not read yet, then those files one at a time (`take_file`),
then a run (`jobs.request_now`). The run is the ordinary night, given a
`ReplayClient` that answers from what the extension sent instead of from
Canvas. StudyBuddy's servers never hold a Canvas credential for these students.

What the extension sends came from the student's browser, so it is the
student's own: their file text is kept in `extension_files`, never in the
pooled `course_materials` a classmate's notes are read from, and a course
row it names is created if missing but never renamed.
"""
from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from types import SimpleNamespace

from pydantic import BaseModel, Field
from sqlalchemy import Engine, text

from studybuddy.canvas_client import CanvasError, CanvasNotFoundError, CanvasPermissionError, select_current_courses
from studybuddy.extract.syllabus import rank_syllabus_candidates
from studybuddy.materials import is_lecture_material
from studybuddy_server.db import shared_scope, student_scope
from studybuddy_server.staging import (MAX_MATERIAL_BYTES, POSTED_ENDPOINT, NotSent, _file_key, announcement_files,
                                  linked_files)
from studybuddy_server.textsafe import clean_json

TICKET_ENDPOINT = "extension_ticket"   # the per-student send counter, canvas_snapshots at canvas_id 0
SYNC_ENDPOINT = "extension_sync"      # the latest listing, one canvas_snapshots row at canvas_id 0
MAX_WANT = 60                          # files asked for in one sync; the rest come the next day


class Refused(ValueError):
    """Why the listing or a file was not taken; safe to show the student."""


class Older(Refused):
    """A listing from a send that began before the one StudyBuddy holds (another browser, or a slower send)."""


class CourseIn(BaseModel):
    course: dict
    files: list[dict] | None = None             # None: the Files tab is denied in this course
    # File objects the listing lacks, resolved by the extension: module File items, syllabus-page links and
    # the files posted on announcements.
    module_files: list[dict] = Field(default_factory=list)
    modules: list[dict] | None = Field(default_factory=list)   # None: Canvas refused Modules today
    assignments: list[dict] | None = None
    assignment_groups: list[dict] | None = Field(default_factory=list)   # None: refused today
    settings: dict | None = None                    # the course's settings, for its own grading standard
    grading_standards: list[dict] | None = None
    announcements: list[dict] | None = None
    # The announcement and remembered file ids Canvas answered 404 for (deleted); a 401 or 403 is not named,
    # since the file may come back (Codex pass 3). None: an extension older than 0.3.2.
    gone: list[int] | None = None
    # Those Canvas answered 403 for: remembered, but not read tonight, as the token path leaves them out.
    locked: list[int] = Field(default_factory=list)


class Snapshot(BaseModel):
    origin: str = Field(max_length=200)
    user_id: int
    courses: list[CourseIn] = Field(max_length=150)     # every enrolment Canvas calls active, past terms too
    # The ticket StudyBuddy gave the send that read this listing (next_ticket), one counter per student whatever the
    # browser or its clock: a listing whose send began before the one StudyBuddy holds is refused, however late it
    # arrives (Codex passes 6 and 7). The same ticket again is that send retrying.
    ticket: int | None = Field(default=None, ge=1, le=2 ** 31 - 1)   # next_ticket's range, nothing past it


def _origin(url: str) -> str:
    return url.strip().rstrip("/").lower()


def _link(engine: Engine, sid: uuid.UUID, origin: str, user_id: int) -> None:
    """Bind the account to this Canvas user at this school, the first time;
    after that a listing from any other Canvas user or school is refused."""
    with shared_scope(engine) as c:
        uni = c.execute(text("SELECT id, canvas_origin FROM universities WHERE lower(canvas_origin) = :o"),
                        {"o": _origin(origin)}).first()
    if uni is None:
        raise Refused(f"StudyBuddy does not work with {origin} yet.")
    with student_scope(engine, sid) as c:
        # The student's row is locked first, so two first listings racing are bound one after the other:
        # the second sees the first's binding and is refused (Codex, 2026-10-12).
        c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": sid})
        row = c.execute(text(
            "SELECT s.university_id, sec.canvas_user_id FROM students s "
            "LEFT JOIN student_secrets sec ON sec.student_id = s.id WHERE s.id = :s"), {"s": sid}).one()
        if row.university_id is not None and row.university_id != uni.id:
            raise Refused("This Canvas is not your school's on StudyBuddy.")
        if row.canvas_user_id is not None and int(row.canvas_user_id) != user_id:
            raise Refused("This is not the Canvas account linked to your StudyBuddy account.")
        if row.university_id is None:
            c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": uni.id, "s": sid})
        if row.canvas_user_id is None:
            c.execute(text(
                "INSERT INTO student_secrets (student_id, canvas_user_id, updated_at) VALUES (:s, :u, now()) "
                "ON CONFLICT (student_id) DO UPDATE SET canvas_user_id = EXCLUDED.canvas_user_id, updated_at = now() "
                "WHERE student_secrets.canvas_user_id IS NULL"),
                {"s": sid, "u": user_id})


def _syllabus_files(course: CourseIn) -> list[dict]:
    """Every file the syllabus search may open: the Files candidates, the
    module ones, and the files the syllabus page links. Their bytes are kept,
    since the search reads a file each night and never a cached text."""
    linked = {int(i) for i in re.findall(r"/files/(\d+)", course.course.get("syllabus_body") or "")}
    return (rank_syllabus_candidates(course.files or []) + rank_syllabus_candidates(course.module_files)
            + [f for f in (course.files or []) + course.module_files if int(f["id"]) in linked])


def _wanted_files(course: CourseIn, remembered: list[dict] = ()) -> list[dict]:
    """The files the night would download in this course: its lecture
    files (by Files, else by modules, as staging picks them, and those posted
    on its announcements or remembered from older ones), every file the
    syllabus search may open, and the files its assignments link."""
    lectures = [f for f in course.files or [] if is_lecture_material(f)]
    if not lectures and not course.files:
        lectures = [f for f in course.module_files if is_lecture_material(f)]
    by_id = {int(f["id"]): f for f in (course.files or []) + course.module_files}
    linked = [by_id[i] for a in course.assignments or []
              for i in linked_files(a.get("description"), course.course["id"]) if i in by_id]
    posted = [by_id[i] for i in announcement_files(course.announcements or [], course.course["id"])
              if i in by_id and is_lecture_material(by_id[i])]
    refused = set(_refused(course, remembered)) | set(course.locked)
    posted += [by_id.get(int(f["id"]), f) for f in remembered
               if int(f["id"]) not in refused and is_lecture_material(by_id.get(int(f["id"]), f))]
    seen: set[int] = set()
    return [f for f in lectures + posted + _syllabus_files(course) + linked
            if not (int(f["id"]) in seen or seen.add(int(f["id"])))]


def _refused(course: CourseIn, remembered: list[dict]) -> list[int]:
    """The remembered files Canvas told the extension today are deleted."""
    gone = set(course.gone or [])
    return [int(f["id"]) for f in remembered if int(f["id"]) in gone]


def remembered_ids(engine: Engine, sid: uuid.UUID, current: list[int]) -> dict[str, list[int]]:
    """The remembered files of this term's classes, for the extension to ask Canvas about on this send."""
    return {str(cid): [int(f["id"]) for f in files]
            for cid, files in _remembered(engine, sid).items() if cid in set(current)}


def _remembered(engine: Engine, sid: uuid.UUID) -> dict[int, list[dict]]:
    """The files the night found on announcements, by course: still this
    term's material once the announcement leaves the listing's two weeks."""
    with student_scope(engine, sid) as c:
        rows = c.execute(text("SELECT course_canvas_id, payload FROM canvas_snapshots WHERE student_id = :s "
                              "AND endpoint = :e"), {"s": sid, "e": POSTED_ENDPOINT}).all()
    found: dict[int, list[dict]] = {}
    for r in rows:
        found.setdefault(int(r.course_canvas_id), []).append(r.payload)
    return found


def current_courses(courses: list[dict]) -> list[int]:
    """The ids of this term's classes, from the bare course list, so the
    extension reads details only for these: a finished course Canvas still
    calls active must not be able to fail a sync."""
    if not courses:
        return []
    try:
        return [int(co["id"]) for co in select_current_courses(courses)]
    except CanvasError as exc:          # no term to be found: said to the student, never a 500
        raise Refused("StudyBuddy could not tell which of your Canvas classes are this term's.") from exc


def take_snapshot(engine: Engine, sid: uuid.UUID, snap: Snapshot, via: str = "",
                  on_retire: Callable[[bytes], object] | None = None) -> list[dict]:
    """Keep the listing and answer the files StudyBuddy still needs: by id, with
    the key of the revision asked for, which the upload must name. A token this listing retires goes to
    `on_retire` (its encrypted blob) once the listing has committed, to be deleted at Canvas."""
    if not snap.courses:
        # An empty listing is a failed read, never "no classes": taken, it would end every enrolment.
        raise Refused("Canvas listed no classes. StudyBuddy kept yesterday's.")
    if snap.ticket is None:
        raise Refused("This copy of StudyBuddy for Canvas is out of date. Update it from the Chrome Web Store.")
    _link(engine, sid, snap.origin, snap.user_id)
    # Only this term's classes: Canvas calls a finished course active for years, and the night reads only these.
    now = set(current_courses([c.course for c in snap.courses]))
    current = [c for c in snap.courses if int(c.course["id"]) in now]
    remembered = _remembered(engine, sid)
    candidates = [(c.course["id"], f) for c in current
                  for f in _wanted_files(c, remembered.get(int(c.course["id"]), []))]
    keys = {_file_key(f) for _, f in candidates}
    syllabus = list({_file_key(f) for c in current for f in _syllabus_files(c)})
    unread = [int(c.course["id"]) for c in current if c.files is None or c.modules is None or c.announcements is None]
    refused = [i for c in current for i in _refused(c, remembered.get(int(c.course["id"]), []))]
    with student_scope(engine, sid) as c:
        # The check, the replacement and its housekeeping are one transaction under the student's lock, so two
        # listings arriving together are taken one after the other and the older can never land second.
        c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": sid})
        held = c.execute(text("SELECT payload->'ticket' FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e"),
                         {"s": sid, "e": SYNC_ENDPOINT}).scalar()
        if held is not None and snap.ticket < int(held):
            raise Older("A newer Canvas listing is already here; this older one was not taken.")
        c.execute(text(
            "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload) VALUES (:s, :e, 0, :p) "
            "ON CONFLICT (student_id, endpoint, canvas_id) DO UPDATE SET payload = EXCLUDED.payload, fetched_at = now()"),
            {"s": sid, "e": SYNC_ENDPOINT, "p": json.dumps({**clean_json(snap.model_dump()), "via": via})})
        # The extension is the one way in (decision 2026-11-27): a token student's first listing from their own
        # Canvas user (_link checked it) retires the stored token here, so the night reads this listing from now on
        # (Codex pass 6).
        retired = c.execute(text(
            "WITH was AS (SELECT student_id, canvas_token FROM student_secrets WHERE student_id = :s "
            "AND canvas_token IS NOT NULL FOR UPDATE) "
            "UPDATE student_secrets sec SET canvas_token = NULL, canvas_expires_on = NULL, updated_at = now() "
            "FROM was WHERE sec.student_id = was.student_id RETURNING was.canvas_token"), {"s": sid}).scalar()
        # A file no longer listed goes, and so do the bytes of one already read, except a syllabus
        # candidate's: the syllabus search opens the file itself every night. A course whose Files could
        # not be read keeps its files, as the night keeps its listing (Codex pass 4).
        c.execute(text("DELETE FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e AND canvas_id = ANY(:r)"),
                  {"s": sid, "e": POSTED_ENDPOINT, "r": refused})
        c.execute(text("DELETE FROM extension_files WHERE student_id = :s AND NOT (file_key = ANY(:k)) "
                       "AND (canvas_course_id IS NULL OR NOT (canvas_course_id = ANY(:unread)))"),
                  {"s": sid, "k": list(keys), "unread": unread})
        c.execute(text("UPDATE extension_files SET data = NULL WHERE student_id = :s AND text IS NOT NULL "
                       "AND NOT (file_key = ANY(:y))"), {"s": sid, "y": syllabus})
        have = set(c.execute(text(
            "SELECT file_key FROM extension_files WHERE student_id = :s "
            "AND (data IS NOT NULL OR (text IS NOT NULL AND NOT (file_key = ANY(:y))))"),
            {"s": sid, "y": syllabus}).scalars())
        asked = {r.file_key: r.asked_at for r in c.execute(text(
            "SELECT file_key, asked_at FROM extension_files WHERE student_id = :s AND asked_at IS NOT NULL"),
            {"s": sid})}
        uni = c.execute(text("SELECT university_id FROM students WHERE id = :s"), {"s": sid}).scalar()
    if retired is not None and on_retire is not None:
        on_retire(bytes(retired))                    # committed: now cancel it at Canvas (Codex pass 8)
    # Pooled text counts only as this school's, for this course: it is read back by course (Codex pass 10).
    with shared_scope(engine) as c:
        pooled = {(int(r.canvas_course_id), r.content_hash) for r in c.execute(text(
            "SELECT co.canvas_course_id, m.content_hash FROM course_materials m JOIN courses co ON co.id = m.course_id "
            "WHERE co.university_id = :u AND co.canvas_course_id = ANY(:cids) AND m.content_hash = ANY(:k) "
            "AND NOT (m.content_hash = ANY(:y))"),
            {"u": uni, "cids": [int(c_.course["id"]) for c_ in current], "k": list(keys), "y": syllabus})}
    # A file past the size cap is never asked for: it would be refused every day, ahead of the rest.
    want = [{"course": cid, "id": int(f["id"]), "key": _file_key(f), "url": f["url"]}
            for cid, f in candidates if _file_key(f) not in have and (int(cid), _file_key(f)) not in pooled
            and (f.get("size") or 0) <= MAX_MATERIAL_BYTES]
    # Never asked first, then the longest since asked: a file that keeps failing to arrive goes to the back,
    # so every file is asked for in turn however often the student syncs (Codex pass 3).
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    want = sorted(want, key=lambda w: (w["key"] in asked, asked.get(w["key"]) or epoch))[:MAX_WANT]
    with student_scope(engine, sid) as c:
        for w in want:
            c.execute(text(
                "INSERT INTO extension_files (student_id, canvas_file_id, file_key, canvas_course_id, asked_at) "
                "VALUES (:s, :f, :k, :co, now()) ON CONFLICT (student_id, canvas_file_id, file_key) "
                "DO UPDATE SET asked_at = now(), canvas_course_id = EXCLUDED.canvas_course_id"),
                {"s": sid, "f": w["id"], "k": w["key"], "co": int(w["course"])})
    return want


def status(engine: Engine, sid: uuid.UUID) -> dict:
    """The latest listing for the page after Connect: when it came (epoch seconds), this term's classes by code
    and name, how many files StudyBuddy holds from the extension, and which connection sent it (`via`, the sending
    token's `helper.connection`). Empty before the first listing."""
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT payload, fetched_at FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e"),
                        {"s": sid, "e": SYNC_ENDPOINT}).first()
        files = c.execute(text("SELECT count(*) FROM extension_files WHERE student_id = :s AND data IS NOT NULL"),
                          {"s": sid}).scalar()
    if row is None:
        return {"at": None, "classes": [], "files": 0}
    try:
        now = set(current_courses([co["course"] for co in row.payload["courses"]]))
    except Refused:
        now = set()
    classes = [{"code": co["course"].get("course_code") or "", "name": co["course"].get("name") or ""}
               for co in row.payload["courses"] if int(co["course"]["id"]) in now]
    return {"at": row.fetched_at.timestamp(), "classes": classes, "files": files, "via": row.payload.get("via", "")}


def next_ticket(engine: Engine, sid: uuid.UUID) -> int:
    """The next send's ticket: a counter StudyBuddy keeps per student, so sends are ordered by when StudyBuddy heard
    them begin, never by any browser's clock."""
    with student_scope(engine, sid) as c:
        c.execute(text("SELECT 1 FROM students WHERE id = :s FOR UPDATE"), {"s": sid})
        n = c.execute(text("SELECT payload->'n' FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e"),
                      {"s": sid, "e": TICKET_ENDPOINT}).scalar()
        n = int(n or 0) + 1
        c.execute(text(
            "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload) VALUES (:s, :e, 0, :p) "
            "ON CONFLICT (student_id, endpoint, canvas_id) DO UPDATE SET payload = EXCLUDED.payload, fetched_at = now()"),
            {"s": sid, "e": TICKET_ENDPOINT, "p": json.dumps({"n": n})})
    return n


def _listing(engine: Engine, sid: uuid.UUID) -> dict | None:
    with student_scope(engine, sid) as c:
        return c.execute(text("SELECT payload FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e"),
                         {"s": sid, "e": SYNC_ENDPOINT}).scalar()


def _files_of(listing: dict) -> dict[int, dict]:
    return {int(f["id"]): f for co in listing["courses"]
            for f in (co.get("files") or []) + (co.get("module_files") or [])}


def take_file(engine: Engine, sid: uuid.UUID, file_id: int, key: str, data: bytes) -> None:
    """Keep one file's bytes. Only a file in the student's own latest listing
    is taken, and only the revision that listing asked for: bytes downloaded
    for an older listing are refused, never filed under a newer key."""
    if len(data) > MAX_MATERIAL_BYTES:
        raise Refused("That file is too large.")
    listing = _listing(engine, sid)
    f = _files_of(listing).get(file_id) if listing else None
    course = next((int(co["course"]["id"]) for co in listing["courses"]
                   if any(int(x["id"]) == file_id for x in (co.get("files") or []) + (co.get("module_files") or []))),
                  None) if f else None
    if f is None:
        raise Refused("That file is not in your latest Canvas listing.")
    if key != _file_key(f):
        raise Refused("That file has changed on Canvas since; the next sync sends it again.")
    with student_scope(engine, sid) as c:
        c.execute(text(
            "INSERT INTO extension_files (student_id, canvas_file_id, file_key, canvas_course_id, data) "
            "VALUES (:s, :f, :k, :co, :d) ON CONFLICT (student_id, canvas_file_id, file_key) DO UPDATE "
            "SET data = EXCLUDED.data, received_at = now(), canvas_course_id = EXCLUDED.canvas_course_id"),
            {"s": sid, "f": file_id, "k": key, "co": course, "d": data})


def uses_extension(engine: Engine, sid: uuid.UUID) -> bool:
    """Linked by the extension: a listing on file and no token."""
    with student_scope(engine, sid) as c:
        return bool(c.execute(text(
            "SELECT EXISTS (SELECT 1 FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e) "
            "AND NOT EXISTS (SELECT 1 FROM student_secrets WHERE student_id = :s AND canvas_token IS NOT NULL)"),
            {"s": sid, "e": SYNC_ENDPOINT}).scalar())


def syllabus_from_private(engine: Engine, sid: uuid.UUID, course_id: uuid.UUID) -> tuple[str, dict] | None:
    """The student's own extension material that reads most like a syllabus: the search the token path
    makes of pooled material, made of theirs alone (Codex pass 9)."""
    from studybuddy_server import extraction
    lo, hi = extraction.SYLLABUS_TEXT_RANGE
    with student_scope(engine, sid) as c:
        rows = c.execute(text(
            # Its posting date ranks it as the pooled row's Canvas date does; the newest first on a tie (Codex pass 10).
            "SELECT canvas_file_id, filename, posted_on::timestamptz AS canvas_updated_at, text FROM extension_files "
            "WHERE student_id = :s AND course_id = :c AND text IS NOT NULL AND length(text) BETWEEN :lo AND :hi "
            "ORDER BY posted_on DESC NULLS LAST, received_at DESC"),
            {"s": sid, "c": course_id, "lo": lo, "hi": hi}).all()
    return extraction.best_syllabus(rows)


def private_text(engine: Engine, sid: uuid.UUID, file_id: int, key: str) -> str | None:
    with student_scope(engine, sid) as c:
        return c.execute(text(
            "SELECT text FROM extension_files WHERE student_id = :s AND canvas_file_id = :f AND file_key = :k"),
            {"s": sid, "f": file_id, "k": key}).scalar()


def keep_text(engine: Engine, sid: uuid.UUID, course_id: uuid.UUID, f: dict, key: str, body: str,
              kind: str, posted: str | None) -> None:
    """A file's text, with what the mock exams read beside the pooled rows."""
    with student_scope(engine, sid) as c:
        c.execute(text(
            "UPDATE extension_files SET text = :t, course_id = :c, filename = :n, kind = :kd, posted_on = :p "
            "WHERE student_id = :s AND canvas_file_id = :f AND file_key = :k"),
            {"s": sid, "f": int(f["id"]), "k": key, "t": body, "c": course_id,
             "n": f.get("display_name") or f.get("filename") or str(f["id"]), "kd": kind, "p": posted})


class _Response:
    def __init__(self, data: bytes):
        self.content = data

    def raise_for_status(self) -> None:
        return None

    def iter_content(self, n: int):
        return (self.content[i:i + n] for i in range(0, len(self.content), n))

    def close(self) -> None:
        return None


class _Session:
    """`requests.Session.get` for a file the extension sent; any other URL is
    a failed download, which the night already handles."""

    def __init__(self, engine: Engine, sid: uuid.UUID, by_url: dict[str, dict]):
        self.engine, self.sid, self.by_url = engine, sid, by_url

    def get(self, url: str, timeout: float = 60, stream: bool = False) -> _Response:
        f = self.by_url.get(url)
        if f is None:
            raise NotSent("not sent by the extension")
        with student_scope(self.engine, self.sid) as c:
            data = c.execute(text(
                "SELECT data FROM extension_files WHERE student_id = :s AND canvas_file_id = :f AND file_key = :k"),
                {"s": self.sid, "f": int(f["id"]), "k": _file_key(f)}).scalar()
        if data is None:
            raise NotSent("not sent by the extension")
        return _Response(bytes(data))


class ReplayClient:
    """The CanvasClient surface the night uses, answered from the student's
    latest listing. `private` tells the night that what it reads here is the
    student's own and must not be pooled."""

    private = True

    def __init__(self, engine: Engine, sid: uuid.UUID):
        listing = _listing(engine, sid)
        if listing is None:
            raise Refused("No Canvas listing from the extension yet.")
        with student_scope(engine, sid) as c:
            origin = c.execute(text(
                "SELECT u.canvas_origin FROM students s JOIN universities u ON u.id = s.university_id "
                "WHERE s.id = :s"), {"s": sid}).scalar_one()
        self.student_id = sid
        self.settings = SimpleNamespace(licence_canvas_id=str(listing["user_id"]), canvas_base_url=origin)
        self._courses = {str(co["course"]["id"]): co for co in listing["courses"]}
        self._files = _files_of(listing)
        # A course-scoped file is answered from that course alone (Codex pass 4): its listing, then the files
        # remembered under it that the latest listing no longer names, unless Canvas locked them today.
        self._by_course = {cid: {int(f["id"]): f for f in (co.get("files") or []) + (co.get("module_files") or [])}
                           for cid, co in self._courses.items()}
        self._locked = {cid: set(co.get("locked") or []) for cid, co in self._courses.items()}
        for cid, files in _remembered(engine, sid).items():
            for f in files:
                if int(f["id"]) not in self._locked.get(str(cid), ()):
                    self._by_course.setdefault(str(cid), {}).setdefault(int(f["id"]), f)
        every = [f for files in self._by_course.values() for f in files.values()]
        self.session = _Session(engine, sid, {f["url"]: f for f in every if f.get("url")})

    def _course(self, cid: str) -> dict:
        return self._courses[str(cid)]

    def all_enrolled_courses(self) -> list[dict]:
        return [co["course"] for co in self._courses.values()]

    def files(self, cid: str) -> list[dict]:
        got = self._course(cid).get("files")
        if got is None:
            raise CanvasPermissionError("the Files tab is denied in this course")
        return got

    def modules(self, cid: str) -> list[dict]:
        got = self._course(cid).get("modules")
        if got is None:
            raise CanvasPermissionError("modules were not readable")
        return got

    def assignments(self, cid: str) -> list[dict]:
        got = self._course(cid).get("assignments")
        if got is None:
            raise CanvasPermissionError("assignments were not readable")
        return got

    def assignment_groups(self, cid: str) -> list[dict]:
        got = self._course(cid).get("assignment_groups")
        if got is None:
            raise CanvasPermissionError("assignment groups were not readable")
        return got

    def course_settings(self, cid: str) -> dict:
        got = self._course(cid).get("settings")
        if got is None:
            raise CanvasPermissionError("course settings were not readable")
        return got

    def paginate(self, path: str, **params: str):
        m = re.fullmatch(r"/api/v1/courses/(\d+)/grading_standards", path)
        got = self._courses.get(m.group(1), {}).get("grading_standards") if m else None
        if got is None:
            raise CanvasPermissionError(f"{path} is not in the extension's listing")
        return iter(got)

    def announcements(self, cids: list[str], start_date: str | None = None) -> list[dict]:
        got = self._course(cids[0]).get("announcements")
        if got is None:
            raise CanvasPermissionError("announcements were not readable")
        return got

    def get(self, path: str, **params: str) -> dict:
        course = re.fullmatch(r"/api/v1/courses/(\d+)", path)
        if course and course.group(1) in self._courses:
            return self._courses[course.group(1)]["course"]     # carries syllabus_body when the extension asked
        scoped = re.fullmatch(r"/api/v1/courses/(\d+)/files/(\d+)", path)
        if scoped:
            f = self._by_course.get(scoped.group(1), {}).get(int(scoped.group(2)))
            if f is not None:                # a listed file wins over a contradictory lock (Codex pass 5)
                return f
            if int(scoped.group(2)) in self._locked.get(scoped.group(1), ()):
                raise CanvasPermissionError(f"{path} was locked when the extension asked")
            raise CanvasNotFoundError(f"{path} is not in the extension's listing")
        m = re.search(r"/files/(\d+)$", path)
        f = self._files.get(int(m.group(1))) if m else None
        if f is None:
            raise CanvasNotFoundError(f"{path} is not in the extension's listing")
        return f

