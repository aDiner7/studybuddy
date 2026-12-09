"""The Upload page's server side (00-inbox/2026-09-30-add-page-plan.md, slice 1).

A student hands StudyBuddy files or a pasted transcript. Each is read to text and
kept as a pending row with StudyBuddy's guess of what it is, which class and which
day; nothing is filed until the student has checked the guess. Filing a
lecture goes through the paste path (`helper.paste`), a syllabus through the
one Settings already had (`extraction.store_uploaded_syllabus`), an
assignment straight into a homework item (00-inbox/2026-11-03-code-project-
homework-spec.md, slice 1). Slides,
photos and audio are refused with a line saying why: they need storage this
slice does not have.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from datetime import date, datetime, time as clock, timezone
from typing import Any

from sqlalchemy import Connection, Engine, text

from studybuddy.dashboard import display_name
from studybuddy.deadlines import bare_code, due_local
from studybuddy.extract.syllabus import BusyError, extract_text
from studybuddy.transcribe import real_words
from studybuddy_server import campus, extraction, helper, jobs, starter
from studybuddy_server.db import student_scope
from studybuddy_server.textsafe import clean_text

MAX_BYTES = 25_000_000         # one file; /upload alone takes a body this large (app.UPLOAD_MAX_BODY)
MAX_FILES = 10
DOC_SECONDS = 10.0             # one document's read, in its child process: a long deck takes seconds
REQUEST_SECONDS = 25.0         # every document of one upload together; past it the rest are refused
MIN_WORDS = 40                                     # the Settings form's floor for a syllabus
MAX_CHARS = 400_000            # what one notes item carries (staging.ITEM_TEXT_CAP), and the paste box's ceiling
KINDS = {"lecture": "Lecture", "syllabus": "Syllabus", "material": "Slides or reading", "assignment": "Assignment",
         "starter": "Starter code"}
SHORT = {"lecture": "Lecture", "syllabus": "Syllabus", "material": "Slides",      # the list and a phone's one line
         "assignment": "Assignment", "starter": "Starter code"}

REFUSED = {
    "audio": "StudyBuddy does not take audio. Paste the transcript your recorder made of it.",
    "photo": "StudyBuddy does not take photos yet.",
    "big": "That file is over 25 MB.",
    "unreadable": "StudyBuddy could not read that file. PDF, Word, PowerPoint, Excel, text and Zoom captions work.",
    "thin": "There is too little text in that file to read.",
    "slow": "StudyBuddy ran out of time reading that one. Upload it by itself.",
    "wait": "StudyBuddy was busy reading another upload. Try that one again in a moment.",
    "short": "That looks too short for a lecture. It needs the whole transcript.",
    "long": "That is longer than any lecture. One lecture at a time.",
    "split": "That is too long for one set of notes. Split it and upload the parts.",
    "many": "Ten files at a time. The rest were left out.",
    "course": "Pick one of your classes.",
    "date": "That date did not read. Pick it again.",
    "twice": "Two of your classes share that code, so StudyBuddy cannot tell them apart. Tell me through Feedback.",
    "have": "That class already has its syllabus.",
    "twin": "Those words are already filed under another class. Use Change on that one instead.",
    "due": "Pick the date it is due.",
    "off": "Your agent is off for that class. Turn it on in Settings, then file this again.",
    "alone": "Starter code is filed with its assignment: file it together with one assignment for the same class.",
    "code": "A zip or code file is filed as Starter code, and only one is.",
}

_AUDIO = (".m4a", ".mp3", ".wav", ".aiff", ".aif", ".caf", ".mp4", ".mov", ".ogg", ".flac", ".aac")
_IMAGE = (b"\xff\xd8\xff", b"\x89PNG", b"GIF8")
_LECTURE_NAME = re.compile(r"record|transcript|memo|otter|zoom", re.I)     # not "lecture": decks are named Lecture 5
_CUE = re.compile(r"^\s*[\d:.,]+\s+-->\s+[\d:.,]+")
_TAG = re.compile(r"<[^>]{1,40}>")
# An assignment by its name, or by a due line and something to hand in near the top of its text.
_ASSIGNMENT_NAME = re.compile(r"(?<![A-Za-z])(hw|homework|assignment|pset|problem[ _-]?set|project)(?![A-Za-z])", re.I)
_DUE = re.compile(r"\bdue\b[^\n]{0,40}?\d", re.I)
_HAND_IN = re.compile(r"\b(submit|turn in|hand in|upload your)\b", re.I)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_DUE_WORDS = re.compile(r"\bdue\b[^\n]{0,30}?\b(" + "|".join(_MONTHS) + r")[a-z]*\.?\s+(\d{1,2})\b", re.I)
_DUE_SLASH = re.compile(r"\bdue\b[^\n]{0,30}?\b(\d{1,2})/(\d{1,2})\b", re.I)
# What only code says: a source file's name, a language, a compiler. Not "function" or "method", which an
# essay uses too (Codex, 2026-11-03).
_CODE = re.compile(r"\w\.(py|java|cpp|js|ts|go|rs|rb|kt|swift)\b|(?<![\w+])(python|java|c\+\+|javascript|typescript|"
                   r"golang|rust|compile[sd]?|compiler|#include|int main\(|def \w+\(|public static)(?![\w+])", re.I)


class Refused(ValueError):
    """A file StudyBuddy will not take; `code` is a key of REFUSED."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def sniff(name: str, data: bytes) -> str:
    """What the bytes are, whatever the name says: pdf, docx, pptx, xlsx, text, photo, audio or other."""
    head = data[:16]
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(_IMAGE) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP") or head[4:12] in (
            b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypheif"):
        return "photo"
    if head[:3] == b"ID3" or head[4:8] == b"ftyp" or (head[:4] == b"RIFF" and head[8:12] == b"WAVE") or head[:4] in (
            b"OggS", b"fLaC") or name.lower().endswith(_AUDIO):
        return "audio"
    if head.startswith(b"PK"):
        ending = name.lower().rsplit(".", 1)[-1]          # the three are all zips; the name says which
        return ending if ending in ("docx", "pptx", "xlsx") else "other"
    if head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "text"                      # UTF-16 with its mark: Word on Windows saves .txt this way
    if b"\x00" in data[:4096]:
        return "other"
    return "text"


