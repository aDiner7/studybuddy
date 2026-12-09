"""Nightly step 7: what the student's Claude finds in list_work.

Homework: one item per dated, unsubmitted assignment. Idempotent on the assignment's id and its
updated_at, so a re-run stages nothing twice and a changed assignment
stages a fresh brief.

Notes: one item per chapter of new lecture material, never two chapters in
one (decision 2026-09-02). A file names its chapter ("Ch 2", "Chapter 14");
files that name none are grouped by the week they were posted. Material
text is fetched once per course and pooled in course_materials, so the
second student in a section pays nothing.

Mock exams: two rounds per exam (decision 2026-09-29): easy, moderate and
hard two weeks out, then advanced moderate, advanced hard and a second
advanced hard at seven, five and two days out, each from the notes the student's Claude
has written and the pooled material inside the exam's window, leaning on
recorded lectures when there are any. The weekend review follows in its
own slice.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import random
import time
from contextlib import closing
import re
import uuid
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import requests
from sqlalchemy import Engine, text

from studybuddy.canvas_client import (CanvasAuthError, CanvasError, CanvasNotFoundError, CanvasPermissionError,
                                 CanvasRequestError, ModuleFiles)
from studybuddy.deadlines import due_fallback, due_local
from studybuddy.exams import (EXAM_KINDS, MOCK_LEAD_DAYS, PAPERS, Exam, chapter_of, chapters_named,
                         coverage_line, window)
from studybuddy.extract.syllabus import LockedFileError, SyllabusError, extract_text
from studybuddy.homework import external_tool, grading_context, only_you, prep_reason, undraftable_reason
from studybuddy.materials import LectureNames, is_lecture_material
from studybuddy_server.textsafe import clean_json, clean_text
from studybuddy_server import campus, emphasis, events, starter, upload
from studybuddy_server.db import shared_scope, student_scope
from studybuddy_server import extraction
from studybuddy_server.extraction import READING

log = logging.getLogger(__name__)
ACCEPTED_SOURCE = {".py", ".java", ".c", ".cpp", ".js", ".ts"}


def _brief_json(brief: dict) -> str:
    """A brief as jsonb takes it. Its materials carry file text that a bad PDF
    can seed with a NUL byte, which jsonb refuses and which would otherwise
    throw inside the night's transaction (G7). Scrub every string first."""
    return json.dumps(clean_json(brief), default=str)
MATERIAL_TEXT_CAP = 200_000          # per file
ITEM_TEXT_CAP = 400_000              # per notes item
READINGS_CAP = 300_000               # per homework brief, every linked file together
def _legacy_policy_label(line: str) -> bool:
    """A line agents wrote above a course's AI policy before 2026-10-13, whole and in any case: "COURSE AI POLICY -
    READ THIS FIRST", "## AI policy for this course". A heading that names AI policy as its subject ("AI POLICY IN
    THE EU") is not one."""
    return bool(_LEGACY_LABEL.fullmatch(line.strip().lstrip("#").strip(" *_:")))


_LEGACY_LABEL = re.compile(r"(?i)(course )?AI[ -]?(use )?policy( for this course)?(\s*[-–—:]\s*read this first)?"
                           r"(\s*\(?(FULL|ASSIST|CHECK|UNKNOWN)\)?|\s*:\s*(FULL|ASSIST|CHECK|UNKNOWN))?")


def without_policy_block(markdown: str) -> str:
    """A note as an agent may read it again, without the AI-policy block agents put at the top of notes written
    before 2026-10-13: one block, found only before the note's content begins (its first section heading or
    capitals section line). A label heading runs to the next heading; a capitals label line to the next blank
    line or heading. Line by line, so a heading ends a block however it is spaced. A later section on AI policy
    is the note's own content and stays (Codex passes 4 and 5 on PR 228)."""
    kept, skipping, done = [], None, False         # skipping: None, "heading" or "caps"
    for line in markdown.split("\n"):
        stripped = line.strip()
        heading = stripped.startswith("#")
        if skipping and (heading or (skipping == "caps" and not stripped)):
            skipping, done = None, True            # the one block has ended
        elif not done and not skipping and _legacy_policy_label(stripped):
            skipping = "heading" if heading else "caps"
        elif not done and not skipping and stripped and (
                (heading and not stripped.startswith("# ")) or (stripped == stripped.upper() and re.search(r"[A-Z]{3}", stripped))):
            done = True                            # the note's content has begun: nothing after it is touched
        if skipping is None:
            kept.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(kept)).strip("\n")


PRIVATE_NOTE = ("Revision material for this student alone, written from their own course files. "
                "It is never submitted, by StudyBuddy or by anyone, and no part of it is handed in.")

# What a chapter's notes are (decision 2026-09-13, notes are written for
# revision). Travels in every notes brief; submit_notes refuses the two
# parts a reader cannot do without, the takeaway and the diagram.
NOTES_FORMAT = {
    "length": "600 to 1200 words of Markdown. Shorter than the source, never a slide dump.",
    "sections": [
        "## Takeaway: two or three sentences, first. What the chapter is about, why it matters, "
        "and the one idea the rest rests on. The chapter only: where the material came from and how its "
        "week or date was worked out never go here, they go in `## About this note`.",
        "## Key terms: each term, a one-line definition in plain words, then one concrete example.",
        "## Core ideas: three to seven sections. Each heading is a QUESTION the student should be able "
        "to answer afterwards (\"Why does a monopoly have no supply curve?\"). Under it: what the idea "
        "is in one sentence, one sentence of analogy to something the student already knows from daily "
        "life, then the mechanism, a worked example where the subject is quantitative, and the mistake "
        "students make on it. The analogy is a sentence, never a paragraph: the worked example and the "
        "mistake are what the student revises from.",
        "## How it connects: two or three lines on what this chapter builds on and what builds on it.",
        "## About this note: last, and only when there is something to say. One or two lines on the "
        "sources (a transcript, a slide deck) and how the week or date was worked out when the material "
        "gave none.",
    ],
    "diagram": "Required. One Mermaid `graph TD` in the `mermaid` field with 6 to 10 nodes showing the "
               "chapter's CAUSAL structure (what one idea makes possible, what it costs, what rule both "
               "lead to), with labelled edges. Not a bubble tree of the headings.",
    "quiz": "5 to 10 questions in the `quiz` field that test understanding (apply, explain, compare), "
            "never recall of a slide title. At least one asks how an idea here connects to an idea it "
            "builds on, naming and stating both. Each question becomes a flashcard the student reviews alone, "
            "weeks later, with no note, slide, diagram or transcript beside it, so each one stands alone: "
            "it states every number, scenario and definition it uses; it never points at \"the example "
            "above\", \"the diagram\", \"Figure 3\", \"slide 12\" or \"the lecture\"; it never asks what the "
            "lecturer said, did or chose as an example, only about the subject itself; and it has one "
            "answer a student who knows the material could give in a sentence or a short calculation. "
            "The answer states that answer first, then one line of why. Multiple choice gives its "
            "options in `choices`, never in the question text.",
    "voice": "Second person. One idea per sentence. No jargon: the first time the prose uses a term, a "
             "short clause says what it means in plain words, even when Key terms lists it, so no sentence "
             "depends on a definition the reader has to go and find. Concrete before abstract, "
             "and purpose before mechanism: say what an idea is for before how it works. The lecturer's "
             "own framing and examples where the material has them. Say when a transcript was the source, in "
             "`## About this note`.",
    "why": "Retrieval practice and self-explanation are what make notes worth revising from; a takeaway "
           "first, question headings, a worked example, a mistake to avoid and one causal picture are "
           "how those get built in.",
}
# Mirrors scripts/add_note.py: singular "Ch 2" names a chapter deck; plural
# "Chapters 1-2" is a practice set that belongs to a chapter and names none.
_CHAPTER = re.compile(r"\bCh(?:apter)?(?!s)\.?\s*(\d+)\b", re.IGNORECASE)
# A file that is the shape of an exam rather than a chapter to learn.
_PRACTICE = re.compile(r"practice|sample|past\s|review\s?(sheet|packet|problems|questions)|"
                       r"\b(midterm|final|exam|quiz)\b.*\b(20\d\d|solutions?|key)\b|"
                       r"\b(solutions?|answer\s?key)\b", re.IGNORECASE)


