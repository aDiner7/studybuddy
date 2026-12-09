"""StudyBuddy asks Stripe for three things (decision 2026-09-30, slice 3): a credit
for a referral's free month, and a subscription cancelled when an account is
ended or deleted. Stripe is faked here; nothing in this file leaves the box."""
from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from studybuddy_server import auth, billing, stripe_api
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_billing import LINK, _earned_before, _event, _settings, _student

KEY = "rk_test_not_a_real_key"


class FakeStripe:
    """httpx's three verbs, answering as Stripe documents them, and keeping what was asked."""
    def __init__(self, subs: dict[str, list[str]] | None = None, fail: str = "") -> None:
        self.subs, self.fail, self.calls = subs or {}, fail, []

    def _answer(self, verb: str, url: str, body: dict) -> SimpleNamespace:
        if self.fail == verb:
            return SimpleNamespace(status_code=402, json=lambda: {"error": {"message": "card_declined, in Stripe's words"}})
        return SimpleNamespace(status_code=200, json=lambda: body)

    def post(self, url, data=None, headers=None, timeout=None):
        self.calls.append(("POST", url, dict(data or {}), dict(headers or {})))
        return self._answer("POST", url, {"id": "cbtxn_" + uuid.uuid4().hex[:10], "object": "customer_balance_transaction"})

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append(("GET", url, dict(params or {}), dict(headers or {})))
        return self._answer("GET", url, {"object": "list", "has_more": False,
                                         "data": [{"id": s, "status": "active"} for s in self.subs.get(params["customer"], [])]})

    def delete(self, url, headers=None, timeout=None):
        self.calls.append(("DELETE", url, {}, dict(headers or {})))
        sub = url.rsplit("/", 1)[1]
        for held in self.subs.values():
            if sub in held:
                held.remove(sub)
        return self._answer("DELETE", url, {"id": sub, "status": "canceled"})

    def of(self, verb: str) -> list[tuple]:
        return [c for c in self.calls if c[0] == verb]


def _client(migrated_db, app_engine, billing_engine, email, fake=None, admin_email="", key=KEY):
    refuse = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a test reached out"))     # noqa: E731
    settings = replace(_settings(migrated_db["app"]), admin_emails=(admin_email,) if admin_email else (),
                       stripe_api_key=key)
    deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda c, u: auth.GoogleIdentity(uuid.uuid4().hex, email, "x"),
                canvas_delete=refuse, google_revoke=refuse,
                stripe_http=fake if fake is not None else SimpleNamespace(post=refuse, get=refuse, delete=refuse))
    cl = TestClient(create_app(deps), follow_redirects=False)
    cl.get("/auth/google")
    cl.get(f"/auth/google/callback?code=ok&state={cl.cookies.get('studybuddy_oauth_state')}")
    return cl


def _admin(migrated_db, app_engine, billing_engine, fake=None, key=KEY):
    email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    return _client(migrated_db, app_engine, billing_engine, email, fake, admin_email=email, key=key)


def _csrf(cl) -> str:
    return auth.csrf_token("csrf-secret", cl.cookies.get(auth.COOKIE))


def _reward(owner_engine, app_engine, billing_engine, kind="month", subscribed=True):
    """A referrer owed one reward: a month three activated friends earned (decision 2026-11-14), or cash a payment
    earned before 2026-11-08; (referrer, customer or None, reward id)."""
    referrer_email = f"r{uuid.uuid4().hex[:6]}@y.edu"
    referrer = _student(owner_engine, referrer_email)
    customer = None
    if subscribed:
        customer = "cus_" + uuid.uuid4().hex[:12]
        billing.handle_event(billing_engine, _event(referrer_email, code=referrer.hex, customer=customer), "plink_first")
    billing.set_reward(app_engine, referrer, kind)
    friend_email = f"f{uuid.uuid4().hex[:6]}@y.edu"
    friend = _student(owner_engine, friend_email)
    assert billing.set_referrer(app_engine, friend, billing.referral_code(app_engine, referrer))
    rid = _earned_before(owner_engine, referrer, friend, stage=0 if kind == "month" else 1, kind=kind)
    return referrer, customer, rid


def _state(owner_engine, referrer, rid):
    with owner_engine.connect() as c:
        r = c.execute(text("SELECT status, stripe_txn FROM referrals WHERE id = :i"), {"i": rid}).one()
        ends = c.execute(text("SELECT expires_on FROM students WHERE id = :s"), {"s": referrer}).scalar_one()
    return r.status, r.stripe_txn, ends


