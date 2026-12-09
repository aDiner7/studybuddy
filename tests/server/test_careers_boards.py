"""Careers, slice 4, T11 (00-inbox/2026-10-01-careers-tab-plan.md): a lead's
full posting from the company's own public board. Three fixed hosts
(Greenhouse, Lever, Ashby), reached by the company's name and never by a
link from an email; no redirect followed; nothing here touches LinkedIn."""
import json
import uuid
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
import pytest
from sqlalchemy import event, text

from studybuddy_server import boards, careers, scorer
from studybuddy_server.db import student_scope
from tests.server.test_careers import NOW, PROFILE, FakeScorer, _admin, _lead, _on
from tests.server.test_connector import _connect, _sid, _tool

FETCH_QUERIES = 8      # +1 the Careers lock (Codex pass 7); the switch, search and leads (2 + the scope), the boards known (1), what was learned (1), one update (1 + the scope)

GREENHOUSE = {"jobs": [
    {"id": 1, "title": "Data Analyst Intern", "location": {"name": "New York, NY"},
     "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
     "content": "&lt;p&gt;You will build dashboards.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;SQL required&lt;/li&gt;&lt;/ul&gt;"},
    {"id": 2, "title": "Senior Data Engineer", "location": {"name": "Remote"},
     "absolute_url": "https://boards.greenhouse.io/acme/jobs/2", "content": "&lt;p&gt;Ten years.&lt;/p&gt;"}]}
LEVER = [{"id": "a", "text": "Quantitative Research Intern", "categories": {"location": "New York", "commitment": "Intern"},
          "hostedUrl": "https://jobs.lever.co/globex/a", "descriptionPlain": "Research with us.",
          "lists": [{"text": "Requirements", "content": "<li>Python</li><li>Statistics</li>"}], "additionalPlain": "Equal opportunity."}]
ASHBY = {"jobs": [{"title": "Software Engineering Intern", "location": "New York", "isListed": True,
                   "descriptionPlain": "Ship features.", "jobUrl": "https://jobs.ashbyhq.com/initech/x"},
                  {"title": "Unlisted Role", "location": "NY", "isListed": False, "descriptionPlain": "Hidden.",
                   "jobUrl": "https://jobs.ashbyhq.com/initech/y"}]}


class FakeGet:
    """What the three public boards answer, by address; anything else is a 404. Every address asked for is kept."""

    def __init__(self, pages: dict[str, object]):
        self.pages, self.asked = pages, []

    def __call__(self, url: str) -> bytes | None:
        self.asked.append(url)
        got = self.pages.get(url)
        return json.dumps(got).encode() if got is not None else None


ACME = "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"
GLOBEX = "https://api.lever.co/v0/postings/globex?mode=json"
INITECH = "https://api.ashbyhq.com/posting-api/job-board/initech"


def test_a_company_name_becomes_a_plain_slug_and_nothing_else():
    assert boards.slugs("Two Sigma") == ["twosigma", "two-sigma"]
    assert boards.slugs("Acme, Inc.") == ["acme"] and boards.slugs("Globex Corporation LLC") == ["globex"]
    # A job email often gives the long name ("Palantir Technologies") and the board the short one. Only a word
    # that says what kind of company it is comes off: never down to a bare first word, which could be another company.
    assert boards.slugs("Palantir Technologies") == ["palantirtechnologies", "palantir-technologies", "palantir"]
    assert boards.slugs("Initech Labs Inc") == ["initechlabs", "initech-labs", "initech"]
    assert boards.slugs("Technologies") == ["technologies"] and "two" not in boards.slugs("Two Sigma")
    # Whatever a job email calls the company, the slug is letters, digits and hyphens: it cannot name a host or a path.
    for odd in ("evil.example/x?y=1", "../../admin", "acme@evil.example", "https://evil.example", "a b\nHost: evil"):
        for slug in boards.slugs(odd):
            assert boards.SLUG.fullmatch(slug), (odd, slug)
    assert boards.slugs("") == [] and boards.slugs("!!!") == [] and boards.slugs("x" * 200) == []
    for vendor in boards.HOSTS:
        assert urlsplit(boards.address(vendor, "two-sigma")).hostname == boards.HOSTS[vendor]
    with pytest.raises(ValueError):
        boards.address("greenhouse", "a/b")