def is_practice(name: str) -> bool:
    return bool(_PRACTICE.search(name or ""))


def format_for(assignment: dict) -> str:
    """doc, tex, source or project, from what the assignment says it accepts."""
    exts = {e.lower() if e.startswith(".") else f".{e.lower()}"
            for e in (assignment.get("allowed_extensions") or [])}
    text_ = f"{assignment.get('name') or ''} {assignment.get('description') or ''}".lower()
    # A zip of code is a project (spec 2026-11-03, slice 2): files written and tested in the agent's sandbox.
    if ".zip" in exts and (exts & ACCEPTED_SOURCE or upload.code_format(text_) == "project"):
        return "project"
    if exts & ACCEPTED_SOURCE:
        return "source"
    if any(k in text_ for k in ("\\(", "\\[", "latex", "integral", "derivative", "theorem", "proof")):
        return "tex"
    return "doc"


# Only this course's own files: a link to another course's, a user's or a
# group's file is one Canvas checks per user, and the pool is per course.
_FILE_LINK = re.compile(r"/courses/(\d+)/files/(\d+)")
_PAGE_LINK = re.compile(r"""https?://(?:[^\s"'<>]|'(?=\w)(?!https?://))+""", re.I)      # an apostrophe inside a word stays
_BRACKETS = {")": "(", "]": "[", "}": "{"}
MAX_LINKS = 10
MAX_LINK_CHARS = 2000                  # one address: ten of these keep a brief's links small (Codex, train 15)
MAX_MATERIAL_BYTES = 25_000_000      # streamed cap on any file download, whatever Canvas says its size is
DOWNLOAD_FAILED = "download failed"


class TooLarge(RuntimeError):
    """A download passed MAX_MATERIAL_BYTES and was abandoned."""


class NotSent(LockedFileError):
    """A file the Canvas extension listed and has not sent (over the cap, or not yet): a syllabus search
    passes over it as over a locked file, and a reading waits for it as for a failed download."""


class DownloadFailed(RuntimeError):
    """The bytes never arrived: HTTP error, socket error, timeout. May pass."""


DOWNLOAD_TRIES = 3
DOWNLOAD_BACKOFF = 1.0               # base seconds; doubles each try, with jitter, capped
# A reset connection, a dropped TLS handshake or a truncated stream reaches
# requests as one of these, raised either on the GET or mid-stream in
# iter_content. They are blips, not bad files, so the download is retried
# before it gives up (G7, live: a connection reset and an SSL error were two
# of three partials). The Canvas API calls already retry this way in
# canvas_client._request; the file download was the one network path that did
# not, because it streams through client.session directly.
_TRANSIENT = (requests.exceptions.ConnectionError, requests.exceptions.SSLError,
              requests.exceptions.ChunkedEncodingError, requests.exceptions.Timeout)


def _download(client: Any, url: str, cap: int | None = None) -> bytes:
    """The file's bytes, streamed under the cap and the connection closed on
    every exit; an HTTP error is an error, never an error page handed to
    the extractor. A transient network error is retried with backoff."""
    cap = MAX_MATERIAL_BYTES if cap is None else cap
    attempt = 0
    while True:
        attempt += 1
        try:
            with closing(client.session.get(url, timeout=60, stream=True)) as resp:
                resp.raise_for_status()
                chunks: list[bytes] = []
                size = 0
                for chunk in resp.iter_content(1 << 16):
                    size += len(chunk)
                    if size > cap:
                        raise TooLarge(f"over {cap} bytes")
                    chunks.append(chunk)
            return b"".join(chunks)
        except _TRANSIENT as exc:
            if attempt >= DOWNLOAD_TRIES:
                raise DownloadFailed(f"{type(exc).__name__} after {attempt} tries") from exc
            delay = min(DOWNLOAD_BACKOFF * 2 ** (attempt - 1), 10) + random.uniform(0, DOWNLOAD_BACKOFF)
            log.warning("material download blip (%s), retrying in %.1fs (attempt %d)",
                        type(exc).__name__, delay, attempt)
            time.sleep(delay)


class TransientReading(RuntimeError):
    """A linked file could not be fetched tonight for a reason that may pass;
    the item is left unstaged so tomorrow's run tries again."""


def linked_files(description: str | None, canvas_course_id: int | str) -> list[int]:
    """Ids of this course's files linked from an assignment's description,
    in order, once each. Links into any other course, user or group are
    dropped, and so are bare `/files/<id>` links, which cannot be attributed."""
    ids: list[int] = []
    for m in _FILE_LINK.finditer(description or ""):
        if m.group(1) != str(canvas_course_id):
            continue
        fid = int(m.group(2))
        if fid not in ids:
            ids.append(fid)
    return ids


