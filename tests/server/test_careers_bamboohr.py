"""Careers also reads BambooHR boards (decision 2026-10-19, kept beside master's SmartRecruiters/Workable/Workday):
a company's own subdomain of bamboohr.com, reached by the company's name like the fixed-host five. Its list carries
no posting's words, so those are asked for one at a time, and only for a posting someone will read. BambooHR answers
a name it has no board for with a redirect, not a 404; it is not followed, but read as the "no board" it means."""
import httpx
import pytest
from sqlalchemy import text

from studybuddy_server import board_feed, boards
from studybuddy_server.db import shared_scope
from tests.server.test_careers_boards import FakeGet


@pytest.fixture(autouse=True)
def _clean_boards(request):
    """board_postings and job_boards are shared; a row left behind would be another test's extra posting."""
    def clear():
        if "app_engine" in request.fixturenames:
            with shared_scope(request.getfixturevalue("app_engine")) as c:
                c.execute(text("DELETE FROM board_postings"))
                c.execute(text("DELETE FROM job_boards"))
    clear()
    yield
    clear()

BH_LIST = "https://scribd.bamboohr.com/careers/list"
BH_169 = "https://scribd.bamboohr.com/careers/169/detail"
BH_170 = "https://scribd.bamboohr.com/careers/170/detail"
BH_BOARD = {"result": [
    {"id": "169", "jobOpeningName": "Software Engineering Intern", "location": {"city": "San Francisco", "state": "California"},
     "isRemote": False},
    {"id": "170", "jobOpeningName": "Support Co-op", "location": {}, "isRemote": True},
    {"id": "", "jobOpeningName": "No Id"}, {"jobOpeningName": "No Id Either"}]}
BH_169_DETAIL = {"result": {"jobOpening": {"description": "<p>Ship it.</p><ul><li>Python</li></ul>"}}}


def test_a_bamboohr_board_is_named_from_a_slug_on_its_own_subdomain():
    assert boards.valid("bamboohr", "scribd") and boards.valid("bamboohr", "acme-labs")
    for bad in ("Scribd", "a.b", "a/b", "scribd..", "", None):
        assert not boards.valid("bamboohr", bad), bad
    assert boards.address("bamboohr", "scribd") == BH_LIST
    assert "bamboohr" in boards.GUESSED and "workday" not in boards.GUESSED
    with pytest.raises(ValueError):
        boards.address("bamboohr", "Scribd")


def test_a_bamboohr_postings_address_names_its_board_and_nothing_else():
    assert boards.from_url("https://scribd.bamboohr.com/careers/169") == ("bamboohr", "scribd")
    for url in ("http://scribd.bamboohr.com/careers/1", "https://scribd.bamboohr.com.evil.example/careers/1",
                "https://bamboohr.com/careers/1", "https://a_b.bamboohr.com/careers/1"):
        assert boards.from_url(url) is None, url


def test_a_bamboohr_board_is_read_and_a_postings_words_come_only_when_wanted():
    get = FakeGet({BH_LIST: BH_BOARD, BH_169: BH_169_DETAIL})
    ps = boards.read(get, "bamboohr", "scribd")
    assert [(p.title, p.place, p.url) for p in ps] == [
        ("Software Engineering Intern", "San Francisco, California", "https://scribd.bamboohr.com/careers/169"),
        ("Support Co-op", "Remote", "https://scribd.bamboohr.com/careers/170")]
    assert get.asked == [BH_LIST], "the list alone: no posting's words yet"
    assert ps[0].text == "Ship it.\n- Python" and get.asked[-1] == BH_169
    assert ps[1].text == "" and get.asked[-1] == BH_170, "no such posting: no words, not a crash"
    # A name BambooHR has no board for (a 404/redirect from the FakeGet, which returns None) is no board.
    assert boards.read(FakeGet({}), "bamboohr", "nobody") is None


def test_the_real_getter_reads_a_bamboohr_redirect_as_no_board_and_refuses_a_foreign_host():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.host == "nobody.bamboohr.com":
            return httpx.Response(302, headers={"location": "https://www.bamboohr.com/"})
        if request.url.host == "suspended.bamboohr.com":
            return httpx.Response(302, headers={"location": "https://suspended.bamboohr.com/login.php"})
        if request.url.host == "busy.bamboohr.com":
            return httpx.Response(503)
        return httpx.Response(200, stream=httpx.ByteStream(b"{}"))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        get = boards.getter(client)
        assert get(BH_LIST) == b"{}"
        # A redirect, to its own site or to a login page, is how BambooHR says "no such board": read as None, not followed.
        assert get("https://nobody.bamboohr.com/careers/list") is None
        assert get("https://suspended.bamboohr.com/careers/list") is None
        with pytest.raises(boards.Unreachable):
            get("https://busy.bamboohr.com/careers/list")
        for bad in ("https://scribd.bamboohr.com.evil.example/careers/list", "https://bamboohr.com/careers/list",
                    "http://scribd.bamboohr.com/careers/list"):
            with pytest.raises(ValueError):
                get(bad)
    assert all(not u.startswith("https://www.bamboohr.com") for u in seen), "the redirect's target is never requested"


def test_find_guesses_a_bamboohr_board_by_the_company_name():
    # Greenhouse/Lever/Ashby/SmartRecruiters all 404; the board is on BambooHR, found by the plain slug.
    get = FakeGet({BH_LIST: BH_BOARD, BH_169: BH_169_DETAIL})
    vendor, slug, postings = boards.find(get, "Scribd")
    assert (vendor, slug) == ("bamboohr", "scribd") and {p.title for p in postings} == {
        "Software Engineering Intern", "Support Co-op"}


def test_an_empty_bamboohr_board_is_still_the_companys_board_for_watching():
    # A board that exists with no job open answers an empty list (not the redirect a missing one gives), so it is
    # kept for a watched company, as Greenhouse/Lever/Ashby are, and unlike SmartRecruiters' empty-for-any-name.
    assert "bamboohr" in boards.EMPTY_IS_A_BOARD
    empty = FakeGet({BH_LIST: {"result": []}})
    assert boards.find(empty, "Scribd") is None                 # nothing to match with no `empty`
    assert boards.find(empty, "Scribd", empty=True) == ("bamboohr", "scribd", [])


def test_the_sweep_reads_a_bamboohr_board_and_asks_a_kept_postings_words_once(app_engine):
    get = FakeGet({BH_LIST: BH_BOARD, BH_169: BH_169_DETAIL})
    seed = [["bamboohr", "scribd", "Scribd"]]
    # Only the early-career titles are kept, and only those with words tonight.
    assert board_feed.sweep(app_engine, get, seed)["kept"] == 1
    with shared_scope(app_engine) as c:
        row = c.execute(text("SELECT vendor, slug, company, title, posting FROM board_postings")).one()
    assert tuple(row) == ("bamboohr", "scribd", "Scribd", "Software Engineering Intern", "Ship it.\n- Python")
    assert get.asked.count(BH_169) == 1
    board_feed.sweep(app_engine, get, seed)
    assert get.asked.count(BH_169) == 1, "a kept posting's words are not asked for again"
