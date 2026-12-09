#!/usr/bin/env python3
"""Upload every drafted assignment to Drive and record where it landed.

    PYTHONPATH=src python scripts/upload_drafts.py [--dry-run]

Run scripts/homework_prep.py first to stage briefs, and let a session fill in
the Draft section; this uploads the ones that have been drafted.

A brief still carrying the placeholder is SKIPPED. Uploading one would put an
empty document in Drive under a title claiming it was homework, which is worse
than no document because it looks finished.

Each Doc leads with a link to the Canvas assignment page it was drafted from,
so the work and the thing it is graded against are one tap apart -- which is
the whole reason for uploading rather than leaving the markdown on the laptop.

Re-running REPLACES the document it made before rather than minting a new one,
so a link already open in Ari's browser keeps working after a redraft.

Exit 0 = nothing to do, 10 = something uploaded, 1 = error.
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.drive import (DriveNotEnabled, ROOT_FOLDER,  # noqa: E402
                         doc_id, doc_url, drive_service, ensure_folder,
                         folder_path, term_label, upload_binary, upload_html)
from studybuddy.dashboard import display_name                # noqa: E402
from studybuddy.extract.syllabus import load_extract         # noqa: E402
from studybuddy.homework import (SOURCE_EXTENSIONS, brief_due,  # noqa: E402
                            brief_fields, brief_title, draft_html,
                            draft_is_ready, needs_you)
from studybuddy.source import (UnsafeName, fallback_name,  # noqa: E402
                          safe_name, syntax_check)
from studybuddy.latex import LatexError, LatexUnavailable, compile_pdf  # noqa: E402
from studybuddy.proofread import proofread                   # noqa: E402

DRAFT_DIR = ROOT / "data" / "drafts"
REGISTRY = ROOT / "data" / "homework-docs.json"
XLSX_MIME = ("application/vnd.openxmlformats-officedocument"
             ".spreadsheetml.sheet")


def _token_ready() -> bool:
    """Whether a cached Drive grant exists.

    Checked BEFORE building the client: without a token the OAuth flow opens a
    browser and waits, and the sweep runs headless under launchd. A hung
    nightly job is far worse than a skipped upload.
    """
    import os
    return Path(os.getenv("GOOGLE_DRIVE_TOKEN_PATH",
                          "./token-drive.json")).exists()


def load_registry() -> dict:
    if not REGISTRY.exists():
        return {"_comment": [
            "Uploaded homework drafts. Key is the draft filename stem.",
            "Written by scripts/upload_drafts.py, read by the dashboard.",
            "`doc` is regenerated in place on a redraft, so the link is stable.",
        ], "drafts": {}}
    return json.loads(REGISTRY.read_text())


def save_registry(registry: dict) -> None:
    """Replace the registry atomically.

    Written after every uploaded row, so a crash mid-sweep keeps the ids of
    what already went up. A plain write_text truncates first: a crash inside
    it would leave invalid JSON that load_registry cannot read, and the next
    sweep would mint a second copy of every Doc.

    Unique per call: a manual run overlapping the nightly sweep must not
    truncate the temporary file the other is still writing.
    """
    import tempfile
    fd, name = tempfile.mkstemp(dir=REGISTRY.parent, prefix=REGISTRY.name,
                                suffix=".tmp")
    with open(fd, "w") as out:
        out.write(json.dumps(registry, indent=2) + "\n")
    Path(name).replace(REGISTRY)


def course_of(title: str) -> str:
    """`PHY-1021` out of `PHY-1021: Problem Set 3`.

    Taken from the brief's own heading rather than the filename: homework_prep
    names files with the full Canvas section code (POL-1301-331), and the
    folder tree is keyed on the bare course code.
    """
    head = title.split(":", 1)[0].strip()
    bits = head.split("-")
    return "-".join(bits[:2]) if len(bits) >= 2 else head


def _print_findings(label: str, text: str) -> None:
    for finding in proofread(text):
        print(f"    {label}: {finding}")


def _run(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    if not DRAFT_DIR.exists():
        print("no drafts directory -- run scripts/homework_prep.py first")
        return 0

    ready: list[tuple[Path, str]] = []
    # Briefs a session could not start because they need a decision from Ari
    # first. Nothing is uploaded for them -- there is no draft to upload -- but
    # they are REGISTERED so the dashboard can say they are waiting on him.
    waiting: list[tuple[Path, str]] = []
    skipped = 0
    for path in sorted(DRAFT_DIR.glob("*.md")):
        text = path.read_text()
        if draft_is_ready(text):
            ready.append((path, text))
        elif needs_you(text):
            waiting.append((path, text))
        else:
            skipped += 1

    if not ready and not waiting:
        print(f"nothing drafted yet ({skipped} staged but undrafted)")
        return 0

    if dry:
        print(f"{len(ready)} draft(s) would be uploaded:")
        for path, text in ready:
            print(f"  {path.stem}: {brief_title(text)}")
            _print_findings(path.stem, text)
        for path, text in waiting:
            print(f"  {path.stem}: {brief_title(text)} -- waiting on you: "
                  f"{needs_you(text)}")
        return 0

    if not _token_ready():
        print("no Drive token yet. Run scripts/upload_note_docs.py once "
              "interactively to grant access, then re-run this.")
        return 1

    registry = load_registry()
    entries = registry.setdefault("drafts", {})

    for path, text in waiting:
        title = brief_title(text) or path.stem
        fields = brief_fields(text)
        # No `doc`: the dashboard renders the row without one and with the
        # reason instead. Overwritten by the real entry once a draft exists.
        # The private file ids are KEPT: a draft that went up, was sent back
        # to Ari and is drafted again replaces its uploaded files rather
        # than minting a second set. (The Doc is keyed on its cleared `doc`
        # URL and is not covered by this; that predates the source path.)
        kept = {k: v for k, v in entries.get(path.stem, {}).items()
                if k.endswith("_id")}
        entries[path.stem] = {
            "course": course_of(title),
            "title": title.split(":", 1)[1].strip() if ":" in title else title,
            "doc": "",
            "canvas": fields.get("Canvas", ""),
            "due": fields.get("Due", ""),
            "due_iso": (due.isoformat() if (due := brief_due(text)) else ""),
            "uploaded": "",
            "sheet": "",
            "sheet_id": "",
            "pdf": "",
            "pdf_id": "",
            "tex": "",
            "tex_id": "",
            "source": "",
            "source_id": "",
            "source_name": "",
            "needs": needs_you(text),
            **kept,
        }
        print(f"  {course_of(title)}: {title} -- waiting on you: {needs_you(text)}")

    if not ready:
        save_registry(registry)
        print(f"nothing to upload; {len(waiting)} waiting on you, "
              f"index at {REGISTRY.name}")
        return 10

    service = drive_service()
    term = term_label(date.today())
    uploaded = 0

    for path, text in ready:
        title = brief_title(text) or path.stem
        fields = brief_fields(text)
        code = course_of(title)
        extract = load_extract(code)
        name = display_name(getattr(extract, "course_name", "") or "", code)

        previous = entries.get(path.stem, {})
        existing = doc_id(previous.get("doc", ""))

        folder = folder_path(service, ROOT_FOLDER, term, name)
        folder = ensure_folder(service, "Homework", folder)

        # Grammar and spelling over the Draft section only, printed and never
        # blocking: a typo is Ari's to fix, and the Doc still goes up.
        _print_findings(code, text)

        doc_name = f"{title} — Draft"
        file_id = upload_html(service, doc_name, draft_html(text), existing)
        if not existing:
            # Only a NEW document needs placing; replacing one leaves it where
            # it already is, and moving it every run would fight a manual tidy.
            service.files().update(fileId=file_id, addParents=folder,
                                   fields="id").execute()

        # A spreadsheet assignment leaves a workbook beside the brief. It is
        # uploaded AS-IS rather than converted to a Google Sheet: this is the
        # file Ari hands to Canvas, and a round trip through Sheets can move
        # formulas and formatting that the grader is marking.
        sheet = path.with_suffix(".xlsx")
        if sheet.exists():
            prior = doc_id(previous.get("sheet_id", "")) or previous.get("sheet_id", "")
            sheet_id = upload_binary(
                service, f"{title} — Workbook.xlsx", sheet, XLSX_MIME,
                parent=folder, file_id=prior)
            sheet_link = f"https://drive.google.com/file/d/{sheet_id}/view"
            print(f"  {code}: {sheet.name}")
        else:
            sheet_id, sheet_link = "", ""

        # A code assignment leaves <stem>.<ext> beside the brief (decision
        # 2026-09-07). Uploaded as-is under the name the prompt asks for,
        # since that is the file handed in. A syntax error is printed and
        # the file still goes up: the student sees it, and a draft that
        # does not parse is still theirs to fix.
        source_id = source_link = source_name = ""
        for ext in SOURCE_EXTENSIONS:
            src = path.with_suffix(f".{ext}")
            if src.exists():
                # Validated: the field is parsed out of a brief that embeds
                # the Canvas prompt, so a crafted line could name a path.
                try:
                    source_name = safe_name(fields.get("Source name", ""))
                except UnsafeName:
                    source_name = fallback_name(title, ext)
                problem = syntax_check(src, source_name)
                if problem:
                    print(f"  {code}: {src.name}: {problem}")
                source_id = upload_binary(
                    service, source_name, src, "text/plain",
                    parent=folder, file_id=previous.get("source_id", ""))
                source_link = f"https://drive.google.com/file/d/{source_id}/view"
                entries[path.stem] = {**previous, "source": source_link,
                                      "source_id": source_id,
                                      "source_name": source_name}
                save_registry(registry)
                previous = entries[path.stem]
                print(f"  {code}: {source_name}")
                break

        # A maths assignment leaves a .tex beside the brief (decision
        # 2026-09-07). Compiled here, at upload, so the PDF is always built
        # from the .tex as it stands -- an edit to the source after a stale
        # PDF was made would otherwise hand in the old work. The LINKS are
        # rebuilt from scratch every run, never carried over: a compile
        # failure or a missing engine is reported, the Doc still goes up,
        # and the dashboard shows no PDF rather than one older than the
        # source. The file ids ARE carried over while the .tex exists, so
        # the next good compile replaces the same Drive file.
        #
        # The source goes up beside the PDF. For most courses the PDF is
        # what Canvas takes; where Canvas lists tex and not pdf the source is
        # the submission, and either way it is what a student pastes into
        # Overleaf from a phone.
        pdf_id = pdf_link = tex_id = tex_link = ""
        tex = path.with_suffix(".tex")
        if tex.exists():
            pdf_id = previous.get("pdf_id", "")
            tex_id = upload_binary(
                service, f"{title} — Draft.tex", tex, "text/x-tex",
                parent=folder, file_id=previous.get("tex_id", ""))
            tex_link = f"https://drive.google.com/file/d/{tex_id}/view"
            # Checkpoint before the compile and the PDF upload, either of
            # which can fail: the new source id must not be lost (a retry
            # would mint a second file), and the old PDF link must already
            # be gone (the dashboard would otherwise keep offering a PDF
            # older than the source just uploaded).
            entries[path.stem] = {**previous, "tex": tex_link,
                                  "tex_id": tex_id, "pdf": ""}
            save_registry(registry)
            previous = entries[path.stem]
            try:
                pdf = compile_pdf(tex)
            except (LatexUnavailable, LatexError) as exc:
                print(f"  {code}: {tex.name} not compiled -- {exc}")
            else:
                pdf_id = upload_binary(
                    service, f"{title} — Draft.pdf", pdf, "application/pdf",
                    parent=folder, file_id=pdf_id)
                pdf_link = f"https://drive.google.com/file/d/{pdf_id}/view"
                print(f"  {code}: {pdf.name}")

        entries[path.stem] = {
            "course": code,
            "title": title.split(":", 1)[1].strip() if ":" in title else title,
            "doc": doc_url(file_id),
            "canvas": fields.get("Canvas", ""),
            "due": fields.get("Due", ""),
            # The same deadline as a value. The dashboard sorts on this and
            # reformats it into the `Wed 09 Sep` the Due next list uses; the
            # display string above is kept because it is what the brief says.
            "due_iso": (due.isoformat() if (due := brief_due(text)) else ""),
            "uploaded": datetime.now().isoformat(timespec="seconds"),
            # Empty for a prose assignment, which is most of them.
            "sheet": sheet_link,
            "sheet_id": sheet_id,
            # Empty unless a .tex exists beside the brief.
            "pdf": pdf_link,
            "pdf_id": pdf_id,
            "tex": tex_link,
            "tex_id": tex_id,
            "source": source_link,
            "source_id": source_id,
            "source_name": source_name,
        }

        # Written after EVERY row, not once at the end: an upload that raises
        # on a later draft would otherwise discard this row's new file ids
        # (a second copy is minted on retry) and its dropped links (the
        # dashboard keeps promoting a PDF older than its source).
        save_registry(registry)
        print(f"  {code}: {doc_name}")
        uploaded += 1

    print(f"{uploaded} draft(s) uploaded; index at {REGISTRY.name}")
    return 10


def main(argv: list[str]) -> int:
    try:
        return _run(argv)
    except DriveNotEnabled as exc:
        print(f"\n{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
