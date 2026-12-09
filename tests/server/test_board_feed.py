"""Careers watches public job boards (plan 2026-10-11, F1): one sweep a night
reads each watched board on Greenhouse, Lever and Ashby and keeps its
early-career postings; each student then takes, with no request, the new ones
that fit their search, at most PER_NIGHT a night and PER_MONTH a month. The
student still presses Submit."""
import json
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import board_feed, boards, careers, scorer
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_careers import PROFILE, _admin, _on
from tests.server.test_connector import _sid

SEED = [["greenhouse", "acme", "Acme Capital"], ["lever", "brightco", "BrightCo"], ["ashby", "quietco", "QuietCo"]]


def _greenhouse(*jobs) -> bytes:
    return json.dumps({"jobs": [{"title": t, "location": {"name": p}, "absolute_url": f"https://job-boards.greenhouse.io/acme/jobs/{i}",
                                 "content": "&lt;p&gt;Build models in Excel.&lt;/p&gt;"} for i, (t, p) in enumerate(jobs)]}).encode()


def _lever(*jobs) -> bytes:
    return json.dumps([{"text": t, "categories": {"location": p}, "hostedUrl": f"https://jobs.lever.co/brightco/{i}",
                        "descriptionPlain": "Analyse deals."} for i, (t, p) in enumerate(jobs)]).encode()


class Boards:
    """Recorded answers by address; every request is kept, and an address with no answer is a 404."""

    def __init__(self, answers: dict[str, bytes | None]):
        self.answers, self.asked = answers, []

    def __call__(self, url: str) -> bytes | None:
        self.asked.append(url)
        return self.answers.get(url)


def _student(migrated_db, app_engine, billing_engine, profile=None):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    _on(app_engine, sid)
    careers.save_profile(app_engine, sid, scorer.Profile(**(profile or PROFILE)))
    return sid


def _leads(app_engine, sid) -> list:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT lead_key, title, company, place, source, posting, posting_url, posting_source "
                              "FROM job_leads ORDER BY title")).all()


def _clear(app_engine) -> None:
    """No board postings, and no board known from another test's leads, so the sweep reads only what it is given."""
    with shared_scope(app_engine) as c:
        c.execute(text("DELETE FROM board_postings"))
        c.execute(text("DELETE FROM job_boards"))


@pytest.fixture(autouse=True)
def _no_postings_left(request):
    """The postings a test kept are shared: left behind, any later test's student would take them at whoami."""
    yield
    if "app_engine" in request.fixturenames:
        with shared_scope(request.getfixturevalue("app_engine")) as c:
            c.execute(text("DELETE FROM board_postings"))


@pytest.fixture(autouse=True)
def _no_named_companies_leak(request):
    """`careers_named_companies()` is SECURITY DEFINER and reads every student's named companies across the
    shared, session-scoped DB, so a careers test in another file leaves students whose companies this file's
    sweep then looks up on each vendor's host (bamboohr's per-company subdomain among them, which is not one of
    boards.HOSTS). Turn Careers off for the students already here so a sweep sees only the ones a test makes,
    then turn those same ones back on so the session's state is unchanged for later files. Owner-scoped: RLS
    hides other students from the app role."""
    if "owner_engine" not in request.fixturenames:
        yield
        return
    engine = request.getfixturevalue("owner_engine")
    with engine.begin() as c:
        was_on = [r[0] for r in c.execute(text(
            "UPDATE preferences SET careers_on = false WHERE careers_on RETURNING student_id")).all()]
    yield
    if was_on:
        with engine.begin() as c:
            c.execute(text("UPDATE preferences SET careers_on = true WHERE student_id = ANY(:ids)"),
                      {"ids": was_on})


