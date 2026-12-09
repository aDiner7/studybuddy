"""The old path shelved (decision 2026-10-03): everyone on the agent path, and every account
but one admin's deleted by `python -m studybuddy_server.purge`. The cluster is shared, so the
deletion is tested on two students made here, never on the plan's whole list."""
import uuid

from sqlalchemy import text

from studybuddy_server import agentpath, auth, purge
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _settings, _sign_in, client  # noqa: F401


def _student(owner_engine, email):
    with owner_engine.begin() as c:
        return c.execute(text("INSERT INTO students (google_sub, email, name) VALUES (:g, :e, 'P') RETURNING id"),
                         {"g": uuid.uuid4().hex, "e": email}).scalar_one()


def test_a_new_sign_up_starts_on_the_agent_path(client, app_engine):
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    assert agentpath.is_on(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM preferences WHERE student_id = :s"), {"s": sid}).scalar() == 1


def test_the_plan_is_everyone_but_the_kept_admin(owner_engine):
    keep, other = f"keep-{uuid.uuid4().hex[:6]}@x.edu", f"go-{uuid.uuid4().hex[:6]}@x.edu"
    _student(owner_engine, keep.upper()), _student(owner_engine, other)
    emails = [a["email"] for a in purge.plan(owner_engine, keep)]
    assert other in emails and keep.upper() not in emails


class _Stripe:
    def __init__(self):
        self.cancelled = []

    def live_subscriptions(self, customer):
        return [f"sub_{customer}"]

    def cancel(self, subscription):
        self.cancelled.append(subscription)


def test_each_account_goes_and_a_payer_is_cancelled_first(owner_engine, app_engine, billing_engine, monkeypatch):
    a, b = _student(owner_engine, "a@x.edu"), _student(owner_engine, "b@x.edu")
    monkeypatch.setattr(purge.billing, "student_customers", lambda eng, sid: ["cus_1"] if sid == b else [])
    stripe, said = _Stripe(), []
    gone = purge.run(app_engine, billing_engine, _settings("x").master_keys, stripe,
                     [{"id": a, "email": "a@x.edu"}, {"id": b, "email": "b@x.edu"}], said.append,
                     google_revoke=lambda *x, **k: None, canvas_delete=lambda *x, **k: None)
    assert gone == 2 and stripe.cancelled == ["sub_cus_1"]
    with owner_engine.begin() as c:
        left = c.execute(text("SELECT count(*) FROM students WHERE id IN (:a, :b) AND state <> 'deleted'"),
                         {"a": a, "b": b}).scalar()
    assert left == 0, said


def test_a_payer_without_a_stripe_key_is_kept_and_named(owner_engine, app_engine, billing_engine, monkeypatch):
    a = _student(owner_engine, "pays@x.edu")
    monkeypatch.setattr(purge.billing, "student_customers", lambda eng, sid: ["cus_2"])
    said = []
    assert purge.run(app_engine, billing_engine, _settings("x").master_keys, None,
                     [{"id": a, "email": "pays@x.edu"}], said.append) == 0
    assert "kept pays@x.edu" in said[0]


def test_the_kept_email_must_be_an_admin(monkeypatch, capsys):
    monkeypatch.setenv("STUDYBUDDY_ADMIN_EMAILS", "boss@x.edu")
    from studybuddy_server.settings import ServerSettings
    monkeypatch.setattr(ServerSettings, "from_env", classmethod(lambda cls: _settings("x").__class__(
        **{**_settings("x").__dict__, "admin_emails": ("boss@x.edu",)})))
    assert purge.main(["--keep", "someone@x.edu"]) == 2
    assert "not in STUDYBUDDY_ADMIN_EMAILS" in capsys.readouterr().err