class _Addresses(HTMLParser):
    """Link targets as written, and apart from them the bare addresses in the text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.targets: list[str] = []
        self.bare: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.targets += [value.strip() for name, value in attrs if name == "href" and value]

    def handle_data(self, data: str) -> None:
        if data.strip() not in self.targets:          # a label repeating its link is not an address of its own
            self.bare += [_without_prose(m.group()) for m in _PAGE_LINK.finditer(data)]


def _without_prose(url: str) -> str:
    """A bare address less the sentence around it: a closing bracket stays when the address opened one."""
    url = url.rstrip(".,;:!?")
    while url and (opener := _BRACKETS.get(url[-1])) and url.count(url[-1]) > url.count(opener):
        url = url[:-1].rstrip(".,;:!?")
    return url


def _host(url: str) -> str | None:
    host = urlsplit(url).hostname
    return host.rstrip(".") if host else None


_HOSTNAME = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+", re.I)


def _public(host: str) -> bool:
    """A host on the public web: never the student's own machine or network, which the agent's web tool may
    reach (Codex, train 15). A dotless or numeric-ending name is a local one, or an address in disguise."""
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        pass
    top = host.rpartition(".")[2].lower()
    return bool(_HOSTNAME.fullmatch(host)) and not top.isdigit() and not top.startswith("0x") and top not in ("localhost", "local", "internal")


def page_links(description: str | None, canvas_url: str | None) -> list[str]:
    """Web addresses in an assignment's text, in order, once each, for the
    agent to read (decision 2026-10-31): StudyBuddy fetches none of them. Links
    come before bare addresses, so a stray match never takes a link's place at
    the cap. Canvas's own pages are dropped, its files reach the brief as
    `readings`, and so is an address carrying a name or password, a host
    written to hide what it is, one not on the public web, or an overlong one."""
    parser = _Addresses()
    parser.feed(description or "")
    parser.close()
    try:
        canvas = _host(canvas_url or "")
    except ValueError:
        canvas = None
    links: list[str] = []
    for url in parser.targets + parser.bare:
        if len(links) == MAX_LINKS:
            break
        try:
            parts = urlsplit(url)
            host = _host(url)
        except ValueError:
            continue
        if (parts.scheme.lower() in ("http", "https") and host and host != canvas and len(url) <= MAX_LINK_CHARS and "\\" not in url
                and host.isascii() and "%" not in host and host != "instructure.com" and not host.endswith(".instructure.com")
                and _public(host) and not parts.username and not parts.password and url not in links):
            links.append(url)
    return links


def announcement_files(announcements: list[dict], canvas_course_id: int | str) -> list[int]:
    """Ids of the files posted on these announcements: attached, then linked
    from the text into this course, once each. Canvas often keeps an
    attachment where the student cannot list it, so the Files tab misses it."""
    ids: list[int] = []
    for a in announcements:
        found = [int(f["id"]) for f in a.get("attachments") or [] if f.get("id")]
        for fid in found + linked_files(a.get("message"), canvas_course_id):
            if fid not in ids:
                ids.append(fid)
    return ids


def _readings(engine: Engine, client: Any, course_id: uuid.UUID, canvas_course_id: int | str,
              description: str | None, code: bool = False) -> tuple[list[dict], list[str], list[dict]]:
    """The text of every readable file the description links from this
    course, through the pooled cache, so a reading assignment reaches the
    agent with its readings and not with links it cannot open (Muse trial,
    2026-09-13). The rows keep the lecture-material kinds, so stage_notes
    still turns a reading into a notes item as it always has. Raises
    TransientReading on a failure that may pass by tomorrow. With `code`, a
    linked zip, source or text file is starter code (slice 3 of the
    2026-11-03 project spec): read as whole files, never pooled, and
    returned third."""
    readings: list[dict] = []
    missing: list[str] = []
    found: list[dict] = []
    full = False                                      # the readings' cap is spent; starter code has its own
    room = READINGS_CAP
    ids = linked_files(description, canvas_course_id)
    for fid in ids:
        try:
            # The course-scoped endpoint: Canvas answers only for a file in
            # this course's context, so a link that names this course but
            # points at a file from elsewhere is refused by Canvas itself.
            f = client.get(f"/api/v1/courses/{canvas_course_id}/files/{fid}")
        except CanvasAuthError:
            raise                                     # the whole staging step fails, not this link
        except (CanvasPermissionError, CanvasNotFoundError, CanvasRequestError) as exc:
            missing.append(f"file {fid}: not readable ({type(exc).__name__})")
            continue
        except Exception as exc:                      # noqa: BLE001 - throttle, 5xx, network
            raise TransientReading(f"file {fid}: {type(exc).__name__}") from exc
        name = f.get("display_name") or f.get("filename") or str(fid)
        if code and starter.is_code_upload(name):
            # Fitted as it comes, so a rejected file is let go at once and a file that cannot fit is never fetched
            # (Codex P1, 2026-11-03: twenty large links were all held until one fit at the end).
            left = starter.room(found)
            # Canvas sizes are bytes and the cap is characters: only a file too big even at four bytes a character
            # is skipped unfetched (Codex, pass 3); the rest are fetched and fitted once decoded.
            if left <= 0 or (not name.lower().endswith(".zip") and int(f.get("size") or 0) > 4 * left):
                missing.append(f"{name}: left out at the brief's starter cap; it is on Canvas")
                continue
            found = starter.fit(found + _starter_file(client, f, name, missing), missing, "on Canvas")
            continue
        if full:
            continue
        if code and name.lower().endswith((".md", ".txt")):
            # A code assignment's instructions often come as a linked README: kept as a reading, whole text, not
            # pooled (train 32 review: the lecture-material check takes neither, so the brief lost them).
            body = _text_reading(client, f, name, missing)
            if body is None:
                continue
            if len(body) > room:
                missing.append(f"{name}: cut at {room:,} characters (brief cap)")
            body = body[:room]
            room -= len(body)
            readings.append({"filename": name, "text": body})
            if room <= 0:
                if fid != ids[-1]:
                    missing.append("later readings omitted at the brief's cap")
                full = True
            continue
        if not is_lecture_material(f):                # locked, no url, not a document, an admin file
            missing.append(f"{name}: not a readable document")
            continue
        if int(f.get("size") or 0) > MAX_MATERIAL_BYTES:      # the download is capped too
            missing.append(f"{name}: too large")
            continue
        notes: list[str] = []
        try:
            got = material_text(engine, client, course_id, f, notes, strict=True)
        except DownloadFailed as exc:
            raise TransientReading(str(exc)) from exc
        if got is None:
            missing.extend(notes)
            continue
        if len(got[1]) >= MATERIAL_TEXT_CAP:               # true of a cache hit too
            missing.append(f"{name}: cut at {MATERIAL_TEXT_CAP:,} characters (file cap)")
        if len(got[1]) > room:
            missing.append(f"{name}: cut at {room:,} characters (brief cap)")
        body = got[1][:room]
        room -= len(body)
        readings.append({"filename": name, "text": body})
        if room <= 0:
            if fid != ids[-1]:
                missing.append("later readings omitted at the brief's cap")
            if not code:
                break
            full = True                               # a starter link after it is still read (Codex P2, 2026-11-03)
    return readings, missing, found


def _starter_file(client: Any, f: dict, name: str, missing: list[str]) -> list[dict]:
    """One linked starter file's text files, or a note in `missing` saying why none. Read once, when the item is
    staged, and kept in its brief alone: never pooled, since code is not a reading anyone else's notes need."""
    if not (f.get("url") or "").strip():
        missing.append(f"{name}: locked")
        return []
    if getattr(client, "private", False):
        missing.append(f"{name}: starter code is read with a Canvas token, not through the extension")
        return []
    if int(f.get("size") or 0) > starter.MAX_ZIP_BYTES:
        missing.append(f"{name}: too large")
        return []
    try:
        data = _download(client, f["url"], cap=starter.MAX_ZIP_BYTES)
    except TooLarge:
        missing.append(f"{name}: too large")
        return []
    except Exception as exc:                          # noqa: BLE001 - as a reading's download: tomorrow tries again
        raise TransientReading(f"{name}: {DOWNLOAD_FAILED} ({type(exc).__name__})") from exc
    files, notes = starter.read(name, data)
    missing.extend(notes)
    return files


def _text_reading(client: Any, f: dict, name: str, missing: list[str]) -> str | None:
    """A linked .md or .txt in a code brief, as text: UTF-8 with no NUL, under MATERIAL_TEXT_CAP characters, else
    None with a note in `missing`. Read like starter code (once, a Canvas token, never pooled), since it is about
    this assignment alone."""
    if not (f.get("url") or "").strip():
        missing.append(f"{name}: locked")
        return None
    if getattr(client, "private", False):
        missing.append(f"{name}: read with a Canvas token, not through the extension")
        return None
    try:
        data = _download(client, f["url"], cap=starter.MAX_ZIP_BYTES)
    except TooLarge:
        missing.append(f"{name}: too large")
        return None
    except Exception as exc:                          # noqa: BLE001 - as a reading's download: tomorrow tries again
        raise TransientReading(f"{name}: {DOWNLOAD_FAILED} ({type(exc).__name__})") from exc
    body = starter.text(data)
    if body is None:
        missing.append(f"{name}: not a text file")
        return None
    if len(body) > MATERIAL_TEXT_CAP:
        missing.append(f"{name}: cut at {MATERIAL_TEXT_CAP:,} characters (file cap)")
    return clean_text(body[:MATERIAL_TEXT_CAP])


# What the agent writes when the questions are where it cannot go (decision 2026-10-29). Filed with submit_draft
# as a doc, like any homework draft.
PREP_WRITE = ("A prep sheet, not answers: {why}. From this brief's prompt, readings and the course's lecture "
              "material you have from StudyBuddy, write what the student needs to do the set fast and get it right: "
              "the topic's key ideas in a line each, every formula with what each term means, two or three worked "
              "examples of the kind of question this set asks, and the usual mistakes. Never guess the platform's "
              "own questions.")


def _past(due_at: str) -> bool:
    try:
        due = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    return due.tzinfo is not None and due <= datetime.now(due.tzinfo)


def _grading(a: dict, r: Any, groups: dict) -> dict:
    """What the grade turns on (decision 2026-10-29): the rubric, attempts and lock time from the assignment,
    its group (with the group's weight when the course weights groups) and the course's late policy from the
    syllabus reading. A key with nothing to say is left out."""
    out = grading_context(a)
    g = groups.get((r.canvas_course_id, a.get("assignment_group_id")))
    if g is not None and g.name:
        out["group"] = {"name": g.name, **({"weight_pct": g.weight} if g.weighted and g.weight else {})}
    if getattr(r, "late_policy", None):
        out["late_policy"] = r.late_policy[:1000]
    return out


def _homework_key(a: dict) -> str:
    """The item's source hash: the assignment at one version."""
    return hashlib.sha256(f"{a['id']}:{a.get('updated_at')}".encode()).hexdigest()


