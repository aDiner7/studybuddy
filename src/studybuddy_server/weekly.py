"""Lectures of the week: one course's notes for one week as one document.

Between the chapter note and the term: every chapter a class taught in a
week, in the order it was written, stitched into a document a class's Week
summaries tab reads in place (2026-10-01). Composed on request from the latest notes
submissions, so it is never stale and there is nothing to store; and unlike
the weekend quizzes it is not cleared on Monday. Past weeks stay listed.

The week is the Monday of the day the note was FIRST written (version 1),
read the way the weekend review reads it, as the timestamp's own date: an
imported note carries its week's Monday at midnight, and converting that to
campus time would drop it into the Sunday before. Later edits make new
versions with new timestamps; the week taught does not move with them.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import Engine, text

from studybuddy.dashboard import display_name
from studybuddy.deadlines import bare_code
from studybuddy.review import week_title
from studybuddy_server import documents
from studybuddy_server.db import student_scope
from studybuddy_server.extraction import READING

@dataclass(frozen=True)
class WeekGroup:
    code: str
    name: str
    monday: date
    titles: list[str]
    current: bool
    title: str = ""        # "Lectures of week 3", or the date when the term start is unknown


def week_of(when: datetime) -> date:
    """The Monday of the week a timestamp falls in, by its own date. Shared
    with the weekend review so both surfaces bucket one note the same way."""
    day = when.date()
    return day - timedelta(days=day.weekday())


def _notes(engine: Engine, sid: uuid.UUID) -> list[dict]:
    with student_scope(engine, sid) as c:
        return _notes_in(c, sid)


def _notes_in(c, sid: uuid.UUID) -> list[dict]:
    """The latest version of every notes submission, on an open scope."""
    return [dict(r) for r in c.execute(text(
        "SELECT s.id, s.kind, s.content, s.meta, s.created_at, w.title, co.code, co.name, "
        "e.dropped IS TRUE AS hidden, "      # the class hidden from StudyBuddy (COAST-60); the Docs mirror keeps it
        "x.payload->>'term_start' AS term_start, "
        "(SELECT min(created_at) FROM submissions f WHERE f.item_id = s.item_id) AS first_at "
        "FROM submissions s JOIN work_items w ON w.id = s.item_id "
        "LEFT JOIN courses co ON co.id = w.course_id "
        "LEFT JOIN enrolments e ON e.course_id = co.id AND e.student_id = :s "
        f"LEFT JOIN {READING} "
        # A chapter's own item too: homework handed in through submit_notes is no lecture (Codex, 2026-11-16).
        "WHERE s.student_id = :s AND s.kind = 'notes' AND w.kind = 'notes' "
        "AND s.version = (SELECT max(version) FROM submissions x WHERE x.item_id = s.item_id) "
        "ORDER BY first_at, w.title, s.id"), {"s": sid}).mappings()]


_WEEK_LABEL = re.compile(r"^Week of (\d{4}-\d{2}-\d{2})$")


def _monday_of(row: dict) -> date:
    """The week a note belongs to: the one its chapter names when the
    material carried no chapter ("Week of 2026-08-31", staging.py), else
    the week it was first written."""
    m = _WEEK_LABEL.match(_label(row))
    if m:
        try:
            when = date.fromisoformat(m.group(1))
            return when - timedelta(days=when.weekday())
        except ValueError:
            pass
    return week_of(row["first_at"])


def _listed_week(row: dict, this_week: date) -> date | None:
    """The week to list a note under, None when its week has not started.
    Only a label can name a later week. A note already written is never in
    the future, though its timestamp's own date is a day ahead of campus on
    a Sunday night."""
    monday = _monday_of(row)
    if monday <= this_week:
        return monday
    return None if _WEEK_LABEL.match(_label(row)) else this_week


def _shown(label: str) -> str:
    """`Week of 2026-08-31` reads as `Week of 31 Aug` on the page."""
    m = _WEEK_LABEL.match(label)
    if m:
        try:
            return f"Week of {date.fromisoformat(m.group(1)):%-d %b}"
        except ValueError:
            pass
    return label


def _label(row: dict) -> str:
    chapter = (row.get("meta") or {}).get("chapter")
    return chapter or row["title"].partition(": ")[2] or row["title"]


def groups(engine: Engine, sid: uuid.UUID, today: date, rows: list[dict] | None = None) -> list[WeekGroup]:
    """One group per course per week already taught, newest first within a
    course. A week that has not started is left out."""
    this_week = today - timedelta(days=today.weekday())
    found: dict[tuple[str, date], list[dict]] = {}
    names: dict[str, str] = {}
    starts: dict[str, str | None] = {}
    for row in (rows if rows is not None else _notes(engine, sid)):
        code = bare_code(row["code"] or "").upper()
        if not code:
            continue
        monday = _listed_week(row, this_week)
        if monday is None:
            continue
        names[code] = display_name(row["name"] or "", code)
        starts[code] = row["term_start"]
        found.setdefault((code, monday), []).append(row)
    return [WeekGroup(code, names[code], monday, [_label(r) for r in rows], monday == this_week,
                      week_title(monday.isoformat(), starts[code]))
            for (code, monday), rows in sorted(found.items(), key=lambda kv: (kv[0][0], -kv[0][1].toordinal()))]


@dataclass(frozen=True)
class Chapter:
    code: str
    name: str
    monday: date
    label: str          # the chapter's title
    content: str        # the note's Markdown, for the excerpt
    current: bool       # taught this week
    week: str           # "Lectures of week 3", or the date when the term start is unknown
    first_at: datetime
    quiz: list[dict] = ()      # the note's quiz questions, for the Review tab
    doc_url: str | None = None   # the Google Doc the mirror made, when the student connected Google
    submission_id: uuid.UUID | None = None   # the note itself: its reader, PDF and DOCX
    mermaid: list[str] = ()      # the chapter's concept diagrams, as Mermaid source
    quiz_doc_url: str | None = None   # the quiz's own Google Doc (decision 2026-09-02)
    from_lecture: bool = False   # written from the student's own recording, not the slides


def chapters(engine: Engine, sid: uuid.UUID, today: date, rows: list[dict] | None = None) -> list[Chapter]:
    """Every chapter written, newest first: what the Classes tab lists. A
    week that has not started is left out, as in `groups`."""
    this_week = today - timedelta(days=today.weekday())
    out = []
    for row in (rows if rows is not None else _notes(engine, sid)):
        code = bare_code(row["code"] or "").upper()
        monday = _listed_week(row, this_week)
        if not code or monday is None:
            continue
        meta = row.get("meta") or {}
        out.append(Chapter(code, display_name(row["name"] or "", code), monday, _shown(_label(row)), row["content"],
                           monday == this_week, week_title(monday.isoformat(), row["term_start"]), row["first_at"],
                           list(meta.get("quiz") or []), meta.get("doc_url") or None, row["id"],
                           [m for m in (meta.get("mermaid") or []) if isinstance(m, str) and m.strip()],
                           meta.get("quiz_doc_url") or None, bool(meta.get("from_lecture"))))
    return sorted(out, key=lambda ch: ch.first_at, reverse=True)


def course_document(engine: Engine, sid: uuid.UUID, code: str, rows: list[dict] | None = None
                    ) -> documents.Doc | None:
    """Every chapter of one course as one document, in the order written:
    the artifact's "All lectures in one doc", to print before a final.
    `rows` lets one read of the library serve every course."""
    code = bare_code(code).upper()
    parts, name = [], code
    for row in (rows if rows is not None else _notes(engine, sid)):
        if bare_code(row["code"] or "").upper() != code:
            continue
        name = display_name(row["name"] or "", code)
        body = documents.compose(row).body_markdown
        if not body.lstrip().startswith("#"):
            body = f"# {_label(row)}\n\n{body}"
        parts.append(body)
    if not parts:
        return None
    return documents.Doc(title=f"{name} — all lectures", body_markdown="\n\n".join(parts))


def week_rows(engine: Engine, sid: uuid.UUID, code: str, monday: date) -> list[dict]:
    """The notes of one course's week, in the order written."""
    code = bare_code(code).upper()
    return [row for row in _notes(engine, sid)
            if bare_code(row["code"] or "").upper() == code and _monday_of(row) == monday]


def document(engine: Engine, sid: uuid.UUID, code: str, monday: date) -> documents.Doc | None:
    """The week's notes of one course as one Markdown document, chapters in
    the order written; None when that week has none."""
    code = bare_code(code).upper()
    parts, name, start = [], code, None
    for row in week_rows(engine, sid, code, monday):
        name = display_name(row["name"] or "", code)
        start = row["term_start"]
        body = documents.compose(row).body_markdown
        if not body.lstrip().startswith("#"):
            body = f"# {_label(row)}\n\n{body}"
        parts.append(body)
    if not parts:
        return None
    label = week_title(monday.isoformat(), start)
    return documents.Doc(title=f"{name} — {label[0].lower()}{label[1:]}",
                         body_markdown="\n\n".join(parts))