def captions(body: str) -> str:
    """The words of a .vtt or .srt file: the header, cue numbers, timings and
    voice tags dropped. Text with no timing line comes back as it was."""
    lines = [line.strip() for line in body.splitlines()]
    if not any(_CUE.match(line) for line in lines):
        return body
    kept = []
    for i, line in enumerate(lines):
        # A cue's number is a line of digits with the timing under it; a year said aloud is not.
        numbered = line.isdigit() and i + 1 < len(lines) and _CUE.match(lines[i + 1])
        if (not line or numbered or _CUE.match(line) or line.startswith("WEBVTT")
                or line == "NOTE" or line.startswith("NOTE ")):
            continue
        kept.append(_TAG.sub("", line))
    return "\n".join(kept)


def read(name: str, data: bytes, seconds: float = DOC_SECONDS, space_width: float | None = None) -> tuple[str, bool]:
    """The file's text, and whether it was plain text or captions rather
    than a document: a transcript, unless its name says syllabus."""
    if len(data) > MAX_BYTES:
        raise Refused("big")
    what = sniff(name, data)
    if what in ("audio", "photo"):
        raise Refused(what)
    if what == "other":
        raise Refused("unreadable")
    if what != "text" and seconds <= 0:
        raise Refused("slow")
    try:
        if what == "text":
            if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                raw = data.decode("utf-16")
            else:
                try:
                    raw = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    raw = data.decode("cp1252", "replace")      # Notepad's default, as the Settings form read it
            if raw.lstrip().startswith("{\\rtf"):
                raise Refused("unreadable")           # TextEdit's default: control words, not a transcript
            raw = captions(raw)
        else:
            # extract_text picks its reader by the name's ending; an upload is read in a bounded child process.
            raw = extract_text(f"upload.{what}", data, untrusted=True, seconds=seconds,
                               **({} if space_width is None else {"space_width": space_width}))
    except BusyError as exc:
        raise Refused("wait" if exc.turn else "slow")
    except Refused:
        raise
    except Exception:                                      # noqa: BLE001 - any unreadable file reads the same
        raise Refused("unreadable")
    return clean_text(raw).strip(), what == "text"


def _courses(c: Connection, sid: uuid.UUID) -> tuple[dict[str, str], dict[str, uuid.UUID]]:
    """The student's current classes, by bare code: the name the page shows, and the course's id."""
    rows = c.execute(text(
        "SELECT co.id, co.code, co.name FROM enrolments e JOIN courses co ON co.id = e.course_id "
        "WHERE e.student_id = :s AND e.active AND NOT e.dropped"), {"s": sid}).all()
    return ({bare_code(r.code or "").upper(): display_name(r.name, bare_code(r.code or "")) for r in rows if r.code},
            {bare_code(r.code or "").upper(): r.id for r in rows if r.code})


def last_class(engine: Engine, sid: uuid.UUID, now: datetime) -> str:
    """The class that ended last today, as a bare code, or '' before any has:
    the paste box's rule (2026-09-29)."""
    ended = [e for e in helper._sessions(engine, sid, now.date()) if e.start.date() == now.date() and e.end <= now]
    return bare_code(max(ended, key=lambda e: e.end).summary.split(" — ")[0].strip()).upper() if ended else ""