def _approve(cl, rid, confirm=True):
    return cl.post(f"/admin/referrals/{rid}/approve", data={"csrf": _csrf(cl), **({"confirm": "yes"} if confirm else {})})


def test_approving_a_month_credits_stripe_once_and_gives_the_month(owner_engine, app_engine, billing_engine, migrated_db):
    referrer, customer, rid = _reward(owner_engine, app_engine, billing_engine)
    fake = FakeStripe({customer: ["sub_live1"]})
    cl = _admin(migrated_db, app_engine, billing_engine, fake)
    _, _, before = _state(owner_engine, referrer, rid)
    # The first press shows the facts and changes nothing; it may ask Stripe, it never tells Stripe.
    ask = _approve(cl, rid, confirm=False)
    assert ask.status_code == 200 and "credits them $4.99 in Stripe" in ask.text and "name=confirm value=yes" in ask.text
    assert f"{before + timedelta(days=31):%-d %b %Y}" in ask.text
    assert fake.of("POST") == [] and _state(owner_engine, referrer, rid) == ("owed", None, before)
    done = _approve(cl, rid)
    assert done.status_code == 303 and done.headers["location"] == "/admin/referrals?did=approve"
    (_, url, data, headers), = fake.of("POST")
    assert url == f"https://api.stripe.com/v1/customers/{customer}/balance_transactions"
    assert data["amount"] == -499 and data["currency"] == "usd"
    assert headers["Authorization"] == f"Bearer {KEY}" and headers["Idempotency-Key"] == f"studybuddy-reward-{rid}"
    status, txn, ends = _state(owner_engine, referrer, rid)
    assert status == "paid" and txn.startswith("cbtxn_") and ends == before + timedelta(days=31)
    # A second press finds nothing owed: no second credit, no second month.
    assert _approve(cl, rid).headers["location"] == "/admin/referrals?did=nothing"
    assert len(fake.of("POST")) == 1 and _state(owner_engine, referrer, rid)[2] == ends
    with shared_scope(billing_engine) as c:
        log = [(r.action, r.detail) for r in c.execute(text("SELECT * FROM admin_action_log(:s)"), {"s": referrer})]
    assert len(log) == 1 and log[0][0] == "approve" and "Stripe credit" in log[0][1] and KEY not in log[0][1]


def test_a_referrer_with_no_subscription_gets_the_month_and_no_credit(owner_engine, app_engine, billing_engine, migrated_db):
    referrer, _, rid = _reward(owner_engine, app_engine, billing_engine, subscribed=False)
    cl = _admin(migrated_db, app_engine, billing_engine)      # a Stripe that refuses every call: none is made
    assert "no Stripe subscription" in _approve(cl, rid, confirm=False).text
    assert _approve(cl, rid).headers["location"].endswith("?did=approve")
    status, txn, ends = _state(owner_engine, referrer, rid)
    assert status == "paid" and txn is None and ends == date.today() + timedelta(days=31)
    # Stripe knows the customer but every subscription is cancelled: the same.
    referrer, customer, rid = _reward(owner_engine, app_engine, billing_engine)
    fake = FakeStripe({customer: []})
    cl = _admin(migrated_db, app_engine, billing_engine, fake)
    assert _approve(cl, rid).headers["location"].endswith("?did=approve")
    assert fake.of("POST") == [] and _state(owner_engine, referrer, rid)[:2] == ("paid", None)


def test_nothing_is_given_when_stripe_cannot_be_asked_or_refuses(owner_engine, app_engine, billing_engine, migrated_db):
    referrer, customer, rid = _reward(owner_engine, app_engine, billing_engine)
    before = _state(owner_engine, referrer, rid)
    # No key: StudyBuddy cannot tell whether a charge is coming, so it does not give half a reward.
    keyless = _admin(migrated_db, app_engine, billing_engine, key="")
    r = _approve(keyless, rid)
    assert r.status_code == 400 and "STUDYBUDDY_STRIPE_API_KEY" in r.text and _state(owner_engine, referrer, rid) == before
    for verb in ("GET", "POST"):
        fake = FakeStripe({customer: ["sub_live1"]}, fail=verb)
        r = _approve(_admin(migrated_db, app_engine, billing_engine, fake), rid)
        assert r.status_code == 502 and "Stripe refused (402)" in r.text and KEY not in r.text
        assert _state(owner_engine, referrer, rid) == before