def stage_homework(engine: Engine, student_id: uuid.UUID, client: Any = None) -> int:
    with student_scope(engine, student_id) as c:
        rows = c.execute(text(
            "SELECT s.payload, co.id AS course_id, co.canvas_course_id, co.code, "
            "x.payload->>'late_policy' AS late_policy "
            "FROM canvas_snapshots s JOIN courses co ON co.canvas_course_id = s.course_canvas_id "
            "JOIN enrolments e ON e.course_id = co.id AND e.student_id = s.student_id "
            f"LEFT JOIN {READING} "
            "WHERE s.student_id = :s AND s.endpoint = 'assignments' AND e.active AND NOT e.dropped AND e.finn_on "
            "ORDER BY s.canvas_id"                    # one insert order, so two nights cannot deadlock
        ), {"s": student_id}).all()
        # Each assignment's group, and its weight where the course weights its groups (decision 2026-10-29).
        groups = {(g.course_canvas_id, g.canvas_id): g for g in c.execute(text(
            "SELECT g.course_canvas_id, g.canvas_id, g.payload->>'name' AS name, "
            "(g.payload->>'group_weight')::float AS weight, "
            "COALESCE((k.payload->>'apply_assignment_group_weights')::boolean, false) AS weighted "
            "FROM canvas_snapshots g LEFT JOIN canvas_snapshots k ON k.student_id = g.student_id "
            "AND k.endpoint = 'courses' AND k.canvas_id = g.course_canvas_id "
            "WHERE g.student_id = :s AND g.endpoint = 'assignment_groups'"), {"s": student_id})}
        staged_keys = set(c.execute(text(
            "SELECT source_hash FROM work_items WHERE student_id = :s AND kind = 'homework'"),
            {"s": student_id}).scalars())
    # Handed in on Canvas since it was staged (trial, 2026-09-15): an item
    # nobody has written leaves the queue, so the agent does not draft it and
    # the dashboard stops counting it. A written draft stays with its item.
    handed_in = [a for a in (r.payload for r in rows)
                 if a.get("submission", {}).get("workflow_state") in ("submitted", "graded")]
    if handed_in:
        # By the Canvas page, so every version of the assignment goes, and by
        # the current version's key for a brief that carries no page.
        with student_scope(engine, student_id) as c:
            c.execute(text(
                "DELETE FROM work_items WHERE id IN (SELECT w.id FROM work_items w "
                "WHERE w.student_id = :s AND w.kind = 'homework' "
                "AND (w.brief->>'canvas_url' = ANY(:urls) OR w.source_hash = ANY(:keys)) "
                "AND NOT EXISTS (SELECT 1 FROM submissions x WHERE x.item_id = w.id) " + BY_ID + ")"),
                {"s": student_id, "urls": [a["html_url"] for a in handed_in if a.get("html_url")],
                 "keys": [_homework_key(a) for a in handed_in]})
    # Fetching happens outside the student's transaction, as stage_notes does.
    pending: list[tuple[Any, str, dict]] = []
    zone = campus.tz(engine, student_id)             # the due time in the brief is the campus's (T3)
    for r in rows:
        a = r.payload
        if not a.get("due_at") or a.get("submission", {}).get("workflow_state") in ("submitted", "graded"):
            continue
        # The local build's rule (studybuddy.homework): a tool-only assignment
        # with no prompt, or an ungraded one, has nothing a draft could
        # address. Anything the agent alone can judge undoable, it parks
        # itself through report_run. Work whose questions live off Canvas, on
        # a publisher's platform or in a Canvas quiz, is staged as a prep
        # sheet instead (decision 2026-10-29), and only while it is still
        # ahead: a prep sheet for a set already due helps nobody.
        prep = prep_reason(a)
        if prep and _past(a["due_at"]):
            continue
        tool = external_tool(a)
        only_tool = a.get("submission_types") == ["external_tool"]
        if (undraftable_reason(a) and not prep) or (only_tool and tool and tool["class"] == "skip"):
            continue                                  # attendance, a call, a video: nothing to write, prompt or not
        key = _homework_key(a)
        if key in staged_keys:
            continue                                  # staged already: no fetch, no insert
        brief = {
            "course": r.code, "assignment": a.get("name"), "due_at": a.get("due_at"),
            "due_local": due_local(a["due_at"], zone),
            "points": a.get("points_possible"), "format": format_for(a),
            "prompt_html": (a.get("description") or "")[:100_000],
            "canvas_url": a.get("html_url"),
            "submission_types": a.get("submission_types"),
            **_grading(a, r, groups),
        }
        # The brief body's own alternative deadline, when it states one
        # (2026-11-08): it rides the brief — the deadline record the queue
        # and get_item read — instead of being stripped away with everything
        # in the body but the header's date.
        if fb := due_fallback(a.get("description"), a.get("due_at"), zone):
            brief["due_fallback"] = fb
        if prep:
            brief["format"], brief["task"], brief["write"] = "doc", "prep", PREP_WRITE.format(why=prep)
        if tool and tool["class"] == "platform":
            brief["tool"] = {"name": tool["name"], "host": tool["host"]}
        if mine := only_you(a):
            brief["only_you"] = mine
        if not prep and (links := page_links(a.get("description"), a.get("html_url"))):
            brief["links"] = links                    # a prep set stays the student's: no page to open
        if client is not None and a.get("description"):
            try:
                readings, missing, given = _readings(engine, client, r.course_id, r.canvas_course_id,
                                                     a.get("description"), code=brief["format"] in ("project", "source"))
            except TransientReading as exc:
                log.warning("homework %s left for tomorrow: %s", a.get("id"), exc)
                continue
            if readings or missing:
                brief["readings"], brief["readings_missing"] = readings, starter.bound(missing)
            if given:
                brief["starter"] = given
        pending.append((r, key, brief))
    staged = 0
    with student_scope(engine, student_id) as c:
        for r, key, brief in pending:
            a = r.payload
            done = c.execute(text(
                "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                "SELECT :s, 'homework', :c, :h, :t, :b WHERE " + FINN_ON + " "
                "ON CONFLICT (student_id, kind, source_hash) DO NOTHING RETURNING id"
            ), {"s": student_id, "c": r.course_id, "h": key,
                "t": f"{r.code}: {a.get('name') or 'assignment'}", "b": _brief_json(brief)}).scalar()
            if done:
                events.emit(c, student_id, "work.queued", f"{r.code}: {a.get('name') or 'assignment'}",
                            course=r.code, ref=str(done))
            staged += 1 if done else 0
    return staged


def chapter_key(name: str) -> str | None:
    found = {m.group(1) for m in _CHAPTER.finditer(name)}
    return f"ch-{int(found.pop())}" if len(found) == 1 else None


def week_key(updated_at: str | None) -> str:
    if not updated_at:
        return "week-unknown"
    try:
        when = datetime.fromisoformat(updated_at.replace("Z", "+00:00")).date()
    except ValueError:
        return "week-unknown"
    return f"week-{(when - timedelta(days=when.weekday())).isoformat()}"


def _file_key(f: dict) -> str:
    return hashlib.sha256(f"{f.get('id')}:{f.get('updated_at')}:{f.get('size')}".encode()).hexdigest()


POSTED_ENDPOINT = "posted_files"   # canvas_snapshots: a file found on an announcement, remembered all term


class Picked(NamedTuple):
    found: list[dict]           # the lecture files to stage tonight
    posted: list[dict]          # announcement files, at the revision in use: remembered
    gone: list[int]             # remembered here and answered 404: forgotten
    held: list[dict] | None     # could not be answered tonight: their chapters wait; None, the whole course