def guess_kind(name: str, body: str, sure_lecture: bool) -> str:
    """A document that says what a syllabus says about itself
    (extraction.SYLLABUS_MARKERS) is one; any other document is the
    student's material, slides or a reading. A paste, a text file, captions,
    or a file named like a recording is a lecture whatever words it uses: the
    first lecture of a term walks through the syllabus (review, 2026-09-30)."""
    if "syllab" in name.lower():
        return "syllabus"
    if sure_lecture or _LECTURE_NAME.search(name):
        return "lecture"
    low = body.lower()
    marks = sum(1 for m in extraction.SYLLABUS_MARKERS if m in low)
    if marks >= extraction.SYLLABUS_MARKS:
        return "syllabus"
    top = body[:4000]
    if _ASSIGNMENT_NAME.search(name) or (_DUE.search(top) and _HAND_IN.search(top)):
        return "assignment"
    return "material"


def due_guess(body: str, today: date) -> date | None:
    """The date a "Due: November 12" or "due 11/12" line names, in the year
    that puts it on or after today. None when there is no such line."""
    top = body[:4000]
    found = _DUE_WORDS.search(top)
    if found:
        month, day = _MONTHS.index(found.group(1).lower()[:3]) + 1, int(found.group(2))
    elif found := _DUE_SLASH.search(top):
        month, day = int(found.group(1)), int(found.group(2))
    else:
        return None
    for year in (today.year, today.year + 1):
        try:
            on = date(year, month, day)
        except ValueError:
            return None
        if on >= today:
            return on
    return None


def code_format(body: str) -> str:
    """The brief's format for an uploaded assignment: a project when it is code (one file or many, the agent
    hands in what it asks for), else a document."""
    return "project" if _CODE.search(body) else "doc"


def named_class(where: str, courses: dict[str, str], by_name: bool) -> str:
    """The one class `where` names by its code ("PHY 1021", "PHY-1021",
    "phy1021") or, for a document, by its name. '' when none or two."""
    found = set()
    for code, name in courses.items():
        subject, _, number = code.partition("-")
        # Not \b: an underscore is a word character, and files are named PHY_1021_lecture3.
        if number and re.search(rf"(?<![A-Za-z0-9]){re.escape(subject)}[\s_-]?{re.escape(number)}(?![A-Za-z0-9])",
                                where, re.I):
            found.add(code)
        elif by_name and len(name) >= 6 and name.lower() in where.lower():
            found.add(code)
    return found.pop() if len(found) == 1 else ""


def guess(name: str, body: str, sure_lecture: bool, courses: dict[str, str], last: str,
          today: date, code: bool = False) -> tuple[str, str, date | None, str]:
    """(kind, course code or '', day, why): only what the code already
    knows. A lecture goes to the class its filename names, else the class
    that ended last today; a syllabus to the class its text names."""
    kind = "starter" if code else guess_kind(name, body, sure_lecture)
    if kind == "starter":
        files = (starter.from_upload_text(body) or ([], []))[0]
        code = named_class(name + "\n" + "\n".join(f["path"] for f in files), courses, by_name=False)
        where = f" It names {courses[code]}." if code else ""
        return kind, code, None, f"{len(files)} file{'s' if len(files) != 1 else ''} of code.{where} File it with its assignment."
    words = f"{real_words(body):,} words."
    if kind == "lecture":
        code = named_class(name, courses, by_name=False)
        if code:
            return kind, code, today, f"{words} Its name says {courses[code]}."
        if last in courses:
            return kind, last, today, f"{words} {courses[last]} was your last class today."
        return kind, "", today, f"{words} StudyBuddy could not tell which class."
    code = named_class(name + "\n" + body[:6000], courses, by_name=True)
    if kind == "assignment":
        where = f" It names {courses[code]}." if code else " StudyBuddy could not tell which class."
        return kind, code, due_guess(body, today), f"{words} Reads like an assignment.{where}"
    if kind == "material":
        return kind, code, None, f"{words} It names {courses[code]}." if code else f"{words} StudyBuddy could not tell which class."
    if code:
        return kind, code, None, f"Reads like a syllabus and names {courses[code]}."
    return kind, "", None, "Reads like a syllabus. StudyBuddy could not tell which class."


def title(filename: str) -> str:
    """What a deck or a reading is called on the page and in its note: its
    name without the ending, underscores and hyphens as spaces."""
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    return re.sub(r"\s+", " ", re.sub(r"[_-]+", " ", stem)).strip()[:80] or "Upload"


def material_hash(body: str) -> str:
    """A material's source hash. Marked, so the same words filed as a lecture
    are a different note: work_items is unique on (student, kind, source_hash)."""
    return hashlib.sha256(("material:" + clean_text(body).strip()).encode()).hexdigest()


