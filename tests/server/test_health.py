"""Is each account working (plan 2026-10-06): fixed rules over admin_health, one verdict per
account, counts and StudyBuddy's own words only."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from studybuddy_server import health
from tests.server.test_alert import _token

NOW = datetime.now(timezone.utc)


def _account(owner_engine, *, age=timedelta(days=3), milestones=("signed_in", "canvas_linked", "agent_connected"),
             state="waitlist"):
    with owner_engine.begin() as c:
        sid = c.execute(text("INSERT INTO students (google_sub, email, state, created_at) VALUES (:g, :e, :st, :at) "
                             "RETURNING id"), {"g": uuid.uuid4().hex, "e": f"h{uuid.uuid4().hex[:6]}@y.edu",
                                               "st": state, "at": NOW - age}).scalar_one()
        for name in milestones:
            c.execute(text("INSERT INTO milestones (student_id, name, at) VALUES (:s, :n, :at)"),
                      {"s": sid, "n": name, "at": NOW - age})
    return sid


def _items(owner_engine, sid, n, kind="notes", status="queued", age=timedelta(hours=3), claimed_until=None):
    with owner_engine.begin() as c:
        for _ in range(n):
            c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status, created_at, "
                           "claimed_until) VALUES (:s, :k, :h, 't', '{}', :st, :at, :cu)"),
                      {"s": sid, "k": kind, "h": uuid.uuid4().hex, "st": status, "at": NOW - age, "cu": claimed_until})


def _calls(owner_engine, sid, tool, n, ago, ok=True, error=None):
    with owner_engine.begin() as c:
        for _ in range(n):
            c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok, error, client) "
                           "VALUES (:s, :at, :t, :ok, :e, 'Claude')"),
                      {"s": sid, "at": NOW - ago, "t": tool, "ok": ok, "e": error})


def _verdict(engine, sid, now=NOW):
    return next(v for v in health.verdicts(engine, now) if v.id8 == str(sid)[:8])


def _cut_first_run(owner_engine, last_call):
    """A sign-up of 2026-10-06: set up in seven minutes, 16 drafts and 2 notes written, 19 notes and 3 syllabi left, no report_run."""
    sid = _account(owner_engine, age=timedelta(hours=3),
                   milestones=("signed_in", "canvas_linked", "agent_connected", "first_run_finished"))
    _token(owner_engine, sid, NOW - last_call)
    _items(owner_engine, sid, 16, kind="homework", status="done")
    _items(owner_engine, sid, 19)
    _items(owner_engine, sid, 3, kind="syllabus")
    _calls(owner_engine, sid, "whoami", 2, last_call + timedelta(minutes=10))
    _calls(owner_engine, sid, "submit_draft", 16, last_call + timedelta(minutes=4))
    _calls(owner_engine, sid, "get_item", 20, last_call)
    return sid


def test_a_first_run_that_stops_without_report_run_is_red_after_two_hours(owner_engine):
    v = _verdict(owner_engine, _cut_first_run(owner_engine, timedelta(hours=2, minutes=10)))
    assert (v.state, v.codes) == ("red", ["FIRST_RUN_CUT"])
    assert v.evidence["waiting"] == {"notes/queued": 19, "syllabus/queued": 3} and v.evidence["last_report_run"] is None


def test_the_same_run_minutes_after_its_last_call_is_amber(owner_engine):
    v = _verdict(owner_engine, _cut_first_run(owner_engine, timedelta(minutes=30)))
    assert (v.state, v.codes) == ("amber", ["FIRST_RUN_CUT"])


def test_a_run_that_reported_is_green_and_a_later_dashboard_read_is_not_work(owner_engine):
    sid = _cut_first_run(owner_engine, timedelta(hours=5))
    _calls(owner_engine, sid, "report_run", 1, timedelta(hours=4, minutes=55))
    _calls(owner_engine, sid, "dashboard_page", 3, timedelta(hours=1))      # the student looking, in Claude
    assert _verdict(owner_engine, sid).state == "green"


def test_a_later_run_cut_short_is_run_cut(owner_engine):
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=3))
    _items(owner_engine, sid, 4)
    _calls(owner_engine, sid, "report_run", 1, timedelta(days=1, hours=1))
    _calls(owner_engine, sid, "get_item", 2, timedelta(hours=3))
    assert _verdict(owner_engine, sid).codes == ["RUN_CUT"]


def test_setup_has_a_day_then_is_red(owner_engine):
    fresh = _account(owner_engine, age=timedelta(hours=2), milestones=("signed_in",))
    stuck = _account(owner_engine, age=timedelta(hours=30), milestones=("signed_in", "canvas_linked"))
    assert (_verdict(owner_engine, fresh).state, _verdict(owner_engine, fresh).codes) == ("amber", ["SETTING_UP"])
    assert _verdict(owner_engine, stuck).codes == ["SETUP_STUCK"]


def test_a_silent_agent_a_lapsed_claim_refusals_and_a_failed_night_are_each_a_code(owner_engine):
    sid = _account(owner_engine, state="active")
    _token(owner_engine, sid, NOW - timedelta(hours=50))
    _items(owner_engine, sid, 5, age=timedelta(hours=48))
    _items(owner_engine, sid, 1, status="claimed", age=timedelta(hours=48), claimed_until=NOW - timedelta(hours=7))
    # A refusal can quote the agent's own words (a policy sentence it says the syllabus holds; Codex P1, 2026-10-06).
    _calls(owner_engine, sid, "submit_notes", 3, timedelta(hours=20), ok=False,
           error="policy sentence not in the syllabus (FULL): 'PHY 1041 Essay 2, ask jane@y.edu'")
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO runs (student_id, kind, finished_at, status, failed_step, error) "
                       "VALUES (:s, 'nightly', :at, 'failed', 'ingest', 'CanvasError: a title here')"),
                  {"s": sid, "at": NOW - timedelta(hours=8)})
    v = _verdict(owner_engine, sid)
    assert v.state == "red" and v.codes == ["FIRST_RUN_CUT", "CLAIM_STUCK", "REFUSING", "NIGHT_FAILED"]  # its refused submits were a run, never reported, so not quiet
    assert v.evidence["night"]["error_class"] == "CanvasError" and "a title here" not in json.dumps(v.evidence)
    assert v.evidence["refusals_24h"] == {"submit_notes": 3}
    assert "PHY 1041" not in json.dumps(v.evidence) and "policy sentence" not in json.dumps(v.evidence)


def test_an_active_agent_leaving_old_work_is_queue_aging(owner_engine):
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=1))
    _items(owner_engine, sid, 2, age=timedelta(days=4))
    _calls(owner_engine, sid, "list_work", 1, timedelta(hours=1))
    _calls(owner_engine, sid, "report_run", 1, timedelta(minutes=55))
    assert _verdict(owner_engine, sid).codes == ["QUEUE_AGING"]


def test_careers_work_waits_unoffered_while_careers_is_off(owner_engine):
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=1))
    _items(owner_engine, sid, 3, kind="find_posting", age=timedelta(days=5))
    v = _verdict(owner_engine, sid)
    assert v.state == "green" and v.evidence["waiting"] == {}


def test_the_json_carries_no_email_and_only_billing_may_read(owner_engine, app_engine, billing_engine):
    sid = _cut_first_run(owner_engine, timedelta(hours=3))
    out = health.as_json(health.verdicts(billing_engine, NOW), NOW)
    assert str(sid)[:8] in out and "@" not in out and str(sid) not in out
    with pytest.raises(DBAPIError):
        health.verdicts(app_engine, NOW)


# /admin/health.json's SQL, however many accounts: admin_health once. A count that only goes down.
# 1 (2026-11-15): the rewriter's beat went with the paraphraser.
HEALTH_JSON_QUERIES = 1


def _clients(migrated_db, app_engine, billing_engine, token):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from studybuddy_server import auth
    from studybuddy_server.app import Deps, create_app
    from tests.server.test_billing import LINK, _settings
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    settings = replace(_settings(migrated_db["app"]), admin_emails=(admin_email,), health_token=token)
    refuse = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a test reached out"))     # noqa: E731
    deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda c, u: auth.GoogleIdentity(uuid.uuid4().hex, admin_email, "x"),
                canvas_delete=refuse, google_revoke=refuse)
    bare = TestClient(create_app(deps), follow_redirects=False)
    signed = TestClient(create_app(deps), follow_redirects=False)
    signed.get("/auth/google")
    signed.get(f"/auth/google/callback?code=ok&state={signed.cookies.get('studybuddy_oauth_state')}")
    return bare, signed


def test_the_json_opens_to_the_bearer_alone(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _cut_first_run(owner_engine, timedelta(hours=3))
    off, _ = _clients(migrated_db, app_engine, billing_engine, "")
    assert off.get("/admin/health.json", headers={"Authorization": "Bearer "}).status_code == 404
    bare, signed = _clients(migrated_db, app_engine, billing_engine, "t0ken")
    assert bare.get("/admin/health.json").status_code == 401
    assert bare.get("/admin/health.json", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert signed.get("/admin/health.json").status_code == 401          # the admin's cookie is not the key
    resp = bare.get("/admin/health.json", headers={"Authorization": "Bearer t0ken"})
    assert resp.status_code == 200 and resp.headers["cache-control"] == "no-store" and "@" not in resp.text
    mine = [a for a in resp.json()["accounts"] if a["id8"] == str(sid)[:8]]
    assert mine and mine[0]["codes"] == ["FIRST_RUN_CUT"]


def test_the_health_page_is_the_admins_and_links_each_account(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _cut_first_run(owner_engine, timedelta(hours=3))
    bare, signed = _clients(migrated_db, app_engine, billing_engine, "t0ken")
    assert bare.get("/admin/health").status_code == 403
    page = signed.get("/admin/health")
    assert page.status_code == 200 and f"/admin/accounts/{sid}" in page.text and "FIRST_RUN_CUT" in page.text


def test_the_json_costs_one_query_however_many_accounts(owner_engine, app_engine, billing_engine, migrated_db):
    from sqlalchemy import event
    bare, _ = _clients(migrated_db, app_engine, billing_engine, "t0ken")

    def count() -> int:
        seen: list[str] = []
        note = lambda *a: seen.append(a[2])     # noqa: E731
        for eng in (app_engine, billing_engine):
            event.listen(eng, "before_cursor_execute", note)
        try:
            assert bare.get("/admin/health.json", headers={"Authorization": "Bearer t0ken"}).status_code == 200
        finally:
            for eng in (app_engine, billing_engine):
                event.remove(eng, "before_cursor_execute", note)
        return len(seen)
    before = count()
    for _ in range(3):
        _cut_first_run(owner_engine, timedelta(hours=3))
    assert count() == before == HEALTH_JSON_QUERIES, f"the route ran {before} queries: pin HEALTH_JSON_QUERIES to it"


def test_a_cut_run_stays_red_until_a_run_reports(owner_engine):
    """Codex P2, 2026-10-06: a run cut short 27 hours ago was green until QUIET's 36 hours."""
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=27))
    _items(owner_engine, sid, 4, age=timedelta(hours=28))     # on the queue before the run that left it
    _calls(owner_engine, sid, "get_item", 2, timedelta(hours=27))
    assert _verdict(owner_engine, sid).codes == ["FIRST_RUN_CUT"]


