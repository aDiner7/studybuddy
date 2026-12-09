"""Upload the generated documents to Drive and record where they landed.

    PYTHONPATH=src python scripts/upload_note_docs.py [--dry-run]

Run scripts/build_note_docs.py first; this uploads what that produced.

The FIRST run opens a browser once to grant `drive.file` -- access to files
this tool creates, and nothing else. The grant is cached in
GOOGLE_DRIVE_TOKEN_PATH (default ./token-drive.json, gitignored) and is
separate from the calendar token on purpose: one grant should not be able to
both write the calendar and touch Drive.

Re-running REPLACES the documents it made before rather than minting new ones,
so a link already in Ari's browser keeps working after a restyle.

Exit 0 = nothing to do, 10 = something uploaded, 1 = error.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.drive import (DriveNotEnabled, ROOT_FOLDER,  # noqa: E402
                                current_courses, doc_id, doc_url,
                                drive_service, ensure_course_tree, find_in,
                                folder_path, place, term_label, upload_binary,
                                upload_html)
from studybuddy.dashboard import display_name                 # noqa: E402
from studybuddy.extract.syllabus import load_extract          # noqa: E402
from studybuddy.notes import parse_note
from studybuddy.review import week_title  # noqa: E402
from studybuddy.transcribe import transcript_slug  # noqa: E402                       # noqa: E402
from studybuddy.transcribe import AUDIO_SUFFIXES              # noqa: E402

from datetime import date                                       # noqa: E402

NOTES_DIR = ROOT / "data" / "notes"
RECORDINGS_DIR = ROOT / "data" / "recordings"
TRANSCRIPT_DIR = ROOT / "data" / "cache" / "transcripts"
AUDIO_MIME = {".m4a": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav",
              ".aiff": "audio/aiff", ".aif": "audio/aiff", ".caf": "audio/x-caf",
              ".mp4": "video/mp4", ".mov": "video/quicktime"}
DOCS_DIR = ROOT / "data" / "cache" / "note-docs"
REGISTRY = ROOT / "data" / "course-docs.json"
WEEK_REGISTRY = ROOT / "data" / "week-docs.json"


def _set_frontmatter(path: Path, key: str, value: str) -> None:
    """Rewrite one frontmatter field in place, leaving the rest untouched."""
    lines = path.read_text().split("\n")
    out, done, inside = [], False, False
    for i, line in enumerate(lines):
        if line.strip() == "---":
            # Closing fence: add the key if the file never had it.
            if inside and not done:
                out.append(f"{key}: {value}")
                done = True
            inside = not inside if i or line.strip() == "---" else inside
            out.append(line)
            continue
        if inside and line.startswith(f"{key}:"):
            out.append(f"{key}: {value}")
            done = True
            continue
        out.append(line)
    path.write_text("\n".join(out))


def main(argv: list[str]) -> int:
    try:
        return _run(argv)
    except DriveNotEnabled as exc:
        print(f"\n{exc}")
        return 1


def _token_ready() -> bool:
    """Whether a cached Drive grant exists.

    Checked BEFORE building the client: without a token the OAuth flow opens a
    browser and waits, and the sweep runs headless under launchd. A hung
    nightly job is far worse than a skipped upload.
    """
    import os
    return Path(os.getenv("GOOGLE_DRIVE_TOKEN_PATH",
                          "./token-drive.json")).exists()


def _run(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    if not dry and not _token_ready():
        print("no Drive grant yet -- documents were generated but not uploaded."
              "\n  Run this once, at a terminal, to authorise:"
              "\n    PYTHONPATH=src python scripts/upload_note_docs.py")
        return 0
    if not DOCS_DIR.exists():
        print("nothing generated yet -- run scripts/build_note_docs.py")
        return 0

    service = None if dry else drive_service()
    registry = json.loads(REGISTRY.read_text()) if REGISTRY.exists() else {}
    docs = registry.setdefault("docs", {})
    week_registry = (json.loads(WEEK_REGISTRY.read_text())
                     if WEEK_REGISTRY.exists() else {})
    week_docs = week_registry.setdefault("docs", {})
    term = term_label(date.today())
    uploaded = 0

    def course_folder(course: str, *rest: str) -> str:
        """StudyBuddy / <term> / <course> / <rest...>, created as needed."""
        extract = load_extract(course)
        name = display_name(extract.course_name if extract else "", course)
        return folder_path(service, ROOT_FOLDER, term, name, *rest)

    # --- folders for every course, before any material exists ---------------
    # A class added to Canvas gets its folders on the next sweep, so the place
    # to put its first lecture is already there before there is a first
    # lecture. Without this only courses that already have notes get a home,
    # which is every course except the ones that need one most.
    # Current courses, plus any past course that still holds material -- a
    # finished course whose notes are in Drive should have the same shape as
    # the rest, not a partial one left over from before this existed.
    with_material = {p.parent.name for p in NOTES_DIR.glob("**/*.md")}
    wanted = {code: extract for code, extract in current_courses()}
    for code in sorted(with_material - set(wanted)):
        wanted[code] = load_extract(code)
    for code in sorted(wanted):
        extract = wanted[code]
        name = display_name(getattr(extract, "course_name", "") or "", code)
        print(f"  {'would create' if dry else 'folders for'} {name}")
        if not dry:
            ensure_course_tree(service, code, extract, term)

    # --- one document per lecture, plus its quiz ----------------------------
    # One document that will not upload must not stop the rest: the loop
    # used to die on the first refusal, and everything after it -- the
    # other lectures, the week and course documents -- went unuploaded for
    # as long as that one file stayed broken.
    failed: list[str] = []
    for path in sorted(NOTES_DIR.glob("**/*.md")):
        note = parse_note(path.read_text())
        html = DOCS_DIR / note.course / f"{path.stem}.html"
        if not html.exists():
            continue
        existing = doc_id(note.notes_url)
        title = f"{note.week} · {note.title}"
        quiz_html_path = DOCS_DIR / note.course / f"QUIZ-{path.stem}.html"
        print(f"  {'would upload' if dry else 'uploading'} {note.course}/"
              f"Lectures/{title}")
        if quiz_html_path.exists():
            # Printed BEFORE the dry-run exit: a dry run that hides half the
            # work it would do is worse than no dry run.
            print(f"  {'would upload' if dry else 'uploading'} {note.course}/"
                  f"Quizzes/{title} — quiz")
        if dry:
            continue
        try:
            lectures = course_folder(note.course, "Lectures")
            new_id = upload_html(service, title, html.read_text(), existing)
            place(service, new_id, lectures)
            if new_id != existing:
                _set_frontmatter(path, "notes_url", doc_url(new_id))
            uploaded += 1

            if quiz_html_path.exists():
                quizzes = course_folder(note.course, "Quizzes")
                quiz_title = f"{note.week} · {note.title} — quiz"
                # The note's own record first, the title lookup only when
                # there is none: after a quiz Doc is replaced (see
                # drive._app_cannot_write) the old, unwritable one keeps its
                # title, and a lookup by title finds it again next sweep and
                # mints another replacement -- one more duplicate per run.
                quiz_id = upload_html(service, quiz_title,
                                      quiz_html_path.read_text(),
                                      doc_id(note.quiz_url)
                                      or find_in(service, quiz_title, quizzes))
                place(service, quiz_id, quizzes)
                _set_frontmatter(path, "quiz_url", doc_url(quiz_id))
                uploaded += 1
        except DriveNotEnabled:
            raise                           # nothing after this can work
        except Exception as exc:            # noqa: BLE001 - one note, one line
            failed.append(f"{note.course}/{title}: {type(exc).__name__}: "
                          f"{str(exc)[:200]}")
            print(f"  FAILED {note.course}/{title} -- {type(exc).__name__}; "
                  "carrying on")

    # --- one document per course per week -----------------------------------
    for html in sorted(DOCS_DIR.glob("*/WEEK-*.html")):
        course = html.parent.name
        monday = html.stem[len(f"WEEK-{course}-"):]
        title = week_title(monday, getattr(load_extract(course), "term_start", None))
        existing = doc_id(week_docs.get(f"{course}/{monday}", ""))
        print(f"  {'would upload' if dry else 'uploading'} {course}/Lectures/{title}")
        if dry:
            continue
        new_id = upload_html(service, title, html.read_text(), existing)
        place(service, new_id, course_folder(course, "Lectures"))
        week_docs[f"{course}/{monday}"] = doc_url(new_id)
        uploaded += 1

    # --- one accumulated document per course --------------------------------
    for html in sorted(DOCS_DIR.glob("*/ALL-*.html")):
        course = html.parent.name
        extract = load_extract(course)
        name = display_name(extract.course_name if extract else "", course)
        title = f"{name} — all lectures"
        existing = doc_id(docs.get(course, ""))
        print(f"  {'would upload' if dry else 'uploading'} {course}/{title}")
        if dry:
            continue
        # At the COURSE level, not inside Lectures: it is the whole term, and
        # burying it among the weeks is where a printable summary goes to die.
        parent = course_folder(course)
        new_id = upload_html(service, title, html.read_text(), existing)
        place(service, new_id, parent)
        docs[course] = doc_url(new_id)
        uploaded += 1

    # --- lecture recordings and their transcripts ---------------------------
    for audio in sorted(RECORDINGS_DIR.glob("*")) if RECORDINGS_DIR.exists() else []:
        if audio.suffix.lower() not in AUDIO_SUFFIXES:
            continue
        # Filed under the course its transcript was matched to; UNMATCHED when
        # the recording did not land in any class's slot.
        #
        # Matched on the SLUG transcribe.py files the transcript under, not on
        # the raw audio stem: it writes `<date>-<slugified stem>.txt`, so a
        # recording called "New Recording 47.m4a" becomes
        # "2026-08-31-new-recording-47.txt". The old lookup searched for
        # `<stem>.md` -- wrong extension AND wrong name -- so every recording
        # was filed UNMATCHED even when its transcript had matched a class.
        transcript = None
        if TRANSCRIPT_DIR.exists():
            wanted = transcript_slug(audio.stem)
            transcript = next(
                (p for p in TRANSCRIPT_DIR.glob("*/*.txt")
                 if p.stem.endswith(wanted)), None)
        course = transcript.parent.name if transcript else "UNMATCHED"
        print(f"  {'would upload' if dry else 'uploading'} {course}/"
              f"Voice memos/{audio.name}")
        if dry:
            continue
        memos = course_folder(course, "Voice memos")
        mime = AUDIO_MIME.get(audio.suffix.lower(), "application/octet-stream")
        upload_binary(service, audio.name, audio, mime, memos,
                      find_in(service, audio.name, memos))
        uploaded += 1
        if transcript:
            title = f"{audio.stem} — transcript"
            tid = upload_html(service, title,
                              f"<html><body><pre>{transcript.read_text()}</pre>"
                              "</body></html>",
                              find_in(service, title, memos))
            place(service, tid, memos)
            uploaded += 1

    if dry:
        print("dry run -- nothing sent")
        return 0
    REGISTRY.write_text(json.dumps(registry, indent=2) + "\n")
    WEEK_REGISTRY.write_text(json.dumps(week_registry, indent=2) + "\n")
    print(f"{uploaded} document(s) uploaded. Rebuild the dashboard to link them:"
          "\n  PYTHONPATH=src python scripts/build_dashboard.py")
    if failed:
        print(f"{len(failed)} document(s) NOT uploaded:")
        for line in failed:
            print(f"  {line}")
        return 1
    return 10 if uploaded else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