def take(engine: Engine, sid: uuid.UUID, now: datetime, files: list[tuple[str, Any]], pasted: str) -> None:
    """Post 1: read each file, guess, and hold it for the student's check.
    Nothing reaches `recordings` or `course_materials` here. A file is its
    bytes or something to read them from: the route hands over the spooled
    upload, so one 25 MB file is in memory at a time, not ten."""
    entries: list[tuple[str, str | None, bool, str]] = []      # name, text, sure it is a lecture, refusal
    code: set[int] = set()                                       # entries read as starter code, by place
    deadline = time.monotonic() + REQUEST_SECONDS
    for name, data in files[:MAX_FILES]:
        name = clean_text(name).strip() or "file"
        if not isinstance(data, bytes):
            data = data.read(MAX_BYTES + 1)
        try:
            if starter.is_code_upload(name):
                # Starter code (slice 3): its files held as text until it is filed with its assignment.
                if len(data) > starter.MAX_ZIP_BYTES:
                    raise Refused("big")
                if time.monotonic() >= deadline:      # one upload's time, whatever its files are (train 31 review)
                    raise Refused("slow")
                kit, left_out = starter.read(name, data)      # not `files`: that is this upload's batch
                if not kit:
                    raise Refused("unreadable")
                code.add(len(entries))
                entries.append((name, starter.as_upload_text(starter.fit(kit, left_out), left_out), False, ""))
                continue
            body, plain = read(name, data, min(DOC_SECONDS, deadline - time.monotonic()))
            if real_words(body) < MIN_WORDS:
                raise Refused("thin")
            if len(body) > MAX_CHARS:
                raise Refused("long" if plain else "split")
            entries.append((name, body, plain, ""))
        except Refused as exc:
            entries.append((name, None, False, exc.code))
    if len(files) > MAX_FILES:
        entries.append((f"{len(files) - MAX_FILES} more", None, False, "many"))
    if pasted.strip():
        body = clean_text(pasted).strip()
        try:
            helper.check_text(body)
            entries.append(("Pasted transcript", body, True, ""))
        except helper.Refused as exc:
            entries.append(("Pasted transcript", None, False, exc.code))
    if not entries:
        return
    last = last_class(engine, sid, now) if any(body is not None for _, body, _, _ in entries) else ""
    with student_scope(engine, sid) as c:
        courses, ids = _courses(c, sid)
        # A refusal is said once: the last batch's go when a new one arrives.
        c.execute(text("DELETE FROM uploads WHERE student_id = :s AND state = 'refused'"), {"s": sid})
        for at, (name, body, sure, no) in enumerate(entries):
            row: dict[str, Any] = {"s": sid, "n": (name or "file")[:200], "st": "refused", "k": None, "c": None,
                                   "d": None, "w": REFUSED.get(no, ""), "words": 0, "t": None}
            if body is not None:
                kind, cls, day, why = guess(name, body, sure, courses, last, now.date(), code=at in code)
                row.update(st="pending", k=kind, c=ids.get(cls), d=day, w=why, words=real_words(body), t=body)
            c.execute(text(
                "INSERT INTO uploads (student_id, filename, state, kind, course_id, day, why, words, text) "
                "VALUES (:s, :n, :st, :k, :c, :d, :w, :words, :t)"), row)


