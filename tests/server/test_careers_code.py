"""The form's emailed code, claimed inside the sitting (decision 2026-11-04): StudyBuddy opens a claim bound to the
one job being filled — the board's sender domain and a twenty-minute window — the agent reads the code from the
student's own Gmail, and only the message's sender and received time ever come back. The code itself is refused."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from studybuddy_server import auth, careers
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call, _connect_muse
from tests.server.test_connector import _sign_in, client  # noqa: F401  (client is a fixture)

GREENHOUSE = "https://job-boards.greenhouse.io/acme/jobs/6164698004"


def _student(client, app_engine, fillable=True):
    """A student with Careers on and one job: pasted, and, when fillable, put on the employer's board as
    get_application would hand it over."""
    _sign_in(client)
    token = _connect_muse(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    careers.switch(app_engine, sid, True)
    careers.paste(app_engine, sid, "Summer Analyst\nAcme Capital, New York", GREENHOUSE)
    with student_scope(app_engine, sid) as c:
        key = c.execute(text("SELECT lead_key FROM job_leads")).scalar_one()
        c.execute(text("UPDATE job_leads SET company = 'Acme Capital'"))
        if fillable:
            c.execute(text("UPDATE job_leads SET posting_source = 'board', posting_url = :u"), {"u": GREENHOUSE})
    return token, sid, key


def _claims(app_engine, sid) -> list:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT vendor, sender_domain, used_at, found_sender FROM form_code_claims "
                              "ORDER BY id")).all()


def test_a_claim_names_only_the_domain_and_the_window_and_a_retry_is_the_same_claim(client, app_engine):
    token, sid, key = _student(client, app_engine)
    got, err = _call(client, token, "careers_form_code", {"lead_key": key})
    assert not err, got
    assert got["vendor"] == "greenhouse" and got["from_domain"] == "greenhouse.io" and got["lead_key"] == key
    since = datetime.fromisoformat(got["since"])
    assert datetime.now(timezone.utc) - timedelta(minutes=5) <= since <= datetime.now(timezone.utc)
    again, err = _call(client, token, "careers_form_code", {"lead_key": key})
    assert not err and again["claim"] == got["claim"]          # a call retried in the sitting is one claim
    rows = _claims(app_engine, sid)
    assert len(rows) == 1 and rows[0].vendor == "greenhouse" and rows[0].used_at is None


def test_the_report_spends_the_claim_on_the_messages_metadata_only(client, app_engine):
    token, sid, key = _student(client, app_engine)
    assert not _call(client, token, "careers_form_code", {"lead_key": key})[1]
    now = datetime.now(timezone.utc).isoformat()
    got, err = _call(client, token, "careers_form_code",
                     {"lead_key": key, "found": {"sender": "no-reply@greenhouse.io", "received": now}})
    assert not err and got == {"lead_key": key, "recorded": True}, got
    rows = _claims(app_engine, sid)
    assert rows[0].used_at is not None and rows[0].found_sender == "no-reply@greenhouse.io"
    # One claim, one code: a second report has nothing left to spend.
    _, err = _call(client, token, "careers_form_code",
                   {"lead_key": key, "found": {"sender": "no-reply@greenhouse.io", "received": now}})
    assert err


def test_the_code_itself_and_any_other_message_are_refused(client, app_engine):
    token, sid, key = _student(client, app_engine)
    assert not _call(client, token, "careers_form_code", {"lead_key": key})[1]
    now = datetime.now(timezone.utc).isoformat()
    got, err = _call(client, token, "careers_form_code",
                     {"lead_key": key, "found": {"sender": "no-reply@greenhouse.io", "received": now,
                                                 "code": "123456"}})
    assert err and "never the code" in got
    # A message from anywhere else does not spend the claim, and neither does one outside its window.
    for found in ({"sender": "recruiter@evil.example", "received": now},
                  {"sender": "no-reply@greenhouse.io",
                   "received": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}):
        _, err = _call(client, token, "careers_form_code", {"lead_key": key, "found": found})
        assert err, found
    assert _claims(app_engine, sid)[0].used_at is None
    # The claim is still there for the message it was opened for.
    got, err = _call(client, token, "careers_form_code",
                     {"lead_key": key, "found": {"sender": "no-reply@greenhouse.io", "received": now}})
    assert not err and got["recorded"], got


def test_a_claim_is_only_for_a_job_studybuddy_hands_over_to_fill(client, app_engine):
    token, sid, key = _student(client, app_engine, fillable=False)      # a paste: no board page to fill
    got, err = _call(client, token, "careers_form_code", {"lead_key": key})
    assert err and "not one StudyBuddy hands over to fill" in got
    got, err = _call(client, token, "careers_form_code", {"lead_key": "no such job"})
    assert err and "no such job" in got
    token, sid, key = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET sent_at = now()"))
    got, err = _call(client, token, "careers_form_code", {"lead_key": key})
    assert err and "already sent" in got


def test_the_day_caps_hold(client, app_engine):
    token, sid, key = _student(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO form_code_claims (student_id, lead_key, client, vendor, sender_domain, "
                       "requested_at, expires_at, used_at) SELECT :s, :k, '', 'greenhouse', 'greenhouse.io', "
                       "now(), now() - interval '1 minute', now() FROM generate_series(1, 3)"),
                  {"s": sid, "k": key})
    got, err = _call(client, token, "careers_form_code", {"lead_key": key})
    assert err and "already claimed 3" in got