def test_a_submit_outside_the_queue_is_not_a_run(owner_engine):
    """Codex P2, 2026-10-06: a shared lecture, a prior GPA or a timetable is submitted with no run around it."""
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=3))
    _items(owner_engine, sid, 4)
    _calls(owner_engine, sid, "report_run", 1, timedelta(hours=20))
    for tool in ("submit_handed_notes", "submit_prior_gpa", "submit_timetable"):
        _calls(owner_engine, sid, tool, 1, timedelta(hours=3))
    assert _verdict(owner_engine, sid).state == "green"


def test_submits_after_the_last_get_item_keep_a_run_alive(owner_engine):
    """Codex pass 2: the last get_item 130 minutes ago, submits until a minute ago; the run is still going."""
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(minutes=1))
    _items(owner_engine, sid, 4)
    _calls(owner_engine, sid, "get_item", 1, timedelta(minutes=130))
    _calls(owner_engine, sid, "submit_draft", 3, timedelta(minutes=1))
    assert (_verdict(owner_engine, sid).state, _verdict(owner_engine, sid).codes) == ("amber", ["FIRST_RUN_CUT"])


def test_a_resumed_run_that_only_submits_and_stops_is_cut(owner_engine):
    """Codex pass 2: an agent submits from briefs it already holds, with no get_item, then stops with work left."""
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=3))
    _items(owner_engine, sid, 4)
    _calls(owner_engine, sid, "get_item", 2, timedelta(hours=20))
    _calls(owner_engine, sid, "report_run", 1, timedelta(hours=19))
    _calls(owner_engine, sid, "submit_notes", 2, timedelta(hours=3))
    assert _verdict(owner_engine, sid).codes == ["RUN_CUT"]