def _file_syllabus(engine: Engine, sid: uuid.UUID, code: str, filename: str, body: str) -> uuid.UUID:
    """The Settings route's rule (2026-09-15): the student's own class, and
    only one that has no syllabus read yet."""
    if code not in helper.course_codes(engine, sid):
        raise Refused("course")
    try:
        course_id = helper.course_id(engine, sid, code)
    except helper.Ambiguous:
        raise Refused("twice")
    with student_scope(engine, sid) as c:
        read_already = c.execute(text(
            f"SELECT {extraction.READING_ID} FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "WHERE e.student_id = :s AND co.id = :c"), {"s": sid, "c": course_id}).scalar()
    if read_already is not None:
        raise Refused("have")
    extraction.store_uploaded_syllabus(engine, course_id, filename, body)
    jobs.request_now(engine, sid)
    return course_id


def _file_material(engine: Engine, sid: uuid.UUID, code: str, upload_id: uuid.UUID, body: str) -> None:
    """A deck or a reading stays in the student's own row, with its text:
    never `recordings` (a lecture, which mock exams and the week lean on) and
    never `course_materials` (the whole section's). The night stages a note
    from it. The same file again under the same class is the one already there."""
    if code not in helper.course_codes(engine, sid):
        raise Refused("course")
    try:
        course_id = helper.course_id(engine, sid, code)
    except helper.Ambiguous:
        raise Refused("twice")
    digest = material_hash(body)
    with student_scope(engine, sid) as c:
        there = c.execute(text("SELECT course_id FROM uploads WHERE student_id = :s AND state = 'filed' "
                               "AND kind = 'material' AND content_hash = :h AND id <> :i"),
                          {"s": sid, "h": digest, "i": upload_id}).scalar()
        if there is not None and there != course_id:
            raise Refused("twin")          # one text, one note: under a second class it would wait for ever
        if there is not None:
            c.execute(text("DELETE FROM uploads WHERE id = :i AND student_id = :s"), {"i": upload_id, "s": sid})
        else:
            c.execute(text("UPDATE uploads SET state = 'filed', kind = 'material', course_id = :c, day = NULL, "
                           "content_hash = :h WHERE id = :i AND student_id = :s"),
                      {"c": course_id, "h": digest, "i": upload_id, "s": sid})


def assignment_hash(body: str) -> str:
    """An uploaded assignment's source hash: one text, one homework item."""
    return hashlib.sha256(("assignment:" + clean_text(body).strip()).encode()).hexdigest()


def _file_assignment(engine: Engine, sid: uuid.UUID, code: str, upload_id: uuid.UUID, filename: str,
                     body: str, day: str) -> tuple[uuid.UUID, str] | None:
    """A homework item from the student's own PDF, due at the end of the day
    they picked on campus, with its text as the brief's one reading. Only a
    class the student has their agent working on (staging.FINN_ON): an
    upload does not get round the switch. The upload keeps its class, due
    date and hash, and gives its text to the brief. Returns the class and
    the item's hash, for starter code filed with it; None when the upload
    was already gone."""
    from studybuddy_server.staging import FINN_ON, READINGS_CAP     # staging imports this module
    try:
        due = date.fromisoformat(day)
    except ValueError:
        raise Refused("due")
    if code not in helper.course_codes(engine, sid):
        raise Refused("course")
    try:
        course_id = helper.course_id(engine, sid, code)
    except helper.Ambiguous:
        raise Refused("twice")
    zone = campus.tz(engine, sid)
    due_at = datetime.combine(due, clock(23, 59), zone).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = assignment_hash(body)
    with student_scope(engine, sid) as c:
        # One filing of a text at a time (Codex P1, 2026-11-03): two at once both found no twin.
        _lock_assignment(c, sid, digest)
        # This upload, still held: a request that read it before another filed it, or before the student
        # removed it, finds it gone and creates nothing (Codex P1, pass 2).
        if c.execute(text("SELECT 1 FROM uploads WHERE id = :i AND student_id = :s AND state = 'pending' FOR UPDATE"),
                     {"i": upload_id, "s": sid}).first() is None:
            return
        owner = c.execute(text("SELECT course_id FROM work_items WHERE student_id = :s AND kind = 'homework' "
                               "AND source_hash = :h"), {"s": sid, "h": digest}).scalar()
        if owner is not None and owner != course_id:
            raise Refused("twin")      # the item is the class's that filed it first, whatever upload row is left
        there = c.execute(text("SELECT course_id FROM uploads WHERE student_id = :s AND state = 'filed' "
                               "AND kind = 'assignment' AND content_hash = :h AND id <> :i"),
                          {"s": sid, "h": digest, "i": upload_id}).scalar()
        if there is not None and there != course_id:
            raise Refused("twin")
        if not c.execute(text(f"SELECT {FINN_ON}"), {"s": sid, "c": course_id}).scalar():
            raise Refused("off")
        if there is not None:      # filed already: this copy goes, and the one left takes the date now picked
            c.execute(text("DELETE FROM uploads WHERE id = :i AND student_id = :s"), {"i": upload_id, "s": sid})
            c.execute(text("UPDATE uploads SET day = :d WHERE student_id = :s AND state = 'filed' AND kind = 'assignment' "
                           "AND content_hash = :h"), {"d": due, "s": sid, "h": digest})
        full = c.execute(text("SELECT code FROM courses WHERE id = :c"), {"c": course_id}).scalar_one()
        brief = {"course": full, "assignment": title(filename), "due_at": due_at, "due_local": due_local(due_at, zone),
                 "points": None, "format": code_format(body), "prompt_html": "",
                 "readings": [{"filename": filename, "text": body[:READINGS_CAP]}], "from_upload": True}
        # The same text filed again (a draft kept it past a Remove) is that item, due when the student now says.
        c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                       "VALUES (:s, 'homework', :c, :h, :t, :b) ON CONFLICT (student_id, kind, source_hash) DO UPDATE "
                       "SET brief = work_items.brief || jsonb_build_object('due_at', CAST(:due AS text), "
                       "'due_local', CAST(:local AS text))"),
                  {"s": sid, "c": course_id, "h": digest, "t": f"{full}: {title(filename)}", "b": json.dumps(brief),
                   "due": due_at, "local": brief["due_local"]})
        c.execute(text("UPDATE uploads SET state = 'filed', kind = 'assignment', course_id = :c, day = :d, "
                       "content_hash = :h, text = NULL WHERE id = :i AND student_id = :s"),
                  {"c": course_id, "d": due, "h": digest, "i": upload_id, "s": sid})
    return course_id, digest


