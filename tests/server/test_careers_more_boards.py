"""Careers reads boards for every field (decision 2026-10-19): SmartRecruiters, Workable and Workday beside
Greenhouse, Lever and Ashby, the job alerts of Handshake and the other job sites beside LinkedIn's, and a board
learned from a posting the student's agent found. A Workday board is never guessed from a name."""
import json
import time
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import text

from studybuddy_server import board_feed, boards, careers
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_careers import _admin
from tests.server.test_careers_boards import FakeGet
from tests.server.test_careers_find_posting import _stuck
from tests.server.test_careers_pack import POSTING, _items, _ready
from tests.server.test_connector import _tool

WD = "abbott.wd5.abbottcareers"
WD_LIST = "https://abbott.wd5.myworkdayjobs.com/wday/cxs/abbott/abbottcareers/jobs"
WD_JOB = "/job/Chicago-IL/Marketing-Intern--Summer-2027_R123"
SR_LIST = "https://api.smartrecruiters.com/v1/companies/Visa/postings?limit=100"
SR_JOB = "https://api.smartrecruiters.com/v1/companies/Visa/postings/744000110543825"
WORKABLE = "https://apply.workable.com/api/v1/widget/accounts/thorlabs?details=true"


class WorkdayGet(FakeGet):
    """Workday's search answers by its body: the searches asked for are kept, a page of 20 at most."""

    def __init__(self, pages, jobs):
        super().__init__(pages)
        self.jobs, self.searched = jobs, []

    def __call__(self, url, body=None):
        if body is None:
            return super().__call__(url)
        self.asked.append(url)
        ask = json.loads(body)
        self.searched.append((ask["searchText"], ask["offset"], ask["limit"]))
        if url != WD_LIST:
            return None
        hits = [j for j in self.jobs if ask["searchText"].lower() in j["title"].lower()]
        return json.dumps({"total": len(hits), "jobPostings": hits[ask["offset"]:ask["offset"] + ask["limit"]]}).encode()


def test_each_vendor_names_its_boards_as_its_own_links_do():
    assert boards.valid("workday", WD) and boards.valid("smartrecruiters", "WesternDigital")
    assert boards.valid("workable", "thorlabs") and not boards.valid("workable", "Thorlabs")
    for vendor, bad in (("workday", "abbott"), ("workday", "abbott.wd5.x/../y"), ("workday", "evil.com.wd5.x"),
                        ("smartrecruiters", "Visa/../x"), ("nobody", "acme"), ("greenhouse", None)):
        assert not boards.valid(vendor, bad), (vendor, bad)
    assert boards.address("workday", WD) == WD_LIST
    assert boards.address("smartrecruiters", "Visa") == SR_LIST and boards.address("workable", "thorlabs") == WORKABLE
    with pytest.raises(ValueError):
        boards.address("workday", "abbott")


def test_a_postings_address_names_its_board_and_nothing_else():
    for url, board in (
            ("https://abbott.wd5.myworkdayjobs.com/abbottcareers/job/Chicago/Intern_R1", ("workday", WD)),
            ("https://abbott.wd5.myworkdayjobs.com/en-US/abbottcareers/job/Chicago/Intern_R1", ("workday", WD)),
            ("https://jobs.smartrecruiters.com/WesternDigital/744000110543825", ("smartrecruiters", "WesternDigital")),
            ("https://apply.workable.com/thorlabs/j/8E2D790DF8/apply", ("workable", "thorlabs")),
            ("https://job-boards.greenhouse.io/Stripe/jobs/1", ("greenhouse", "stripe")),
            ("https://jobs.lever.co/globex/a", ("lever", "globex")),
            ("https://jobs.ashbyhq.com/initech/x", ("ashby", "initech"))):
        assert boards.from_url(url) == board, url
    for url in ("https://careers.acme.example/jobs/1", "http://abbott.wd5.myworkdayjobs.com/x/job/1",
                "https://abbott.wd5.myworkdayjobs.com.evil.example/x/job/1", "https://www.linkedin.com/jobs/view/1",
                "https://abbott.wd5.myworkdayjobs.com/", "https://evil.example/jobs.lever.co/globex"):
        assert boards.from_url(url) is None, url