def test_a_credit_already_written_down_is_never_made_again(owner_engine, app_engine, billing_engine, migrated_db):
    """The press that credited Stripe and then died: the next one finishes the StudyBuddy side only."""
    referrer, customer, rid = _reward(owner_engine, app_engine, billing_engine)
    with shared_scope(billing_engine) as c:
        assert c.execute(text("SELECT referral_credited(:i, 'cbtxn_earlier')"), {"i": rid}).scalar()
        assert c.execute(text("SELECT referral_credited(:i, 'cbtxn_again')"), {"i": rid}).scalar() is None
    fake = FakeStripe({customer: ["sub_live1"]})
    assert _approve(_admin(migrated_db, app_engine, billing_engine, fake), rid).headers["location"].endswith("?did=approve")
    assert fake.calls == [] and _state(owner_engine, referrer, rid)[:2] == ("paid", "cbtxn_earlier")


def test_a_reward_voided_after_the_credit_is_said_plainly_and_logged(owner_engine, app_engine, billing_engine, migrated_db,
                                                                    monkeypatch):
    """A refund voids the reward between the credit and the comp: no month is given, and the credit is not lost."""
    referrer, customer, rid = _reward(owner_engine, app_engine, billing_engine)
    fake = FakeStripe({customer: ["sub_live1"]})
    cl = _admin(migrated_db, app_engine, billing_engine, fake)
    real = billing.referral_credited

    def credited_then_voided(engine, referral_id, txn):
        out = real(engine, referral_id, txn)
        with owner_engine.begin() as c:
            c.execute(text("UPDATE referrals SET status = 'void', voided_at = now() WHERE id = :i"), {"i": referral_id})
        return out
    monkeypatch.setattr(billing, "referral_credited", credited_then_voided)
    before = _state(owner_engine, referrer, rid)[2]
    r = _approve(cl, rid)
    assert r.status_code == 409 and "Reverse the credit in Stripe" in r.text and len(fake.of("POST")) == 1
    assert _state(owner_engine, referrer, rid)[2] == before
    with shared_scope(billing_engine) as c:
        detail = c.execute(text("SELECT detail FROM admin_action_log(:s)"), {"s": referrer}).scalar_one()
    assert detail.startswith("NOT given") and "cbtxn_" in detail


def test_cash_is_not_approved_here_and_only_an_admin_approves(owner_engine, app_engine, billing_engine, migrated_db):
    referrer, _, rid = _reward(owner_engine, app_engine, billing_engine, kind="cash", subscribed=False)
    cl = _admin(migrated_db, app_engine, billing_engine)
    assert _approve(cl, rid).headers["location"].endswith("?did=nothing")
    assert _state(owner_engine, referrer, rid)[0] == "owed"
    student = _client(migrated_db, app_engine, billing_engine, f"s{uuid.uuid4().hex[:6]}@y.edu", admin_email="other@y.edu")
    assert _approve(student, rid).status_code == 403
    assert cl.post(f"/admin/referrals/{rid}/approve", data={"confirm": "yes"}).status_code == 403      # no form token
    for call in ("SELECT approve_month(:a)", "SELECT referral_credited(:a, 'x')", "SELECT * FROM student_customers(:a)"):
        with pytest.raises(DBAPIError, match="permission denied"):
            with student_scope(app_engine, referrer) as c:
                c.execute(text(call), {"a": referrer})


def _subscriber(owner_engine, billing_engine):
    email = f"p{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email)
    customer = "cus_" + uuid.uuid4().hex[:12]
    billing.handle_event(billing_engine, _event(email, code=sid.hex, customer=customer), "plink_first")
    return sid, email, customer


def _act(cl, sid, action, **fields):
    return cl.post(f"/admin/accounts/{sid}/act", data={"csrf": _csrf(cl), "action": action, "confirm": "yes", **fields})


def test_ending_access_cancels_the_subscription_first(owner_engine, app_engine, billing_engine, migrated_db):
    sid, _, customer = _subscriber(owner_engine, billing_engine)
    fake = FakeStripe({customer: ["sub_one", "sub_two"]})
    cl = _admin(migrated_db, app_engine, billing_engine, fake)
    ask = cl.post(f"/admin/accounts/{sid}/act", data={"csrf": _csrf(cl), "action": "end"})
    assert "StudyBuddy cancels their Stripe subscription first" in ask.text and "no refund" in ask.text.lower()
    assert fake.of("DELETE") == []
    assert _act(cl, sid, "end").headers["location"].endswith("?did=end")
    assert [c[1] for c in fake.of("DELETE")] == [f"https://api.stripe.com/v1/subscriptions/{s}" for s in ("sub_one", "sub_two")]
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar_one() == "expired"
    with shared_scope(billing_engine) as c:
        detail = c.execute(text("SELECT detail FROM admin_action_log(:s)"), {"s": sid}).scalar_one()
    assert detail == "2 Stripe subscription(s) cancelled"
    # Stripe refuses: nothing here changes, so an account is never ended while it is still charged.
    sid, _, customer = _subscriber(owner_engine, billing_engine)
    r = _act(_admin(migrated_db, app_engine, billing_engine, FakeStripe({customer: ["sub_x"]}, fail="DELETE")), sid, "end")
    assert r.status_code == 502
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar_one() == "active"


