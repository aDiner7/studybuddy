"""Rewriting a note's frontmatter after its document is uploaded."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from upload_note_docs import _set_frontmatter  # noqa: E402

NOTE = ("---\ncourse: COM-1320\nweek: 2026-02-09\ntitle: Arrays\n"
        "kind: notes\nnotes_url: https://docs.google.com/document/d/OLD/edit\n"
        "---\n\n## NOTES\n\nA line mentioning notes_url: not frontmatter.\n")


def test_the_url_is_replaced_in_place(tmp_path):
    path = tmp_path / "n.md"
    path.write_text(NOTE)
    _set_frontmatter(path, "notes_url", "https://docs.google.com/document/d/NEW/edit")
    text = path.read_text()
    assert "d/NEW/edit" in text and "d/OLD/edit" not in text


def test_a_matching_line_in_the_BODY_is_left_alone(tmp_path):
    """Only the frontmatter block is rewritten. Prose that happens to contain
    the key is note content, not configuration."""
    path = tmp_path / "n.md"
    path.write_text(NOTE)
    _set_frontmatter(path, "notes_url", "https://x/edit")
    assert "notes_url: not frontmatter." in path.read_text()


def test_a_missing_field_is_added_inside_the_fence(tmp_path):
    """Appended after the closing --- it would be body text, and the parser
    would never see it."""
    path = tmp_path / "n.md"
    path.write_text("---\ncourse: C\nweek: 2026-02-09\n---\n\nBody.\n")
    _set_frontmatter(path, "notes_url", "https://x/edit")
    text = path.read_text()
    assert "notes_url: https://x/edit" in text
    assert text.index("notes_url") < text.rindex("---")


def test_the_note_still_parses_after_rewriting(tmp_path):
    from studybuddy.notes import parse_note
    path = tmp_path / "n.md"
    path.write_text(NOTE)
    _set_frontmatter(path, "notes_url", "https://docs.google.com/document/d/NEW/edit")
    assert parse_note(path.read_text()).notes_url.endswith("d/NEW/edit")


def test_a_missing_drive_grant_skips_rather_than_hanging(tmp_path, capsys, monkeypatch):
    """Without a token the OAuth flow opens a browser and WAITS. The sweep
    runs headless under launchd, where a hung nightly job is far worse than a
    skipped upload."""
    import upload_note_docs as u
    monkeypatch.setenv("GOOGLE_DRIVE_TOKEN_PATH", str(tmp_path / "absent.json"))
    assert u.main([]) == 0
    assert "no Drive grant yet" in capsys.readouterr().out


def test_a_present_token_does_not_short_circuit(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    token.write_text("{}")
    monkeypatch.setenv("GOOGLE_DRIVE_TOKEN_PATH", str(token))
    import upload_note_docs as u
    assert u._token_ready() is True


def test_one_document_that_will_not_upload_does_not_stop_the_rest(tmp_path, capsys, monkeypatch):
    """2026-09-08: one quiz Doc refused every update, and because the loop
    died there, every lecture after it and the week and course documents
    went unuploaded for twelve sweeps. Now that note is reported and the
    rest still land; the exit code says something failed."""
    import upload_note_docs as u
    token = tmp_path / "token.json"
    token.write_text("{}")
    monkeypatch.setenv("GOOGLE_DRIVE_TOKEN_PATH", str(token))
    notes = tmp_path / "notes" / "AAA-1000"
    docs = tmp_path / "docs" / "AAA-1000"
    notes.mkdir(parents=True), docs.mkdir(parents=True)
    for stem in ("2026-01-05-bad", "2026-01-12-good"):
        (notes / f"{stem}.md").write_text(
            f"---\ncourse: AAA-1000\nweek: {stem[:10]}\ntitle: {stem[11:]}\nkind: notes\n"
            "summary: s\nquiz_url: https://docs.google.com/document/d/OLD-QUIZ/edit\n"
            "---\n\n## NOTES\n\nProse.\n")
        (docs / f"{stem}.html").write_text("<p>x</p>")
        (docs / f"QUIZ-{stem}.html").write_text("<p>q</p>")
    monkeypatch.setattr(u, "NOTES_DIR", notes.parent)
    monkeypatch.setattr(u, "DOCS_DIR", docs.parent)
    monkeypatch.setattr(u, "RECORDINGS_DIR", tmp_path / "none")
    monkeypatch.setattr(u, "REGISTRY", tmp_path / "course-docs.json")
    monkeypatch.setattr(u, "WEEK_REGISTRY", tmp_path / "week-docs.json")
    monkeypatch.setattr(u, "drive_service", lambda: object())
    monkeypatch.setattr(u, "current_courses", lambda: [])
    monkeypatch.setattr(u, "load_extract", lambda code: None)
    monkeypatch.setattr(u, "ensure_course_tree", lambda *a: "F")
    monkeypatch.setattr(u, "folder_path", lambda *a: "F")
    monkeypatch.setattr(u, "find_in", lambda *a: "BY-TITLE")
    monkeypatch.setattr(u, "place", lambda *a: None)
    asked = []

    def upload(service, title, html, file_id=""):
        asked.append((title, file_id))
        if "bad" in title:
            raise RuntimeError("refused")
        return "GOOD-ID"
    monkeypatch.setattr(u, "upload_html", upload)

    assert u.main([]) == 1
    out = capsys.readouterr().out
    assert "FAILED AAA-1000/2026-01-05 · bad" in out and "1 document(s) NOT uploaded" in out
    assert "docs.google.com/document/d/GOOD-ID" in (notes / "2026-01-12-good.md").read_text()
    assert "GOOD-ID" not in (notes / "2026-01-05-bad.md").read_text()
    # The quiz is replaced through the note's own record, not a title lookup
    # that would find the old unwritable Doc again every sweep.
    assert ("2026-01-12 · good — quiz", "OLD-QUIZ") in asked