def test_a_title_and_a_place_are_read_against_the_search_with_no_model():
    p = scorer.Profile(**PROFILE)                                     # internships, New York or remote
    assert scorer.early(p, "Investment Banking Summer Analyst Intern", "New York, NY")
    assert scorer.early(p, "Co-op, Equity Research", "Remote - US")
    assert scorer.early(p, "Summer Internship 2027", "")              # no place said: the first cut decides
    assert not scorer.early(p, "Vice President, Credit", "New York, NY")
    assert not scorer.early(p, "Analyst Intern", "London, UK")
    assert not scorer.early(p, "Internal Audit Manager", "New York")  # "internal" is not "intern"
    grad = scorer.Profile(**{**PROFILE, "kinds": ["new_grad"], "places": "Chicago"})
    assert scorer.early(grad, "Analyst, New Grad 2027", "Chicago, IL") and not scorer.early(grad, "Analyst Intern", "Chicago")
    either = scorer.Profile(**{**PROFILE, "places": "New York OR Boston"})      # "or" in any case separates
    assert scorer.early(either, "Analyst Intern", "Boston, MA") and scorer.early(either, "Analyst Intern", "New York")
    anywhere = scorer.Profile(**{**PROFILE, "places": "Anywhere"})
    assert scorer.early(anywhere, "Analyst Intern", "Tokyo")


def test_the_sweep_reads_only_the_three_boards_and_a_new_posting_is_a_lead_the_same_night(
        owner_engine, app_engine, billing_engine, migrated_db):
    _clear(app_engine)
    sid = _student(migrated_db, app_engine, billing_engine)
    other = _student(migrated_db, app_engine, billing_engine, {**PROFILE, "places": "Chicago"})
    get = Boards({boards.address("greenhouse", "acme"): _greenhouse(("Summer Analyst Intern", "New York, NY"),
                                                                     ("Managing Director", "New York, NY")),
                  boards.address("lever", "brightco"): _lever(("Deals Intern", "Remote")),
                  boards.address("ashby", "quietco"): b"not json"})          # one board broken: the rest still read
    with shared_scope(app_engine) as c:                                       # a company known to keep none of the three
        c.execute(text("INSERT INTO job_boards (company_key, vendor, slug) VALUES ('noboard', NULL, NULL) "
                       "ON CONFLICT DO NOTHING"))
    got = board_feed.sweep(app_engine, get, SEED)
    assert {k: got[k] for k in ("boards", "kept", "unreachable")} == {"boards": 3, "kept": 2, "unreachable": 1}
    assert {u.split("/")[2] for u in get.asked} <= set(boards.HOSTS.values())
    assert len(get.asked) == len({u for u in get.asked})                     # each board once, however many students
    # The student whose search it fits takes it with no request, its posting attached, so no board is asked again.
    assert board_feed.pull(app_engine, sid) == 2 and board_feed.pull(app_engine, sid) == 0
    leads = _leads(app_engine, sid)
    assert [(r.title, r.company, r.source, r.posting_source) for r in leads] == [
        ("Deals Intern", "BrightCo", "board", "board"), ("Summer Analyst Intern", "Acme Capital", "board", "board")]
    assert "Build models in Excel." in leads[1].posting and leads[1].posting_url.startswith("https://job-boards.greenhouse.io/")
    assert board_feed.pull(app_engine, other) == 1                            # Chicago: only the remote one
    # A posting already among a student's leads by its address is not taken twice.
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM job_leads WHERE title = 'Deals Intern'"))
        c.execute(text("UPDATE job_leads SET posting_url = 'https://jobs.lever.co/brightco/0', source = 'alert' "
                       "WHERE title = 'Summer Analyst Intern'"))
    assert board_feed.pull(app_engine, sid) == 0


def test_a_night_takes_at_most_per_night_and_a_month_at_most_per_month(owner_engine, app_engine, billing_engine,
                                                                       migrated_db, monkeypatch):
    _clear(app_engine)
    sid = _student(migrated_db, app_engine, billing_engine, {**PROFILE, "companies": "Lever Dream"})
    many = [(f"Analyst Intern {i:02d}", "New York, NY") for i in range(board_feed.PER_NIGHT + 5)]
    get = Boards({boards.address("greenhouse", "acme"): _greenhouse(*many),
                  boards.address("lever", "dream"): _lever(("Dream Intern", "New York"))})
    board_feed.sweep(app_engine, get, SEED[:1] + [["lever", "dream", "Lever Dream"]])
    assert board_feed.pull(app_engine, sid) == board_feed.PER_NIGHT and board_feed.pull(app_engine, sid) == 0
    assert "Dream Intern" in {r.title for r in _leads(app_engine, sid)}      # a company the student named comes first
    # The month's cap is the tighter one when it is nearer: a second student, three left this month, takes three.
    second = _student(migrated_db, app_engine, billing_engine)
    monkeypatch.setattr(board_feed, "PER_MONTH", 3)
    assert board_feed.pull(app_engine, second) == 3 and board_feed.pull(app_engine, second) == 0