def _file_starter(engine: Engine, sid: uuid.UUID, code: str, upload_id: uuid.UUID, body: str,
                  filed: list[tuple[uuid.UUID, str]]) -> None:
    """Starter code onto the one assignment filed in the same post under its class: its files become the brief's
    `starter`, what was left out joins `readings_missing`, and the held row goes, since the brief now holds it."""
    if starter.from_upload_text(body) is None:
        raise Refused("code")
    if code not in helper.course_codes(engine, sid):
        raise Refused("course")
    try:
        course_id = helper.course_id(engine, sid, code)
    except helper.Ambiguous:
        raise Refused("twice")
    mine = [digest for course, digest in filed if course == course_id]
    if len(mine) != 1:
        raise Refused("alone")
    with student_scope(engine, sid) as c:
        _lock_assignment(c, sid, mine[0])          # as filing and removal take it: the item cannot go mid-way
        # The row as it is now, held: one filed or dropped since this post read it is not attached (Codex, pass 2).
        now = c.execute(text("SELECT text FROM uploads WHERE id = :i AND student_id = :s AND state = 'pending' "
                             "AND kind = 'starter' FOR UPDATE"), {"i": upload_id, "s": sid}).scalar()
        held = starter.from_upload_text(now)
        if held is None:
            return
        files, notes = held
        brief = c.execute(text("SELECT brief FROM work_items WHERE student_id = :s AND kind = 'homework' "
                               "AND source_hash = :h"), {"s": sid, "h": mine[0]}).scalar()
        if brief is None:
            raise Refused("alone")                  # removed between the two filings
        # Added to what is there, a second file beside the first (Codex P2, 2026-11-03), whole files to the cap.
        missing = list(brief.get("readings_missing") or []) + notes
        files = starter.fit(list(brief.get("starter") or []) + files, missing)
        missing = starter.bound(missing)          # nine zips filed together still make a short list (Codex, pass 4)
        # Starter code is the surest sign the work is code: an assignment read as writing becomes a project, so its
        # brief says how to use the starter (train 31 review).
        c.execute(text("UPDATE work_items SET brief = brief || jsonb_build_object('starter', CAST(:f AS jsonb), "
                       "'readings_missing', CAST(:n AS jsonb), 'format', CASE WHEN brief->>'format' IN "
                       "('project', 'source') THEN brief->>'format' ELSE 'project' END) "
                       "WHERE student_id = :s AND kind = 'homework' AND source_hash = :h"),
                  {"f": json.dumps(files), "n": json.dumps(missing), "s": sid, "h": mine[0]})
        c.execute(text("DELETE FROM uploads WHERE id = :i AND student_id = :s"), {"i": upload_id, "s": sid})


def file(engine: Engine, sid: uuid.UUID, form: dict[str, Any]) -> int:
    """Post 2: file every held row the form names a class for, as the kind,
    class and day the student left on it. A row with no class stays held, and
    so does one that cannot be filed as asked: it keeps its text and says
    why, so the student changes the answer, not the upload. Returns how many
    were filed."""
    with student_scope(engine, sid) as c:
        held = c.execute(text(
            "SELECT id, filename, kind, text FROM uploads WHERE student_id = :s AND state = 'pending' "
            "AND created_at > now() - interval '1 day' ORDER BY created_at"), {"s": sid}).all()
    filed = 0
    assignments: list[tuple[uuid.UUID, str]] = []      # filed in this post: what starter code may join
    # Starter code last, so the assignment it belongs to is filed first whatever order they were uploaded in.
    held = sorted(held, key=lambda r: str(form.get(f"kind-{r.id}") or "") == "starter")
    for row in held:
        kind, course = str(form.get(f"kind-{row.id}") or ""), str(form.get(f"course-{row.id}") or "")
        if kind not in KINDS or not course:
            continue
        code = bare_code(course).upper()
        try:
            if (kind == "starter") != (row.kind == "starter"):
                raise Refused("code")           # what StudyBuddy read as code is only ever starter code, and a document never is
            if kind == "starter":
                _file_starter(engine, sid, code, row.id, row.text, assignments)
            elif kind == "lecture":
                # The same words under two classes can only ever get one note (work_items is
                # unique on the text), so the second copy would wait for ever (review, 2026-09-30).
                body_hash = hashlib.sha256(clean_text(row.text).strip().encode()).hexdigest()
                with student_scope(engine, sid) as c:
                    elsewhere = c.execute(text(
                        "SELECT 1 FROM recordings r JOIN courses co ON co.id = r.course_id WHERE r.student_id = :s "
                        "AND r.content_hash = :h AND upper(split_part(co.code, '-', 1) || '-' || split_part(co.code, '-', 2)) <> :c"),
                        {"s": sid, "h": body_hash, "c": code}).first()
                if elsewhere:
                    raise Refused("twin")
                try:
                    helper.paste(engine, sid, code, str(form.get(f"day-{row.id}") or ""), row.text, row.filename)
                except helper.Refused as exc:
                    raise Refused(exc.code)
                with student_scope(engine, sid) as c:
                    c.execute(text("DELETE FROM uploads WHERE id = :i AND student_id = :s"), {"i": row.id, "s": sid})
            elif kind == "material":
                _file_material(engine, sid, code, row.id, row.text)
            elif kind == "assignment":
                if done := _file_assignment(engine, sid, code, row.id, row.filename, row.text,
                                            str(form.get(f"day-{row.id}") or "")):
                    assignments.append(done)
            else:
                course_id = _file_syllabus(engine, sid, code, row.filename, row.text)
                with student_scope(engine, sid) as c:
                    c.execute(text("UPDATE uploads SET state = 'filed', kind = 'syllabus', course_id = :c, day = NULL, "
                                   "text = NULL WHERE id = :i AND student_id = :s"),
                              {"c": course_id, "i": row.id, "s": sid})
            filed += 1
        except Refused as exc:
            with student_scope(engine, sid) as c:
                c.execute(text("UPDATE uploads SET why = :w WHERE id = :i AND student_id = :s"),
                          {"w": REFUSED[exc.code], "i": row.id, "s": sid})
    return filed


