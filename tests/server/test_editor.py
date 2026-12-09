"""The on-site editor: the latest version in a box, Save is a new version
marked as edited on the site, unchanged text saves nothing, the scope
holds, and the Docs mirror hook fires."""
import uuid

from sqlalchemy import text

from studybuddy_server import auth, documents, tools
from studybuddy_server.db import student_scope
from studybuddy_server import dashboard
from tests.server.test_dashboard import NOW, _seed, client  # noqa: F401


def _ids(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT (SELECT id FROM submissions WHERE kind='doc'), "
                              "(SELECT id FROM submissions WHERE kind='notes')")).one()


def test_edit_shows_the_latest_and_save_makes_a_version(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    page = client.get(f"/work/{draft}/edit")
    assert page.status_code == 200 and "# Draft" in page.text and "Version 1" in page.text and "Preview" in page.text
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post(f"/work/{draft}/edit", data={"content": "# Draft\r\n\r\nBetter."}).status_code == 403
    r = client.post(f"/work/{draft}/edit", data={"csrf": csrf, "content": "# Draft\r\n\r\nBetter."})
    assert r.status_code == 303 and r.headers["location"].endswith("/edit?saved=1"), "the editor says Saved"
    new_id = r.headers["location"].split("/")[2]
    assert new_id != str(draft)
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT id, version, content, meta FROM submissions WHERE kind='doc' ORDER BY version")).all()
    assert [r.version for r in rows] == [1, 2] and rows[1].content == "# Draft\n\nBetter."
    assert rows[1].meta["edited_on_site"] is True
    # the old link opens the newest version; the same text again is no new version
    assert "Version 2" in client.get(f"/work/{draft}/edit").text
    again = client.post(f"/work/{draft}/edit", data={"csrf": csrf, "content": "# Draft\n\nBetter."})
    assert again.headers["location"].split("/")[2] == new_id
    assert client.get(f"/work/{new_id}.md").text == "# Draft\n\nBetter."
    assert "Better." in "".join(p.get_text() for p in __import__("pymupdf").open(
        stream=client.get(f"/work/{new_id}.pdf").content, filetype="pdf"))


def test_notes_keep_their_quiz_and_empty_text_is_refused(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    _, note = _ids(app_engine, sid)
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    r = client.post(f"/work/{note}/edit", data={"csrf": csrf, "content": "   "})
    assert r.status_code == 200 and "nothing to save" in r.text
    r = client.post(f"/work/{note}/edit", data={"csrf": csrf, "content": "# Ch 2\n\nRewritten."})
    new_id = r.headers["location"].split("/")[2]
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE id = :i"), {"i": new_id}).scalar_one()
    assert meta["quiz"][0]["question"] == "What is F?" and meta["chapter"] == "Chapter 2"
    assert "What is F?" in client.get(f"/work/{new_id}.md").text


def test_another_students_submission_cannot_be_opened_or_saved(owner_engine, app_engine, client):
    _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'o@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'homework', 'z', 'theirs', '{}') RETURNING id"), {"s": other}).scalar_one()
        theirs = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                                "VALUES (:s, :i, 'doc', 1, 'q', 'secret') RETURNING id"), {"s": other, "i": item}).scalar_one()
    assert client.get(f"/work/{theirs}/edit").status_code == 404
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post(f"/work/{theirs}/edit", data={"csrf": csrf, "content": "mine now"}).status_code == 404


def test_an_expired_account_cannot_save_but_can_still_sign_out(owner_engine, app_engine, client):
    """Codex pass A: read-only means read-only for coursework."""
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.get(f"/work/{draft}/edit").status_code == 200
    assert client.post(f"/work/{draft}/edit", data={"csrf": csrf, "content": "late edit"}).status_code == 403
    assert client.post("/settings", data={"csrf": csrf, "theme": "dark"}).status_code == 303
    assert client.post("/auth/signout", data={"csrf": csrf}).status_code == 303


def test_a_save_reaches_the_docs_mirror_hook(owner_engine, app_engine, client, monkeypatch):
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    calls = []
    monkeypatch.setattr(tools, "AFTER_SUBMIT", lambda eng, s, sub_id: calls.append(sub_id))
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    client.post(f"/work/{draft}/edit", data={"csrf": csrf, "content": "# Draft\n\nMirrored."})
    assert len(calls) == 1 and str(calls[0]) != str(draft)
    # The Assignments row no longer lists the editor (three links only, 2026-09-13); its page still answers.
    assert client.get(f"/work/{draft}/edit").status_code == 200 and "edit</a>" not in client.get("/?tab=due").text