def test_each_boards_answer_is_read_to_plain_postings():
    gh = boards.read(FakeGet({ACME: GREENHOUSE}), "greenhouse", "acme")
    assert [p.title for p in gh] == ["Data Analyst Intern", "Senior Data Engineer"]
    assert gh[0].place == "New York, NY" and gh[0].url.endswith("/acme/jobs/1")
    assert "You will build dashboards." in gh[0].text and "SQL required" in gh[0].text and "<" not in gh[0].text
    lv = boards.read(FakeGet({GLOBEX: LEVER}), "lever", "globex")
    assert lv[0].title == "Quantitative Research Intern" and "Requirements" in lv[0].text and "Python" in lv[0].text
    assert "Equal opportunity." in lv[0].text and "<li>" not in lv[0].text
    ab = boards.read(FakeGet({INITECH: ASHBY}), "ashby", "initech")
    assert [p.title for p in ab] == ["Software Engineering Intern"]          # an unlisted job is not a posting
    assert boards.read(FakeGet({}), "lever", "nobody") is None
    # An answer of another shape is no board, not a crash.
    for junk in ({"jobs": "no"}, ["x", 3], {"jobs": [{"title": 5}]}, "text"):
        assert boards.read(FakeGet({ACME: junk}), "greenhouse", "acme") == []
    with pytest.raises(boards.Unreachable):                                   # not JSON at all: a broken board, not none
        boards.read(lambda url: b"<html>maintenance</html>", "greenhouse", "acme")


def test_a_lead_is_matched_by_title_and_the_place_breaks_a_tie():
    ps = [boards.Posting("Data Analyst Intern", "Boston, MA", "u1", "t1"), boards.Posting("Data Analyst Intern", "New York, NY", "u2", "t2"),
          boards.Posting("Senior Data Engineer", "Remote", "u3", "t3")]
    assert boards.match(ps, "Data Analyst Intern", "New York, NY").url == "u2"
    assert boards.match(ps, "data analyst intern (Summer 2027)", "New York").url == "u2"
    assert boards.match(ps, "Data Analyst Intern", "").url == "u1"
    assert boards.match(ps, "Marketing Intern", "New York") is None and boards.match([], "x", "y") is None
    # In-house review, 2026-10-01: a near title is another job. A different number or level is never the same
    # posting, and a posting in another place is not the lead's when both say where.
    levels = [boards.Posting("Software Engineer II", "New York", "u", "t"), boards.Posting("Analyst, Summer 2027", "London", "u", "t")]
    assert boards.match(levels, "Software Engineer I", "New York") is None
    assert boards.match(levels, "Software Engineer II", "New York, NY").title == "Software Engineer II"
    assert boards.match(levels, "Analyst, Summer 2026", "New York") is None
    assert boards.match(levels, "Analyst, Summer 2027", "New York") is None            # the right title, the wrong city
    assert boards.match(levels, "Analyst, Summer 2027", "").title == "Analyst, Summer 2027"
    # Second pass: one shared word is not the same city. The lead's city is compared whole, with the two
    # short names everyone uses; when it cannot be told, there is no match.
    P = lambda place: [boards.Posting("Analyst", place, place, "t")]     # noqa: E731
    for lead, there, same in (("New York, NY", "New Delhi", False), ("San Francisco, CA", "San Diego", False),
                              ("San Francisco, CA", "SF", True), ("New York, NY (Hybrid)", "Hybrid - London", False),
                              ("New York, NY", "NYC", True), ("New York City, NY", "New York", True),
                              ("United States", "New York", False), ("Remote", "Remote - US", True),
                              ("Remote", "New York", False), ("New York, NY", "New York, Seattle, South San Francisco HQ", True),
                              ("Paris", "Paris, France", True), ("New York, NY", "", True)):
        assert (boards.match(P(there), "Analyst", lead) is not None) is same, (lead, there)
    both = [boards.Posting("Analyst", "San Diego", "wrong", "t"), boards.Posting("Analyst", "SF", "right", "t")]
    assert boards.match(both, "Analyst", "San Francisco, CA").url == "right"