def drop(engine: Engine, sid: uuid.UUID, upload_id: str) -> None:
    """Leave one held or refused file out."""
    try:
        uid = uuid.UUID(upload_id)
    except ValueError:
        return
    with student_scope(engine, sid) as c:
        c.execute(text("DELETE FROM uploads WHERE id = :i AND student_id = :s AND state <> 'filed'"),
                  {"i": uid, "s": sid})


def _lock_assignment(c: Connection, sid: uuid.UUID, digest: str) -> None:
    """One filing or removal of a student's assignment text at a time (Codex P1, 2026-11-03): two at once
    each found no twin, and a removal between a filing's steps left an item with no upload to remove it by."""
    c.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('studybuddy.assignment:' || CAST(:s AS text) || :h, 0))"),
              {"s": sid, "h": digest})


def _remove_assignment(engine: Engine, sid: uuid.UUID, uid: uuid.UUID) -> bool:
    """A filed assignment, gone with its homework item, unless a draft was
    written for it: that stays with its item, as when Canvas says it was
    handed in (staging.stage_homework). False when it is no assignment."""
    with student_scope(engine, sid) as c:
        digest = c.execute(text("SELECT content_hash FROM uploads WHERE id = :i AND student_id = :s AND state = 'filed' "
                                "AND kind = 'assignment'"), {"i": uid, "s": sid}).scalar()
        if digest is None:
            return False
        _lock_assignment(c, sid, digest)          # after any filing of this text, never between its steps (Codex, pass 3)
        if c.execute(text("DELETE FROM uploads WHERE id = :i AND student_id = :s RETURNING id"),
                     {"i": uid, "s": sid}).first() is None:
            return True                            # a filing of the same text already took this row's place
        c.execute(text("DELETE FROM work_items w WHERE w.student_id = :s AND w.kind = 'homework' AND w.source_hash = :h "
                       "AND NOT EXISTS (SELECT 1 FROM submissions x WHERE x.item_id = w.id)"), {"s": sid, "h": digest})
    return True


def _change_material(engine: Engine, sid: uuid.UUID, uid: uuid.UUID, course: str, remove: bool) -> str:
    """A filed deck or reading: to another class, or gone, its note with it."""
    with student_scope(engine, sid) as c:
        row = c.execute(text("SELECT course_id, content_hash FROM uploads WHERE id = :i AND student_id = :s "
                             "AND state = 'filed' AND kind = 'material'"), {"i": uid, "s": sid}).first()
    if row is None:
        return "course"
    forget = text("DELETE FROM work_items WHERE student_id = :s AND kind = 'notes' AND source_hash = :h "
                  "AND course_id = :c")
    mine = {"s": sid, "h": row.content_hash, "c": row.course_id}
    if remove:
        with student_scope(engine, sid) as c:
            c.execute(text("DELETE FROM uploads WHERE id = :i AND student_id = :s"), {"i": uid, "s": sid})
            c.execute(forget, mine)
        return "removed"
    code = bare_code(course).upper()
    if code not in helper.course_codes(engine, sid):
        return "course"
    try:
        course_id = helper.course_id(engine, sid, code)
    except helper.Ambiguous:
        return "twice"
    except helper.Unplaced:
        return "course"
    if course_id == row.course_id:
        return "same"
    with student_scope(engine, sid) as c:
        c.execute(text("UPDATE uploads SET course_id = :c WHERE id = :i AND student_id = :s"),
                  {"c": course_id, "i": uid, "s": sid})
        c.execute(forget, mine)
    return "moved"