def test_work_for_an_unticked_class_is_not_counted(owner_engine):
    # list_work offers an unticked class only its syllabus (0100); health counts what is offered (Codex, 2026-10-12).
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=1))
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        co = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                            "VALUES (:u, :cid, 'X-1', 'x') RETURNING id"),
                       {"u": uni, "cid": 500000 + uuid.uuid4().int % 400000}).scalar_one()
        c.execute(text("INSERT INTO enrolments (student_id, course_id, finn_on) VALUES (:s, :c, false)"), {"s": sid, "c": co})
        for kind, status, cu in (("notes", "queued", None), ("homework", "claimed", NOW - timedelta(days=1))):
            c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status, "
                           "created_at, claimed_until) VALUES (:s, :k, :c, :h, 't', '{}', :st, :at, :cu)"),
                      {"s": sid, "k": kind, "c": co, "h": uuid.uuid4().hex, "st": status, "at": NOW - timedelta(days=5),
                       "cu": cu})
    v = _verdict(owner_engine, sid)
    assert v.state == "green" and v.evidence["waiting"] == {}


def test_restaged_work_ages_from_when_it_went_back_on_the_queue(owner_engine):
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=1))
    _items(owner_engine, sid, 1, age=timedelta(days=7))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE work_items SET queued_at = :q WHERE student_id = :s"), {"s": sid, "q": NOW - timedelta(hours=1)})
    _calls(owner_engine, sid, "list_work", 1, timedelta(days=2))
    _calls(owner_engine, sid, "report_run", 1, timedelta(days=2) - timedelta(minutes=5))
    assert _verdict(owner_engine, sid).state == "green"


