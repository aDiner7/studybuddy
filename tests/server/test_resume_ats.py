"""Careers T6 (00-inbox/2026-10-19-careers-takes-from-career-ops-plan.md): a
resume PDF StudyBuddy builds is read back as an employer's system reads it, as
plain text, and every line the agent handed in must be there, in order. A
line that is not is named to the student beside the PDF, before they upload
it, and so are joined letters (ligatures) a search would not match; the
agent is not refused, since the layout is StudyBuddy's and not its."""
import io
import json
import shutil
from datetime import datetime, timezone

import pymupdf
import pytest
from docx import Document
from sqlalchemy import text

from studybuddy_server import careers, documents, resume, resume_tex
from studybuddy_server.db import student_scope
from tests.server.test_careers import _admin
from tests.server.test_careers_pack import POSTING, FakeModel, _fit, _items, _ready
from tests.server.test_careers_rewrite import REWRITE, _chosen
from tests.server.test_careers_rewrite import _items as _rewrites
from tests.server.test_connector import _tool

# No word with ff, fi or fl in it: a PDF set with the font's ligatures prints those as one glyph.
PLAIN = ("# Dana Levi\ndana.levi@example.edu | (212) 555-0142 | New York, NY\n\n## Education\n"
         "Yeshiva University, Sy Syms School of Business — B.S. Finance, expected May 2028\n\n## Experience\n"
         "**Acme Capital — Summer Analyst**, June 2026 to August 2026\n\n"
         "- Built a valuation model covering 14 portfolio companies\n"
         "- Presented the results to clients, in Hebrew, with [the deck](https://example.com/deck)\n\n"
         "## Skills\nExcel, Python, SQL\n")
HEBREW = "\n- Volunteer, בית ספר\n"      # Helvetica has no Hebrew: the words drop out
CLEAN = {"unread": [], "ligatures": False}


def _pdf(markdown: str) -> bytes:
    return documents.pdf_bytes(documents.Doc("Tailored resume", markdown), documents.subtitle_for(datetime.now(timezone.utc)))


def _joined(words: str) -> bytes:
    """`words` set by PyMuPDF's own layout with the font's ligatures on, as StudyBuddy's PDFs were before 2026-10-19."""
    buf = io.BytesIO()
    writer = pymupdf.DocumentWriter(buf)
    story, page = pymupdf.Story(html="".join(f"<p>{w}</p>" for w in words.splitlines())), pymupdf.paper_rect("letter")
    dev = writer.begin_page(page)
    story.place(page + (54, 54, -54, -54))
    story.draw(dev)
    writer.end_page()
    writer.close()
    return buf.getvalue()


def test_every_line_reads_back_in_order_or_is_named():
    assert resume.read_back(_pdf(PLAIN), PLAIN) == (1, CLEAN)
    # A line the PDF does not carry is named as the student wrote it, without its marks.
    assert resume.read_back(_pdf(PLAIN), PLAIN + "\n- Led a team of 4 analysts\n")[1]["unread"] == ["Led a team of 4 analysts"]
    # Out of order is not as written: an employer's system reads the page top to bottom.
    lines = PLAIN.splitlines()
    swapped = "\n".join(lines[:9] + [lines[10], lines[9]] + lines[11:])
    assert resume.read_back(_pdf(PLAIN), swapped)[1]["unread"] == ["Built a valuation model covering 14 portfolio companies"]
    md = PLAIN + HEBREW
    assert resume.read_back(_pdf(md), md)[1]["unread"] == ["Volunteer, בית ספר"]


def test_markdown_is_compared_as_it_prints():
    # Codex, 2026-10-19: an entity, a link's title and inline HTML print as their words, not as their source.
    md = PLAIN + ("- Research &amp; Development at [Portfolio](https://example.com \"Portfolio\")\n"
                  "- Led <b>three</b> teams and `SQL` reviews, *weekly* and _monthly_\n### Acme | 2025\n")
    assert resume.read_back(_pdf(md), md) == (1, CLEAN)
    # LaTeX sets the Markdown as written, a link as its brackets and an entity as its letters.
    assert resume.read_back(_pdf("Research & Development, the deck"), "Research &amp; Development, [the deck](x)",
                            tex=True)[1]["unread"] == ["Research &amp; Development, [the deck](x)"]