def change(engine: Engine, sid: uuid.UUID, recording_id: str, course: str, day: str, remove: bool,
           src: str = "recording") -> str:
    """Move a filed lecture to another class or day, or remove it. Either
    way the notes written from it go (decision 7): a lecture under the wrong
    class leaves a wrong note behind, and the next run writes it again from
    where the recording now is. `src` "upload" is a deck or a reading, which
    has a class and no day. Returns moved, removed, same, or a REFUSED key."""
    try:
        rid = uuid.UUID(recording_id)
    except ValueError:
        return "course"
    if src == "upload":
        if remove and _remove_assignment(engine, sid, rid):
            return "removed"
        return _change_material(engine, sid, rid, course, remove)
    with student_scope(engine, sid) as c:
        rec = c.execute(text("SELECT course_id, posted_on, content_hash FROM recordings "
                             "WHERE id = :i AND student_id = :s"), {"i": rid, "s": sid}).first()
    if rec is None:
        return "course"
    # Only the note written from THIS recording: the same words under another
    # class are that class's recording, and its note stays (review, 2026-09-30).
    forget = text("DELETE FROM work_items WHERE student_id = :s AND kind = 'notes' AND source_hash = :h "
                  "AND course_id = :c")
    mine = {"s": sid, "h": rec.content_hash, "c": rec.course_id}
    if remove:
        with student_scope(engine, sid) as c:
            c.execute(text("DELETE FROM recordings WHERE id = :i AND student_id = :s"), {"i": rid, "s": sid})
            c.execute(forget, mine)
        return "removed"
    code = bare_code(course).upper()
    try:
        on = date.fromisoformat(day)
    except ValueError:
        return "date"
    if code not in helper.course_codes(engine, sid):
        return "course"                    # a class that is over: the night stages nothing for it
    try:
        course_id = helper.course_id(engine, sid, code)
    except helper.Ambiguous:
        return "twice"
    except helper.Unplaced:
        return "course"
    if course_id == rec.course_id and on == rec.posted_on:
        return "same"
    with student_scope(engine, sid) as c:
        # The same words already under that class are one recording: this copy goes.
        twin = c.execute(text("SELECT 1 FROM recordings WHERE student_id = :s AND course_id = :c "
                              "AND content_hash = :h AND id <> :i"),
                         {"s": sid, "c": course_id, "h": rec.content_hash, "i": rid}).first()
        if twin:
            c.execute(text("DELETE FROM recordings WHERE id = :i AND student_id = :s"), {"i": rid, "s": sid})
        else:
            c.execute(text("UPDATE recordings SET course_id = :c, posted_on = :d WHERE id = :i AND student_id = :s"),
                      {"c": course_id, "d": on, "i": rid, "s": sid})
        c.execute(forget, mine)
    return "moved"


def listing(c: Connection, sid: uuid.UUID) -> list[dict]:
    """What the page shows, in one statement: the files held for a check or
    refused today, the syllabi and material filed here, and every lecture the
    student has (pasted, uploaded or sent by the shortcut), each lecture and
    material with its note if one was written. Newest first."""
    return [dict(r) for r in c.execute(text(
        "SELECT 'recording' AS src, r.id, r.filename, 'filed' AS state, 'lecture' AS kind, co.code, "
        "r.posted_on AS day, '' AS why, r.created_at, "
        "(SELECT sub.id FROM work_items w JOIN submissions sub ON sub.item_id = w.id "
        " WHERE w.student_id = r.student_id AND w.kind = 'notes' AND w.source_hash = r.content_hash "
        " AND w.course_id = r.course_id LIMIT 1) AS note "
        "FROM recordings r JOIN courses co ON co.id = r.course_id WHERE r.student_id = :s "
        # Nor a hidden class's (COAST-60): kept, out of sight until it is shown again.
        "AND NOT EXISTS (SELECT 1 FROM enrolments e WHERE e.student_id = :s AND e.course_id = r.course_id AND e.dropped) "
        "UNION ALL "
        "SELECT 'upload', u.id, u.filename, u.state, u.kind, co.code, u.day, u.why, u.created_at, "
        "(SELECT sub.id FROM work_items w JOIN submissions sub ON sub.item_id = w.id "
        " WHERE w.student_id = u.student_id AND w.kind = CASE u.kind WHEN 'material' THEN 'notes' "
        " WHEN 'assignment' THEN 'homework' END "
        " AND w.source_hash = u.content_hash AND w.course_id = u.course_id LIMIT 1) "
        "FROM uploads u LEFT JOIN courses co ON co.id = u.course_id WHERE u.student_id = :s "
        "AND (u.state = 'filed' OR u.created_at > now() - interval '1 day') "
        "AND NOT EXISTS (SELECT 1 FROM enrolments e WHERE e.student_id = :s AND e.course_id = u.course_id AND e.dropped) "
        "ORDER BY created_at DESC, filename DESC"), {"s": sid}).mappings()]


def sweep(engine: Engine, sid: uuid.UUID) -> int:
    """The night clears what was uploaded and never filed."""
    with student_scope(engine, sid) as c:
        return c.execute(text("DELETE FROM uploads WHERE student_id = :s AND state <> 'filed' "
                              "AND created_at < now() - interval '1 day'"), {"s": sid}).rowcount
