"""Careers: the student's standard answers (decision 2026-10-01, the
student's agent fills an application, and the student submits it; plan
slice 1). The spike left seven required questions of one form empty because
only the student knows them. They say them once here; nothing is guessed,
and nothing fills a form yet."""
import io
import json
import zipfile

import pytest
from pydantic import ValidationError
from sqlalchemy import event, text

from studybuddy_server import account, answers
from studybuddy_server.db import student_scope
from tests.server.test_careers import CAREERS_PAGE_QUERIES, _admin, _on
from tests.server.test_connector import _csrf, _sid, _sign_in, client  # noqa: F401  (client is a fixture)

GOOD = {"phone": "+1 (212) 555-0142", "city": "New York", "state": "New York", "linkedin": "https://www.linkedin.com/in/danalevi",
        "website": "https://github.com/danalevi", "authorised": "yes", "sponsorship": "no", "salary": "Open", "decline": "1"}


def _stored(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT careers_answers FROM preferences WHERE student_id = :s"), {"s": sid}).scalar()


def test_an_answer_is_a_short_line_a_real_link_or_one_of_a_few_words():
    a = answers.Answers(**{**GOOD, "decline": True, "city": "  New   York \n"})
    assert a.city == "New York" and a.decline is True and a.authorised == "yes"
    assert answers.Answers().model_dump() == {"phone": "", "city": "", "state": "", "linkedin": "", "website": "",
                                              "authorised": "", "sponsorship": "", "salary": "", "decline": True,
                                              "school": "", "degree": "", "major": "", "graduation": "", "start": "",
                                              "relocate": "", "heard": ""}
    for bad in ({"phone": "call me"}, {"phone": "1" * 41}, {"linkedin": "javascript:alert(1)"}, {"website": "ftp://x.test/a"},
                {"linkedin": "linkedin.com/in/x"}, {"website": "http://github.com/x"}, {"authorised": "maybe"}, {"sponsorship": "later"}, {"city": "x" * 101},
                {"salary": "y" * 81}, {"state": "a\x00b"}, {"nickname": "Dan"}, {"graduation": "2028"},
                {"graduation": "Spring 2028"}, {"degree": "BA"}, {"relocate": "maybe"}, {"school": "s" * 151}):
        with pytest.raises(ValidationError):
            answers.Answers(**bad)


def test_the_answers_are_said_once_on_careers_and_kept_as_said(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid = _sid(boss, app_engine)
    assert "Your standard answers" not in boss.get("/careers/info").text          # Careers off: nothing to answer for
    _on(app_engine, sid)
    page = boss.get("/careers/info").text
    part = page.split("<h2>Your standard answers</h2>")[1].split("<h2>")[0]
    for said in ("name=phone", "name=city", "name=state", "name=linkedin", "name=website", "name=authorised", "name=sponsorship",
                 "name=salary", "name=decline value=1 checked", "never guesses", "only when you ask it to fill an application"):
        assert said in part, said
    assert "Not answered" in part and _stored(app_engine, sid) is None
    r = boss.post("/careers/answers", data={"csrf": _csrf(boss), **GOOD, "city": "New <b>York</b>"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/careers/info?answers=1#answers"
    kept = _stored(app_engine, sid)
    assert kept["phone"] == "+1 (212) 555-0142" and kept["authorised"] == "yes" and kept["sponsorship"] == "no"
    assert kept["decline"] is True and kept["at"].startswith("20")
    page = boss.get("/careers/info?answers=1").text
    assert "value='New &lt;b&gt;York&lt;/b&gt;'" in page and "<b>York</b>" not in page and "Saved" in page
    assert "value='https://github.com/danalevi'" in page and "<option value='yes' selected>" in page
    # The box unticked is an answer too: leave the voluntary questions for me.
    boss.post("/careers/answers", data={"csrf": _csrf(boss), **{k: v for k, v in GOOD.items() if k != "decline"}})
    assert _stored(app_engine, sid)["decline"] is False and "name=decline value=1>" in boss.get("/careers/info").text
    # An answer that is not one is not saved over the ones that were.
    r = boss.post("/careers/answers", data={"csrf": _csrf(boss), **GOOD, "linkedin": "javascript:alert(1)"}, follow_redirects=False)
    assert r.headers["location"] == "/careers/info?answers=0#answers" and _stored(app_engine, sid)["linkedin"] == GOOD["linkedin"]
    assert "Not saved" in boss.get("/careers/info?answers=0").text
    assert boss.post("/careers/answers", data={"csrf": "wrong", **GOOD}).status_code == 403
    queries: list[str] = []
    count = lambda *a: queries.append(a[2])     # noqa: E731
    event.listen(app_engine, "before_cursor_execute", count)
    try:
        boss.get("/careers")
    finally:
        event.remove(app_engine, "before_cursor_execute", count)
    assert len(queries) == CAREERS_PAGE_QUERIES                               # the answers ride on the page's one statement
    # They are the student's: in the export, under preferences.
    with zipfile.ZipFile(io.BytesIO(account.export_zip(app_engine, sid))) as z:
        prefs = json.loads(z.read(next(n for n in z.namelist() if "preferences" in n)))
    assert json.dumps(prefs).count("555-0142") == 1


def test_only_an_admin_may_save_them_and_the_privacy_page_says_they_are_kept(client, app_engine):
    _sign_in(client)
    assert client.post("/careers/answers", data={"csrf": _csrf(client), **GOOD}).status_code == 403
    kept = client.get("/privacy").text.split("What StudyBuddy stores about you")[1]
    assert "the answers you save for application forms" in kept and "whether you may work in the US" in kept