def test_careers_off_or_no_search_takes_nothing(owner_engine, app_engine, billing_engine, migrated_db):
    _clear(app_engine)
    sid = _student(migrated_db, app_engine, billing_engine)
    board_feed.sweep(app_engine, Boards({boards.address("greenhouse", "acme"): _greenhouse(("Analyst Intern", "New York"))}),
                     SEED[:1])
    _on(app_engine, sid, False)
    assert board_feed.pull(app_engine, sid) == 0 and _leads(app_engine, sid) == []
    assert board_feed.pull(app_engine, uuid.uuid4()) == 0


def test_the_seed_list_is_facts_on_the_boards_studybuddy_reads_only():
    rows = json.loads(board_feed.SEED_FILE.read_text())
    assert len(rows) > 2000
    for vendor, slug, company in rows:
        assert boards.valid(vendor, slug) and isinstance(company, str)
    # Workday, where most employers outside tech post (decision 2026-10-19), is in it.
    assert sum(vendor == "workday" for vendor, _s, _c in rows) > 1000


def test_the_board_migration_goes_down_and_back_up(pg_cluster):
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
    table = "SELECT to_regclass('board_postings') IS NOT NULL"
    with owner.begin() as c:              # a board lead does not survive going back; an alert's does
        s = c.execute(text("INSERT INTO students (google_sub, email) VALUES ('g', 'm@y.edu') RETURNING id")).scalar_one()
        for src in ("board", "alert"):
            c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, source, received_at) "
                           "VALUES (:s, :k, 't', :k, now())"), {"s": s, "k": src})
    command.downgrade(cfg, "0105")
    with owner.connect() as c:
        assert not c.execute(text(table)).scalar()
        assert c.execute(text("SELECT array_agg(source) FROM job_leads")).scalar() == ["alert"]
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(table)).scalar()
    owner.dispose()


def test_a_slow_board_or_a_long_sweep_cannot_hold_the_worker(app_engine, monkeypatch):
    import httpx
    import pytest as _pytest
    _clear(app_engine)
    # One answer has a limit start to end, not only between bytes.
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=httpx.ByteStream(b"[]"))))
    monkeypatch.setattr(boards, "WHOLE_SECONDS", -1.0)
    with _pytest.raises(boards.Unreachable):
        boards.getter(client)(boards.address("lever", "brightco"))
    # Past the sweep's own limit no board is started; what was not read is counted, not waited for.
    monkeypatch.setattr(board_feed, "SWEEP_SECONDS", -1)
    get = Boards({})
    got = board_feed.sweep(app_engine, get, SEED)
    assert {k: got[k] for k in ("boards", "kept", "unreachable")} == {"boards": 3, "kept": 0, "unreachable": 3}
    assert got["named"]["found"] == 0 and get.asked == []                     # no company looked for past it either


def test_two_pulls_at_once_take_turns_so_the_caps_hold(owner_engine, app_engine, billing_engine, migrated_db):
    import threading
    _clear(app_engine)
    sid = _student(migrated_db, app_engine, billing_engine)
    board_feed.sweep(app_engine, Boards({boards.address("greenhouse", "acme"): _greenhouse(("Analyst Intern", "New York"))}),
                     SEED[:1])
    took: list = []
    with app_engine.begin() as c:          # another pull for this student, holding the student's lock
        c.execute(text("SELECT pg_advisory_xact_lock(hashtext('board_pull'), hashtext(CAST(:s AS text)))"), {"s": sid})
        t = threading.Thread(target=lambda: took.append(board_feed.pull(app_engine, sid)))
        t.start()
        t.join(1.0)
        assert t.is_alive() and took == []                 # it waits, and has counted nothing yet
    t.join(10)
    assert took == [1]


