"""Careers, slice 3 (00-inbox/2026-10-01-careers-tab-plan.md, T8 and T9): the
student's resume, held alone and private; the lines of it that make a claim,
none confirmed until ticked; and a pass-or-fail checklist, part counted here
and part answered by the student's own agent with its critique (decision
2026-10-01, the student's agent answers the resume checklist and the fit)."""
import re
import uuid

import pytest
from sqlalchemy import event, text

from studybuddy_server import careers, resume, scorer
from studybuddy_server.db import student_scope
from tests.server.test_admin import _client
from tests.server.test_careers import CAREERS_PAGE_QUERIES, _admin, _on
from tests.server.test_connector import _connect, _csrf, _sid, _tool

RESUME = """Dana Levi
dana.levi@example.edu | (212) 555-0142 | linkedin.com/in/danalevi | New York, NY

EDUCATION
Yeshiva University, Sy Syms School of Business — B.S. Finance, expected May 2028
GPA 3.71; Dean's List 2025

EXPERIENCE
Acme Capital — Summer Analyst, June 2026 to August 2026
- Built a discounted cash flow model covering 14 portfolio companies
- Cut the weekly reporting run from 6 hours to 45 minutes with a Python script
Campus Investment Club — Treasurer, 2025 to present
- Managed a $12,000 student fund and presented 3 pitches a term

SKILLS
Excel, Python, SQL, Bloomberg Terminal
"""
GOOD = {"dated_roles": True, "quantified_bullets": True, "education_dated": True, "skills_section": True, "action_verbs": False}


def _upload(cl, name="resume.txt", body=RESUME, csrf=None):
    data = body.encode() if isinstance(body, str) else body
    return cl.post("/careers/resume", data={"csrf": csrf or _csrf(cl)}, files={"file": (name, data, "application/octet-stream")})


