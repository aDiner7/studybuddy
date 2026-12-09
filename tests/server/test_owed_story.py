"""One owed-story (2026-11-08): list_work and get_today read the same
handed-in predicate (dashboard.handed_in), so a homework item with a
draft filed whose assignment Canvas does not yet show as handed in is
owed on BOTH surfaces — the queue no longer says "nothing pending"
while Today shows it owed with a draft — and once Canvas says it is
handed in, it leaves both.
"""
import json

from sqlalchemy import text

from studybuddy_server import tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401 - the fixture

FUTURE = "2027-01-15T04:59:00Z"
URL_END = "/assignments/5"


def _assignment(app_engine, sid, **bits):
    with student_scope(app_engine, sid) as c:
        payload = c.execute(text(
            "SELECT payload FROM canvas_snapshots WHERE student_id = :s "
            "AND endpoint = 'assignments' AND canvas_id = 5"), {"s": sid}).scalar_one()
        c.execute(text(
            "UPDATE canvas_snapshots SET payload = :p WHERE student_id = :s "
            "AND endpoint = 'assignments' AND canvas_id = 5"),
            {"s": sid, "p": json.dumps({**payload, **bits})})


def test_a_drafted_homework_is_owed_on_both_surfaces(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)   # a done homework item, draft filed, canvas_url set
    _assignment(app_engine, sid, due_at=FUTURE)     # seeded payload has no submission: not handed in
    work = tools.call(app_engine, sid, "list_work", {})
    drafted = [w for w in work if w.get("draft")]
    assert len(drafted) == 1 and drafted[0]["status"] == "done" and drafted[0]["kind"] == "homework"
    today = tools.call(app_engine, sid, "get_today", {})
    owed = [o for o in today["owed"] if o["url"] and o["url"].endswith(URL_END)]
    assert owed and owed[0]["draft"] is True


def test_once_canvas_says_handed_in_it_leaves_both(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    _assignment(app_engine, sid, due_at=FUTURE, submission={"workflow_state": "submitted"})
    assert [w for w in tools.call(app_engine, sid, "list_work", {}) if w.get("draft")] == []
    today = tools.call(app_engine, sid, "get_today", {})
    assert [o for o in today["owed"] if o["url"] and o["url"].endswith(URL_END)] == []