def test_one_vendor_being_down_does_not_hide_a_board_on_another():
    def get(url):
        if "greenhouse" in url:
            raise boards.Unreachable("503")
        return json.dumps(LEVER).encode() if url == GLOBEX else None
    assert boards.find(get, "Globex")[0] == "lever"
    # Found nowhere while one vendor could not answer: not "no board", since it may be on that one.
    with pytest.raises(boards.Unreachable):
        boards.find(get, "Initech")
    assert boards.find(lambda url: None, "Initech") is None


def test_hostile_html_costs_no_time_and_only_the_matched_posting_is_converted(monkeypatch):
    import time
    for hostile in ("<" * 1_000_000, "<a " * 300_000, "<p>" + "<" * 500_000 + "</p>", "&lt;" * 400_000):
        t = time.monotonic()
        boards.plain(hostile)
        assert time.monotonic() - t < 2, hostile[:6]
    assert boards.plain("<p>One</p><ul><li>Two</li><li>Three &amp; four</li></ul><script>x()</script><br>Five") == \
        "One\n- Two\n- Three & four\nFive"
    assert len(boards.plain("<p>" + "word " * 100_000 + "</p>")) <= boards.TEXT_CAP
    # A board of many postings is read without converting any; the words are made when one is matched.
    big = {"jobs": [{"id": i, "title": f"Role {i}", "location": {"name": "NY"}, "absolute_url": "https://x.test/j",
                     "content": "&lt;p&gt;" + "&lt;" * 20_000 + "&lt;/p&gt;"} for i in range(400)]}
    converted = []
    monkeypatch.setattr(boards, "plain", lambda html: converted.append(html) or "")
    ps = boards.read(FakeGet({ACME: big}), "greenhouse", "acme")
    assert len(ps) == 400 and converted == []
    assert ps[0].text == "" and len(converted) == 1


def test_the_real_getter_follows_no_redirect_and_takes_no_oversized_or_foreign_answer():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if "moved" in str(request.url):
            return httpx.Response(302, headers={"location": "https://www.linkedin.com/jobs/view/1"})
        if "huge" in str(request.url):
            return httpx.Response(200, stream=httpx.ByteStream(b"[" + b"1," * 6_000_000 + b"1]"))   # streamed, as a real answer
        if "gone" in str(request.url):
            return httpx.Response(404)
        if "busy" in str(request.url):
            return httpx.Response(429)
        return httpx.Response(200, stream=httpx.ByteStream(b"[]"))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        get = boards.getter(client)
        assert get("https://api.lever.co/v0/postings/ok?mode=json") == b"[]"
        # Only a 404 says "no such board". A redirect, a busy or broken board and an oversized answer are
        # failures, raised, so they are never remembered as a company keeping no board.
        assert get("https://api.lever.co/v0/postings/gone?mode=json") is None
        for bad in ("moved", "huge", "busy"):
            with pytest.raises(boards.Unreachable):
                get(f"https://api.lever.co/v0/postings/{bad}?mode=json")
        # A host off the list is never requested, whatever asks.
        for foreign in ("https://www.linkedin.com/jobs/view/1", "https://evil.example/v0/postings/x",
                        "http://api.lever.co/v0/postings/x", "https://api.lever.co.evil.example/x"):
            with pytest.raises(ValueError):
                get(foreign)
    assert len(seen) == 5 and not any("linkedin" in u or "evil" in u for u in seen)


def _student(client_, app_engine):
    sid = _sid(client_, app_engine)
    _on(app_engine, sid)
    careers.save_profile(app_engine, sid, scorer.Profile(**PROFILE))
    _, tok = _connect(client_)
    return sid, tok["access_token"]