def _candidates(client: Any, files: list[dict] | None, modules: list[dict], canvas_course_id: str,
                announcements: list[dict] = (), remembered: list[dict] = ()) -> Picked:
    """Lecture files by the Files listing, else by module File items
    resolved to file objects (the Files tab is denied on some courses),
    and either way the files posted on announcements: on the two weeks
    ingest keeps, and on older ones (`remembered`), so a chapter keeps its
    file after the announcement ages out (Codex reviews, 2026-10-26)."""
    found = [f for f in (files or []) if is_lecture_material(f)]
    if not (found or files):
        found = _module_candidates(client, modules)
    listed = {int(f["id"]): f for f in (files or [])}
    have = {int(f["id"]): f for f in found}
    known = {int(f["id"]): f for a in announcements for f in a.get("attachments") or [] if f.get("id")}
    known.update({int(f["id"]): f for f in remembered})
    mine = {int(f["id"]) for f in remembered}
    posted: list[dict] = []
    gone: list[int] = []
    held: list[dict] | None = []
    for fid in dict.fromkeys(announcement_files(announcements, canvas_course_id) + list(mine)):
        if fid in have:                      # already chosen: remembered as Files or modules has it now
            posted.append(have[fid])
            continue
        try:
            obj = listed.get(fid) or client.get(f"/api/v1/courses/{canvas_course_id}/files/{fid}")
        except CanvasNotFoundError:
            if fid in mine:
                gone.append(fid)             # deleted: forgotten, by this course only
            continue
        except CanvasPermissionError:        # locked or hidden today: remembered, left out tonight
            continue
        except Exception:                    # noqa: BLE001 - a bad night (5xx, signed out): its chapter waits
            f = known.get(fid) or {}
            if held is not None and (f.get("display_name") or f.get("filename")):
                held.append(f)
            else:
                held = None                  # a link with no name: no telling its chapter, so the course waits
            continue
        if is_lecture_material(obj):
            found.append(obj)
            posted.append(obj)
            have[fid] = obj
    return Picked(found, posted, gone, held)


def _group(f: dict) -> str:
    """A lecture file's chapter, else the week it was posted: one notes item each."""
    name = f.get("display_name") or f.get("filename") or ""
    return chapter_key(name) or week_key(f.get("updated_at"))


def _module_candidates(client: Any, modules: list[dict]) -> list[dict]:
    """Lecture files from module File items. content_details drops the GETs
    for files that are not lecture material, and the client's cache makes a
    file fetched during ingest free here."""
    return [f for f in ModuleFiles.files(client, modules, LectureNames.might_be)
            if is_lecture_material(f)]


def material_text(engine: Engine, client: Any, course_id: uuid.UUID, f: dict,
                  notes: list[str], strict: bool = False) -> tuple[str, str] | None:
    """(key, text) for one file, from the pooled cache or one download. A
    download that fails is a note, or with `strict` a DownloadFailed, so a
    caller can tell a bad night from a bad file by type, never by text."""
    key = _file_key(f)
    with shared_scope(engine) as c:
        cached = c.execute(text(
            "SELECT text FROM course_materials WHERE course_id = :c AND canvas_file_id = :f "
            "AND content_hash = :h"), {"c": course_id, "f": int(f["id"]), "h": key}).scalar()
    if cached:
        # A row cached before the scrub reached this path (or by another writer) can still hold a NUL.
        return key, clean_text(cached)
    # Read through the Canvas extension: the student's own, never pooled (decision 2026-10-12).
    private = getattr(client, "private", False)
    if private:
        from studybuddy_server import extension       # extension imports this module
    if private and (mine := extension.private_text(engine, client.student_id, int(f["id"]), key)):
        return key, clean_text(mine)
    name = f.get("display_name") or f.get("filename") or str(f["id"])
    try:
        data = _download(client, f["url"])
        # The extension's bytes came from a student's browser: read as an upload is, bounded (Codex, 2026-10-12).
        body = clean_text(extract_text(name, data, **({"untrusted": True} if private else {})))[:MATERIAL_TEXT_CAP]
    except NotSent as exc:
        if strict:
            raise DownloadFailed(f"{name}: {DOWNLOAD_FAILED} (not sent yet)") from exc
        notes.append(f"{name}: {DOWNLOAD_FAILED} (not sent yet)")
        return None
    except SyllabusError as exc:
        notes.append(f"{name}: not readable ({type(exc).__name__})")
        return None
    except TooLarge:
        notes.append(f"{name}: too large")
        return None
    except Exception as exc:                          # noqa: BLE001 - one file, one note
        if strict:
            raise DownloadFailed(f"{name}: {DOWNLOAD_FAILED} ({type(exc).__name__})") from exc
        notes.append(f"{name}: {DOWNLOAD_FAILED} ({type(exc).__name__})")
        return None
    posted = (f.get("updated_at") or "")[:10] or None
    if private:
        extension.keep_text(engine, client.student_id, course_id, f, key, body,
                            "practice" if is_practice(name) else "slides", posted)
        return key, body
    with shared_scope(engine) as c:
        c.execute(text(
            "INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, content_hash, "
            "canvas_updated_at, text, posted_on) VALUES (:c, :f, :n, :k, :h, :u, :t, :p) "
            "ON CONFLICT (course_id, canvas_file_id, content_hash) DO UPDATE SET text = EXCLUDED.text, "
            "kind = EXCLUDED.kind"
        ), {"c": course_id, "f": int(f["id"]), "n": name, "k": "practice" if is_practice(name) else "slides",
            "h": key, "u": f.get("updated_at"), "t": body, "p": posted})
    return key, body


# Re-read at the insert (Codex P2, 2026-10-09): a class unticked while the night was reading its files
# gets no item. No row lock (Codex pass 2: it deadlocked against the untick); an insert that still lands
# beside an untick is never started (tools.get_item) and goes at the next whoami or night (drop_unticked).
FINN_ON = "EXISTS (SELECT 1 FROM enrolments WHERE student_id = :s AND course_id = :c AND finn_on)"
# A delete of several of a student's items locks them in id order, the order tools.report_run parks them in, so the
# two cannot each hold a row the other waits on (2026-10-19). Ends the inner select of `id IN (SELECT w.id ...)`.
BY_ID = "ORDER BY w.id FOR UPDATE OF w"


def choose_classes(c: Any, student_id: uuid.UUID, on: list[str]) -> None:
    """The classes Finn works on (plan 2026-10-08): those in `on` (course ids)
    and no others of this term's. An unticked class's unstarted items go, so
    no run writes them; one being written and one done stay, and so does its
    syllabus reading, which Today's deadlines come from. Ticked again, the
    next run stages it afresh."""
    c.execute(text("UPDATE enrolments SET finn_on = (course_id::text = ANY(:on)) "
                   "WHERE student_id = :s AND active AND NOT dropped"), {"s": student_id, "on": on})
    drop_unticked(c, student_id)


def hide_classes(c: Any, student_id: uuid.UUID, hide: list[str]) -> None:
    """The classes the student hid from StudyBuddy (COAST-60, 2026-10-13): those in `hide` (course ids)
    and no others of this term's. `dropped` is the student's own flag, which every read already
    leaves out; a hidden class's unstarted items go, its syllabus reading too, and its Canvas
    data stays, so showing it again brings it back."""
    c.execute(text("UPDATE enrolments SET dropped = (course_id::text = ANY(:hide)) "
                   "WHERE student_id = :s AND active"), {"s": student_id, "hide": hide})
    drop_unticked(c, student_id)


def drop_unticked(c: Any, student_id: uuid.UUID) -> None:
    """An unticked or hidden class's unstarted items, gone: those queued before the untick, and one a run
    already under way inserted beside it. A hidden class loses its syllabus reading too."""
    c.execute(text("DELETE FROM work_items WHERE id IN (SELECT w.id FROM work_items w JOIN enrolments e "
                   "ON e.student_id = :s AND e.course_id = w.course_id WHERE w.student_id = :s AND w.status = 'queued' "
                   "AND (e.dropped OR (w.kind <> 'syllabus' AND NOT e.finn_on)) " + BY_ID + ")"),
              {"s": student_id})


