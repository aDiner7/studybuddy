"""Careers: the accepted edits become a resume in LaTeX and a PDF (decision
2026-10-01, the critique is edits the student accepts, and the agent writes
the accepted resume in LaTeX; slice 2). Once the student has taken an edit,
StudyBuddy stages the rewrite for their agent. The agent writes the resume in a
small Markdown; StudyBuddy checks it states nothing the student did not, sets it
in its own LaTeX template, and compiles that. The layout is StudyBuddy's: the
agent never writes LaTeX."""
import io
import re
import shutil
from pathlib import Path

import pytest
from sqlalchemy import text

from studybuddy_server import careers, documents, resume, resume_tex
from studybuddy_server.db import student_scope
from tests.server.test_careers_edits import EDITS, _boss
from tests.server.test_careers_resume import GOOD, RESUME, _row, _upload
from tests.server.test_connector import _csrf, _tool

REWRITE = """# Dana Levi
dana.levi@example.edu | (212) 555-0142 | linkedin.com/in/danalevi | New York, NY

## Education
### Yeshiva University, Sy Syms School of Business | Expected May 2028
B.S. Finance
GPA 3.71; Dean's List 2025

## Experience
### Acme Capital — Summer Analyst | June 2026 to August 2026
- Built a discounted cash flow model covering 14 portfolio companies, used by the investment committee to size two positions
- Cut the weekly reporting run from 6 hours to 45 minutes with a Python script
### Campus Investment Club — Treasurer | 2025 to present
- Managed a $12,000 student fund and presented 3 pitches a term

## Skills
Python, SQL, Excel, Bloomberg Terminal
"""


def _items(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT id, brief, status, source_hash FROM work_items WHERE kind = 'resume_rewrite' "
                              "ORDER BY created_at")).all()


def _take(boss, app_engine, sid, **form):
    return boss.post("/careers/edits", data={"csrf": _csrf(boss), "resume": _row(app_engine, sid)["content_hash"], **form},
                     follow_redirects=False)


def _chosen(migrated_db, app_engine, billing_engine):
    """A resume, its critique handed in, and two edits taken: one with its blanks filled, one a reordering."""
    boss, sid, tok, item = _boss(migrated_db, app_engine, billing_engine)
    assert not _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS})[1]
    _take(boss, app_engine, sid, take0="yes", fill0_0="the investment committee", fill0_1="size two positions",
          take1="no", take2="yes")
    return boss, sid, tok


STANDARD = """# Dana Levi
(212) 555-0142 | dana.levi@example.edu | github.com/danalevi

## Education
### Yeshiva University | New York, NY
B.S. Computer Science | Expected May 2028

## Experience
### Software Engineering Intern | June 2026 to August 2026
Acme Capital | New York, NY
- Built a Go service that reconciles 14 ledgers a night

## Projects
### Coursewise | Python, Postgres | 2026
- Cached extraction on a content hash

## Technical Skills
**Languages:** Python, Go, SQL
"""