def test_a_workday_board_is_read_by_its_early_career_searches_and_a_posting_s_words_only_when_read():
    jobs = [{"title": f"Finance Intern {i}", "externalPath": f"/job/Chicago-IL/Finance-Intern-{i}_R{i}",
             "locationsText": "Chicago, IL"} for i in range(25)]
    jobs.append({"title": "Marketing Intern - Summer 2027", "externalPath": WD_JOB, "locationsText": "Chicago, IL"})
    jobs.append({"title": "Bad Intern", "externalPath": "https://evil.example/x", "locationsText": ""})
    detail = {"jobPostingInfo": {"title": "Marketing Intern", "jobDescription": "<p>Plan campaigns.</p><ul><li>Excel</li></ul>"}}
    get = WorkdayGet({f"https://abbott.wd5.myworkdayjobs.com/wday/cxs/abbott/abbottcareers{WD_JOB}": detail}, jobs)
    got = boards.read(get, "workday", WD)
    assert len(got) == 26 and all(p.url.startswith("https://abbott.wd5.myworkdayjobs.com/abbottcareers/job/") for p in got)
    # Twenty a page, the next page only while there is more, and no detail asked for while listing.
    assert get.searched[:2] == [("intern", 0, 20), ("intern", 20, 20)] and all(n <= 20 for _q, _o, n in get.searched)
    assert {q for q, _o, _n in get.searched} == set(boards.EARLY_WORDS) and len(get.asked) == len(get.searched)
    hit = boards.match(got, "Marketing Intern - Summer 2027", "Chicago, IL")
    assert hit.text == "Plan campaigns.\n- Excel" and get.asked[-1].endswith(WD_JOB)


def test_smartrecruiters_and_workable_boards_are_read_to_plain_postings():
    listing = {"totalFound": 1, "limit": 100, "offset": 0, "content": [
        {"id": "744000110543825", "name": "Supply Chain Intern", "location": {"city": "Austin", "region": "TX",
                                                                             "country": "us", "remote": False}},
        {"id": "../../x", "name": "Bad", "location": {}}]}
    detail = {"name": "Supply Chain Intern", "jobAd": {"sections": {
        "jobDescription": {"title": "Job Description", "text": "<p>Plan the flow of parts.</p>"},
        "qualifications": {"title": "Qualifications", "text": "<ul><li>Excel</li></ul>"}}}}
    get = FakeGet({SR_LIST + "&offset=0": listing, SR_JOB: detail})
    (p,) = boards.read(get, "smartrecruiters", "Visa")
    assert (p.title, p.place, p.url) == ("Supply Chain Intern", "Austin, TX, us",
                                         "https://jobs.smartrecruiters.com/Visa/744000110543825")
    assert SR_JOB not in get.asked, "a posting's words are asked for only when it is read"
    assert p.text == "Job Description\nPlan the flow of parts.\nQualifications\n- Excel"
    work = {"name": "thorlabs", "jobs": [{"title": "Optics Co-op", "city": "Newton", "state": "NJ", "country": "United States",
                                         "telecommuting": False, "url": "https://apply.workable.com/j/8E2D790DF8",
                                         "description": "<p>Align lasers.</p>"}]}
    (w,) = boards.read(FakeGet({WORKABLE: work}), "workable", "thorlabs")
    assert (w.title, w.place, w.url, w.text) == ("Optics Co-op", "Newton, NJ, United States",
                                                 "https://apply.workable.com/j/8E2D790DF8", "Align lasers.")
    assert boards.read(FakeGet({}), "smartrecruiters", "Nobody") is None
    # A detail reply that is not the shape SmartRecruiters documents reads as no words, never a crash.
    (odd,) = boards.read(FakeGet({SR_LIST + "&offset=0": listing, SR_JOB: ["not", "a", "posting"]}), "smartrecruiters", "Visa")
    assert odd.text == ""


def test_a_board_read_past_the_nights_deadline_stops_after_its_first_page():
    jobs = [{"title": f"Finance Intern {i}", "externalPath": f"/job/Chicago-IL/Finance-Intern-{i}_R{i}",
             "locationsText": "Chicago, IL"} for i in range(25)]
    get = WorkdayGet({}, jobs)
    got = boards.read(get, "workday", WD, time.monotonic() - 1)
    assert get.searched == [("intern", 0, 20)] and len(got) == 20