def stage_uploaded(c: Any, student_id: uuid.UUID) -> int:
    """What the student gave StudyBuddy themselves, each as one note of its own: a
    lecture's transcript, and a deck or a reading (2026-09-30), theirs alone
    and kept in `uploads`. From the tables alone, no Canvas, so the night
    stages it and so does every run's whoami (decision 2026-10-01): an upload
    does not wait for 02:00. Only what has no item yet is read."""
    staged = 0
    enrolled = ("JOIN courses co ON co.id = {t}.course_id JOIN enrolments e ON e.course_id = {t}.course_id "
                "AND e.student_id = {t}.student_id WHERE {t}.student_id = :s AND e.active AND NOT e.dropped AND e.finn_on "
                "AND NOT EXISTS (SELECT 1 FROM work_items w WHERE w.student_id = {t}.student_id AND w.kind = 'notes' "
                "AND w.source_hash = {t}.content_hash) ")
    insert = text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                  "SELECT :s, 'notes', :c, :h, :t, :b WHERE " + FINN_ON + " "
                  "ON CONFLICT (student_id, kind, source_hash) DO NOTHING RETURNING id")
    for tr in c.execute(text(
            "SELECT r.course_id, co.code, r.filename, r.content_hash, r.posted_on, r.text FROM recordings r "
            + enrolled.format(t="r") + "ORDER BY co.code, r.posted_on, r.content_hash"), {"s": student_id}).all():
        label = f"Lecture of {tr.posted_on:%d %B %Y}" if tr.posted_on else "Recorded lecture"
        brief = {
            "private": PRIVATE_NOTE,
            "course": tr.code, "chapter": label, "from_lecture": True,
            "rule": "One note and one quiz for this lecture only, the note phrased the way the "
                    "lecturer framed it; never fold in another. The quiz asks about the subject, "
                    "never about the lecture or the lecturer.",
            "format": NOTES_FORMAT,
            "materials": [{"name": tr.filename, "posted_on": str(tr.posted_on or ""),
                           "text": (tr.text or "")[:ITEM_TEXT_CAP]}],
        }
        done = c.execute(insert, {"s": student_id, "c": tr.course_id, "h": tr.content_hash,
                                  "t": f"{tr.code}: {label}", "b": _brief_json(brief)}).scalar()
        if done:
            events.emit(c, student_id, "work.queued", f"{tr.code}: {label}", course=tr.code, ref=str(done))
        staged += 1 if done else 0
    for m in c.execute(text(
            "SELECT u.course_id, co.code, u.filename, u.content_hash, u.text FROM uploads u "
            + enrolled.format(t="u") + "AND u.state = 'filed' AND u.kind = 'material' "
            "ORDER BY co.code, u.created_at, u.content_hash"), {"s": student_id}).all():
        label = upload.title(m.filename)
        brief = {
            "private": PRIVATE_NOTE,
            "course": m.code, "chapter": label, "from_upload": True,
            "rule": "One note and one quiz for this file only; never fold in another.",
            "format": NOTES_FORMAT,
            "materials": [{"name": m.filename, "text": (m.text or "")[:ITEM_TEXT_CAP]}],
        }
        done = c.execute(insert, {"s": student_id, "c": m.course_id, "h": m.content_hash,
                                  "t": f"{m.code}: {label}", "b": _brief_json(brief)}).scalar()
        if done:
            events.emit(c, student_id, "work.queued", f"{m.code}: {label}", course=m.code, ref=str(done))
        staged += 1 if done else 0
    return staged


def stage_syllabus(engine: Engine, student_id: uuid.UUID, found: dict[uuid.UUID, str]) -> int:
    """A course's syllabus for the student's own agent to read (decision
    2026-10-02): one item per course and text, with the text, the rules the
    server's own reader was given, and the shape to answer in. Not staged for
    a text the student's agent has already read. `found` is each course's
    syllabus text, as the night found it."""
    from studybuddy.extract.syllabus import SyllabusExtract
    staged = 0
    for course_id, body in found.items():
        h = extraction.text_hash(body)
        with student_scope(engine, student_id) as c:
            if extraction.has_read(c, student_id, course_id, body):
                continue
        brief = {
            "text": body[:extraction.MAX_SYLLABUS_CHARS], "rules": extraction.PROMPT,
            "shape": SyllabusExtract.model_json_schema(),
            "then": "Answer with studybuddy_write, what \"syllabus_extract\", args {id: this item's id, extract: the "
                    "structure}. It becomes this student's reading of the course, and theirs alone.",
        }
        with student_scope(engine, student_id) as c:
            code = c.execute(text(
                "SELECT co.code FROM enrolments e JOIN courses co ON co.id = e.course_id "
                "WHERE e.student_id = :s AND co.id = :c AND e.active AND NOT e.dropped"),
                {"s": student_id, "c": course_id}).scalar()
            if code is None:
                continue
            done = c.execute(text(
                "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                "VALUES (:s, 'syllabus', :c, :h, :t, :b) "
                "ON CONFLICT (student_id, kind, source_hash) DO NOTHING RETURNING id"),
                {"s": student_id, "c": course_id, "h": hashlib.sha256(f"{course_id}\x00{h}".encode()).hexdigest(),
                 "t": f"{code}: syllabus", "b": _brief_json({"course": code, **brief})}).scalar()
            if done:
                events.emit(c, student_id, "work.queued", f"{code}: syllabus", course=code, ref=str(done))
        staged += 1 if done else 0
    return staged