def test_a_short_line_is_not_found_in_the_text_studybuddy_adds_and_a_repeat_is_its_own():
    # Codex, 2026-10-19: a dropped one-letter line must not match a letter of StudyBuddy's line under the title...
    assert resume.read_back(_pdf(PLAIN), "R\n" + PLAIN)[1]["unread"] == ["R"]
    # ...and of a line written twice, the one missing is the one named.
    assert resume.read_back(_pdf("Python\n\nSQL\n"), "SQL\nPython\nSQL\n")[1]["unread"] == ["SQL"]
    assert resume.read_back(_pdf("SQL\n\nPython\n"), "SQL\nPython\nSQL\n")[1]["unread"] == ["SQL"]


def test_lines_found_in_order_are_read_even_when_a_longer_run_sits_earlier():
    # Codex, 2026-10-19: difflib took the first long run ("gamma delta epsilon zeta") and lost "alpha beta gamma",
    # though both lines are there, in order, further down.
    pdf = _pdf("gamma delta epsilon zeta\n\nalpha beta gamma\n\nomega\n\ndelta epsilon zeta\n")
    assert resume.read_back(pdf, "alpha beta gamma\ndelta epsilon zeta\n")[1] == CLEAN
    # A line is its words unbroken: another word printed inside it is not the line as written.
    assert resume.read_back(_pdf("alpha omega beta\n"), "alpha beta\n")[1]["unread"] == ["alpha beta"]


def test_every_place_a_line_could_be_is_considered():
    # Codex, 2026-10-20: capped candidates dropped the place the best chain needed. 41 identical lines read as 41...
    assert resume._found([["sql"]] * 41, ["sql"] * 41) == set(range(41))
    # ...and a line whose only place starts at the 161st of its first word is found.
    first = ["alpha", "filler"] * 160
    assert resume._found([first, ["alpha", "beta"]], first + ["alpha", "beta"]) == {0, 1}


def test_the_chain_found_is_as_heavy_as_any():
    import random
    from functools import lru_cache

    def heaviest(lines, read):
        """Every chain, tried: the most words of lines placed unbroken, in order, one place a line."""
        @lru_cache(None)
        def go(n, at):
            if n == len(lines):
                return 0
            w, size = lines[n], len(lines[n])
            return max([go(n + 1, at)] + [size + go(n + 1, s + size) for s in range(at, len(read) - size + 1)
                                          if read[s:s + size] == w])
        return go(0, 0)
    rng = random.Random(20261020)
    for _ in range(400):
        lines = [[rng.choice("abc") for _ in range(rng.randint(1, 3))] for _ in range(rng.randint(1, 7))]
        read = [rng.choice("abcx") for _ in range(rng.randint(0, 14))]
        found = resume._found(lines, read)
        assert sum(len(lines[n]) for n in found) == heaviest(tuple(map(tuple, lines)), tuple(read)), (lines, read)
        # What is found is a chain that is there: each line unbroken, each after the one before.
        at = 0
        for n in sorted(found):
            at = next(s for s in range(at, len(read)) if read[s:s + len(lines[n])] == lines[n]) + len(lines[n])


def test_the_whole_markdown_is_rendered_as_the_pdf_renders_it():
    # Codex, 2026-10-19: a reference link prints as its words and its definition not at all; a fence's language
    # is not printed.
    md = PLAIN + "\n[Portfolio][site]\n\n[site]: https://example.com\n\n```python\nprint(total)\n```\n"
    assert resume.read_back(_pdf(md), md) == (1, CLEAN)


def test_what_is_not_a_resume_is_not_read_back():
    # Aligning words is quadratic in the worst case: past a resume's length nothing is aligned, and nothing is said.
    long = "\n".join(f"- line {i} of a long document" for i in range(700))
    assert resume.read_back(_pdf(long), long) == (resume.read_back(_pdf(long), long)[0], None)
    assert resume.read_back(_pdf(PLAIN), PLAIN + " word" * resume.READ_WORDS)[1] is None
    assert resume.read_back_said(None) == ""