def test_an_old_board_lead_goes_even_when_careers_is_off(owner_engine, app_engine, billing_engine, migrated_db):
    _clear(app_engine)
    sid = _student(migrated_db, app_engine, billing_engine)
    board_feed.sweep(app_engine, Boards({boards.address("greenhouse", "acme"): _greenhouse(("Analyst Intern", "New York"))}),
                     SEED[:1])
    assert board_feed.pull(app_engine, sid) == 1
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET received_at = now() - make_interval(days => :d)"), {"d": careers.KEEP_DAYS + 1})
    _on(app_engine, sid, False)
    assert board_feed.pull(app_engine, sid) == 0 and _leads(app_engine, sid) == []


class _Trickle(__import__("httpx").SyncByteStream):
    """A board that never stops sending, one byte at a time."""

    def __iter__(self):
        while True:
            yield b"x"


def test_a_board_that_trickles_or_compresses_is_cut_off(monkeypatch):
    import itertools
    import httpx
    import pytest as _pytest
    url = boards.address("lever", "brightco")
    seen: list = []
    clock = itertools.count()
    monkeypatch.setattr(boards.time, "monotonic", lambda: next(clock))        # a second a call

    def trickle(request):
        seen.append(request.headers.get("accept-encoding"))
        return httpx.Response(200, stream=_Trickle())
    with _pytest.raises(boards.Unreachable, match="took more than"):
        boards.getter(httpx.Client(transport=httpx.MockTransport(trickle)))(url)
    assert seen == ["identity"]                                               # asked for the body uncompressed
    zipped = httpx.MockTransport(lambda r: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=_Trickle()))
    with _pytest.raises(boards.Unreachable, match="compressed"):
        boards.getter(httpx.Client(transport=zipped))(url)


def test_the_sweep_runs_beside_the_workers_loop_not_in_it():
    import threading
    from studybuddy_server import scheduler
    go = threading.Event()
    started = scheduler.sweep_aside(None, lambda engine: go.wait(10))
    assert started.is_alive() and started.daemon                              # returned while the sweep still runs
    go.set()
    started.join(5)
    assert not started.is_alive()


def test_a_board_that_holds_back_its_headers_is_given_up_on(monkeypatch):
    """Codex, PR 199 pass 3: a server can hold the headers back (a 103 every few seconds), before any body byte is
    there to time; the caller waits WHOLE_SECONDS at most however the request stalls."""
    import time
    import httpx
    import pytest as _pytest
    monkeypatch.setattr(boards, "WHOLE_SECONDS", 0.2)
    stalled = httpx.MockTransport(lambda r: (time.sleep(5), httpx.Response(200, stream=httpx.ByteStream(b"[]")))[1])
    began = time.monotonic()
    with _pytest.raises(boards.Unreachable, match="took more than"):
        boards.getter(httpx.Client(transport=stalled))(boards.address("lever", "brightco"))
    assert time.monotonic() - began < 3


def test_a_stalled_board_does_not_hold_the_process_at_exit(tmp_path):
    """Codex, PR 199 pass 3: Python joins a thread pool's readers at exit, so a reader stuck in a request held a
    stopped worker. The readers now return in WHOLE_SECONDS; the request they gave up on is a daemon's."""
    import subprocess
    import sys
    import time
    script = tmp_path / "exit.py"
    script.write_text(
        "import time\n"
        "from concurrent.futures import ThreadPoolExecutor\n"
        "import httpx\n"
        "from studybuddy_server import boards\n"
        "boards.WHOLE_SECONDS = 0.2\n"
        "stalled = httpx.MockTransport(lambda r: (time.sleep(120), httpx.Response(200))[1])\n"
        "get = boards.getter(httpx.Client(transport=stalled))\n"
        "def one(slug):\n"
        "    try:\n"
        "        return get(boards.address('lever', slug))\n"
        "    except boards.Unreachable:\n"
        "        return 'gave up'\n"
        "with ThreadPoolExecutor(4) as pool:\n"
        "    print(list(pool.map(one, ['a', 'b', 'c'])))\n")
    began = time.monotonic()
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=60,
                          env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"})
    assert done.returncode == 0, done.stderr
    assert "['gave up', 'gave up', 'gave up']" in done.stdout and time.monotonic() - began < 30