def stage_notes(engine: Engine, student_id: uuid.UUID, client: Any) -> tuple[int, list[str]]:
    notes: list[str] = []
    with student_scope(engine, student_id) as c:
        courses = c.execute(text(
            "SELECT co.id, co.canvas_course_id, co.code "
            "FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "WHERE e.student_id = :s AND e.active AND NOT e.dropped AND e.finn_on ORDER BY co.code"
        ), {"s": student_id}).all()
        snaps = c.execute(text(
            "SELECT endpoint, course_canvas_id, payload FROM canvas_snapshots "
            "WHERE student_id = :s AND endpoint IN ('files', 'modules', 'announcements', :p)"),
            {"s": student_id, "p": POSTED_ENDPOINT}).all()
    files: dict[int, list[dict]] = {}
    modules: dict[int, list[dict]] = {}
    announcements: dict[int, list[dict]] = {}
    remembered: dict[int, list[dict]] = {}
    fetched_files: set[int] = set()
    for r in snaps:
        if r.course_canvas_id is None:
            continue
        cid = int(r.course_canvas_id)
        if r.endpoint == "files":
            files.setdefault(cid, []).append(r.payload)
            fetched_files.add(cid)
        elif r.endpoint == "announcements":
            announcements.setdefault(cid, []).append(r.payload)
        elif r.endpoint == POSTED_ENDPOINT:
            remembered.setdefault(cid, []).append(r.payload)
        else:
            modules.setdefault(cid, []).append(r.payload)

    with student_scope(engine, student_id) as c:
        staged = stage_uploaded(c, student_id)
    posted: list[tuple[int, dict]] = []
    gone: list[tuple[int, int]] = []
    for co in courses:
        cid = int(co.canvas_course_id)
        listing = files.get(cid, []) if cid in fetched_files else None
        picked = _candidates(client, listing, modules.get(cid, []), str(cid), announcements.get(cid, []),
                             remembered.get(cid, []))
        candidates = picked.found
        posted += [(cid, f) for f in picked.posted]
        gone += [(cid, fid) for fid in picked.gone]
        if picked.held is None:
            notes.append(f"{co.code}: an announcement's file could not be read tonight; notes left as they were")
            continue
        # Only a file the notes would take holds its chapter: never a practice paper or an admin file (Codex pass 5).
        waiting = {_group(f) for f in picked.held
                   if is_lecture_material(f) and not is_practice(f.get("display_name") or f.get("filename") or "")}
        if waiting:
            notes.append(f"{co.code}: an announcement's file could not be read tonight; its chapter waits")
        groups: dict[str, list[tuple[str, dict, str]]] = {}
        for f in candidates:
            got = material_text(engine, client, co.id, f, notes)
            if got is None:
                continue
            key, body = got
            name = f.get("display_name") or f.get("filename") or ""
            if is_practice(name):
                continue            # the shape of an exam, not a chapter: the mock papers use it
            group = _group(f)
            if group in waiting:
                continue                    # left as it was tonight: its item stands
            groups.setdefault(group, []).append((key, f, body))
        built = []
        for group, members in groups.items():
            members.sort(key=lambda m: (m[1].get("updated_at") or "", m[1].get("display_name") or ""))
            source_hash = hashlib.sha256(":".join(sorted(m[0] for m in members)).encode()).hexdigest()
            label = (f"Chapter {group[3:]}" if group.startswith("ch-")
                     else f"Week of {group[5:]}" if group != "week-unknown" else "Undated material")
            budget = ITEM_TEXT_CAP
            materials = []
            for key, f, body in members:
                piece = body[:max(0, budget)]
                budget -= len(piece)
                materials.append({"name": f.get("display_name") or f.get("filename"),
                                  "posted_on": (f.get("updated_at") or "")[:10] or None,
                                  "text": piece})
            brief = {
                "private": PRIVATE_NOTE,
                "course": co.code, "chapter": label,
                "rule": "One note and one quiz for this chapter only; never fold in another.",
                "format": NOTES_FORMAT,
                "materials": materials,
                "emphasis": emphasis.brief_section(emphasis.for_course(engine, student_id, co.id)),
            }
            built.append((f"{co.code}: {label}", source_hash, brief))
        if not built:
            continue
        with student_scope(engine, student_id) as c:
            # More material for a week already staged makes a new source
            # hash and so a new item; the old one, if nobody has written
            # it, goes (student U's account, 2026-09-15: one week of FIN-2221
            # was staged twice). Mock exams already work this way. A week
            # whose note is written keeps its item: the work is done.
            # Every chapter's old item in one delete, so they lock in id order (2026-10-19).
            c.execute(text(
                "DELETE FROM work_items WHERE id IN (SELECT w.id FROM work_items w "
                "WHERE w.student_id = :s AND w.kind = 'notes' AND w.course_id = :c "
                "AND EXISTS (SELECT 1 FROM unnest(CAST(:t AS text[]), CAST(:h AS text[])) g(title, hash) "
                "WHERE g.title = w.title AND g.hash <> w.source_hash) "
                # Not the student's own upload of the same name ("Chapter 3.pdf"): that is its
                # own note, staged above, and this pass deleted it every night (review, 2026-09-30).
                "AND w.brief->>'from_upload' IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM submissions x WHERE x.item_id = w.id) " + BY_ID + ")"),
                {"s": student_id, "c": co.id, "t": [b[0] for b in built], "h": [b[1] for b in built]})
            for title, source_hash, brief in built:
                done = c.execute(text(
                    "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                    "SELECT :s, 'notes', :c, :h, :t, :b WHERE " + FINN_ON + " "
                    "ON CONFLICT (student_id, kind, source_hash) DO NOTHING RETURNING id"
                ), {"s": student_id, "c": co.id, "h": source_hash, "t": title, "b": _brief_json(brief)}).scalar()
                if done:
                    events.emit(c, student_id, "work.queued", title,
                                course=co.code, ref=str(done))
                staged += 1 if done else 0
    if posted or gone:
        # Remembered (and kept fresh for retention) or forgotten, the night's last writes.
        with student_scope(engine, student_id) as c:
            c.execute(text("DELETE FROM canvas_snapshots WHERE student_id = :s AND endpoint = :e "
                           "AND (course_canvas_id, canvas_id) IN (SELECT * FROM unnest(CAST(:co AS bigint[]), "
                           "CAST(:g AS bigint[])))"),
                      {"s": student_id, "e": POSTED_ENDPOINT, "co": [c_ for c_, _ in gone], "g": [f for _, f in gone]})
            c.execute(text(
                "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload, fetched_at) "
                "SELECT :s, :e, g.id, g.course, CAST(g.payload AS jsonb), now() "
                "FROM unnest(CAST(:i AS bigint[]), CAST(:co AS bigint[]), CAST(:p AS text[])) g(id, course, payload) "
                "ON CONFLICT (student_id, endpoint, canvas_id) DO UPDATE "
                "SET course_canvas_id = EXCLUDED.course_canvas_id, payload = EXCLUDED.payload, fetched_at = now()"),
                {"s": student_id, "e": POSTED_ENDPOINT, "i": [int(f["id"]) for _, f in posted],
                 "co": [cid for cid, _ in posted], "p": [json.dumps(clean_json(f)) for _, f in posted]})
    return staged, notes


# ------------------------------------------------------------ mock exams

def _exams(courses: list) -> list[Exam]:
    found: list[Exam] = []
    for co in courses:
        if not co.extract:
            continue
        for entry in co.extract.get("key_dates") or []:
            if entry.get("kind") not in EXAM_KINDS:
                continue
            try:
                when = date.fromisoformat(entry.get("date") or "")
            except ValueError:
                continue
            found.append(Exam(course=co.code, title=entry.get("title") or "Exam", on=when,
                              kind=entry["kind"], cumulative=entry.get("cumulative"),
                              covers=entry.get("covers"), coverage_quote=entry.get("coverage_quote")))
    return found


def _in_window(when: date | None, start: date | None, end: date) -> bool:
    return when is not None and (start is None or when > start) and when <= end