def test_joined_letters_are_their_own_finding():
    # "ﬃ" is one glyph: an employer searching "office" may not match it. It is named as such, not as a line lost.
    words = "Dana Levi\nRan the office's weekly workflow"
    assert resume.read_back(_joined(words), words)[1] == {"unread": [], "ligatures": True}
    said = resume.read_back_said({"unread": [], "ligatures": True})
    assert "joined letters" in said and "every line" not in said
    assert "every line" in resume.read_back_said(CLEAN) and resume.read_back_said(None) == ""
    # The first shape stored was a list of lines (Codex, 2026-10-19): it still says them.
    assert "\u201cA line\u201d" in resume.read_back_said(["A line"]) and "every line" in resume.read_back_said([])


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_coasts_latex_resume_reads_back_whole():
    md = REWRITE + "- An efficient official workflow at Café Zoë — 100% & more\n"
    pdf, log = documents.compile_tex(resume_tex.latex(md))
    assert pdf is not None, log
    assert resume.read_back(pdf, md, tex=True) == (1, CLEAN)


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_the_tailored_resume_downloads_as_the_latex_resume_with_no_line_of_coasts(owner_engine, app_engine, billing_engine,
                                                                                 migrated_db):
    """Decision 2026-11-23: what goes to an employer is the one-page LaTeX resume, not StudyBuddy's study-file layout."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET agent_path = false WHERE student_id = :s"), {"s": sid})
    careers.paste(app_engine, sid, POSTING, "")
    careers.score_new(app_engine, sid, FakeModel())
    _fit(boss, tok, app_engine, sid)
    item = next(i for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    assert resume_tex.LAYOUT in item.brief["format"] and resume_tex.STYLE in item.brief["format"]
    _tool(boss, tok, "get_item", {"id": str(item.id)})
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": PLAIN})
    assert not err and out["ats"] == CLEAN, out
    with student_scope(app_engine, sid) as c:
        sub = c.execute(text("SELECT id FROM submissions")).scalar_one()
    got = boss.get(f"/work/{sub}.pdf")
    assert got.status_code == 200
    with pymupdf.open(stream=got.content, filetype="pdf") as pdf:
        said = pdf[0].get_text()
        assert pdf.page_count == 1 and "xdvipdfmx" in pdf.metadata["producer"]         # Tectonic's, not PyMuPDF's
    assert "Dana Levi" in said and "StudyBuddy draft" not in said and "watermark" not in said
    word = "\n".join(p.text for p in Document(io.BytesIO(boss.get(f"/work/{sub}.docx").content)).paragraphs)
    assert "Dana Levi" in word and "StudyBuddy draft" not in word
    assert boss.get(f"/work/{sub}.pdf").content == got.content                           # compiled once, then kept


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_a_resume_that_could_not_be_set_is_refused_and_never_kept_in_the_other_layout(owner_engine, app_engine, billing_engine,
                                                                                     migrated_db, monkeypatch):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET agent_path = false WHERE student_id = :s"), {"s": sid})
    careers.paste(app_engine, sid, POSTING, "")
    careers.score_new(app_engine, sid, FakeModel())
    _fit(boss, tok, app_engine, sid)
    item = next(i for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    assert item.brief["layout"] == resume_tex.NAME
    _tool(boss, tok, "get_item", {"id": str(item.id)})
    # Every slot busy, or a compile that failed: unchecked is not one page (Codex, 2026-11-23). Nothing is stored.
    for why in ("busy: StudyBuddy is compiling other documents right now", "draft.tex did not compile within 60s"):
        monkeypatch.setattr(documents, "resume_pdf", lambda markdown, wait=0, why=why: (None, why))
        out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": PLAIN})
        assert err and "submit it again in a minute" in json.dumps(out), out
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions")).scalar_one() == 0
    # An engine with no sandbox to run it in is not "no engine" (Codex pass 2): still nothing stored.
    monkeypatch.setattr(documents, "resume_pdf", lambda markdown, wait=0: (None, "no LaTeX engine on this server: no sandbox"))
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": PLAIN})
    assert err and "submit it again in a minute" in json.dumps(out), out
    # A machine with no LaTeX engine at all (never the server) checks the page count in the older layout.
    monkeypatch.setattr(documents, "latex_engine", lambda: None)
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": PLAIN})
    assert not err and out["ats"] == CLEAN, out
    long = PLAIN + "\n".join(["- Built a valuation model covering 14 portfolio companies"] * 150)
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": long})
    assert err and "a tailored resume is one page" in json.dumps(out)
    with student_scope(app_engine, sid) as c:
        sub = c.execute(text("SELECT id FROM submissions")).scalar_one()
    monkeypatch.undo()
    # A revision is a resume too (Codex pass 2): the site's editor and the agent's revise keep one page.
    with pytest.raises(documents.DocumentError, match="one page"):
        documents.save_edit(app_engine, sid, sub, long)
    monkeypatch.setattr(documents, "resume_pdf", lambda markdown, wait=0: (None, "busy"))
    with pytest.raises(documents.DocumentError, match="again in a minute"):
        documents.save_edit(app_engine, sid, sub, PLAIN + "\n- Presented the results to clients\n")
    monkeypatch.undo()
    monkeypatch.setattr(documents, "latex_engine", lambda: None)                         # no engine: the older check
    with pytest.raises(documents.DocumentError, match="one page"):
        documents.save_edit(app_engine, sid, sub, long)
    monkeypatch.undo()
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions")).scalar_one() == 1
    # A download that cannot compile says so, gives no file and keeps none: the next one is the LaTeX resume.
    monkeypatch.setattr(documents, "resume_pdf", lambda markdown, wait=0: (None, "busy"))
    refused = boss.get(f"/work/{sub}.pdf")
    assert "pdf" not in refused.headers["content-type"] and "try again in a minute" in refused.text
    assert boss.get(f"/work/{sub}.docx").status_code == 200
    monkeypatch.undo()
    got = boss.get(f"/work/{sub}.pdf")
    with pymupdf.open(stream=got.content, filetype="pdf") as pdf:
        assert got.status_code == 200 and "xdvipdfmx" in pdf.metadata["producer"] and pdf.page_count == 1


def test_a_machine_with_no_latex_engine_still_hands_out_a_resume_file(owner_engine, app_engine, billing_engine,
                                                                     migrated_db, monkeypatch):
    """Train 108, shard 12: with no engine (never the server) a submit falls back to the older page check, so the
    download and the pack's hand-out fall back to the older layout too, without StudyBuddy's line. Twenty-two
    hand-out tests failed in the cloud containers, which have no Tectonic, and passed on master."""
    from studybuddy_server import careers_verify
    monkeypatch.setattr(documents, "latex_engine", lambda: None)
    monkeypatch.setattr(documents, "resume_pdf", lambda markdown, wait=0: (None, "no LaTeX engine on this server: none"))
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET agent_path = false WHERE student_id = :s"), {"s": sid})
    careers.paste(app_engine, sid, POSTING, "")
    careers.score_new(app_engine, sid, FakeModel())
    _fit(boss, tok, app_engine, sid)
    item = next(i for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    _tool(boss, tok, "get_item", {"id": str(item.id)})
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": PLAIN})
    assert not err, out
    with student_scope(app_engine, sid) as c:
        sub = c.execute(text("SELECT id FROM submissions")).scalar_one()
    got = boss.get(f"/work/{sub}.pdf")
    assert got.status_code == 200 and "pdf" in got.headers["content-type"]
    with pymupdf.open(stream=got.content, filetype="pdf") as pdf:
        said = pdf[0].get_text()
    assert "Dana Levi" in said and "StudyBuddy draft" not in said
    assert careers_verify.artefact(app_engine, sid, sub)["ok"]
    assert boss.get(f"/work/{sub}.pdf").content == got.content         # one file: a pack names it by its hash


def test_a_resume_written_to_a_brief_from_before_the_latex_layout_is_set_as_it_was(owner_engine, app_engine,
                                                                                  billing_engine, migrated_db):
    """Its Markdown is free-form (links, bold lines): never set by a grammar it was not written for."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET agent_path = false WHERE student_id = :s"), {"s": sid})
    careers.paste(app_engine, sid, POSTING, "")
    careers.score_new(app_engine, sid, FakeModel())
    _fit(boss, tok, app_engine, sid)
    item = next(str(i.id) for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE work_items SET brief = brief - 'layout' WHERE id = :i"), {"i": item})
    _tool(boss, tok, "get_item", {"id": item})
    out, err = _tool(boss, tok, "submit_draft", {"id": item, "kind": "doc", "content": PLAIN})
    assert not err and out["ats"] == CLEAN, out
    with student_scope(app_engine, sid) as c:
        sub = c.execute(text("SELECT id FROM submissions")).scalar_one()
    with pymupdf.open(stream=boss.get(f"/work/{sub}.pdf").content, filetype="pdf") as pdf:
        said = pdf[0].get_text()
        assert "xdvipdfmx" not in (pdf.metadata["producer"] or "")
    assert "the deck" in said and "https://example.com/deck" not in said                 # a link is its words


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_the_tailored_resume_names_what_does_not_read_back_beside_its_pdf(owner_engine, app_engine, billing_engine,
                                                                         migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    with owner_engine.begin() as c:                           # StudyBuddy's own sort, as the pack's tests have it
        c.execute(text("UPDATE preferences SET agent_path = false WHERE student_id = :s"), {"s": sid})
    careers.paste(app_engine, sid, POSTING, "")
    careers.score_new(app_engine, sid, FakeModel())
    _fit(boss, tok, app_engine, sid)
    item = next(str(i.id) for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    _tool(boss, tok, "get_item", {"id": item})
    bad = PLAIN + HEBREW
    out, err = _tool(boss, tok, "submit_draft", {"id": item, "kind": "doc", "content": bad})
    assert not err, out                                       # the layout is StudyBuddy's: the agent is not refused
    assert out["ats"]["unread"] == ["Volunteer, בית ספר"]
    with student_scope(app_engine, sid) as c:
        sub, meta = c.execute(text("SELECT id, meta FROM submissions")).one()
    assert meta["ats"] == out["ats"]
    page = boss.get("/careers").text
    pane = next(dd for dd in page.split("<dd>") if f"href='/work/{sub}.pdf'" in dd)      # the resume's own line
    assert "may not read" in pane and "Volunteer, " in pane and f"/work/{sub}.docx" in pane
    # The same words again are the same version, and say what was stored for it (Codex, 2026-10-19).
    with owner_engine.begin() as c:
        c.execute(text("UPDATE submissions SET meta = meta || '{\"ats\": {\"unread\": [\"stored\"], \"ligatures\": false}}'"))
    again, err = _tool(boss, tok, "submit_draft", {"id": item, "kind": "doc", "content": bad})
    assert not err and again["duplicate"] and again["ats"]["unread"] == ["stored"], again
    # Every line reading back says so and warns of nothing.
    out, err = _tool(boss, tok, "submit_draft", {"id": item, "kind": "doc", "content": PLAIN})
    assert not err and out["ats"] == CLEAN, out
    page = boss.get("/careers").text
    assert "may not read" not in page and "found every line" in page


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_the_rewritten_resume_is_read_back_after_it_is_stored(owner_engine, app_engine, billing_engine, migrated_db,
                                                             monkeypatch):
    boss, sid, tok = _chosen(migrated_db, app_engine, billing_engine)
    (item,) = _rewrites(app_engine, sid)
    compiled, real = [], documents.compile_tex

    def compile_(source, timeout=300):
        # Codex, 2026-10-19: no connection is held while Tectonic runs, and a duplicate is not compiled again.
        compiled.append(app_engine.pool.checkedout())
        return real(source, timeout)
    monkeypatch.setattr(documents, "compile_tex", compile_)
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": REWRITE})
    assert not err and out["ats"] == CLEAN and compiled == [0], (out, compiled)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT meta->'ats' FROM submissions WHERE item_id = :i"), {"i": item.id}).scalar_one() == CLEAN
    again, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": REWRITE})
    assert not err and again["duplicate"] and again["ats"] == CLEAN and compiled == [0], (again, compiled)
    page = boss.get("/careers/info").text
    assert "Your new resume" in page and "found every line" in page and "may not read" not in page


def test_a_job_the_agent_fills_says_the_read_back_beside_its_resume():
    # Since the one-page Careers (2026-10-20), a job the agent may fill draws What goes out from the Outbox's pack.
    def job(ats):
        return {"company": "Acme", "pack": {"apply_url": "https://boards.greenhouse.io/acme/jobs/1", "letter": "",
                                            "resume": {"pdf": "https://studybuddy.example/work/abc.pdf", "ats": ats},
                                            "questions": [], "answers": "", "standard": {}}}
    said = careers._goes_send(job({"unread": ["Volunteer, <b>x</b>"], "ligatures": False}), "Finn")
    resume_row = said.split("<dt>Resume</dt>")[1].split("</dd>")[0]
    assert "/work/abc.pdf" in resume_row and "may not read" in resume_row and "&lt;b&gt;x&lt;/b&gt;" in resume_row
    assert "may not read" not in careers._goes_send(job(None), "Finn") and "found every line" in careers._goes_send(job(CLEAN), "Finn")


@pytest.mark.usefixtures("old_path")                  # the pack's own set-up is the old path's (test_careers_fill)
def test_the_read_back_of_a_job_the_agent_fills_comes_with_the_resume_it_links(monkeypatch, owner_engine, app_engine,
                                                                            billing_engine, migrated_db):
    # Codex, 2026-10-20: the link and the read-back were read apart, so a newer PDF could carry an older verdict, and a
    # job past the page's leads lost it. Both come from the Outbox's own pack row now.
    from tests.server.test_careers_send import _filled
    boss, sid, tok, key = _filled(monkeypatch, migrated_db, app_engine, billing_engine)
    with owner_engine.begin() as c:
        sub = c.execute(text("UPDATE submissions s SET meta = s.meta || '{\"ats\": {\"unread\": [\"Volunteer\"], "
                             "\"ligatures\": false}}' FROM work_items w WHERE w.id = s.item_id AND w.kind = 'tailored_resume' "
                             "AND w.student_id = :s AND w.source_hash = :k RETURNING s.id"), {"s": sid, "k": key}).scalar_one()
    got, err = _tool(boss, tok, "get_application", {"lead": key})
    assert not err and got["resume"]["pdf"].endswith(f"/work/{sub}.pdf") and got["resume"]["ats"]["unread"] == ["Volunteer"]
    pane = boss.get("/careers?s=apply").text.split("<dt>Resume</dt>")[1].split("</dd>")[0]
    assert f"/work/{sub}.pdf" in pane and "may not read" in pane and "Volunteer" in pane
    # Past the page's leads the job is still drawn from the Outbox, and still says it.
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, source, received_at) "
                       "VALUES (:s, 'newer', 'Analyst', 'Globex', 'paste', now() + interval '1 day')"), {"s": sid})
    monkeypatch.setattr(careers, "SHOWN", 1)
    assert "Globex" in boss.get("/careers?s=new").text             # the one lead the page reads: a new job
    page = boss.get("/careers?s=apply").text
    pane = page.split("<dt>Resume</dt>")[1].split("</dd>")[0]
    assert f"/work/{sub}.pdf" in pane and "may not read" in pane