def test_markdown_is_set_in_the_standard_layout_and_nothing_in_it_is_latex():
    tex = resume_tex.latex(STANDARD)
    assert tex.startswith("\\documentclass[11pt,letterpaper]") and tex.rstrip().endswith("\\end{document}")
    for said in ("{\\Huge\\scshape Dana Levi}",
                 "{\\small (212) 555-0142 $|$ dana.levi@example.edu $|$ github.com/danalevi}",
                 "\\rsection{Education}",
                 # Two rows a role, as a US software resume has them: what and when, then where.
                 "\\rentry{\\textbf{Yeshiva University}}{New York, NY}\n\\rsub{B.S. Computer Science}{Expected May 2028}",
                 "\\rentry{\\textbf{Software Engineering Intern}}{June 2026 to August 2026}\n\\rsub{Acme Capital}{New York, NY}",
                 "\\rentry{\\textbf{Coursewise} $|$ \\textit{Python, Postgres}}{2026}",
                 "\\item Built a Go service that reconciles 14 ledgers a night",
                 "\\rline{\\textbf{Languages:} Python, Go, SQL}"):
        assert said in tex, said
    assert tex.count("\\begin{itemize}") == tex.count("\\end{itemize}") == 2
    assert tex.count("\\begin{center}") == tex.count("\\end{center}") == 1
    # A resume written the way StudyBuddy asked before 2026-11-23 is still set: one row a role, the line under it its second.
    old = resume_tex.latex(REWRITE)
    assert "\\rentry{\\textbf{Acme Capital — Summer Analyst}}{June 2026 to August 2026}\n\\begin{itemize}" in old
    assert "\\rsub{B.S. Finance}{}\n\\rline{GPA 3.71; Dean's List 2025}" in old
    assert "\\rline{Python, SQL, Excel, Bloomberg Terminal}" in old
    # Every character LaTeX would act on is set as itself: a line is words, never a command.
    body = resume_tex.latex("# A\n\n## S\n- \\input{/etc/passwd} 50% of R&D_x #1 {a} ~b ^c $5 **bold & true** *not*\n"
                            "### \\write18{rm} | \\today\n\\end{document}\\newcommand | $x$")
    assert "\\item \\textbackslash{}input\\{/etc/passwd\\} 50\\% of R\\&D\\_x \\#1 \\{a\\} \\textasciitilde{}b " \
           "\\textasciicircum{}c \\$5 \\textbf{bold \\& true} *not*" in body
    assert "\\rentry{\\textbf{\\textbackslash{}write18\\{rm\\}}}{\\textbackslash{}today}" in body
    assert "\\rsub{\\textbackslash{}end\\{document\\}\\textbackslash{}newcommand}{\\$x\\$}" in body
    assert body.count("\\end{document}") == 1 and "\\input{" not in body and "\\write18{" not in body
    # A resume with no name line, or nothing at all, is still a document.
    assert "\\begin{document}" in resume_tex.latex("just a line") and "\\begin{document}" in resume_tex.latex("")


def test_the_rows_the_template_sets_are_the_rows_the_fact_check_reads():
    """One parse (Codex pass 2): what stands on a role's row in the PDF is what was checked as that row."""
    got = resume_tex.rows("# A B\nx | y\n## Skills\n**L:** a\n### T | 2026\n** **\u2028Google | NY\n- did\nplain\n")
    assert got == [("name", "A B"), ("contact", "x | y"), ("section", "Skills"), ("line", "**L:** a"),
                   ("entry", "T", "2026"), ("sub", "** **Google", "NY"), ("bullet", "did"), ("line", "plain")]
    assert "\\rsub{\\textbf{ }Google}{NY}" in resume_tex.latex("# A\n### T | 2026\n** **\u2028Google | NY\n")


def test_what_the_fact_check_reads_is_what_the_template_prints():
    """Codex pass 3: one function says what a row prints; the check reads that and nothing else."""
    said = "**Go**ogle [by](200%) a\u200bb\u2028c **x"
    assert resume_tex.printed(said) == "Google [by](200%) abc **x"
    assert "\\textbf{Go}ogle [by](200\\%) abc **x" in resume_tex.latex("- " + said)
    assert resume_tex.rows("- " + said) == [("bullet", "**Go**ogle [by](200%) abc **x")]


def test_a_character_the_page_cannot_show_is_dropped_or_shown_as_a_mark_before_anything_reads_it():
    """Codex pass 4: one policy for the template and the fact check. What prints as nothing joins its
    neighbours for both; what the font has no letter for is a visible ? for both, never a silent gap."""
    assert resume_tex.printed("Go\u034fogle Go\u3164ogle Go\ufe0fogle e\u0301 Go\u4e2dogle caf\u00e9") == \
        "Google Google Google \u00e9 Go?ogle caf\u00e9"
    assert "Go?ogle" in resume_tex.latex("- Go\u4e2dogle") and "\u4e2d" not in resume_tex.latex("- Go\u4e2dogle")
    # Its own words, for the read-back to name what the page does not show.
    assert resume_tex.rows("- Volunteer, \u05d1\u05d9\u05ea", raw=True) == [("bullet", "Volunteer, \u05d1\u05d9\u05ea")]


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_every_character_the_template_keeps_is_one_its_fonts_print():
    """Regular, bold, italic and small capitals: a kept character with no glyph would print as nothing."""
    from pypdf import PdfReader
    kept = [ch for ch in map(chr, range(0x21, 0x180)) if resume_tex.printed(ch) == ch] + sorted(resume_tex.MARKS)
    assert len(kept) > 300
    for wrap in ("- {}", "### {} | r", "## {}", "{}", "### a | r\n{} | r"):
        md = "# N\n## S\n### e | r\nsub | r\n" + "\n".join(wrap.format(f"x{ch}y") for ch in kept if ch not in "|#")
        pdf, log = documents.compile_tex(resume_tex.latex(md), timeout=120)
        assert pdf is not None, log
        read = "".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)
        # TeX sets a straight quote as the curly one: the same mark to the eye, and no word is split by it.
        curly = {'"': "\u201d", "'": "\u2019", "`": "\u2018"}
        missing = [ch for ch in kept if ch not in "|#" and f"x{curly.get(ch, ch)}y".lower() not in read.lower()]
        assert not missing, (wrap, [hex(ord(ch)) for ch in missing])


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_the_read_back_reads_the_rows_the_template_set():
    """Codex pass 4: no second parse. A break the template drops is no break in what is looked for."""
    md = "# Dana Levi\n## Experience\n### Analyst | 2026\nAcme | NY\n- Built a port\u2028folio model\n- Volunteer, \u05d1\u05d9\u05ea\n"
    pdf, log = documents.compile_tex(resume_tex.latex(md))
    assert pdf is not None, log
    assert resume.read_back(pdf, md, tex=True) == (1, {"unread": ["Volunteer, \u05d1\u05d9\u05ea"], "ligatures": False})