def test_requests_given_up_on_are_capped_for_the_whole_process(monkeypatch):
    """Codex, PR 199 pass 4: a request given up on keeps its thread and socket, so a night of stalled boards piled
    them up. Past OPEN_MAX open at once, no request is started and the board is unreachable."""
    import threading
    import time
    import httpx
    import pytest as _pytest
    monkeypatch.setattr(boards, "WHOLE_SECONDS", 0.1)
    monkeypatch.setattr(boards, "_OPEN", threading.BoundedSemaphore(3))
    monkeypatch.setattr(boards, "OPEN_MAX", 3)
    release = threading.Event()
    stalled = httpx.MockTransport(lambda r: (release.wait(30), httpx.Response(200, stream=httpx.ByteStream(b"[]")))[1])
    get = boards.getter(httpx.Client(transport=stalled))
    url = boards.address("lever", "brightco")
    for _ in range(3):
        with _pytest.raises(boards.Unreachable, match="took more than"):
            get(url)
    asked = len([t for t in threading.enumerate() if t.name == "board-get"])
    with _pytest.raises(boards.Unreachable, match="still open"):
        get(url)
    assert len([t for t in threading.enumerate() if t.name == "board-get"]) == asked <= 3       # none started
    release.set()                      # the servers let go: the requests close and the cap frees
    deadline = time.monotonic() + 10
    while any(t.name == "board-get" for t in threading.enumerate()) and time.monotonic() < deadline:
        time.sleep(0.05)
    monkeypatch.setattr(boards, "WHOLE_SECONDS", 5)
    assert get(url) == b"[]"                                                                         # healthy again


def test_a_company_a_student_named_is_found_once_and_read_the_same_night(owner_engine, app_engine, billing_engine,
                                                                         migrated_db, monkeypatch):
    """Decision 2026-10-20: the companies a student named are watched, not only the seed list's."""
    _clear(app_engine)
    sid = _student(migrated_db, app_engine, billing_engine, {**PROFILE, "companies": "Dream Bank; Nowhere Co, Dream Bank"})
    off = _student(migrated_db, app_engine, billing_engine, {**PROFILE, "companies": "Secret Holdings Ltd"})
    careers.switch(app_engine, off, False)
    with shared_scope(app_engine) as c:
        named = c.execute(text("SELECT * FROM careers_named_companies()")).all()
    assert all(len(r) == 1 for r in named)                                     # names alone, never who named them
    names = {r[0] for r in named}
    assert {"dream bank", "nowhere co"} <= names and "secret holdings ltd" not in names   # Careers off: not watched
    get = Boards({boards.address("greenhouse", "dreambank"): _greenhouse(("Analyst Intern", "New York, NY"))})
    got = board_feed.sweep(app_engine, get, [])
    assert got["named"]["found"] >= 1
    with shared_scope(app_engine) as c:
        known = dict(c.execute(text("SELECT company_key, vendor FROM job_boards WHERE company_key IN "
                                    "('dream bank', 'nowhere')")).all())
    assert known == {"dream bank": "greenhouse", "nowhere": None}               # "Co" is a suffix: the key is "nowhere"
    assert board_feed.pull(app_engine, sid) == 1                               # read the same night, a lead with no request
    # The next night neither is looked for again: one is known, the other was found to keep none this month.
    get = Boards({boards.address("greenhouse", "dreambank"): _greenhouse(("Analyst Intern", "New York, NY"))})
    board_feed.sweep(app_engine, get, [])
    assert not any("nowhere" in u for u in get.asked)
    assert get.asked.count(boards.address("greenhouse", "dreambank")) == 1    # read as a watched board, not looked for
    # After NAMED_RETRY_DAYS it is asked again.
    with shared_scope(app_engine) as c:
        c.execute(text("UPDATE job_boards SET checked_at = now() - interval '31 days' WHERE company_key = 'nowhere'"))
    get = Boards({})
    board_feed.sweep(app_engine, get, [])
    assert any("nowhere" in u for u in get.asked)