def _row(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT * FROM resumes")).mappings().first()


def test_the_lines_that_make_a_claim_are_found_by_pattern():
    claims = resume.claims(RESUME)
    for line in ("Yeshiva University, Sy Syms School of Business — B.S. Finance, expected May 2028",
                 "GPA 3.71; Dean's List 2025", "Acme Capital — Summer Analyst, June 2026 to August 2026",
                 "Built a discounted cash flow model covering 14 portfolio companies",
                 "Cut the weekly reporting run from 6 hours to 45 minutes with a Python script",
                 "Managed a $12,000 student fund and presented 3 pitches a term"):
        assert line in claims, line
    # Contact details and bare headings claim nothing, and a line is listed once.
    assert not any("555" in c or "@" in c for c in claims) and "SKILLS" not in claims and len(claims) == len(set(claims))
    # The lines at the head of a resume, down to the first blank one, are who the student is and where: not claims.
    assert resume.claims("Dana Levi\n245 Lexington Ave, New York, NY 10016\n\nEXPERIENCE\nAcme, 2026") == ["Acme, 2026"]
    # A reader that drops the blank line must not cost the education lines (in-house review): the head ends at
    # the first heading too, and with neither a blank line nor a heading near the top nothing is skipped.
    tight = "Dana Levi\n245 Lexington Ave, NY 10016\nEDUCATION\nYeshiva University, expected May 2028\nGPA 3.71\nEXPERIENCE\nAcme, 2026"
    assert resume.claims(tight) == ["Yeshiva University, expected May 2028", "GPA 3.71", "Acme, 2026"]
    assert resume.claims("Acme analyst 2026\nGlobex intern 2025\nInitech clerk 2024") == [
        "Acme analyst 2026", "Globex intern 2025", "Initech clerk 2024"]
    late = "\n".join(f"line {i} of 2024" for i in range(8)) + "\n\nmore in 2025"
    assert len(resume.claims(late)) == 9                    # a blank line far down is not the end of a head
    assert resume.claims("") == [] and len(resume.claims("\n".join(f"Did thing {i} in 2024" for i in range(300)))) == resume.MAX_CLAIMS


def test_links_and_addresses_are_taken_out_of_what_an_agent_reads_of_a_posting():
    """No model of StudyBuddy's is sent a resume any more, so nothing is taken out of one. A posting is anyone's
    words and goes into an agent's brief: its links and addresses are the easiest way to send an agent somewhere."""
    clean = lambda words: resume._LINK_OUT.sub("[removed]", resume._EMAIL_OUT.sub("[removed]", words))      # noqa: E731
    out = clean(RESUME)
    for gone in ("dana.levi@example.edu", "linkedin.com/in/danalevi"):
        assert gone not in out
    assert "Acme Capital" in out and "$12,000" in out and "June 2026" in out and "3.71" in out
    # In-house review, 2026-10-01: sites on other endings and an address broken across a line got through.
    for gone in ("danalevi.ai", "ari.xyz/cv", "www.dana.page", "https://github.com/dana"):
        assert gone not in clean(f"Reach me: {gone} today"), gone
    split = clean("dana.levi@\nexample.edu\nNew York")
    assert "dana.levi" not in split and "example.edu" not in split and "New York" in split
    for kept in ("2024-2026", "Node.js", "ASP.NET", "B.S. Finance", "Ph.D.", "GPA 3.71", "$1,250,000", "U.S. Army"):
        assert kept in clean(f"Used {kept} there"), kept
    assert not hasattr(resume, "redact") and not hasattr(scorer, "check_resume") and not hasattr(scorer, "score_posting")


def test_only_an_admin_uploads_and_one_resume_is_kept(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email, email = f"admin{uuid.uuid4().hex[:6]}@y.edu", f"s{uuid.uuid4().hex[:6]}@y.edu"
    student = _client(migrated_db, app_engine, billing_engine, email, admin_email=admin_email)
    assert _upload(student).status_code == 403
    assert student.post("/careers/facts", data={"csrf": _csrf(student)}).status_code == 403
    assert student.post("/careers/resume/remove", data={"csrf": _csrf(student)}).status_code == 403
    boss = _client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    assert "Upload your resume" in boss.get("/careers/info").text
    assert _upload(boss, csrf="wrong").status_code == 403 and _row(app_engine, sid) is None
    r = _upload(boss)
    assert r.status_code == 303 and r.headers["location"] == "/careers/info?resume=ok#resume"
    row = _row(app_engine, sid)
    assert row["filename"] == "resume.txt" and "Acme Capital" in row["text"] and row["confirmed"] == [] and len(row["claims"]) >= 6
    # What StudyBuddy will not take, each with its own line on the page; the resume held is untouched.
    for name, body, code, says in (("r.txt", "Too short to be a resume.", "short", "too short to be a resume"),
                                   ("r.jpg", b"\xff\xd8\xff" + b"0" * 2000, "kind", "a PDF, a Word file or plain text"),
                                   ("r.txt", "word " * 9000, "long", "too long to be a resume")):
        r = _upload(boss, name, body)
        assert r.headers["location"] == f"/careers/info?resume={code}#resume", name
        assert says in boss.get(f"/careers/info?resume={code}").text and _row(app_engine, sid)["filename"] == "resume.txt"
    assert _upload(boss, "big.txt", b"x" * 2_100_000).status_code == 413            # the site's own ceiling on a body
    # A second resume replaces the first: one row.
    _upload(boss, "resume-v2.txt", RESUME.replace("14 portfolio", "15 portfolio"))
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM resumes")).scalar_one() == 1
    assert _row(app_engine, sid)["filename"] == "resume-v2.txt"
    with owner_engine.begin() as c:       # uploaded at 01:30 UTC on the 2nd is the evening of the 1st on campus
        c.execute(text("UPDATE resumes SET uploaded_at = '2026-10-02 01:30+00' WHERE student_id = :s"), {"s": sid})
    assert "uploaded 1 Oct" in boss.get("/careers/info").text
    page = boss.get("/careers/info").text
    assert "resume-v2.txt" in page and "dana.levi@example.edu" not in page       # the page lists claims, never the contact line
    _upload(boss, "<img src=x onerror=alert(1)>.txt", RESUME)
    page = boss.get("/careers/info").text
    assert "&lt;img src=x onerror=alert(1)&gt;.txt" in page and "<img src=x" not in page
    boss.post("/careers/resume/remove", data={"csrf": _csrf(boss)})
    assert _row(app_engine, sid) is None and "Upload your resume" in boss.get("/careers/info").text


def test_nothing_is_confirmed_until_ticked_and_a_tick_survives_a_new_resume(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    _upload(boss)
    claims = _row(app_engine, sid)["claims"]
    page = boss.get("/careers/info").text
    ticks = lambda html: len(re.findall(r"name=claim value=\d+ checked", html))      # noqa: E731
    assert page.count("name=claim") == len(claims) and ticks(page) == 0
    pick = [claims.index(c) for c in claims if "14 portfolio" in c or "$12,000" in c]
    assert boss.post("/careers/facts", data={"csrf": "wrong", "claim": pick}).status_code == 403
    held = _row(app_engine, sid)["content_hash"]
    assert f"name=resume value='{held}'" in page
    # A save from a page that showed another resume ticks nothing: the places would land on lines never seen.
    r = boss.post("/careers/facts", data={"csrf": _csrf(boss), "claim": pick, "resume": "0" * 64})
    assert r.headers["location"] == "/careers/info?facts=0#resume" and _row(app_engine, sid)["confirmed"] == []
    assert "your resume changed" in boss.get("/careers/info?facts=0").text
    r = boss.post("/careers/facts", data={"csrf": _csrf(boss), "resume": held, "claim": pick + [999, "x", "²"],
                                          "extras": "Fluent in Hebrew\n\n" + "<b>Eagle Scout</b>\n" + "z" * 400})
    assert r.status_code == 303 and r.headers["location"] == "/careers/info?facts=1#resume"
    row = _row(app_engine, sid)
    assert sorted(row["confirmed"]) == sorted(claims[i] for i in pick)
    assert "the dates and figures" in boss.get("/careers/info").text and "your own agent gets it whole" in boss.get("/careers/info").text
    assert row["extras"] == ["Fluent in Hebrew", "<b>Eagle Scout</b>", "z" * resume.EXTRA_CHARS]
    page = boss.get("/careers/info?facts=1").text
    assert ticks(page) == len(pick) == 2 and "&lt;b&gt;Eagle Scout&lt;/b&gt;" in page and "<b>Eagle Scout</b>" not in page
    # A new resume: a ticked line still on it stays ticked; one that changed is a new claim, unticked. The extras stay.
    _upload(boss, "v2.txt", RESUME.replace("14 portfolio", "15 portfolio"))
    row = _row(app_engine, sid)
    assert row["confirmed"] == [c for c in row["claims"] if "$12,000" in c] and row["extras"][0] == "Fluent in Hebrew"


def test_the_checklist_is_part_counted_and_part_the_agents(owner_engine, app_engine, billing_engine, migrated_db):
    """No model of StudyBuddy's reads the resume. Two lines are counted in the database; five come with the critique
    the student's own agent hands in."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    tok = _connect(boss)[1]["access_token"]
    assert careers.SCORER is None                                                     # there is no client to ask, and none is needed
    _upload(boss)
    page = boss.get("/careers/info").text
    # The two StudyBuddy counts itself need no model: contact details, and length. The rest wait for the agent.
    assert "An email or a phone number is on it" in page and "It fits a page" in page
    assert "Finn answers it on its next run" in page and "Every role has its dates" not in page
    (item,) = _tool(boss, tok, "list_work", {"kind": "resume_critique"})[0]
    brief = _tool(boss, tok, "get_item", {"id": item["id"]})[0]["brief"]
    assert "checklist" not in brief and "dated_roles" in brief["asks"] and "First `checklist`" in brief["format"]
    edit = {"was": "- Built a discounted cash flow model covering 14 portfolio companies",
            "now": "- Built a discounted cash flow model covering 14 portfolio companies worth [how much]", "why": "Size it."}
    out, err = _tool(boss, tok, "submit_resume_edits", {"id": item["id"], "edits": [edit]})
    assert err and "checklist" in out                                                 # the five answers come with the critique
    out, err = _tool(boss, tok, "submit_resume_edits", {"id": item["id"], "edits": [edit], "checklist": {"dated_roles": True}})
    assert err and _row(app_engine, sid)["checklist"] is None                         # every item, or it is not an answer
    out, err = _tool(boss, tok, "submit_resume_edits", {"id": item["id"], "edits": [edit], "checklist": GOOD})
    assert not err, out
    row = _row(app_engine, sid)
    assert row["checklist"] == GOOD and row["check_version"] == f"agent/check-v1/{row['content_hash'][:12]}"
    page = boss.get("/careers/info").text
    for line in ("Every role has its dates", "Education shows when you graduate", "<b>Fix:</b> open each bullet with a verb"):
        assert line in page, line
    _upload(boss)                                                                     # the same words again: the same answers
    assert _row(app_engine, sid)["checklist"] == GOOD
    # An answer StudyBuddy's own model stored before the move still stands for the same resume.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE resumes SET check_version = replace(check_version, 'agent/', 'claude-haiku-4-5/')"))
    assert "Every role has its dates" in boss.get("/careers/info").text
    # A resume with no contact line and too many words fails the two counted items; new words are not yet answered for.
    _upload(boss, "long.txt", RESUME.split("\n", 2)[2] + "\nLed projects in 2024. " * 400)
    page = boss.get("/careers/info").text
    assert "<b>Fix:</b> put an email or a phone number on it" in page and "<b>Fix:</b> cut it to a page" in page
    assert _row(app_engine, sid)["checklist"] is None and "Finn answers it on its next run" in page
    with pytest.raises(Exception):
        scorer.ResumeCheck(dated_roles=True)                                          # every item, or it is not an answer


def test_the_resume_rides_the_pages_one_statement_and_stays_the_students(owner_engine, app_engine, billing_engine,
                                                                        migrated_db, two_students):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    _upload(boss)
    queries: list[str] = []
    count = lambda *a: queries.append(a[2])     # noqa: E731
    event.listen(app_engine, "before_cursor_execute", count)
    try:
        assert boss.get("/careers").status_code == 200
    finally:
        event.remove(app_engine, "before_cursor_execute", count)
    assert len(queries) == CAREERS_PAGE_QUERIES
    from tests.server.test_careers import _lead
    from tests.server.test_connector import _connect, _tool
    _, tok = _connect(boss)
    _tool(boss, tok["access_token"], "submit_job_leads", {"items": [_lead(title=f"Job {i}", link=None) for i in range(5)]})
    with student_scope(app_engine, sid) as c:           # the resume comes back once, not on every lead's row
        sent = c.execute(careers._LOAD, {"s": sid, "n": careers.SHOWN, "d": careers.READ_DAYS,
                                         "contact": careers.CONTACT_SQL, "words": careers.PAGE_WORDS}).all()
    assert len(sent) == 5 and sum(1 for r in sent if r.resume is not None) == 1
    # Wherever among the rows the database puts it (leads of one email share a time), it is found.
    real = careers.student_scope

    class Reversed:
        def __init__(self, c): self.c = c
        def execute(self, *a, **k):
            got = self.c.execute(*a, **k)
            return type("R", (), {"all": lambda _s, rows=got.all(): rows[::-1]})() if a and a[0] is careers._LOAD else got
    import contextlib

    @contextlib.contextmanager
    def flipped(engine, s):
        with real(engine, s) as c:
            yield Reversed(c)
    careers.student_scope = flipped
    try:
        assert careers.load(app_engine, sid)[4]["filename"] == "resume.txt"
    finally:
        careers.student_scope = real
    held = careers.load(app_engine, sid)[4]              # the row without its words: they never reach the page's code
    assert "text" not in held and held["filename"] == "resume.txt" and held["counted"] == {"contact": True, "length": True}
    for other in two_students:
        with student_scope(app_engine, other) as c:
            assert c.execute(text("SELECT count(*) FROM resumes")).scalar_one() == 0
    from studybuddy_server import account
    names = __import__("zipfile").ZipFile(__import__("io").BytesIO(account.export_zip(app_engine, sid))).namelist()
    assert "tables/resumes.json" in names                # the student's own export carries it, words and all


def test_the_resume_migration_goes_down_and_back_up(pg_cluster):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from studybuddy_server import db
    sock = pg_cluster["sock"]
    name = "studybuddy_" + uuid.uuid4().hex[:8]
    with create_engine(f"postgresql+psycopg://postgres@/postgres?host={sock}", isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(url, app_password="app-pw", billing_password="billing-pw")
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    owner = create_engine(url)
    has = "SELECT count(*) FROM information_schema.tables WHERE table_name = 'resumes'"
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 1
        assert c.execute(text("SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE relname = 'resumes'")).scalar()
    command.downgrade(cfg, "0066")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 0
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 1
    owner.dispose()


# --- a resume set in LaTeX reads as its words (2026-10-01: Ari's own came through broken) -------------

def _tex_pdf(lines: list[bytes]) -> bytes:
    """A one-page PDF set the way pdfTeX sets bitmap fonts: a Type3 font with no space glyph and no
    ToUnicode, kerned inside words, its ligatures at the T1 encoding's own codes."""
    import io
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject, NumberObject
    w = PdfWriter()
    page = w.add_blank_page(612, 792)
    proc = DecodedStreamObject()
    proc.set_data(b"500 0 0 0 500 700 d1")
    codes = [c for c in range(21, 137) if c != 32]
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type3"),
        NameObject("/FontBBox"): ArrayObject([NumberObject(n) for n in (0, 0, 100, 100)]),
        NameObject("/FontMatrix"): ArrayObject([FloatObject(0.01), NumberObject(0), NumberObject(0), FloatObject(0.01),
                                                NumberObject(0), NumberObject(0)]),
        NameObject("/CharProcs"): DictionaryObject({NameObject(f"/a{c}"): w._add_object(proc) for c in codes}),
        NameObject("/Encoding"): DictionaryObject({
            NameObject("/Type"): NameObject("/Encoding"),
            NameObject("/Differences"): ArrayObject([NumberObject(21)] + [
                NameObject(f"/a{c}" if c != 32 else "/.notdef") for c in range(21, 137)])}),
        NameObject("/FirstChar"): NumberObject(21), NameObject("/LastChar"): NumberObject(136),
        NameObject("/Widths"): ArrayObject([NumberObject(0 if c == 32 else 50) for c in range(21, 137)])})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(font)})})
    body = DecodedStreamObject()
    body.set_data(b"BT /F1 10 Tf 50 740 Td " + b" 0 -14 Td ".join(lines) + b" ET")
    page[NameObject("/Contents")] = w._add_object(body)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


