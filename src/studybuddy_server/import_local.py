"""Migrate a local build's `data/` folder into a hosted account
(hosted-behavior §13). Extracts, notes with their quizzes and diagrams,
homework drafts, mock exams, the registrar timetable with credits, the
prior GPA and the study preferences. Tokens are never imported: the
student pastes the Canvas token and grants Google again on the hosted
consent screen. Idempotent on each file's hash, so a re-run adds nothing.

    python -m studybuddy_server.import_local <data dir> --email <student's sign-in email>

Runs after the student has linked Canvas and one ingest has created the
course rows; a course the registrar knows and Canvas does not gets a row
with a synthetic (negative) Canvas id.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
import zlib
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from sqlalchemy import Engine, text

from studybuddy.calendar_sync import is_finished
from studybuddy.deadlines import bare_code
from studybuddy.drive import doc_id
from studybuddy.exams import LEVELS
from studybuddy.extract.syllabus import SyllabusExtract, review_flags
from studybuddy.notes import from_recording, parse_note, parse_quiz, section_of, valid_mermaid
from studybuddy_server.db import student_scope

log = logging.getLogger(__name__)


@dataclass
class ImportReport:
    extracts: int = 0
    notes: int = 0
    drafts: int = 0
    exams: int = 0
    timetable: int = 0
    skipped: int = 0
    notes_list: list[str] = field(default_factory=list)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _course_id(c, sid: uuid.UUID, university_id: uuid.UUID, code: str, name: str,
               known: dict[str, uuid.UUID]) -> uuid.UUID:
    """The course row for a bare code, by the student's enrolments first;
    otherwise created with a synthetic id and an enrolment."""
    code = bare_code(code).upper()
    if code in known:
        return known[code]
    # Namespaced to the student (Codex pass B): an unmatched course from an
    # import is this student's row, never a shared one another import could
    # land on by the same bare code.
    synthetic = -int(zlib.crc32(f"{sid}:{code}".encode()))
    cid = c.execute(text(
        "INSERT INTO courses (university_id, canvas_course_id, code, name) VALUES (:u, :c, :code, :n) "
        "ON CONFLICT (university_id, canvas_course_id) DO UPDATE SET name = EXCLUDED.name RETURNING id"
    ), {"u": university_id, "c": synthetic, "code": code, "n": name or code}).scalar_one()
    c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c) ON CONFLICT DO NOTHING"),
              {"s": sid, "c": cid})
    known[code] = cid
    return cid


def _item(c, sid: uuid.UUID, kind: str, course_id: uuid.UUID | None, source_hash: str, title: str,
          brief: dict) -> uuid.UUID | None:
    return c.execute(text(
        "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
        "VALUES (:s, :k, :c, :h, :t, :b, 'done') ON CONFLICT (student_id, kind, source_hash) DO NOTHING RETURNING id"
    ), {"s": sid, "k": kind, "c": course_id, "h": source_hash, "t": title, "b": json.dumps(brief)}).scalar()


def _submission(c, sid: uuid.UUID, item: uuid.UUID, kind: str, content: str, meta: dict,
                created: date | None = None) -> None:
    c.execute(text(
        "INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
        "VALUES (:s, :i, :k, 1, :h, :c, :m, coalesce(CAST(:d AS timestamptz), now()))"
    ), {"s": sid, "i": item, "k": kind, "h": _sha(content.encode()), "c": content, "m": json.dumps(meta),
        "d": created.isoformat() if created else None})


def _files(folder: Path, pattern: str) -> list[Path]:
    """The matching files, minus macOS AppleDouble siblings (`._name`): a
    folder zipped on a Mac carries them, and they are not text (seen live
    on 2026-09-11)."""
    return [p for p in folder.glob(pattern) if not p.name.startswith("._")]


def import_folder(engine: Engine, sid: uuid.UUID, data_dir: Path, today: date | None = None) -> ImportReport:
    data_dir = Path(data_dir)
    r = ImportReport()
    with student_scope(engine, sid) as c:
        university_id = c.execute(text("SELECT university_id FROM students WHERE id = :s"), {"s": sid}).scalar_one()
        known = {bare_code(code or "").upper(): cid for cid, code in c.execute(text(
            "SELECT co.id, co.code FROM enrolments e JOIN courses co ON co.id = e.course_id WHERE e.student_id = :s"),
            {"s": sid}).all()}

        # Extracts: the syllabus per course, current from the first file.
        for path in sorted(_files(data_dir / "extracts", "*.json")):
            raw = path.read_bytes()
            try:
                extract = SyllabusExtract.model_validate(json.loads(raw))
            except Exception as exc:                  # noqa: BLE001
                r.notes_list.append(f"{path.name}: not a valid extract ({type(exc).__name__})")
                continue
            cid = _course_id(c, sid, university_id, path.stem, extract.course_name, known)
            if is_finished(extract, today):
                # A past term's course: its notes and papers are kept, but it
                # is not a current class on the dashboard or the feed.
                c.execute(text("UPDATE enrolments SET active = false WHERE student_id = :s AND course_id = :c"),
                          {"s": sid, "c": cid})
            xid = c.execute(text(
                "INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by, flags) "
                "VALUES (:c, :h, :p, 'local-import', :f) ON CONFLICT (course_id, content_hash) DO NOTHING RETURNING id"
            ), {"c": cid, "h": _sha(raw), "p": json.dumps(extract.model_dump()),
                "f": json.dumps(review_flags(extract))}).scalar()
            if xid:
                # A canonical course (one Canvas serves) keeps its current
                # extract; an import fills the pointer only where none exists.
                c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c "
                               "AND (current_extract_id IS NULL OR canvas_course_id < 0)"), {"x": xid, "c": cid})
                r.extracts += 1
            else:
                r.skipped += 1

        # The registrar timetable with credits, and the prior GPA.
        reg = data_dir / "registrar-schedule.json"
        meetings = []
        if reg.exists():
            for row in json.loads(reg.read_text(encoding="utf-8")).get("registrations", []):
                for m in row.get("meetings", []):
                    meetings.append({"course_code": row.get("code"), "days": m.get("days", []),
                                     "start": m.get("start"), "end": m.get("end"),
                                     "room": " ".join(filter(None, [m.get("building"), m.get("room")])) or None,
                                     "credits": row.get("credit_hours")})
        gpa = data_dir / "gpa.json"
        prior = json.loads(gpa.read_text(encoding="utf-8")) if gpa.exists() else {}
        if meetings or prior.get("prior_gpa") is not None:
            c.execute(text(
                "INSERT INTO student_facts (student_id, timetable, prior_gpa, prior_credits) VALUES (:s, :t, :g, :cr) "
                "ON CONFLICT (student_id) DO UPDATE SET timetable = coalesce(EXCLUDED.timetable, student_facts.timetable), "
                "prior_gpa = coalesce(EXCLUDED.prior_gpa, student_facts.prior_gpa), "
                "prior_credits = coalesce(EXCLUDED.prior_credits, student_facts.prior_credits), updated_at = now()"
            ), {"s": sid, "t": json.dumps(meetings) if meetings else None, "g": prior.get("prior_gpa"),
                "cr": prior.get("prior_credits")})
            r.timetable = len(meetings)

        # Study preferences.
        prefs_file = data_dir / "study-preferences.json"
        if prefs_file.exists():
            p = json.loads(prefs_file.read_text(encoding="utf-8"))
            window = p.get("study_window") if p.get("study_window") in ("morning", "afternoon", "evening") else "evening"
            c.execute(text(
                "INSERT INTO preferences (student_id, study_on_shabbat, study_window, hours_per_weight_point) "
                "VALUES (:s, :sh, :w, :h) ON CONFLICT (student_id) DO UPDATE SET study_on_shabbat = EXCLUDED.study_on_shabbat, "
                "study_window = EXCLUDED.study_window, hours_per_weight_point = EXCLUDED.hours_per_weight_point"
            ), {"s": sid, "sh": bool(p.get("study_on_shabbat", False)), "w": window,
                "h": float(p.get("hours_per_weight_point", 0.15))})

        # Notes: one item and one submission per note file; quiz and diagram
        # from its sections, the old Doc kept as a link only (a Doc another
        # client made cannot be updated under drive.file; the mirror makes one).
        for path in sorted(_files(data_dir / "notes", "*/*.md")):
            raw = path.read_text(encoding="utf-8")
            try:
                note = parse_note(raw)
            except Exception as exc:                  # noqa: BLE001
                r.notes_list.append(f"{path}: unreadable note ({type(exc).__name__})")
                continue
            cid = _course_id(c, sid, university_id, note.course, note.course, known)
            item = _item(c, sid, "notes", cid, _sha(raw.encode()), f"{note.course}: {note.title}",
                         {"chapter": note.title, "imported_from": str(path.relative_to(data_dir)),
                          "from_lecture": from_recording(note)})
            if item is None:
                r.skipped += 1
                continue
            body = section_of(note.body, "NOTES") or note.body
            quiz = [{"question": q.question, "answer": q.answer} for q in parse_quiz(note.body)]
            diagram = section_of(note.body, "DIAGRAM")
            meta = {"chapter": note.title, "quiz": quiz, "week": note.week,
                    "mermaid": [diagram] if diagram and valid_mermaid(diagram) else [],
                    "from_lecture": from_recording(note), "summary": note.summary,
                    "legacy_doc_url": note.notes_url, "legacy_quiz_url": note.quiz_url}
            try:
                created = date.fromisoformat(note.week)
            except ValueError:
                created = None
            _submission(c, sid, item, "notes", f"# {note.title}\n\n{body}", meta, created)
            r.notes += 1

        # Homework drafts, with the uploaded Doc's link where the registry has one.
        docs = {}
        reg_file = data_dir / "homework-docs.json"
        if reg_file.exists():
            docs = json.loads(reg_file.read_text(encoding="utf-8")).get("drafts", {})
        for path in sorted(_files(data_dir / "drafts", "*.md")):
            raw = path.read_text(encoding="utf-8")
            head = raw.splitlines()[0].lstrip("# ").strip() if raw.strip() else path.stem
            code = head.split(":")[0]
            url = re.search(r"\*\*Canvas:\*\*\s*(\S+)", raw)
            cid = _course_id(c, sid, university_id, code, code, known) if bare_code(code) else None
            item = _item(c, sid, "homework", cid, _sha(raw.encode()), head,
                         {"canvas_url": url.group(1) if url else None, "imported_from": path.name})
            if item is None:
                r.skipped += 1
                continue
            entry = docs.get(path.stem, {})
            _submission(c, sid, item, "doc", raw, {"legacy_doc_url": entry.get("doc"), "filename": path.name})
            r.drafts += 1

        # Mock exams: one item per paper and level.
        exam_docs = {}
        ex_file = data_dir / "exam-docs.json"
        if ex_file.exists():
            exam_docs = json.loads(ex_file.read_text(encoding="utf-8")).get("exams", {})
        for path in sorted(_files(data_dir / "exams", "*.txt")):
            m = re.match(r"^(.*)-(easy|moderate|hard|extra-hard)$", path.stem)
            if not m:
                continue
            key, level = m.groups()
            raw = path.read_text(encoding="utf-8")
            entry = exam_docs.get(key, {})
            code = entry.get("course") or key.split("-exam")[0].upper()
            cid = _course_id(c, sid, university_id, code, code, known)
            title = f"{code}: {entry.get('title') or key} — {level} paper"
            item = _item(c, sid, "mock_exam", cid, _sha(raw.encode()), title,
                         {"level": level, "exam_key": f"{code}:{entry.get('title')}:{entry.get('date')}",
                          "imported_from": path.name, "retired_level": level not in LEVELS})
            if item is None:
                r.skipped += 1
                continue
            _submission(c, sid, item, "mock_exam", raw, {"level": level, "legacy_doc_url": entry.get(level)})
            r.exams += 1
    return r


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    from studybuddy_server.db import app_engine, migrate_engine

    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("--email", required=True)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    with migrate_engine().connect() as c:
        sid = c.execute(text("SELECT id FROM students WHERE email = :e AND state <> 'deleted'"),
                        {"e": args.email}).scalar()
    if sid is None:
        print(f"no account signed in as {args.email}; sign in on the site first", file=sys.stderr)
        return 1
    report = import_folder(app_engine(), sid, Path(args.data_dir))
    log.info("imported: %s", report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