def _posting(app_engine, sid) -> dict:
    with student_scope(app_engine, sid) as c:
        return {r.title: r for r in c.execute(text(
            "SELECT title, posting, posting_url, posting_source, board_tried_at FROM job_leads"))}


def test_the_night_finds_a_fits_posting_on_the_companys_board(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _student(boss, app_engine)
    co = uuid.uuid4().hex[:8]             # this test's own companies: the boards known are shared by every student
    acme, globex, nowhere = f"Acme{co}", f"Globex{co}", f"Nowhere{co}"
    pages = {f"https://boards-api.greenhouse.io/v1/boards/acme{co}/jobs?content=true": GREENHOUSE,
             f"https://api.lever.co/v0/postings/globex{co}?mode=json": LEVER}
    _tool(boss, tok, "submit_job_leads", {"items": [
        _lead(title="Data Analyst Intern", company=acme, link=None),
        _lead(title="Senior Data Engineer", company=acme, link=None),
        _lead(title="Quantitative Research Intern", company=globex, place="New York", link=None),
        _lead(title="Mystery Intern", company=nowhere, link=None),
        _lead(title="No Company Intern", company="", link=None)]})
    careers.paste(app_engine, sid, "Pasted Intern\nIts own words.", "")
    get = FakeGet(pages)
    # Before the first cut nothing is fetched: the sorter decides what is worth a request.
    assert careers.fetch_postings(app_engine, sid, get) == 0 and get.asked == []
    careers.score_new(app_engine, sid, FakeScorer({"Senior Data Engineer": ("experienced", 0.97, 0.9, 0.9)}))
    assert careers.fetch_postings(app_engine, sid, get) == 2
    got = _posting(app_engine, sid)
    assert "SQL required" in got["Data Analyst Intern"].posting and got["Data Analyst Intern"].posting_source == "board"
    assert got["Data Analyst Intern"].posting_url == "https://boards.greenhouse.io/acme/jobs/1"
    assert "Statistics" in got["Quantitative Research Intern"].posting
    # A hidden lead costs no request and gets no posting, and is marked so it does not fill the night's window
    # again tomorrow; one with no board is marked tried; a paste keeps its own words.
    assert got["Senior Data Engineer"].posting is None and got["Senior Data Engineer"].board_tried_at is not None
    assert got["Mystery Intern"].posting is None and got["Mystery Intern"].board_tried_at is not None
    assert got["Pasted Intern"].posting.startswith("Pasted Intern") and got["Pasted Intern"].posting_source is None
    # Every address asked for is one of the boards' hosts (BambooHR's are a company's own subdomain), and a company's
    # board is fetched once however many leads name it.
    assert all(h in boards.HOSTS.values() or boards.BAMBOOHR_HOST.fullmatch(h or "")
               for h in {urlsplit(u).hostname for u in get.asked})
    assert sum(1 for u in get.asked if f"acme{co}" in u) == 1
    asked = len(get.asked)
    # The same night again: nothing left to look for, no request.
    assert careers.fetch_postings(app_engine, sid, get) == 0 and len(get.asked) == asked
    page = boss.get("/careers?s=new&view=list").text
    assert "The full posting on the company&#x27;s own board: &ldquo;Data Analyst Intern&rdquo;" in page
    assert "href='https://boards.greenhouse.io/acme/jobs/1'" in page
    assert "No full posting found. Paste it to have it checked against your resume." in page
    assert "SQL required" not in page                                        # the page lists; it does not print a posting
    # Three days on, the lead with no board is looked for again: its company is remembered as having none, so no request.
    with owner_engine.begin() as c:
        c.execute(text("UPDATE job_leads SET board_tried_at = now() - interval '4 days' WHERE student_id = :s"), {"s": sid})
    assert careers.fetch_postings(app_engine, sid, get) == 0 and len(get.asked) == asked
    # A remembered board whose row is not a slug (it never should be) is not trusted: the company is looked up afresh.
    with owner_engine.begin() as c:
        c.execute(text("ALTER TABLE job_boards DROP CONSTRAINT job_boards_slug_check"))
        c.execute(text("UPDATE job_boards SET slug = '../evil' WHERE company_key = :k"), {"k": acme.lower()})
    _tool(boss, tok, "submit_job_leads", {"items": [_lead(title="Data Analyst Intern", company=acme, place="New York, NY",
                                                          link="https://www.linkedin.com/jobs/view/4426300001")]})
    careers.score_new(app_engine, sid, FakeScorer())
    assert careers.fetch_postings(app_engine, sid, get) == 1 and not any("evil" in u for u in get.asked)
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT slug FROM job_boards WHERE company_key = :k"), {"k": acme.lower()}).scalar() == f"acme{co}"
        c.execute(text("ALTER TABLE job_boards ADD CONSTRAINT job_boards_slug_check "
                       "CHECK (slug ~ '^[A-Za-z0-9]([A-Za-z0-9._-]{0,198}[A-Za-z0-9])?$')"))
    asked = len(get.asked)
    # A new lead at a company whose board is known goes straight to it: one request.
    _tool(boss, tok, "submit_job_leads", {"items": [_lead(title="Senior Data Engineer II", company=acme, link=None)]})
    careers.score_new(app_engine, sid, FakeScorer())
    careers.fetch_postings(app_engine, sid, get)
    assert len(get.asked) == asked + 1 and get.asked[-1].startswith("https://boards-api.greenhouse.io/")


def test_a_board_that_is_down_is_not_remembered_as_no_board(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _student(boss, app_engine)
    co = f"Flaky{uuid.uuid4().hex[:8]}"
    _tool(boss, tok, "submit_job_leads", {"items": [_lead(title="Data Analyst Intern", company=co, link=None)]})
    careers.score_new(app_engine, sid, FakeScorer())

    def down(url: str):
        raise httpx.ConnectError("no route")

    def busy(url: str):
        raise boards.Unreachable("429")
    for broken, error in ((down, httpx.ConnectError), (busy, boards.Unreachable)):
        with pytest.raises(error):
            careers.fetch_postings(app_engine, sid, broken)
        assert _posting(app_engine, sid)["Data Analyst Intern"].board_tried_at is None
        with owner_engine.begin() as c:
            assert c.execute(text("SELECT count(*) FROM job_boards WHERE company_key = :k"), {"k": co.lower()}).scalar() == 0
    up = FakeGet({f"https://boards-api.greenhouse.io/v1/boards/{co.lower()}/jobs?content=true": GREENHOUSE})
    assert careers.fetch_postings(app_engine, sid, up) == 1


def test_a_company_on_the_seed_list_is_looked_for_on_its_seeded_board(owner_engine, app_engine, billing_engine,
                                                                      migrated_db, monkeypatch):
    """2026-11-10: a company the seed list knows (a Workday board no name can tell, or a slug unlike its name) is
    asked on that board, not guessed and then remembered as keeping none."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _student(boss, app_engine)
    co = f"Seeded{uuid.uuid4().hex[:8]}"
    board = f"zz{co.lower()}careers"                                       # no slug of the name would reach it
    monkeypatch.setattr(boards, "seeded", lambda rows=None: {boards.key(co): ("greenhouse", board)})
    with owner_engine.begin() as c:                                        # a guess last week found nothing
        c.execute(text("INSERT INTO job_boards (company_key, vendor, slug) VALUES (:k, NULL, NULL)"), {"k": boards.key(co)})
    _tool(boss, tok, "submit_job_leads", {"items": [_lead(title="Data Analyst Intern", company=co, link=None)]})
    careers.score_new(app_engine, sid, FakeScorer())
    get = FakeGet({f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true": GREENHOUSE})
    assert careers.fetch_postings(app_engine, sid, get) == 1
    assert get.asked[0].startswith(f"https://boards-api.greenhouse.io/v1/boards/{board}/")       # the seed's board first
    assert "SQL required" in _posting(app_engine, sid)["Data Analyst Intern"].posting
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT vendor, slug FROM job_boards WHERE company_key = :k"),
                         {"k": boards.key(co)}).one() == ("greenhouse", board)


def test_the_fetch_count_does_not_grow_with_the_leads(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _student(boss, app_engine)

    def counted(n: int) -> int:
        tag = uuid.uuid4().hex[:6]
        _tool(boss, tok, "submit_job_leads", {"items": [_lead(title=f"Intern {tag} {i}", company=f"Co{tag}{i}", link=None)
                                                         for i in range(n)]})
        careers.score_new(app_engine, sid, FakeScorer())
        queries: list[str] = []
        count = lambda *a: queries.append(a[2])     # noqa: E731
        event.listen(app_engine, "before_cursor_execute", count)
        try:
            careers.fetch_postings(app_engine, sid, FakeGet({}))
        finally:
            event.remove(app_engine, "before_cursor_execute", count)
        return len(queries)
    one, many = counted(1), counted(9)
    assert one == many == FETCH_QUERIES, f"lower FETCH_QUERIES to {(one, many)}"


def test_the_night_looks_for_postings_and_an_outage_is_a_note(owner_engine, app_engine, monkeypatch):
    from studybuddy_server import nightly
    from tests.server.test_ingest import FakeCanvas
    from tests.server.test_nightly import _api, _keys, _linked
    sid = _linked(owner_engine, app_engine, _keys())
    api, seen = _api(monkeypatch), []
    monkeypatch.setattr("studybuddy_server.extraction.extract_course", lambda *a, **k: None)
    monkeypatch.setattr(careers, "fetch_postings", lambda engine, s, get=None, limit=0: seen.append(s) or 0)
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api)
    assert r.status == "ok" and seen == [sid]

    def boom(*a, **k):
        raise RuntimeError("down")
    monkeypatch.setattr(careers, "fetch_postings", boom)
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api)
    assert r.status == "ok" and any("full postings were not looked for" in n for n in r.notes)


def test_the_boards_migration_goes_down_and_back_up(pg_cluster):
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
    has = ("SELECT (SELECT count(*) FROM information_schema.tables WHERE table_name = 'job_boards') + "
           "(SELECT count(*) FROM information_schema.columns WHERE table_name = 'job_leads' "
           " AND column_name IN ('posting_url', 'posting_source', 'posting_title', 'board_tried_at'))")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 5
        with pytest.raises(Exception):                                       # a slug is letters, digits and hyphens
            c.execute(text("INSERT INTO job_boards (company_key, vendor, slug) VALUES ('x', 'lever', '../evil')"))
        c.rollback()
        assert c.execute(text("SELECT has_table_privilege('studybuddy_app', 'job_boards', 'SELECT, INSERT, UPDATE')")).scalar()
    command.downgrade(cfg, "0067")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 0
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 5
    owner.dispose()


def test_hidden_leads_do_not_fill_the_nights_window(owner_engine, app_engine, billing_engine, migrated_db):
    """In-house review, 2026-10-01: the newest thirty were taken before the hidden ones were set aside,
    so thirty hidden leads at the top meant nothing was ever looked for."""
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _student(boss, app_engine)
    co = f"Deep{uuid.uuid4().hex[:8]}"
    _tool(boss, tok, "submit_job_leads", {"items": [
        _lead(title="Data Analyst Intern", company=co, link=None, received=(NOW - timedelta(days=2)).isoformat())]
        + [_lead(title=f"Senior Thing {i}", company=f"Other{i}{co}", link=None) for i in range(4)]})
    careers.score_new(app_engine, sid, FakeScorer({f"Senior Thing {i}": ("experienced", 0.97, 0.9, 0.9) for i in range(4)}))
    get = FakeGet({f"https://boards-api.greenhouse.io/v1/boards/{co.lower()}/jobs?content=true": GREENHOUSE})
    assert careers.fetch_postings(app_engine, sid, get, limit=4) == 0 and get.asked == []       # the four hidden fill it once
    assert careers.fetch_postings(app_engine, sid, get, limit=4) == 1                          # and then are out of the way


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")