def stage_mock_exams(engine: Engine, student_id: uuid.UUID, today: date | None = None) -> int:
    """One item per paper whose day has come (PAPERS) for each exam inside
    MOCK_LEAD_DAYS, from the notes the student's Claude has written and the
    pooled material in the window up to today. The source set is the
    fingerprint: a changed set retires and re-stages the papers nobody has
    touched; a level written, declined or being written is not staged
    again. Round one marks nothing new; a later paper marks what was taught
    since the last written one."""
    today = today or date.today()
    with student_scope(engine, student_id) as c:
        courses = c.execute(text(
            "SELECT co.id, co.code, x.payload AS extract "
            "FROM enrolments e JOIN courses co ON co.id = e.course_id "
            f"LEFT JOIN {READING} "
            "WHERE e.student_id = :s AND e.active AND NOT e.dropped AND e.finn_on ORDER BY co.code"
        ), {"s": student_id}).all()
        notes = c.execute(text(
            "SELECT w.course_id, sub.id, sub.content, sub.meta, sub.created_at::date AS written, "
            "(sub.meta->>'from_lecture')::boolean AS from_lecture, w.brief->'materials' AS sources, "
            "(SELECT min(x.created_at) FROM submissions x WHERE x.item_id = sub.item_id)::date AS first_written "
            "FROM submissions sub JOIN work_items w ON w.id = sub.item_id "
            "WHERE sub.student_id = :s AND sub.kind = 'notes' "
            "AND sub.version = (SELECT max(version) FROM submissions x WHERE x.item_id = sub.item_id)"
        ), {"s": student_id}).all()
    with shared_scope(engine) as c:
        materials = c.execute(text(
            "SELECT course_id, canvas_file_id, filename, kind, content_hash, posted_on, text "
            "FROM course_materials WHERE course_id = ANY(:ids) AND kind IN ('slides', 'practice') "
            "AND text IS NOT NULL ORDER BY posted_on, filename"),
            {"ids": [co.id for co in courses]}).all()
    with student_scope(engine, student_id) as c:
        # The student's own recordings ride beside the pooled material as
        # kind 'transcript': theirs, and nobody else's.
        materials = list(materials) + [
            r for r in c.execute(text(
                "SELECT course_id, NULL AS canvas_file_id, filename, 'transcript' AS kind, content_hash, "
                "posted_on, text FROM recordings WHERE student_id = :s ORDER BY posted_on"), {"s": student_id}).all()]
        # And what the student's Canvas extension sent (decision 2026-10-12), theirs alone too.
        materials += c.execute(text(
            "SELECT course_id, canvas_file_id, filename, kind, file_key AS content_hash, posted_on, text "
            "FROM extension_files WHERE student_id = :s AND course_id = ANY(:ids) AND kind IN ('slides', 'practice') "
            "AND text IS NOT NULL ORDER BY posted_on, filename"),
            {"s": student_id, "ids": [co.id for co in courses]}).all()

    exams = _exams(courses)
    staged = 0
    for co in courses:
        mine = [e for e in exams if e.course == co.code]
        for exam in mine:
            if not (today < exam.on <= today + timedelta(days=MOCK_LEAD_DAYS)):
                continue
            start, end = window(exam, exams)
            chapters = chapters_named(exam.covers)
            picked_notes, picked_materials = [], []
            for n in notes:
                if n.course_id != co.id:
                    continue
                chapter = chapter_of(n.meta.get("chapter") or "")
                if chapters and chapter is not None:
                    if chapter in chapters:
                        picked_notes.append(n)
                    continue
                if _in_window(n.written, start, end):
                    picked_notes.append(n)
            for m in materials:
                if m.course_id != co.id or m.kind == "practice":
                    continue
                chapter = chapter_of(m.filename or "")
                if chapters and chapter is not None and m.kind == "slides":
                    if chapter in chapters:
                        picked_materials.append(m)
                    continue
                if _in_window(m.posted_on, start, end):
                    picked_materials.append(m)
            practice = [m for m in materials if m.course_id == co.id and m.kind == "practice"]
            names = sorted([f"note:{n.id}" + (" (lecture)" if n.from_lecture else "") for n in picked_notes]
                           + [f"{m.kind}:{m.content_hash}" for m in picked_materials + practice])
            fingerprint = hashlib.sha256("\n".join(names).encode()).hexdigest()[:16]
            lecture = any(n.from_lecture for n in picked_notes) or any(
                m.kind == "transcript" for m in picked_materials)
            key = f"{exam.course}:{exam.title}:{exam.on.isoformat()}"
            with student_scope(engine, student_id) as c:
                done_rows = c.execute(text(
                    "SELECT brief->>'through' AS through FROM work_items "
                    "WHERE student_id = :s AND kind = 'mock_exam' AND status = 'done' AND brief->>'exam_key' = :k"),
                    {"s": student_id, "k": key}).all()
            # What was taught since the last written paper is new to this one (Ari, 2026-09-29).
            since = max((date.fromisoformat(r.through) for r in done_rows if r.through), default=None)
            is_new = lambda when: since is not None and when is not None and when > since
            base = {
                "private": PRIVATE_NOTE,
                "course": co.code,
                "exam": {"title": exam.title, "date": exam.on.isoformat(), "kind": exam.kind,
                         "cumulative": exam.cumulative, "covers": exam.covers,
                         "coverage_quote": exam.coverage_quote},
                "coverage": coverage_line(exam, start),
                "notes": [{"chapter": n.meta.get("chapter"), "from_lecture": bool(n.from_lecture),
                           "new": is_new(_taught(n)), "markdown": without_policy_block(n.content)[:100_000]}
                          for n in picked_notes],
                "materials": [{"name": m.filename, "kind": m.kind, "posted_on": str(m.posted_on or ""),
                               "new": is_new(m.posted_on), "text": (m.text or "")[:60_000]}
                              for m in picked_materials if m.kind != "practice"],
                "practice": ([{"name": m.filename, "text": (m.text or "")[:60_000]} for m in practice] or None),
                "practice_rule": ("Past papers and practice sets are posted for this course: match their "
                                  "shape, length and question style; do not copy their questions."
                                  if practice else None),
                "emphasis": emphasis.brief_section(emphasis.for_course(engine, student_id, co.id)),
                "weighting": (
                    "Lean on the recorded lecture material: the transcripts and the notes marked "
                    "as written from a recorded lecture. What the lecturer chose to say, repeat, or "
                    "work through in class is what gets examined; the slides fill in what the "
                    "lectures did not reach." if lecture else None),
                "shape": "QUESTIONS then ANSWERS, every answer worked, at the length of the real paper.",
                "through": today.isoformat(),
                "cutoff": (f"This paper covers what was taught through {today:%a %-d %b}; lectures after "
                           "that are not in it. Say so in the paper's first line."),
                "new_since": since.isoformat() if since else None,
                "new_rule": (f"The notes and material marked new were taught after the papers written through "
                             f"{since:%a %-d %b}. Weight this paper toward them; the earlier papers already "
                             "tested the rest." if since else None),
            }
            # Round one is the first pass: nothing in it is new, whatever a sibling has been written
            # through (review 2026-09-30).
            first = {**base, "new_since": None, "new_rule": None,
                     "notes": [{**n, "new": False} for n in base["notes"]],
                     "materials": [{**m, "new": False} for m in base["materials"]]}
            with student_scope(engine, student_id) as c:
                # Retire the papers nobody has touched that were staged from an older source set: a
                # queued one, or a claim that lapsed. A paper the agent declined stays parked, and one
                # it is writing stays under it (review 2026-09-30).
                c.execute(text(
                    "DELETE FROM work_items WHERE id IN (SELECT w.id FROM work_items w "
                    "WHERE w.student_id = :s AND w.kind = 'mock_exam' "
                    "AND w.brief->>'exam_key' = :k AND w.brief->>'fingerprint' <> :f "
                    "AND (w.status = 'queued' OR (w.status = 'claimed' AND w.claimed_until < now())) " + BY_ID + ")"
                ), {"s": student_id, "k": key, "f": fingerprint})
                # A level still held from an older source set (written, declined or being written) is
                # not staged again.
                held = {r[0] for r in c.execute(text(
                    "SELECT brief->>'level' FROM work_items WHERE student_id = :s AND kind = 'mock_exam' "
                    "AND brief->>'exam_key' = :k AND brief->>'fingerprint' <> :f"),
                    {"s": student_id, "k": key, "f": fingerprint})}
                days_out = (exam.on - today).days
                for level, lead in PAPERS:
                    if days_out > lead or level in held:
                        continue
                    brief = {**(first if lead == MOCK_LEAD_DAYS else base), "level": level,
                             "level_guidance": LEVEL_GUIDANCE[level], "exam_key": key, "fingerprint": fingerprint}
                    done = c.execute(text(
                        "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                        "SELECT :s, 'mock_exam', :c, :h, :t, :b WHERE " + FINN_ON + " "
                        "ON CONFLICT (student_id, kind, source_hash) DO NOTHING RETURNING id"
                    ), {"s": student_id, "c": co.id,
                        "h": hashlib.sha256(f"{key}:{fingerprint}:{level}".encode()).hexdigest(),
                        "t": f"{co.code}: {exam.title} — {PAPER_NAMES[level]} paper",
                        "b": _brief_json(brief)}).scalar()
                    if done:
                        events.emit(c, student_id, "work.queued",
                                    f"{co.code}: {exam.title} — {PAPER_NAMES[level]} paper",
                                    course=co.code, ref=str(done))
                    staged += 1 if done else 0
    return staged


def _taught(note) -> date | None:
    """When a note's material was taught: the latest posting date among the
    files its item was staged from, else the day its first version was
    written. Not the latest version's date, which a rewrite or a backlog
    caught up late moves (review 2026-09-30)."""
    posted = []
    for m in note.sources if isinstance(note.sources, list) else []:
        try:
            posted.append(date.fromisoformat(str(m.get("posted_on") or "")[:10]))
        except (AttributeError, ValueError):
            continue
    return max(posted, default=note.first_written)


LEVEL_GUIDANCE = {
    "easy": "the core ideas one at a time, the way a first practice run should feel",
    "moderate": "apply and compare ideas across lectures, at the length of the real paper",
    "hard": "multi-step synthesis; every question needs two or more ideas combined",
    "advanced-moderate": "the real paper's length and style, pitched a step above it, weighted to what "
                         "was taught since the first round",
    "advanced-hard": "past the real paper: edge cases, unstated assumptions, the questions that "
                     "separate the top of the class",
    "advanced-hard-2": "past the real paper, again, with new questions and weighted to the latest "
                       "lectures; do not repeat the earlier advanced hard paper",
}
PAPER_NAMES = {"easy": "easy", "moderate": "moderate", "hard": "hard", "advanced-moderate": "advanced moderate",
               "advanced-hard": "advanced hard", "advanced-hard-2": "second advanced hard"}