TEX_LINES = [
    b"[(Educa)97(tion)-412(A)130(w)129(ards)] TJ",
    b"[(Y)95(eshiv)64(a)-381(Univ)32(ersit)31(y)-332(New)-332(Y)83(ork)-332(Exp)-28(ected)-332(2029)] TJ",
    b"[(National)-332(Senior)-332(Certi\\034cate)-332(with)-332(e\\036cient)-332(\\035ow)-332(diagrams)] TJ",
    b"[(Soccer)-332(Statistics)-332(T)83(rac)28(k)28(er)-332(Jan)-332(\\025)-332(No)28(v)-332(2024)] TJ",
    b"[(\\210)-500(Dev)28(elop)-28(ed)-332(a)-332(Ja)28(v)55(a)-332(application)-332(to)-332(trac)28(k)-332(team)-332(statistics)] TJ",
] + [b"[(Built)-332(a)-332(login)-332(system)-332(for)-332(the)-332(team)-332(in)-332(%d)] TJ" % (2015 + i) for i in range(9)]


def test_a_latex_resume_reads_as_its_words_and_other_uploads_read_as_before(owner_engine, app_engine, billing_engine, migrated_db):
    from studybuddy_server import upload
    data = _tex_pdf(TEX_LINES)
    # Any other upload is read as it always was: the looser rule is the resume's alone, since on a lecture's
    # maths it joined words that belong apart (tried on course PDFs, 2026-10-01).
    plain, _ = upload.read("lecture.pdf", data)
    assert "Educa tion" in plain and "Y eshiv" in plain
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    assert resume.take(app_engine, sid, "resume.pdf", data) == "ok"
    body = _row(app_engine, sid)["text"]
    for said in ("Education Awards", "Yeshiva University New York Expected 2029", "Certificate with efficient flow diagrams",
                 "Soccer Statistics Tracker Jan \u2013 Nov 2024", "\u2022 Developed a Java application to track team statistics"):
        assert said in body, said
    for broken in ("Educa tion", "A w ards", "Y eshiva", "T racker", "Ja va"):
        assert broken not in body, broken
    assert not [c for c in body if (ord(c) < 32 and c not in "\n\t") or 0x7f <= ord(c) < 0xa0]
    # A ligature's code is a line break to Python: unmapped, "Certificate" was two lines to tick.
    assert len(body.splitlines()) == len(TEX_LINES)


def test_the_ligature_codes_are_spelled_out_and_ordinary_text_is_left_alone():
    assert resume.tex("di\x1cer \x1dow e\x1ecient o\x1bset ba\x1fe \x10hi\x11 a \x15 b \x16 c \x88 d") == \
        "difier flow efficient offset baffle \u201chi\u201d a \u2013 b \u2014 c \u2022 d"
    plain = "Résumé — naïve café\n\tindented, 100% “quoted”"
    assert resume.tex(plain) == plain