def test_deleting_an_account_cancels_its_subscription_whoever_deletes(owner_engine, app_engine, billing_engine, migrated_db):
    sid, email, customer = _subscriber(owner_engine, billing_engine)
    fake = FakeStripe({customer: ["sub_adm"]})
    cl = _admin(migrated_db, app_engine, billing_engine, fake)
    assert _act(cl, sid, "delete", email=email).headers["location"] == "/admin/log?did=delete"
    assert len(fake.of("DELETE")) == 1
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM students WHERE id = :s"), {"s": sid}).scalar_one() == 0
    # The student's own delete, from Settings.
    email = f"own{uuid.uuid4().hex[:6]}@y.edu"
    fake = FakeStripe()
    student = _client(migrated_db, app_engine, billing_engine, email, fake)
    me = auth.resolve(app_engine, student.cookies.get(auth.COOKIE))
    customer = "cus_" + uuid.uuid4().hex[:12]
    billing.handle_event(billing_engine, _event(email, code=me.hex, customer=customer), "plink_first")
    fake.subs[customer] = ["sub_mine"]
    gone = student.post("/settings/delete", data={"csrf": _csrf(student), "confirm": "yes"})
    assert gone.status_code == 200 and len(fake.of("DELETE")) == 1 and "subscription is cancelled" in gone.text
    # Stripe down: the account still goes, and the page says what to cancel by hand.
    email = f"own{uuid.uuid4().hex[:6]}@y.edu"
    fake = FakeStripe(fail="GET")
    student = _client(migrated_db, app_engine, billing_engine, email, fake)
    me = auth.resolve(app_engine, student.cookies.get(auth.COOKIE))
    billing.handle_event(billing_engine, _event(email, code=me.hex, customer="cus_" + uuid.uuid4().hex[:12]), "plink_first")
    gone = student.post("/settings/delete", data={"csrf": _csrf(student), "confirm": "yes"})
    assert gone.status_code == 200 and "Stripe: cancel your subscription" in gone.text
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM students WHERE id = :s"), {"s": me}).scalar_one() == 0


def test_the_morning_alert_announces_each_reward_once(owner_engine, app_engine, billing_engine, monkeypatch):
    from studybuddy_server import alert
    monkeypatch.setenv("STUDYBUDDY_ALERT_URL", "https://ntfy.sh/studybuddy")
    _reward(owner_engine, app_engine, billing_engine, subscribed=False)
    sent: list[str] = []
    fake = lambda url, **kw: sent.append(kw["content"].decode()) or SimpleNamespace(status_code=200)     # noqa: E731
    now = datetime(2026, 10, 2, 7, 0, tzinfo=ZoneInfo("America/New_York"))
    alert.run_check(owner_engine, now=now, post=fake)
    told = [m for m in sent if "to approve" in m]
    assert len(told) == 1 and "free month" in told[0] and "/admin/referrals" in told[0] and "@" not in told[0]
    sent.clear()
    alert.run_check(owner_engine, now=now, post=fake)
    assert not [m for m in sent if "to approve" in m], "a reward is announced once"


def test_the_stripe_client_refuses_what_is_not_an_id_and_keeps_the_key_out_of_errors():
    fake = FakeStripe(fail="POST")
    client = stripe_api.Stripe(KEY, fake)
    for bad in ("", "cus_", "../v1/charges", "cus_abc/../x", "sub_abc"):
        with pytest.raises(stripe_api.StripeError):
            client.credit(bad, 1500, "k")
    with pytest.raises(stripe_api.StripeError):
        client.cancel("cus_notasub")
    with pytest.raises(stripe_api.StripeError) as err:
        client.credit("cus_abc", 1500, "k")
    assert "card_declined, in Stripe's words" in str(err.value) and KEY not in str(err.value)
    assert stripe_api.Stripe(KEY, FakeStripe({"cus_abc": ["sub_1", "bogus"]})).live_subscriptions("cus_abc") == ["sub_1"]