def test_a_named_company_on_the_seed_list_is_read_not_looked_for(owner_engine, app_engine, billing_engine, migrated_db):
    """2026-11-10: the seed list already watches it, so no lookup is spent on it and no "keeps none" is recorded."""
    _clear(app_engine)
    _student(migrated_db, app_engine, billing_engine, {**PROFILE, "companies": "Acme Capital"})
    get = Boards({boards.address("greenhouse", "acme"): _greenhouse(("Analyst Intern", "New York, NY"))})
    got = board_feed.sweep(app_engine, get, SEED)
    assert got["named"] == {"looked": 0, "found": 0}
    assert get.asked.count(boards.address("greenhouse", "acme")) == 1          # read once, as the seed's board
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM job_boards")).scalar_one() == 0


def test_the_lookups_have_a_cap_and_an_unreachable_vendor_records_nothing(owner_engine, app_engine, billing_engine,
                                                                          migrated_db, monkeypatch):
    _clear(app_engine)
    _student(migrated_db, app_engine, billing_engine, {**PROFILE, "companies": "Alpha Firm, Beta Firm, Gamma Firm"})
    monkeypatch.setattr(board_feed, "NAMED_LOOKUPS", 2)
    got = board_feed.sweep(app_engine, Boards({}), [])
    assert got["named"] == {"looked": 2, "found": 0}

    def down(url):
        raise boards.Unreachable(url)

    with shared_scope(app_engine) as c:
        c.execute(text("DELETE FROM job_boards"))
    assert board_feed.sweep(app_engine, down, [])["named"] == {"looked": 0, "found": 0}
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM job_boards")).scalar_one() == 0   # asked again tomorrow


def test_a_lookup_starts_no_request_past_its_deadline(monkeypatch):
    """Codex, 2026-10-20: the deadline holds inside one company's lookup, and running out is never "no board"."""
    now = [0.0]
    monkeypatch.setattr(boards.time, "monotonic", lambda: now[0])

    class Slow(Boards):                                                       # each request takes a minute
        def __call__(self, url):
            now[0] += 60.0
            return super().__call__(url)

    get = Slow({})
    with pytest.raises(boards.Unreachable):
        boards.find(get, "Slow Company", until=50.0)
    assert len(get.asked) == 1                                                  # one request, then out of time


def test_the_named_lookups_take_turns_across_nights(owner_engine, app_engine, billing_engine, migrated_db, monkeypatch):
    """Codex, 2026-10-20: companies whose vendors keep failing do not take the whole cap every night."""
    _clear(app_engine)
    _student(migrated_db, app_engine, billing_engine, {**PROFILE, "companies": "Alpha Firm, Beta Firm, Gamma Firm"})
    monkeypatch.setattr(board_feed, "NAMED_LOOKUPS", 2)
    tried = set()

    def down(url):
        tried.add(url)
        raise boards.Unreachable(url)

    import datetime as dt
    for day in range(1, 8):                                                     # a week of nights
        monkeypatch.setattr(board_feed, "datetime", type("D", (), {"now": staticmethod(
            lambda tz=None, d=day: dt.datetime(2026, 10, d, tzinfo=dt.timezone.utc))}))
        board_feed.sweep(app_engine, down, [])
    assert any("gamma" in t for t in tried)


def test_a_named_company_with_an_empty_board_keeps_it(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex, 2026-10-20: a board with no job open today is the company's board, not "none" for a month; but only
    from a vendor that says 404 for a board that does not exist."""
    _clear(app_engine)
    _student(migrated_db, app_engine, billing_engine, {**PROFILE, "companies": "Quiet Bank, Hollow Co"})
    get = Boards({boards.address("greenhouse", "quietbank"): json.dumps({"jobs": []}).encode(),
                  boards.address("smartrecruiters", "hollow"): json.dumps({"content": [], "totalFound": 0}).encode()})
    board_feed.sweep(app_engine, get, [])
    with shared_scope(app_engine) as c:
        known = dict(c.execute(text("SELECT company_key, vendor FROM job_boards WHERE company_key IN "
                                    "('quiet bank', 'hollow')")).all())
    assert known == {"quiet bank": "greenhouse", "hollow": None}
    assert boards.find(get, "Quiet Bank") is None                              # other callers still need jobs to match