def test_the_pdf_and_its_read_back_are_one_row_even_when_two_versions_tie(owner_engine, app_engine, billing_engine,
                                                                       migrated_db):
    # Codex, 2026-10-20: a version is not unique (two submits can both take max + 1), and the page took the PDF and its
    # read-back from two subqueries ordered by version alone, free to pick different rows of a tie.
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET agent_path = false WHERE student_id = :s"), {"s": sid})
    careers.paste(app_engine, sid, POSTING, "")
    careers.score_new(app_engine, sid, FakeModel())
    _fit(boss, tok, app_engine, sid)
    item = next(str(i.id) for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    _tool(boss, tok, "get_item", {"id": item})
    assert not _tool(boss, tok, "submit_draft", {"id": item, "kind": "doc", "content": PLAIN})[1]
    with owner_engine.begin() as c:
        c.execute(text("UPDATE submissions SET meta = meta || '{\"ats\": {\"unread\": [\"first\"], \"ligatures\": false}}' "
                       "WHERE item_id = :i"), {"i": item})
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "SELECT student_id, item_id, kind, version, 'tied', content || ' ', "
                       "'{\"ats\": {\"unread\": [\"second\"], \"ligatures\": false}}' FROM submissions WHERE item_id = :i"),
                  {"i": item})
        said = dict(c.execute(text("SELECT id::text, meta->'ats'->'unread'->>0 FROM submissions WHERE item_id = :i"),
                              {"i": item}).all())
    for _ in range(5):
        pane = boss.get("/careers").text.split("<dt>Resume</dt>")[1].split("</dd>")[0]
        (sub,) = [s for s in said if f"/work/{s}.pdf" in pane]
        assert said[sub] in pane and ({"first", "second"} - {said[sub]}).pop() not in pane