def test_the_approve_migration_goes_down_and_back_up(pg_cluster):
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
    has = ("SELECT (SELECT count(*) FROM pg_proc WHERE proname IN ('approve_month', 'referral_credited', 'student_customers'))"
           " + (SELECT count(*) FROM information_schema.columns WHERE table_name = 'referrals' "
           "AND column_name IN ('stripe_txn', 'notified_at'))")
    with owner.begin() as c:
        assert c.execute(text(has)).scalar() == 5
        c.execute(text("SELECT admin_log('a@y.edu', 'approve', NULL, 'x')"))
    command.downgrade(cfg, "0062")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 0
        assert c.execute(text("SELECT has_function_privilege('studybuddy_billing', 'owed_referrals()', 'EXECUTE')")).scalar()
        assert c.execute(text("SELECT count(*) FROM admin_actions")).scalar() == 0
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text(has)).scalar() == 5
    owner.dispose()


def test_a_comped_account_stripe_still_charges_is_said_so_before_it_is_ended_or_deleted(owner_engine, app_engine,
                                                                                        billing_engine, migrated_db):
    """The latest payment is a comp, so the plan no longer reads as paying, yet Stripe holds the
    customer and may hold a subscription (2026-10-01: an account deleted this way kept its subscription)."""
    sid, _, customer = _subscriber(owner_engine, billing_engine)
    billing.comp_student(billing_engine, sid, date.today() + timedelta(days=60))
    cl = _admin(migrated_db, app_engine, billing_engine, FakeStripe({customer: ["sub_c"]}))
    for action in ("end", "delete"):
        ask = cl.post(f"/admin/accounts/{sid}/act", data={"csrf": _csrf(cl), "action": action})
        assert "StudyBuddy cancels their Stripe subscription first" in ask.text
    # No key: StudyBuddy cannot cancel, and says to do it in Stripe.
    cl = _admin(migrated_db, app_engine, billing_engine, key="")
    for action in ("end", "delete"):
        ask = cl.post(f"/admin/accounts/{sid}/act", data={"csrf": _csrf(cl), "action": action})
        assert "cancel their subscription in Stripe" in ask.text
    # An account Stripe has never seen is told nothing about Stripe.
    never = _student(owner_engine, f"n{uuid.uuid4().hex[:6]}@y.edu")
    ask = cl.post(f"/admin/accounts/{never}/act", data={"csrf": _csrf(cl), "action": "delete"})
    assert "Stripe" not in ask.text


def test_a_payer_stripe_cannot_be_found_for_is_not_promised_a_cancel(owner_engine, app_engine, billing_engine, migrated_db):
    """A payment from before the customer was kept (0034) left no customer row: StudyBuddy has nothing to
    cancel with, so the page must say to do it in Stripe, key or no key."""
    sid, email, customer = _subscriber(owner_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM stripe_customers WHERE student_id = :s"), {"s": sid})
    fake = FakeStripe({customer: ["sub_lost"]})
    cl = _admin(migrated_db, app_engine, billing_engine, fake)
    for action in ("end", "delete"):
        ask = cl.post(f"/admin/accounts/{sid}/act", data={"csrf": _csrf(cl), "action": action})
        assert "cancel their subscription in Stripe" in ask.text and "StudyBuddy cancels" not in ask.text


def test_a_month_given_by_another_press_in_between_is_not_called_a_stray_credit(owner_engine, app_engine, billing_engine,
                                                                                migrated_db):
    """Two presses at once credit once (one idempotency key) and give once: the slower one changes
    nothing, and must not tell Ari to reverse a credit that paid for the month just given."""
    referrer, customer, rid = _reward(owner_engine, app_engine, billing_engine)

    class Raced(FakeStripe):
        def post(self, url, data=None, headers=None, timeout=None):
            answer = super().post(url, data=data, headers=headers, timeout=timeout)
            assert billing.approve_month(billing_engine, rid) is not None      # the other press finishes first
            return answer

    cl = _admin(migrated_db, app_engine, billing_engine, Raced({customer: ["sub_live"]}))
    done = _approve(cl, rid)
    assert done.status_code == 303 and done.headers["location"] == "/admin/referrals?did=nothing"
    with shared_scope(billing_engine) as c:
        assert [r.detail for r in c.execute(text("SELECT * FROM admin_action_log(:s)"), {"s": referrer})] == []
