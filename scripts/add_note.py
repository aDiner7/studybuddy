"""Record a week's notes/quiz as an index entry, validating as it writes.

    PYTHONPATH=src python scripts/add_note.py \
        --course COM-1320 --week 2026-02-02 --title "Git and GitHub" \
        --summary "..." --notes-url https://... --quiz-url https://... \
        --source 02.1-Intro-to-Git.pdf

Writes data/notes/<COURSE>/<week>-<slug>.md and then PARSES IT BACK, failing
loudly if the result is not readable. The daily task calls this rather than
hand-writing frontmatter, because a malformed note is a silent empty card on the
dashboard -- and a URL contains a colon, which is exactly the kind of thing
hand-written frontmatter gets wrong.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

from studybuddy.notes import parse_note, valid_mermaid


def shown(path: Path) -> str:
    """Repo-relative when it is inside the repo, absolute otherwise."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)

ROOT = Path(__file__).resolve().parents[1]
# Overridable so a test can write somewhere other than the real vault.
NOTES_DIR = Path(os.environ.get("CANVAS_NOTES_DIR", ROOT / "data" / "notes"))


def slug(text: str) -> str:
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")


# Singular "Ch 2" / "Chapter 14" / "Ch. 3" names a chapter deck. Plural
# "Chapters 1- 2" is a practice set that BELONGS to a chapter and is skipped
# by the "(?!s)" so it never reads as a second chapter.
_CHAPTER = re.compile(r"\bCh(?:apter)?(?!s)\.?\s*(\d+)\b", re.IGNORECASE)


def chapters_in(source: str) -> set[str]:
    """The distinct chapter numbers a --source list names."""
    return {m.group(1) for m in _CHAPTER.finditer(source)}


def publish_commands() -> list[list[str]]:
    """Build the documents, then upload them. In that order.

    upload_note_docs.py uploads whatever build_note_docs.py last produced, so
    running these the other way round would upload the PREVIOUS render of the
    note just written -- which looks like it worked and silently is not the
    note you wrote.
    """
    return [[sys.executable, str(ROOT / "scripts" / "build_note_docs.py")],
            [sys.executable, str(ROOT / "scripts" / "upload_note_docs.py")]]


def publish(runner=None) -> bool:
    """Turn the note into its Google Docs NOW, not at the next sweep.

    The docs step is stage 8 of the sweep, which runs at 07:00, 15:00 and
    20:00. A note written just after one waited up to twelve hours for its
    Doc, and in the meantime the dashboard showed the card with no link --
    which reads as a broken feature rather than a pending one.

    NEVER fails the caller. The note is already on disk and correct; Drive
    being unreachable is a reason to say so and move on, not to report that
    the note was not written. Returns whether every step succeeded.
    """
    import subprocess

    def run(cmd):
        return subprocess.run(cmd, cwd=ROOT,
                              env={**os.environ, "PYTHONPATH": "src"}).returncode

    runner = runner or run
    for cmd in publish_commands():
        # upload_note_docs.py exits 10 for "something uploaded", 0 for
        # "nothing to do". Both are success.
        if runner(cmd) not in (0, 10):
            print(f"note written, but publishing stopped at "
                  f"{Path(cmd[-1]).name}. Re-run "
                  f"scripts/upload_note_docs.py when Drive is reachable.",
                  file=sys.stderr)
            return False
    return True


