"""What the students' browsers and the students themselves tell StudyBuddy
(decision 2026-09-17): a script error in the page is kept with its place and
no page content, a word from the student is kept as written, and the 07:00
alert carries the counts and never the text."""
import dataclasses
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import alert, auth, pulse
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _csrf, _seed, _settings  # noqa: F401


@pytest.fixture
def client(app_engine, migrated_db):
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "d@y.edu", "Dee"),
                prove=lambda o, t: "4242")
    return TestClient(create_app(deps), follow_redirects=False)


def _error(client, **over):
    body = {"message": "TypeError: x is undefined", "source": "https://studybuddy.test/static/studybuddy.js?v=abc",
            "line": 212, "col": 9, "tab": "now"} | over
    return client.post("/client-error", json=body, headers={"X-CSRF": _csrf(client)})


def _rows(engine, sid, table):
    with student_scope(engine, sid) as c:
        return c.execute(text(f"SELECT * FROM {table} ORDER BY at")).mappings().all()


def test_a_script_error_is_kept_with_its_place(client, owner_engine, app_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert _error(client).status_code == 204
    (row,) = _rows(app_engine, sid, "client_errors")
    assert (row["message"], row["source"], row["line"], row["col"], row["tab"]) == \
        ("TypeError: x is undefined", "/static/studybuddy.js", 212, 9, "now"), "the source is a path: no host, no query"


def test_an_error_report_needs_the_session_and_its_token(client, owner_engine, app_engine):
    assert client.post("/client-error", json={"message": "x"}).status_code == 403, "signed out"
    _seed(owner_engine, app_engine, client)
    assert client.post("/client-error", json={"message": "x"}).status_code == 403, "no token"


def test_an_error_report_is_cut_to_size_and_odd_shapes_are_refused(client, owner_engine, app_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert _error(client, message="m" * 5000, tab="t" * 99, line="nope", col=None).status_code == 204
    (row,) = _rows(app_engine, sid, "client_errors")
    assert len(row["message"]) == pulse.MESSAGE_MAX and row["tab"] == "" and row["line"] is None
    assert _error(client, message="").status_code == 400
    assert client.post("/client-error", content=b"[1]", headers={"X-CSRF": _csrf(client),
                       "Content-Type": "application/json"}).status_code == 400


def test_a_page_that_throws_in_a_loop_is_stopped(client, owner_engine, app_engine):
    sid = _seed(owner_engine, app_engine, client)
    codes = [_error(client).status_code for _ in range(pulse.ERRORS_A_DAY + 3)]
    assert codes.count(204) == pulse.ERRORS_A_DAY and set(codes[pulse.ERRORS_A_DAY:]) == {429}
    assert len(_rows(app_engine, sid, "client_errors")) == pulse.ERRORS_A_DAY


def test_a_word_from_the_student_is_kept_as_written(client, owner_engine, app_engine):
    sid = _seed(owner_engine, app_engine, client)
    r = client.post("/feedback", data={"csrf": _csrf(client), "verdict": "better", "body": " The due tab is slow. ",
                                       "tab": "due"})
    assert (r.status_code, r.headers["location"]) == (303, "/?tab=due&said=1")
    (row,) = _rows(app_engine, sid, "feedback")
    assert (row["verdict"], row["body"], row["tab"]) == ("better", "The due tab is slow.", "due")


def test_feedback_needs_a_verdict_or_a_word_and_the_token(client, owner_engine, app_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert client.post("/feedback", data={"verdict": "good"}).status_code == 403
    assert client.post("/feedback", data={"csrf": _csrf(client), "verdict": "", "body": "  "}).status_code == 303
    assert _rows(app_engine, sid, "feedback") == [], "an empty form is not a row"
    assert client.post("/feedback", data={"csrf": _csrf(client), "verdict": "shouting", "body": "x"}).status_code == 303
    (row,) = _rows(app_engine, sid, "feedback")
    assert row["verdict"] == "" and row["body"] == "x", "an unknown verdict is dropped, the word is kept"
    assert client.post("/feedback", data={"csrf": _csrf(client), "verdict": "good", "tab": "nowhere",
                                          "body": "b" * 9000}).headers["location"] == "/?said=1"
    assert len(_rows(app_engine, sid, "feedback")[-1]["body"]) == pulse.BODY_MAX


def test_one_student_never_reads_anothers(two_students, app_engine):
    a, b = two_students
    pulse.record_error(app_engine, a, {"message": "boom"})
    pulse.record_feedback(app_engine, a, "good", "fine", "now")
    assert _rows(app_engine, b, "client_errors") == [] and _rows(app_engine, b, "feedback") == []


def test_the_dashboard_offers_the_form_and_thanks_once(client, owner_engine, app_engine):
    _seed(owner_engine, app_engine, client)
    page = client.get("/").text
    assert "action='/feedback'" in page and "Something off?" in page and "Thanks" not in page
    rail = page.split("<nav class=rail", 1)[1].split("</nav>", 1)[0]
    assert "for=say" in rail and "Feedback" in rail, "a button in the left rail opens it"
    foot = page.split("<footer", 1)[1]
    assert "/feedback" not in foot and "Something off?" not in foot, "no longer in the footer"
    assert "id=say class='sayin openin'>" in page, "closed until pressed"
    thanked = client.get("/?said=1").text
    assert "Thanks, that reached Ari." in thanked and "id=say class='sayin openin' checked>" in thanked


def test_the_alert_counts_and_never_quotes(two_students, owner_engine, app_engine):
    a, b = two_students
    with owner_engine.begin() as c:                  # the cluster is shared by the session's tests
        c.execute(text("TRUNCATE client_errors, feedback"))
    secret = "my grade in PHY is 61"
    pulse.record_error(app_engine, a, {"message": f"TypeError: {secret}", "source": "/static/studybuddy.js", "line": 5})
    pulse.record_error(app_engine, a, {"message": f"TypeError: {secret}", "source": "/static/studybuddy.js", "line": 5})
    pulse.record_error(app_engine, b, {"message": "RangeError: depth", "source": "/static/studybuddy.js", "line": 9})
    pulse.record_feedback(app_engine, a, "better", secret, "now")
    pulse.record_feedback(app_engine, b, "good", "", "now")
    now = datetime.now(timezone.utc) + timedelta(seconds=5)
    with owner_engine.connect() as c:
        lines = pulse.alert_lines(c, now)
    assert "browser: 3 script error(s) from 2 student(s) since yesterday; most often TypeError at /static/studybuddy.js:5 (2)" in lines
    assert "feedback: 2 new since yesterday, 1 could be better (read them: python -m studybuddy_server.pulse)" in lines
    assert secret not in "\n".join(lines)
    with owner_engine.connect() as c:
        assert pulse.alert_lines(c, now + timedelta(days=2)) == [], "yesterday's are reported once"
        assert set(pulse.alert_lines(c, now)) <= set(alert.check(owner_engine, now).lines)


def test_the_reader_prints_the_words_for_the_owner(two_students, owner_engine, app_engine, capsys):
    a, _ = two_students
    pulse.record_feedback(app_engine, a, "better", "The due tab is slow.", "due")
    pulse.record_error(app_engine, a, {"message": "TypeError: nope", "source": "/static/studybuddy.js", "line": 5})
    pulse.show(owner_engine, days=7)
    out = capsys.readouterr().out
    assert "The due tab is slow." in out and f"student {str(a)[:8]}" in out and "TypeError: nope" in out


# ------------------------------------------------ a copy to Plane (decision 2026-09-28)

class _Plane:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def __call__(self, url, **kw):
        self.calls.append((url, kw))
        if isinstance(self.fail, Exception):
            raise self.fail
        return httpx.Response(self.fail or 201, request=httpx.Request("POST", url))


def _plane_client(app_engine, migrated_db, plane, key="plane-key", workspace="studybuddy-ws", project="proj-1"):
    s = dataclasses.replace(_settings(migrated_db["app"]), plane_api_key=key, plane_workspace=workspace,
                            plane_project_id=project)
    deps = Deps(settings=s, engine=app_engine, plane_post=plane,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "d@y.edu", "Dee"),
                prove=lambda o, t: "4242")
    return TestClient(create_app(deps), follow_redirects=False)


def test_a_word_is_copied_to_the_plane_intake(app_engine, owner_engine, migrated_db):
    plane = _Plane()
    client = _plane_client(app_engine, migrated_db, plane)
    sid = _seed(owner_engine, app_engine, client)
    r = client.post("/feedback", data={"csrf": _csrf(client), "verdict": "better", "tab": "due",
                                       "body": "The <due> tab is slow."})
    assert r.headers["location"] == "/?tab=due&said=1"
    ((url, kw),) = plane.calls
    assert url == "https://api.plane.so/api/v1/workspaces/studybuddy-ws/projects/proj-1/intake-issues/"
    assert kw["headers"] == {"X-API-Key": "plane-key"} and kw["timeout"] == pulse.PLANE_TIMEOUT
    issue = kw["json"]["issue"]
    assert issue["name"] == "Feedback: could be better (due)"
    assert "The &lt;due&gt; tab is slow." in issue["description_html"], "the word is escaped"
    assert str(sid)[:8] in issue["description_html"]
    assert "d@y.edu" not in str(kw) and "Dee" not in str(kw), "a StudyBuddy id, never the email or the name"


def test_nothing_goes_to_plane_without_a_key_or_a_word(app_engine, owner_engine, migrated_db):
    plane = _Plane()
    client = _plane_client(app_engine, migrated_db, plane, key="")
    _seed(owner_engine, app_engine, client)
    client.post("/feedback", data={"csrf": _csrf(client), "verdict": "good", "body": "fine"})
    assert plane.calls == [], "no key, nothing sent"
    plane = _Plane()
    client = _plane_client(app_engine, migrated_db, plane)
    _seed(owner_engine, app_engine, client)
    client.post("/feedback", data={"csrf": _csrf(client), "verdict": "", "body": "  "})
    assert plane.calls == [], "an empty form is not a card"


@pytest.mark.parametrize("fail", [httpx.ConnectTimeout("slow"), 500,
                                  httpx.InvalidURL("bad slug my grade in PHY is 61"),
                                  ValueError("my grade in PHY is 61")])
def test_a_plane_failure_never_reaches_the_student_or_the_log(app_engine, owner_engine, migrated_db, caplog, fail):
    client = _plane_client(app_engine, migrated_db, _Plane(fail))
    sid = _seed(owner_engine, app_engine, client)
    secret = "my grade in PHY is 61"
    r = client.post("/feedback", data={"csrf": _csrf(client), "verdict": "better", "body": secret})
    assert r.headers["location"] == "/?said=1"
    assert _rows(app_engine, sid, "feedback")[-1]["body"] == secret, "the row is the record"
    assert "Plane" in caplog.text and secret not in caplog.text and "plane-key" not in caplog.text


def test_the_form_says_where_the_word_goes(client, owner_engine, app_engine):
    _seed(owner_engine, app_engine, client)
    assert "Plane" in client.get("/").text


@pytest.mark.parametrize("missing", [{"workspace": ""}, {"project": ""}])
def test_a_half_set_plane_sends_nothing(app_engine, owner_engine, migrated_db, missing):
    plane = _Plane()
    client = _plane_client(app_engine, migrated_db, plane, **missing)
    _seed(owner_engine, app_engine, client)
    client.post("/feedback", data={"csrf": _csrf(client), "verdict": "good", "body": "fine"})
    assert plane.calls == []


def test_a_held_down_form_is_stopped_before_plane(app_engine, owner_engine, migrated_db):
    plane = _Plane()
    client = _plane_client(app_engine, migrated_db, plane)
    sid = _seed(owner_engine, app_engine, client)
    for _ in range(pulse.FEEDBACK_A_DAY + 3):
        client.post("/feedback", data={"csrf": _csrf(client), "verdict": "better", "body": "again"})
    assert len(_rows(app_engine, sid, "feedback")) == len(plane.calls) == pulse.FEEDBACK_A_DAY


@pytest.fixture
def sentry_events(monkeypatch):
    """Sentry started as in production, its events kept here instead of sent."""
    import sentry_sdk
    from sentry_sdk.transport import Transport

    from studybuddy_server import monitoring

    class Events(list):
        items: list[bytes]                            # every envelope item, event or not

    class Captured(Transport):
        def __init__(self) -> None:
            super().__init__()
            self.events = Events()
            self.events.items = []

        def capture_envelope(self, envelope) -> None:
            self.events += [i.get_event() for i in envelope.items if i.get_event()]
            self.events.items += [i.serialize() for i in envelope.items]

    sent = Captured()
    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: real_init(transport=sent, **kw))
    monkeypatch.setenv("SENTRY_DSN", "https://key@o1.ingest.sentry.io/1")
    assert monitoring.init_sentry() is True
    try:
        yield sent.events
    finally:
        real_init(dsn="")                        # off for the rest of the suite


def test_a_script_error_reaches_sentry_as_its_class_and_place_only(client, owner_engine, app_engine, sentry_events):
    """Decision 2026-10-07: Sentry makes the Plane card the fixer reads. It
    gets the class and the place, never the browser's message, the student,
    the browser or the request that carried the report."""
    import json

    import sentry_sdk
    sid = _seed(owner_engine, app_engine, client)
    assert _error(client, message="TypeError: d.student@mail.yu.edu is undefined").status_code == 204
    sentry_sdk.flush()
    (event,) = sentry_events
    assert event["message"] == "Page error: TypeError at /static/studybuddy.js:212:9"
    assert event["fingerprint"] == ["page-error", "TypeError", "/static/studybuddy.js", "212"]
    assert event["tags"]["tab"] == "now"
    dumped = json.dumps(event)
    for leaked in ("is undefined", "d.student", str(sid), "testclient", _csrf(client)):
        assert leaked not in dumped, leaked
    assert "request" not in event and "user" not in event


def test_an_error_without_a_class_or_refused_sends_nothing_odd(client, owner_engine, app_engine, sentry_events):
    import sentry_sdk
    _seed(owner_engine, app_engine, client)
    assert _error(client, message="Script error.", source="", line=None, col=None).status_code == 204
    assert _error(client, message="").status_code == 400
    sentry_sdk.flush()
    (event,) = sentry_events
    assert event["message"] == "Page error: an error at an unknown file:?:?"


def test_a_page_throwing_in_a_loop_sends_sentry_no_more_than_it_keeps(client, owner_engine, app_engine, sentry_events):
    import sentry_sdk
    _seed(owner_engine, app_engine, client)
    for _ in range(pulse.ERRORS_A_DAY + 3):
        _error(client)
    sentry_sdk.flush()
    assert len(sentry_events) == pulse.ERRORS_A_DAY


def test_nothing_a_scope_carries_reaches_sentry_with_a_page_error(client, owner_engine, app_engine, sentry_events):
    """Codex, 2026-10-07: clearing the current scope left the isolation
    scope's contexts, extras and log breadcrumbs on the event."""
    import json
    import logging

    import sentry_sdk
    sid = _seed(owner_engine, app_engine, client)
    with sentry_sdk.isolation_scope() as iso:
        iso.set_context("student", {"id": str(sid), "said": "private-" + "words"})
        iso.set_extra("headers", {"X-CSRF": "csrf-" + "value"})
        iso.add_attachment(bytes=f"{sid} csrf-value secret-message".encode(), filename="request.txt")
        logging.getLogger("studybuddy_server.app").warning("the page said %s", "secret-" + "message")
        pulse.record_error(app_engine, sid, {"message": "TypeError: secret-message", "line": 0, "col": 0})
    sentry_sdk.flush()
    (event,) = sentry_events
    dumped = json.dumps(event)
    for leaked in (str(sid), "private-words", "csrf-value", "secret-message", '"contexts"', '"extra"'):
        assert leaked not in dumped, leaked
    assert event.get("breadcrumbs", {}).get("values", []) == [], "the SDK puts back an empty list, never a crumb"
    sent = b"".join(sentry_events.items)
    for leaked in (str(sid), "csrf-value", "secret-message", "request.txt"):
        assert leaked.encode() not in sent, f"{leaked} in an envelope item"
    assert event["message"] == "Page error: TypeError at an unknown file:0:0", "a zero is a place, not a ?"


def test_sentry_failing_does_not_fail_a_kept_report(client, owner_engine, app_engine, monkeypatch):
    import sentry_sdk
    sid = _seed(owner_engine, app_engine, client)

    def boom(*a, **kw):
        raise RuntimeError("transport down")
    monkeypatch.setattr(sentry_sdk, "capture_message", boom)
    assert _error(client).status_code == 204
    assert len(_rows(app_engine, sid, "client_errors")) == 1


def test_the_page_in_claude_and_the_site_share_one_allowance(client, owner_engine, app_engine, sentry_events):
    import sentry_sdk
    sid = _seed(owner_engine, app_engine, client)
    kept = [pulse.record_error(app_engine, sid, {"message": f"E{n}"}, "StudyBuddy page in Claude")
            for n in range(pulse.ERRORS_A_DAY)]
    assert all(kept)
    assert {_error(client).status_code for _ in range(3)} == {204}, "the route answers the same; it keeps nothing"
    sentry_sdk.flush()
    assert len(_rows(app_engine, sid, "client_errors")) == pulse.ERRORS_A_DAY
    assert len(sentry_events) == pulse.ERRORS_A_DAY