def test_a_rewrite_staged_before_the_latex_layout_is_checked_as_it_was(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex pass 4: its brief asked for free Markdown, where a link's address is not a name."""
    boss, sid, tok = _chosen(migrated_db, app_engine, billing_engine)
    (item,) = _items(app_engine, sid)
    assert item.brief["layout"] == resume_tex.NAME
    linked = REWRITE.replace("- Cut the weekly", "- [Cut](https://Example.invalid) the weekly")
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": linked})
    assert err and "Example" in out, out                               # set by the template: the address prints
    with owner_engine.begin() as c:
        c.execute(text("UPDATE work_items SET brief = brief - 'layout' WHERE id = :i"), {"i": item.id})
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": linked})
    assert not err, out


def test_the_brief_asks_for_the_markdown_the_template_sets():
    for mark in ("`# Name`", "`### Title | dates`", "`Employer | City, ST`", "`### Name | what it is built with | dates`",
                 "Education, Experience, Projects, Technical Skills", "never LaTeX", "the resume's own labels"):
        assert mark in resume_tex.LAYOUT, mark
    # The rewrite is the student's own resume: it takes the layout, and none of the rewording a tailored one may do.
    assert resume_tex.LAYOUT in resume.REWRITE_FORMAT and resume_tex.STYLE not in resume.REWRITE_FORMAT
    # No brief asks for a number: figures come only from the lines the student ticked (decision 2026-10-01).
    assert "quantif" not in (resume_tex.LAYOUT + resume_tex.STYLE).lower()


def test_the_image_warms_the_resume_as_the_template_sets_it():
    """A confined compile has no network, and Tectonic fetches file by file: the image compiles a resume this
    module set, so the class size, every package and every font the template names are there."""
    root = Path(__file__).resolve().parents[2]
    assert (root / "docker" / "warm-resume.tex").read_text() == resume_tex.latex(STANDARD), \
        "docker/warm-resume.tex is not resume_tex.latex(STANDARD): write it again"
    docker = (root / "Dockerfile").read_text()
    assert "COPY docker/warm-resume.tex" in docker and "tectonic --outdir /tmp/warm /tmp/warm/warm-resume.tex" in docker
    # The build context is everything .dockerignore lets through, and it lets through only what it names: a COPY
    # of a file it does not name fails the image build (train 108's deploy, 2026-11-24).
    ignore = (root / ".dockerignore").read_text().splitlines()
    assert ignore[0] == "*" and "!docker/warm-resume.tex" in ignore


def test_every_file_the_dockerfile_copies_is_in_the_build_context():
    """A COPY of a path .dockerignore leaves out fails the build on Fly, and nothing else would catch it."""
    import fnmatch
    root = Path(__file__).resolve().parents[2]
    ignore = [line.strip() for line in (root / ".dockerignore").read_text().splitlines() if line.strip() and not line.startswith("#")]
    assert ignore[0] == "*", "this test reads an allow-list .dockerignore"
    allowed = [line[1:].rstrip("/") for line in ignore if line.startswith("!")]
    for line in (root / "Dockerfile").read_text().splitlines():
        parts = line.split()
        if parts[:1] == ["COPY"] and not any(p.startswith("--from") for p in parts):
            for src in parts[1:-1]:
                if src.startswith("--"):
                    continue
                assert any(src == a or src.startswith(a + "/") or fnmatch.fnmatch(src, a) for a in allowed), \
                    f"Dockerfile copies {src}, which .dockerignore keeps out of the build context"


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_a_standard_resume_is_one_page_and_every_line_reads_back():
    pdf, log = documents.compile_tex(resume_tex.latex(STANDARD))
    assert pdf is not None, log
    assert resume.read_back(pdf, STANDARD, tex=True) == (1, {"unread": [], "ligatures": False})


def test_taking_an_edit_stages_the_rewrite_and_changing_the_answer_stages_it_afresh(owner_engine, app_engine, billing_engine,
                                                                                   migrated_db):
    boss, sid, tok, item = _boss(migrated_db, app_engine, billing_engine)
    assert not _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": EDITS})[1]
    assert _items(app_engine, sid) == []                                    # nothing taken, nothing to write
    _take(boss, app_engine, sid, take0="yes", fill0_0="the investment committee", fill0_1="size two positions", take2="no")
    (one,) = _items(app_engine, sid)
    assert one.status == "queued" and one.brief["careers"] is True and "Acme Capital" in one.brief["resume"]
    assert one.brief["edits"] == [{
        "was": EDITS[0]["was"],
        "now": "- Built a discounted cash flow model covering 14 portfolio companies, used by the investment committee "
               "to size two positions"}]
    assert "Markdown" in one.brief["format"] and "submit_draft" in one.brief["format"] and "LaTeX" in one.brief["format"]
    assert "resume_rewrite" in careers.KINDS
    listed, err = _tool(boss, tok, "list_work", {"kind": "resume_rewrite"})
    assert not err and [w["title"] for w in listed] == ["Your resume, with the edits you took"]
    # The same answer again is the same item; another answer replaces the one not yet written.
    _take(boss, app_engine, sid, take0="yes", fill0_0="the investment committee", fill0_1="size two positions", take2="no")
    assert [i.id for i in _items(app_engine, sid)] == [one.id]
    _take(boss, app_engine, sid, take0="yes", fill0_0="the investment committee", fill0_1="size two positions", take3="yes")
    (two,) = _items(app_engine, sid)
    assert two.id != one.id and [e["now"] for e in two.brief["edits"]][1] == ""       # a line to remove
    # A line added under "Also true" is the student's to have worked in: the brief carries it, afresh.
    boss.post("/careers/facts", data={"csrf": _csrf(boss), "resume": _row(app_engine, sid)["content_hash"],
                                      "extras": "Built StudyBuddy, a study tool used by 4 students"})
    (three,) = _items(app_engine, sid)
    assert three.id != two.id and three.brief["extras"] == ["Built StudyBuddy, a study tool used by 4 students"]
    # Nothing taken any more, or another resume: nothing to write.
    _take(boss, app_engine, sid, take0="no")
    assert _items(app_engine, sid) == []
    _take(boss, app_engine, sid, take2="yes")
    assert len(_items(app_engine, sid)) == 1
    _upload(boss, body=RESUME.replace("14 portfolio", "15 portfolio"))
    assert _items(app_engine, sid) == []


def test_the_agents_resume_must_carry_the_edits_taken_and_state_nothing_new(owner_engine, app_engine, billing_engine,
                                                                             migrated_db):
    boss, sid, tok = _chosen(migrated_db, app_engine, billing_engine)
    (item,) = _items(app_engine, sid)
    draft = {"id": str(item.id), "kind": "doc"}
    # LaTeX from the agent is not StudyBuddy's layout.
    out, err = _tool(boss, tok, "submit_draft", {**draft, "kind": "tex", "content": "\\documentclass{article}"})
    assert err and "document" in out
    # An edit the student took and the agent left out; the old line kept beside the new.
    out, err = _tool(boss, tok, "submit_draft", {**draft, "content": REWRITE.replace(
        ", used by the investment committee to size two positions", "")})
    assert err and "used by the investment committee to size two positions" in out and "edit the student took" in out
    out, err = _tool(boss, tok, "submit_draft", {**draft, "content": REWRITE + "\nExcel, Python, SQL, Bloomberg Terminal\n"})
    assert err and "Excel, Python, SQL, Bloomberg Terminal" in out and "still has" in out
    # A figure and an employer nobody confirmed.
    out, err = _tool(boss, tok, "submit_draft", {**draft, "content": REWRITE.replace(
        "presented 3 pitches a term", "presented 3 pitches a term and grew it 40% at Goldman")})
    assert err and "40%" in out and "Goldman" in out
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions WHERE item_id = :i"), {"i": item.id}).scalar_one() == 0
    out, err = _tool(boss, tok, "submit_draft", {**draft, "content": REWRITE, "notes_to_student": "Two edits applied."})
    assert not err, out
    with student_scope(app_engine, sid) as c:
        sub = c.execute(text("SELECT id, kind, content, meta FROM submissions WHERE item_id = :i"), {"i": item.id}).one()
        assert c.execute(text("SELECT status FROM work_items WHERE id = :i"), {"i": item.id}).scalar_one() == "done"
    assert sub.kind == "tex" and sub.content == resume_tex.latex(REWRITE) and sub.meta["notes_to_student"] == "Two edits applied."
    # The same Markdown again is the same version.
    again, err = _tool(boss, tok, "submit_draft", {**draft, "content": REWRITE, "notes_to_student": "Two edits applied."})
    assert not err and again["duplicate"] and again["version_id"] == out["version_id"]
    # The page offers both files, and the LaTeX is the student's to download.
    page = boss.get("/careers/info").text
    assert f"href='/work/{sub.id}.pdf'" in page and f"href='/work/{sub.id}.tex'" in page and "Your new resume" in page
    got = boss.get(f"/work/{sub.id}.tex")
    assert got.status_code == 200 and got.text == sub.content
    # A written resume is the student's: a later change of answer stages another and leaves this one.
    _take(boss, app_engine, sid, take2="yes")
    assert len(_items(app_engine, sid)) == 2
    assert "Finn writes it on its next run" in boss.get("/careers/info").text


def test_before_the_agent_has_written_the_page_says_it_is_waiting(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok = _chosen(migrated_db, app_engine, billing_engine)
    page = boss.get("/careers/info").text
    assert "Finn writes it on its next run" in page and ".pdf'" not in page.split("Suggested edits")[1].split("<h2>")[0]


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_the_pdf_compiles_confined_and_reads_back_as_the_words():
    from pypdf import PdfReader
    pdf, log = documents.compile_tex(resume_tex.latex(REWRITE + "- An efficient official workflow at Café Zoë — 100% & more\n"))
    assert pdf is not None, log
    read = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    for said in ("Dana Levi", "Yeshiva University, Sy Syms School of Business", "Expected May 2028", "Education", "Experience",
                 "Managed a $12,000 student fund", "An efficient official workflow at Café Zoë — 100% & more"):
        assert said in read, said
    # What an employer's system reads: no joined letters, no stray spaces inside a word.
    assert not re.search("[\ufb00-\ufb06]", read) and "Y eshiva" not in read and "o ffi" not in read


# --- in-house review, 2026-10-01 -------------------------------------------------------------------------

def test_a_role_under_the_name_a_bracket_bullet_and_stray_characters_still_make_a_document():
    tex = resume_tex.latex("# Dana Levi\ndana@example.edu\n### Acme | 2024\n- [Lead] a team\n- a\x7fb\u2028c\x9bd\n")
    assert tex.count("\\begin{center}") == tex.count("\\end{center}") == 1
    assert tex.index("\\end{center}") < tex.index("\\rentry{\\textbf{Acme}}{2024}")
    assert "\\item{} [Lead] a team" in tex and "\\item abcd" in tex


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_the_awkward_document_compiles_too():
    pdf, log = documents.compile_tex(resume_tex.latex("# Dana Levi\ndana@example.edu\n### Acme | 2024\n- [Lead] a team\n- a\x7fb\n"))
    assert pdf is not None, log


def test_an_edit_is_of_whole_lines_once_and_its_new_words_are_the_resumes_or_a_blank(owner_engine, app_engine, billing_engine,
                                                                                    migrated_db):
    boss, sid, tok, item = _boss(migrated_db, app_engine, billing_engine)
    why = "Because."

    def hand(*edits):
        return _tool(boss, tok, "submit_resume_edits", {"id": str(item.id), "checklist": GOOD, "edits": [{"why": why, **e} for e in edits]})
    # A scrap of a line is not a line: "e" would let any words stand in for the whole resume.
    out, err = hand({"was": "e", "now": "Led a team"})
    assert err and "as the resume has it" in out
    out, err = hand({"was": "Excel, Python", "now": "Python, Excel"})
    assert err and "Excel, Python" in out
    # The same line twice is two answers to one question.
    out, err = hand({"was": "Excel, Python, SQL, Bloomberg Terminal", "now": "Python"},
                    {"was": "Excel, Python, SQL, Bloomberg Terminal", "now": "SQL"})
    assert err and "twice" in out
    # A figure or a name the resume does not have is the student's to give, in a blank; the agent may not write it.
    out, err = hand({"was": "Excel, Python, SQL, Bloomberg Terminal", "now": "Excel, Python, SQL, Tableau and 40 dashboards"})
    assert err and "Tableau" in out and "40" in out and "square brackets" in out
    assert _row(app_engine, sid)["edits"] is None
    # In a blank it is a question, not a claim; the words of the resume, and a sentence's first word, are free.
    out, err = hand({"was": "Excel, Python, SQL, Bloomberg Terminal", "now": "Python, SQL, Excel, [another tool], Bloomberg Terminal"},
                    # Two lines of the resume, as one edit: a line the PDF wrapped is still one thing to change.
                    {"was": "- Built a discounted cash flow model covering 14 portfolio companies - Cut the weekly reporting run "
                            "from 6 hours to 45 minutes with a Python script",
                     "now": "- Modelled 14 portfolio companies and cut the weekly reporting run from 6 hours to 45 minutes"},
                    {"was": "Acme Capital — Summer Analyst, June 2026 to August 2026",
                     "now": "Acme Capital — Summer Analyst, June 2026 to August 2026, [city]"})
    assert not err, out
    # The agent writes a role as the format says, with a bar before its dates: that is the edit, taken.
    _take(boss, app_engine, sid, take2="yes", fill2_0="New  York\n")
    (rewrite,) = _items(app_engine, sid)
    assert rewrite.brief["edits"][0]["now"] == "Acme Capital — Summer Analyst, June 2026 to August 2026, New York"
    draft = REWRITE.replace("### Acme Capital — Summer Analyst | June 2026 to August 2026",
                            "### Acme Capital — Summer Analyst | June 2026 to August 2026, New York").replace(
        ", used by the investment committee to size two positions", "").replace(
        "Python, SQL, Excel, Bloomberg Terminal", "Excel, Python, SQL, Bloomberg Terminal")
    out, err = _tool(boss, tok, "submit_draft", {"id": str(rewrite.id), "kind": "doc", "content": draft})
    assert not err, out


def test_new_edits_and_a_removed_resume_leave_nothing_stale(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok = _chosen(migrated_db, app_engine, billing_engine)
    (old,) = _items(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        critique = c.execute(text("SELECT id FROM work_items WHERE kind = 'resume_critique'")).scalar_one()
    # Other edits from the agent: the answers were to the old ones, so the rewrite staged from them goes.
    assert not _tool(boss, tok, "submit_resume_edits", {"id": str(critique), "checklist": GOOD, "edits": EDITS[:1]})[1]
    assert _items(app_engine, sid) == [] and _row(app_engine, sid)["edits"][0]["take"] is None
    # A written rewrite outlives the resume, without the resume's words in its brief.
    _take(boss, app_engine, sid, take0="yes", fill0_0="the committee", fill0_1="size positions")
    (item,) = _items(app_engine, sid)
    assert not _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": REWRITE.replace(
        "used by the investment committee to size two positions", "used by the committee to size positions").replace(
        "Python, SQL, Excel, Bloomberg Terminal", "Excel, Python, SQL, Bloomberg Terminal")})[1]
    boss.post("/careers/resume/remove", data={"csrf": _csrf(boss)})
    (kept,) = _items(app_engine, sid)
    assert kept.id == item.id and not {"resume", "edits", "extras"} & set(kept.brief)


def test_a_rewrite_that_drops_most_of_the_resume_is_refused(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok = _chosen(migrated_db, app_engine, billing_engine)
    (item,) = _items(app_engine, sid)
    short = ("# Dana Levi\n\n## Experience\n- Built a discounted cash flow model covering 14 portfolio companies, used by the "
             "investment committee to size two positions\n\n## Skills\nPython, SQL, Excel, Bloomberg Terminal\n")
    out, err = _tool(boss, tok, "submit_draft", {"id": str(item.id), "kind": "doc", "content": short})
    assert err and "leaves out most of the resume" in out