def test_the_real_getter_posts_only_workdays_search_and_only_to_a_workday_board():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.headers.get("accept")))
        return httpx.Response(200, stream=httpx.ByteStream(b"{}"))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        get = boards.getter(client)
        assert get(WD_LIST, b'{"searchText": "intern"}') == b"{}"
        assert get("https://api.smartrecruiters.com/v1/companies/Visa/postings?limit=100") == b"{}"
        for url, body in ((WD_LIST.replace("/jobs", "/other"), b"{}"), (SR_LIST, b"{}"),
                          ("https://abbott.wd5.myworkdayjobs.com.evil.example/wday/cxs/a/b/jobs", b"{}"),
                          ("https://myworkdayjobs.com/wday/cxs/a/b/jobs", None)):
            with pytest.raises(ValueError):
                get(url, body)
    assert [m for m, _u, _a in seen] == ["POST", "GET"] and all(a == "application/json" for _m, _u, a in seen)


def test_the_sweep_reads_the_new_boards_and_asks_a_kept_postings_words_once(app_engine):
    jobs = [{"title": "Marketing Intern - Summer 2027", "externalPath": WD_JOB, "locationsText": "Chicago, IL"},
            {"title": "Senior Director", "externalPath": "/job/Chicago/Director_R9", "locationsText": "Chicago"}]
    detail_url = f"https://abbott.wd5.myworkdayjobs.com/wday/cxs/abbott/abbottcareers{WD_JOB}"
    get = WorkdayGet({detail_url: {"jobPostingInfo": {"jobDescription": "<p>Plan campaigns.</p>"}}}, jobs)
    seed = [["workday", WD, "Abbott"], ["workday", "not a board", "Nobody"]]
    assert board_feed.sweep(app_engine, get, seed)["kept"] == 1
    with shared_scope(app_engine) as c:
        row = c.execute(text("SELECT vendor, slug, company, posting FROM board_postings")).one()
    assert tuple(row) == ("workday", WD, "Abbott", "Plan campaigns.")
    assert get.asked.count(detail_url) == 1
    board_feed.sweep(app_engine, get, seed)
    assert get.asked.count(detail_url) == 1, "a kept posting's words are not asked for again"
    # One SmartRecruiters company spelt two ways is one board, read once.
    twice = [["smartrecruiters", "Visa", "Visa"], ["smartrecruiters", "visa", "Visa"]]
    assert [b[0] for b in board_feed._watched(app_engine, twice)].count("smartrecruiters") == 1


def test_a_posting_found_on_a_board_teaches_studybuddy_the_board(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    _stuck(boss, tok, app_engine, sid, "Software Engineering Intern")
    careers.stage_find(app_engine, sid)
    (item,) = [i for i in _items(app_engine, sid) if i.kind == "find_posting"]
    url = "https://acme.wd1.myworkdayjobs.com/en-US/External/job/New-York/Software-Engineering-Intern_R7"
    out, err = _tool(boss, tok, "submit_posting", {"id": str(item.id), "url": url, "text": POSTING})
    assert not err, out
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT vendor, slug FROM job_boards WHERE company_key = 'acme'")).one() == ("workday",
                                                                                                         "acme.wd1.External")
    assert ("workday", "acme.wd1.External", "acme") in board_feed._watched(app_engine, [])
    # A board named for another company is not learned as this one's.
    assert not careers.learn_board(app_engine, "Beta Labs", "https://jobs.lever.co/acme/2")
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM job_boards WHERE company_key = 'beta labs'")).scalar() == 0
    # A company already known to keep a board keeps it.
    assert not careers.learn_board(app_engine, "Acme", "https://not-a-board.example/x")
    careers.learn_board(app_engine, "Acme", "https://jobs.lever.co/acme/1")
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT vendor FROM job_boards WHERE company_key = 'acme'")).scalar() == "workday"


def test_the_agent_reads_handshakes_and_the_other_job_sites_alerts(owner_engine, app_engine, billing_engine, migrated_db):
    assert {"joinhandshake.com", "indeed.com", "glassdoor.com", "ziprecruiter.com", "simplify.jobs"} <= set(careers.SENDERS)
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    me, _ = _tool(boss, tok, "whoami", {})
    assert "joinhandshake.com" in me["careers"]["senders"]
    # A Handshake job keeps no link, as any job email's link that is not LinkedIn's: the posting is found later.
    out, err = _tool(boss, tok, "submit_job_leads", {"items": [
        {"title": "Marketing Intern", "company": "Abbott", "place": "Chicago, IL",
         "link": "https://app.joinhandshake.com/jobs/12345?ref=email", "alert": "Marketing internships",
         "received": datetime.now(timezone.utc).isoformat()}]})
    assert not err, out
    with student_scope(app_engine, sid) as c:
        lead = c.execute(text("SELECT lead_key, link FROM job_leads WHERE title = 'Marketing Intern'")).one()
    assert lead.lead_key.startswith("h:") and lead.link is None