def test_a_save_makes_its_drive_copy_off_the_servers_loop(owner_engine, app_engine, client, monkeypatch):
    """Codex gate, train 104 pass 2: work_save is async and called the copy straight, so a Drive upload held every
    student's request. Seen from inside the copy: no event loop is running in the thread it is given."""
    import asyncio
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    on_loop = []

    def copy(eng, s, sub_id):
        try:
            asyncio.get_running_loop()
            on_loop.append(True)
        except RuntimeError:
            on_loop.append(False)
    monkeypatch.setattr(tools, "AFTER_SUBMIT", copy)
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    client.post(f"/work/{draft}/edit", data={"csrf": csrf, "content": "# Draft\n\nCopied."})
    assert on_loop == [False]


def test_a_draft_reads_in_studybuddy_without_a_doc(owner_engine, app_engine, client):
    """No Google, no Docs app (Alejandro, 2026-09-23): the Assignments row
    said "Draft ready" and offered nothing to open. The row's first link is
    now Read, a page in StudyBuddy with the draft, the agent's note and an Edit
    button; a Doc, when the mirror made one, keeps that first place."""
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = '# Draft\n\nForce is **ma**.', "
                       "meta = '{\"notes_to_student\": \"The syllabus says: no AI-written work. This is a draft for your review.\"}' "
                       "WHERE id = :i"), {"i": draft})
    due = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "due", "c")
    assert f"<a href='/work/{draft}'>Read</a>" in due
    page = client.get(f"/work/{draft}")
    assert page.status_code == 200
    assert "<strong>ma</strong>" in page.text and "no AI-written work" in page.text
    assert f"href='/work/{draft}/edit'" in page.text and f"/work/{draft}.docx" in page.text
    assert f"href='/work/{draft}'" in client.get(f"/work/{draft}/edit").text, "the editor leads back to reading"
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = meta || '{\"doc_url\": \"https://docs.google.com/document/d/abc/edit\"}' "
                       "WHERE id = :i"), {"i": draft})
    due = dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "due", "c")
    assert "document/d/abc/edit' target=_blank rel='noopener noreferrer'>Doc</a>" in due and f"<a href='/work/{draft}'>Read</a>" not in due   # the draft's own; the seed's notes have no Doc


def test_the_read_page_shows_the_newest_version_and_holds_the_scope(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    client.post(f"/work/{draft}/edit", data={"csrf": csrf, "content": "# Draft\n\nSecond thoughts."})
    assert "Second thoughts." in client.get(f"/work/{draft}").text
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'p@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'homework', 'z2', 'theirs', '{}') RETURNING id"), {"s": other}).scalar_one()
        theirs = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                                "VALUES (:s, :i, 'doc', 1, 'q', 'secret') RETURNING id"), {"s": other, "i": item}).scalar_one()
    assert client.get(f"/work/{theirs}").status_code == 404
    client.cookies.clear()
    assert client.get(f"/work/{draft}").status_code == 303


def test_a_latex_draft_reads_as_its_source_with_the_pdf(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET kind = 'tex', content = '\\section{A} $x<y$' WHERE id = :i"), {"i": draft})
    page = client.get(f"/work/{draft}").text
    assert "<pre" in page and "$x&lt;y$" in page and f"/work/{draft}.pdf" in page


def test_notes_without_a_doc_can_be_edited_from_the_notes_tab(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    _, note = _ids(app_engine, sid)
    classes = client.get("/?tab=classes").text
    assert f"<a href='/work/{note}/edit'>Edit</a>" in classes
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = meta || '{\"doc_url\": \"https://docs.google.com/document/d/n/edit\"}' "
                       "WHERE id = :i"), {"i": note})
    assert f"/work/{note}/edit'>Edit</a>" not in client.get("/?tab=classes").text, "the Doc is where a connected student edits"


def test_back_returns_to_the_tab_the_work_lives_on(owner_engine, app_engine, client):
    """Codex, 2026-09-24: Notes -> Edit -> Read -> Back landed on Assignments."""
    sid = _seed(owner_engine, app_engine, client)
    draft, note = _ids(app_engine, sid)
    for path in (f"/work/{note}", f"/work/{note}/edit"):
        page = client.get(path).text
        assert "href='/?tab=classes'>Back</a>" in page and "?tab=due'>Back" not in page, path
    for path in (f"/work/{draft}", f"/work/{draft}/edit"):
        assert "href='/?tab=due'>Back</a>" in client.get(path).text, path