def test_an_unreported_run_is_not_blamed_for_work_staged_after_it(owner_engine):
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=1))
    _calls(owner_engine, sid, "list_work", 1, timedelta(hours=20))      # yesterday: cleared the queue, never reported
    _items(owner_engine, sid, 1, age=timedelta(hours=3))                 # tonight's chapter, not yet offered to a run
    assert _verdict(owner_engine, sid).state == "green"


def test_a_lapsed_claim_on_old_work_ages_like_queued_work(owner_engine):
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=1))
    _items(owner_engine, sid, 1, status="claimed", age=timedelta(days=4), claimed_until=NOW - timedelta(hours=1))
    _calls(owner_engine, sid, "get_item", 1, timedelta(hours=3))
    _calls(owner_engine, sid, "report_run", 1, timedelta(hours=2))
    assert _verdict(owner_engine, sid).codes == ["QUEUE_AGING"]


def _hide_all(owner_engine, sid, *, dropped=True, finn_on=True):
    """Puts each of the student's items in a class of its own, hidden or unticked."""
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        co = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) VALUES (:u, :cid, 'X-1', 'x') "
                            "RETURNING id"), {"u": uni, "cid": 500000 + uuid.uuid4().int % 400000}).scalar_one()
        c.execute(text("INSERT INTO enrolments (student_id, course_id, dropped, finn_on) VALUES (:s, :c, :d, :f)"),
                  {"s": sid, "c": co, "d": dropped, "f": finn_on})
        c.execute(text("UPDATE work_items SET course_id = :c WHERE student_id = :s"), {"s": sid, "c": co})


def test_a_hidden_class_s_lapsed_claim_is_not_an_alarm(owner_engine):
    """Codex review of c00db28: hiding a class keeps its claimed items, and list_work never offers them."""
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=1))
    _items(owner_engine, sid, 1, status="claimed", age=timedelta(days=4), claimed_until=NOW - timedelta(hours=8))
    _calls(owner_engine, sid, "get_item", 1, timedelta(hours=3))
    _calls(owner_engine, sid, "report_run", 1, timedelta(hours=2))
    _hide_all(owner_engine, sid)
    v = _verdict(owner_engine, sid)
    assert "CLAIM_STUCK" not in v.codes and "QUEUE_AGING" not in v.codes and v.evidence["waiting"] == {}


def test_the_dashboard_drawn_is_not_a_run_that_keeps_quiet_away(owner_engine):
    """137044f7, 2026-10-15: green for days with a note waiting, because opening the dashboard stamped the
    connector as used. QUIET reads the run's own calls, never the token's last use."""
    sid = _account(owner_engine)
    _token(owner_engine, sid, NOW - timedelta(hours=1))
    _calls(owner_engine, sid, "page", 1, timedelta(hours=1))
    _items(owner_engine, sid, 1, age=timedelta(hours=40))
    _calls(owner_engine, sid, "list_work", 1, timedelta(hours=50))
    _calls(owner_engine, sid, "report_run", 1, timedelta(hours=50))
    assert _verdict(owner_engine, sid).codes == ["QUIET"]