def strip_course_code(text: str, course: str) -> str:
    """Drop `CODE Notes: ` or `CODE: ` from the front of a block's first line.

    A visible DEPT-NNNN anywhere on the dashboard is a tested invariant; the
    course is already the note's course. Three FYWR notes opened with
    "FYWR-1020 Notes: ..." and the page failed that test -- 2026-09-06.
    """
    return re.sub(rf"^{re.escape(course)}\s*(?:Notes\s*)?[:\u2014-]?\s*", "", text, count=1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--course", required=True)
    ap.add_argument("--week", required=True, help="ISO date of that week's Monday")
    ap.add_argument("--title", required=True)
    ap.add_argument("--summary", required=True,
                    help="2-3 sentences: what the week was about. Shown on the dashboard.")
    ap.add_argument("--notes-url", default="")
    ap.add_argument("--quiz-url", default="")
    ap.add_argument("--source", default="", help="the slide deck it came from")
    ap.add_argument("--also", action="store_true",
                    help="add a SECOND entry for a week that already has one "
                         "-- a twice-weekly course, or a lecture alongside the "
                         "syllabus write-up")
    ap.add_argument("--notes-file", default="",
                    help="file holding the FULL notes text, stored in the repo so "
                         "the content survives the Google Doc being deleted")
    ap.add_argument("--quiz-file", default="", help="file holding the full quiz text")
    ap.add_argument("--diagram-file", default="",
                    help="file holding Mermaid source for the concept diagram. "
                         "Rejected unless it is plausibly Mermaid: prose in "
                         "that block renders as a red error box on the page.")
    ap.add_argument("--no-publish", action="store_true",
                    help="write the note only; do not build or upload its docs")
    ap.add_argument("--publish-dry-run", action="store_true",
                    help="print what publishing would run, and run nothing")
    args = ap.parse_args()

    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.week):
        print(f"--week must be an ISO date, got {args.week!r}", file=sys.stderr)
        return 2
    # Every chapter is its own doc (decisions/2026-09-02-every-chapter-is-
    # its-own-doc.md). ECO-1010 Chapter 1 was folded into the Chapter 2 note
    # because nothing stopped it, and to Ari that read as the chapter having
    # been skipped. Two chapter numbers in one source list is that mistake
    # about to happen again; refuse, and say which chapters to split.
    chapters = chapters_in(args.source)
    if len(chapters) > 1:
        print("--source names chapters " + ", ".join(sorted(chapters, key=int))
              + " -- one chapter is one entry. Write each chapter as its own "
              "note (pass --also for the second one in a week), with the "
              "handouts and practice sets that belong to it.", file=sys.stderr)
        return 2
    for label, url in (("--notes-url", args.notes_url), ("--quiz-url", args.quiz_url)):
        if url and not url.startswith("https://"):
            print(f"{label} must be an https URL, got {url!r}", file=sys.stderr)
            return 2

    # The Google Doc is where these are READ; this file is where they are KEPT.
    # Storing only a link would mean a deleted Doc loses the content entirely,
    # which is not a backup. The dashboard still shows just the summary, so
    # carrying the full text here costs nothing on the page.
    body_parts = []
    if args.source:
        body_parts.append(f"Source deck: {args.source}")
    # This caveat goes BEFORE the sections, not after: section_of() reads to the
    # next "## " heading, so a trailing paragraph is swallowed into whichever
    # section happens to be last -- it landed inside a Mermaid block and would
    # have rendered as a diagram error.
    if not (args.notes_file or args.quiz_file):
        body_parts.append(
            "Full text lives in the linked Google Doc only -- no local copy was "
            "supplied, so this entry is a link, not a backup.")
    for label, path_str in (("NOTES", args.notes_file), ("QUIZ", args.quiz_file),
                            ("DIAGRAM", args.diagram_file)):
        if not path_str:
            continue
        source = Path(path_str)
        if not source.exists():
            print(f"--{label.lower()}-file not found: {source}", file=sys.stderr)
            return 2
        text_block = strip_course_code(source.read_text().strip(), args.course)
        if not text_block:
            print(f"--{label.lower()}-file is empty: {source}", file=sys.stderr)
            return 2
        if label == "DIAGRAM" and not valid_mermaid(text_block):
            print("--diagram-file does not look like Mermaid (expected a line "
                  "such as 'graph TD' and balanced brackets). Refusing: prose "
                  "in that block renders as a red error box on the dashboard.",
                  file=sys.stderr)
            return 2
        body_parts.append(f"## {label}\n\n{text_block}")
    body = "\n\n".join(body_parts)

    lines = ["---", f"course: {args.course}", f"week: {args.week}",
             f"title: {args.title}", "kind: notes", f"summary: {args.summary}"]
    if args.notes_url:
        lines.append(f"notes_url: {args.notes_url}")
    if args.quiz_url:
        lines.append(f"quiz_url: {args.quiz_url}")
    lines += ["---", "", body, ""]
    text = "\n".join(lines)

    try:
        note = parse_note(text)
    except ValueError as exc:
        print(f"refusing to write an unreadable note: {exc}", file=sys.stderr)
        return 1
    if args.notes_url and note.notes_url != args.notes_url:
        print("notes_url did not survive parsing -- check for a newline in --summary",
              file=sys.stderr)
        return 1

    folder = NOTES_DIR / args.course
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{args.week}-{slug(args.title)}.md"

    # The slug comes from the title, so re-running with a reworded title
    # silently writes a SECOND file and the dashboard renders the week twice.
    # Refuse by default rather than guess which is real.
    #
    # But a week legitimately holds more than one entry: POL-1101 meets Monday
    # AND Wednesday, so two lectures in one week is the normal case, not an
    # accident -- and a syllabus write-up is not the same material as the
    # lecture it precedes. --also says the caller means it, which keeps the
    # guard useful against the reworded-title mistake it was built for.
    clash = [p for p in folder.glob(f"{args.week}-*.md") if p != path]
    if clash and not args.also:
        print(f"{args.course} {args.week} already has an entry: "
              f"{shown(clash[0])}\n"
              "Reuse its title to replace it, pass --also to add a second "
              "entry for the same week, or remove that file.",
              file=sys.stderr)
        return 1

    path.write_text(text)
    print(f"wrote {shown(path)}")

    # Publish by DEFAULT. Leaving it to the sweep is what made a fresh note
    # sit on the board without a Doc link for hours.
    if args.no_publish:
        return 0
    if args.publish_dry_run:
        for cmd in publish_commands():
            print("would run: " + Path(cmd[-1]).name)
        return 0
    publish()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
