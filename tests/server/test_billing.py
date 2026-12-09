"""The Stripe webhook for the $4.99 a month subscription (decision
2026-09-14): signature checked, a paid checkout session opens the month,
a paid renewal invoice extends it to its period's end plus grace, an
unknown email is held and claimed at sign-in, a referral code credits $10
on the opening month only, duplicates are one payment, and the nightly
expiry and purge move accounts on."""
import base64
import calendar
import json
import os
import re
import time
import uuid
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import auth, billing, campus, crypto
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import shared_scope, student_scope
from studybuddy_server.settings import ServerSettings

SECRET = "whsec_test"



# The setup page sells nothing before Canvas is linked (2026-09-16): tests
# that read the plan row link a token first, through these fakes.
LINK = dict(prove=lambda origin, token: "4242", courses=lambda origin, token, uid: [])


def _link(cl: TestClient, app_engine=None) -> None:
    """Canvas linked and, given the engine, setup finished (the questions and
    the calendar skipped, the agent's first call recorded), so home is the
    dashboard (decision 2026-10-01)."""
    csrf = auth.csrf_token("csrf-secret", cl.cookies.get(auth.COOKIE))
    assert cl.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu", "csrf": csrf}).status_code == 200
    if app_engine is not None:
        _finish_setup(cl, app_engine)


def _finish_setup(cl: TestClient, app_engine) -> None:
    from studybuddy_server import milestones
    csrf = auth.csrf_token("csrf-secret", cl.cookies.get(auth.COOKIE))
    cl.post("/onboarding/questions", data={"skip": "1", "csrf": csrf})
    cl.post("/onboarding/calendar", data={"csrf": csrf})
    milestones.record(app_engine, auth.resolve(app_engine, cl.cookies.get(auth.COOKIE)), "agent_connected")

def _settings(url):
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    return ServerSettings(database_url=url, base_url="http://testserver", google_client_id="c",
                          google_client_secret="s", master_keys=crypto.MasterKeys.from_env(raw),
                          csrf_secret="csrf-secret", secure_cookies=False, stripe_webhook_secret=SECRET,
                          payment_link="https://buy.stripe.com/test_abc", payment_link_id="plink_first",
                          billing_portal="https://billing.stripe.com/p/login/test_portal",
                          paywall=True,     # these tests exercise the Subscribe path; test_free_pages runs it off
                          referrals=True)   # and the referral path, off by default since 2026-11-21

MONTH = timedelta(days=billing.MONTH_DAYS + billing.GRACE_DAYS)


def _event(email, session=None, code=None, link="plink_first", amount=1500, paid=True, customer=None):
    return {"type": "checkout.session.completed", "data": {"object": {
        "id": session or "cs_" + uuid.uuid4().hex[:10], "currency": "usd", "payment_status": "paid" if paid else "unpaid", "amount_total": amount,
        "mode": "subscription", "payment_link": link, "client_reference_id": code, "customer_details": {"email": email},
        "customer": customer}}}


def _free(email, code=None, customer=None, subtotal=1500, discount=1500, status="no_payment_required",
          link="plink_first", currency="usd"):
    """A checkout a 100%-off promotion code brought to $0 (2026-09-23)."""
    ev = _event(email, code=code, link=link, amount=0, customer=customer)
    ev["data"]["object"].update({"payment_status": status, "amount_subtotal": subtotal, "currency": currency,
                                 "total_details": {"amount_discount": discount}})
    return ev


def _trial(email, code=None, customer=None):
    """The free week (2026-09-25): the Payment Link's 7-day trial takes the
    card and charges nothing, so the session is $0 with no discount. Stripe
    marks it `paid`, not `no_payment_required`: read off a real sandbox
    trial checkout on the Payment Link, 2026-09-28."""
    ev = _event(email, code=code, amount=0, customer=customer)
    ev["data"]["object"].update({"payment_status": "paid", "amount_subtotal": 0,
                                 "total_details": {"amount_discount": 0}})
    return ev


def _invoice(email, period_end, invoice=None, reason="subscription_cycle", amount=1500, status="paid", currency="usd",
             customer=None):
    end = calendar.timegm(period_end.timetuple()) + 3600      # 01:00 UTC: the date is the UTC one, not the server's
    return {"type": "invoice.paid", "data": {"object": {
        "id": invoice or "in_" + uuid.uuid4().hex[:10], "currency": currency, "status": status, "amount_paid": amount,
        "billing_reason": reason, "customer_email": email, "customer": customer,
        "lines": {"data": [{"period": {"start": end - 30 * 86400, "end": end}}]}}}}


def _linked(owner_engine, customer):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT student_id FROM stripe_customers WHERE customer = :c"), {"c": customer}).scalar()


def _student(owner_engine, email, state="waitlist"):
    with owner_engine.begin() as c:
        return c.execute(text("INSERT INTO students (google_sub, email, state) VALUES (:g, :e, :st) RETURNING id"),
                         {"g": uuid.uuid4().hex, "e": email, "st": state}).scalar_one()


def _earned_before(owner_engine, referrer, friend, stage=1, kind="month", status="owed", invoice=None):
    """A reward a friend's payment earned before 2026-11-14, still owed, given or void: no payment writes one now."""
    with owner_engine.begin() as c:
        rid = c.execute(text(
            "INSERT INTO referrals (student_id, referred_student_id, session_id, stage, kind, status, voided_at, created_at, invoice) "
            "VALUES (:r, :f, :s, :t, :k, :st, CASE WHEN :st = 'void' THEN now() END, now() - interval '30 days', :i) "
            "RETURNING id"),
            {"r": referrer, "f": friend, "s": "before:" + uuid.uuid4().hex, "t": stage, "k": kind,
             "st": status, "i": invoice}).scalar_one()
        # 0166's trigger makes every new row a month; cash from before 2026-11-08 is set after, as it was kept.
        c.execute(text("UPDATE referrals SET kind = :k WHERE id = :i"), {"k": kind, "i": rid})
    return rid


def _state(owner_engine, sid):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT state, expires_on FROM students WHERE id = :s"), {"s": sid}).one()


def test_signature_is_checked():
    body = b'{"x":1}'
    billing.verify(body, billing.sign(body, SECRET), SECRET)
    with pytest.raises(billing.SignatureError):
        billing.verify(body, billing.sign(body, "other"), SECRET)
    with pytest.raises(billing.SignatureError, match="stale"):
        billing.verify(body, billing.sign(body, SECRET, ts=int(time.time()) - 900), SECRET)
    with pytest.raises(billing.SignatureError):
        billing.verify(body, None, SECRET)
    with pytest.raises(billing.SignatureError):
        billing.verify(body + b" ", billing.sign(body, SECRET), SECRET)


def test_a_paid_checkout_opens_a_month_and_a_renewal_invoice_extends_it(owner_engine, app_engine, billing_engine):
    email = f"{uuid.uuid4().hex[:8]}@y.edu"
    sid = _student(owner_engine, email)
    ev = _event(email.upper())
    out = billing.handle_event(billing_engine, ev, "plink_first")
    assert out.kind == "activated" and out.product == "first_month"
    st = _state(owner_engine, sid)
    assert st.state == "active" and st.expires_on == date.today() + MONTH
    assert billing.handle_event(billing_engine, ev, "plink_first").kind == "duplicate"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM payments")).scalar_one() == 1
    # the subscription's first invoice is the checkout's own charge: not counted twice
    first = _invoice(email, date.today() + timedelta(days=31), reason="subscription_create")
    assert billing.handle_event(billing_engine, first, "plink_first").kind == "ignored"
    # a renewal extends to its period's end plus the grace days, and once only
    end = date.today() + timedelta(days=61)
    renewal = _invoice(email, end)
    out = billing.handle_event(billing_engine, renewal, "plink_first")
    assert out.kind == "activated" and out.product == "renewal"
    assert _state(owner_engine, sid).expires_on == end + timedelta(days=billing.GRACE_DAYS)
    assert billing.handle_event(billing_engine, renewal, "plink_first").kind == "duplicate"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM payments")).scalar_one() == 2
    # cancelling sends nothing StudyBuddy needs: with no further invoice the expiry stands and the night expires it
    assert billing.handle_event(billing_engine, {"type": "customer.subscription.deleted", "data": {"object": {}}},
                                "plink_first").kind == "ignored"
    assert _state(owner_engine, sid).expires_on == end + timedelta(days=billing.GRACE_DAYS)


def test_an_unknown_email_is_held_and_claimed_at_sign_in(owner_engine, app_engine, billing_engine):
    email = f"{uuid.uuid4().hex[:8]}@y.edu"
    out = billing.handle_event(billing_engine, _event(email), "plink_first")
    assert out.kind == "held"
    with billing_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM held_payments WHERE email = :e AND claimed_by IS NULL"),
                         {"e": email}).scalar_one() == 1
    sid = _student(owner_engine, email)
    assert billing.claim_held(billing_engine, sid, email) == 1
    assert _state(owner_engine, sid) == ("active", date.today() + MONTH), "an opening payment buys a month from sign-in"
    assert billing.claim_held(billing_engine, sid, email) == 0


def test_a_held_renewal_keeps_its_paid_period_when_claimed(owner_engine, billing_engine):
    """Codex, 2026-09-14: a student who paid, cancelled, and first signs in
    after the paid period must not get a fresh month from the renewal."""
    email = f"{uuid.uuid4().hex[:8]}@y.edu"
    past_end = date.today() - timedelta(days=10)
    assert billing.handle_event(billing_engine, _invoice(email, past_end), "plink_first").kind == "held"
    sid = _student(owner_engine, email)
    assert billing.claim_held(billing_engine, sid, email) == 1
    assert _state(owner_engine, sid) == ("active", past_end + timedelta(days=billing.GRACE_DAYS))
    assert billing.expire_and_purge(billing_engine)[0] >= 1 and _state(owner_engine, sid).state == "expired"


def test_a_referral_code_is_kept_and_a_friends_payment_earns_a_student_nothing(owner_engine, app_engine,
                                                                               billing_engine):
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    code = billing.referral_code(app_engine, referrer)
    assert billing.referral_code(app_engine, referrer) == code and code.startswith("c")
    friend_email = f"f{uuid.uuid4().hex[:6]}@y.edu"
    friend = _student(owner_engine, friend_email)
    for _ in range(3):
        billing.handle_event(billing_engine, _event(friend_email, code=code), "plink_first")
    assert billing.ledger(app_engine, referrer) == [], "activations earn a student's months (decision 2026-11-14)"
    assert billing.ledger(app_engine, friend) == []
    self_email = f"s{uuid.uuid4().hex[:6]}@y.edu"
    me = _student(owner_engine, self_email)
    my_code = billing.referral_code(app_engine, me)
    billing.handle_event(billing_engine, _event(self_email, code=my_code), "plink_first")
    assert billing.ledger(app_engine, me) == [], "no self-referral"
    billing.handle_event(billing_engine, _event(f"x{uuid.uuid4().hex[:6]}@y.edu", code="nobody"), "plink_first")
    assert billing.referral_link("https://studybuddy.test", code) == f"https://studybuddy.test/r/{code}"


def test_unpaid_unknown_and_other_events_are_ignored(billing_engine):
    ok = ("plink_first",)
    end = date.today() + timedelta(days=61)
    assert billing.handle_event(billing_engine, _event("a@y.edu", paid=False), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, {"type": "invoice.paid"}, *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, {"type": "invoice.payment_failed", "data": {"object": {}}}, *ok).kind == "ignored"
    # a paid session on a link that is not StudyBuddy's buys nothing (Codex pass A)
    assert billing.handle_event(billing_engine, _event("a@y.edu", link="plink_other"), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _event("a@y.edu", link=None), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _event("a@y.edu", link="plink_first"), "").kind == "ignored", "no link configured"
    # a $0 one-off buys nothing; a $0 subscription with no discount is the free week
    zero = _event("a@y.edu", amount=0)
    zero["data"]["object"]["mode"] = "payment"
    assert billing.handle_event(billing_engine, zero, *ok).kind == "ignored"
    euro = _event("a@y.edu")
    euro["data"]["object"]["currency"] = "eur"
    assert billing.handle_event(billing_engine, euro, *ok).kind == "ignored"
    no_currency = _event("a@y.edu")
    no_currency["data"]["object"].pop("currency", None)
    assert billing.handle_event(billing_engine, no_currency, *ok).kind == "ignored"
    # renewals: unpaid, free, foreign or not a cycle buy nothing
    assert billing.handle_event(billing_engine, _invoice("a@y.edu", end, status="open"), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _invoice("a@y.edu", end, amount=0), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _invoice("a@y.edu", end, currency="eur"), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _invoice("a@y.edu", end, reason="subscription_update"), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _invoice("a@y.edu", end, reason="manual"), *ok).kind == "ignored"


def test_a_fully_discounted_checkout_opens_a_free_month_that_pays_no_referral(owner_engine, app_engine, billing_engine):
    """A promotion code for the whole first month (2026-09-23): the session
    is $0 and `no_payment_required`, and it opens a month like a paid one.
    It is a `promo_month`, so the referrer is paid nothing for it, and the
    customer is written down so the first $15 renewal finds the student."""
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    code = billing.referral_code(app_engine, referrer)
    email = f"p{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email)
    customer = "cus_" + uuid.uuid4().hex[:8]
    ev = _free(email, code=code, customer=customer)
    out = billing.handle_event(billing_engine, ev, "plink_first")
    assert out.kind == "activated" and out.product == "promo_month" and out.student_id == sid
    assert _state(owner_engine, sid) == ("active", date.today() + MONTH)
    assert billing.handle_event(billing_engine, ev, "plink_first").kind == "duplicate"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT amount_cents, product FROM payments")).one() == (0, "promo_month")
    assert billing.ledger(app_engine, referrer) == [], "a free month pays no referral"
    end = date.today() + timedelta(days=61)
    out = billing.handle_event(billing_engine, _invoice("card@gmail.com", end, customer=customer), "plink_first")
    assert out.kind == "activated" and out.student_id == sid and out.product == "renewal"
    assert _state(owner_engine, sid).expires_on == end + timedelta(days=billing.GRACE_DAYS)
    # Stripe may call a $0 session `paid`; the discount is what makes it a promo month either way.
    other_email = f"q{uuid.uuid4().hex[:6]}@y.edu"
    _student(owner_engine, other_email)
    assert billing.handle_event(billing_engine, _free(other_email, status="paid"), "plink_first").product == "promo_month"


def test_a_free_session_is_held_and_claimed_as_a_promo_month(owner_engine, billing_engine):
    email = f"h{uuid.uuid4().hex[:6]}@y.edu"
    out = billing.handle_event(billing_engine, _free(email), "plink_first")
    assert out.kind == "held" and out.product == "promo_month"
    sid = _student(owner_engine, email)
    assert billing.claim_held(billing_engine, sid, email) == 1
    assert _state(owner_engine, sid) == ("active", date.today() + MONTH)


def test_a_zero_session_without_a_whole_discount_buys_nothing(billing_engine):
    """A $0 session with no discount at all is the free week (2026-09-25),
    held here for want of an account; any other $0 buys nothing."""
    ok = ("plink_first",)
    assert billing.handle_event(billing_engine, _free("a@y.edu", discount=0), *ok).product == "trial"
    assert billing.handle_event(billing_engine, _free("a@y.edu", discount=1000), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _free("a@y.edu", subtotal=0, discount=0), *ok).product == "trial"
    assert billing.handle_event(billing_engine, _free("a@y.edu", status="unpaid"), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _free("a@y.edu", link="plink_other"), *ok).kind == "ignored"
    assert billing.handle_event(billing_engine, _free("a@y.edu", currency="eur"), *ok).kind == "ignored"
    no_details = _free("a@y.edu")
    no_details["data"]["object"].pop("total_details")
    assert billing.handle_event(billing_engine, no_details, *ok).product == "trial"
    unmarked = _trial("b@y.edu")
    unmarked["data"]["object"]["payment_status"] = "no_payment_required"
    assert billing.handle_event(billing_engine, unmarked, *ok).product == "trial", "458b6dd's assumed status"
    one_off = _trial("a@y.edu")
    one_off["data"]["object"]["mode"] = "payment"
    assert billing.handle_event(billing_engine, one_off, *ok).kind == "ignored", "a trial is a subscription's"


def test_expiry_and_purge(owner_engine, app_engine, billing_engine):
    today = date(2026, 12, 1)
    live = _student(owner_engine, f"l{uuid.uuid4().hex[:6]}@y.edu", "active")
    lapsed = _student(owner_engine, f"e{uuid.uuid4().hex[:6]}@y.edu", "active")
    gone = _student(owner_engine, f"g{uuid.uuid4().hex[:6]}@y.edu", "expired")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET expires_on = '2026-12-31' WHERE id = :s"), {"s": live})
        c.execute(text("UPDATE students SET expires_on = '2026-11-30' WHERE id = :s"), {"s": lapsed})
        c.execute(text("UPDATE students SET expires_on = '2026-10-15' WHERE id = :s"), {"s": gone})
    expired, purged = billing.expire_and_purge(billing_engine, today)
    assert expired >= 1 and purged >= 1
    assert _state(owner_engine, live).state == "active" and _state(owner_engine, lapsed).state == "expired"
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM students WHERE id = :s"), {"s": gone}).scalar_one() == 0


def test_the_webhook_route_and_the_settings_line(owner_engine, app_engine, billing_engine, migrated_db):
    settings = _settings(migrated_db["app"])
    email = f"w{uuid.uuid4().hex[:6]}@y.edu"
    deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, email, "W"))
    client = TestClient(create_app(deps), follow_redirects=False)
    body = json.dumps(_event(email)).encode()
    assert client.post("/stripe/webhook", content=body).status_code == 400
    assert client.post("/stripe/webhook", content=body, headers={"stripe-signature": billing.sign(body, "wrong")}
                       ).status_code == 400
    r = client.post("/stripe/webhook", content=body, headers={"stripe-signature": billing.sign(body, SECRET)})
    assert r.status_code == 200 and r.json()["result"] == "held"        # nobody signed in as this email yet
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    assert _state(owner_engine, sid).state == "active", "sign-in claimed the held payment"
    _link(client, app_engine)
    # The plan lives in Settings; the wizard is one step per page (2026-09-28).
    page = client.get("/?tab=settings").text
    assert "active until" in page and "http://testserver/r/c" in page and "$4.99 a month" in page
    assert "https://billing.stripe.com/p/login/test_portal" in page and "cancel your subscription" in page
    assert "Start your 10 day trial" not in page          # paid: the step is not shown
    assert "Subscribe, $4.99 a month" not in page          # and there is nothing to buy
    # Expired is not cancelled: Stripe may still be retrying the card, so the portal stays reachable
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    page = client.get("/?tab=settings").text
    assert "ended, read-only" in page and "https://billing.stripe.com/p/login/test_portal" in page
    assert "subscribe again, $4.99 a month" in page


def _signed_in(migrated_db, app_engine, billing_engine, email, sub=None, agent=False):
    """`agent`: and the student's agent has made its first call, which opens the free week (2026-10-02)."""
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda code, uri: auth.GoogleIdentity(sub or uuid.uuid4().hex, email, "U"))
    client = TestClient(create_app(deps), follow_redirects=False)
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    if agent:
        from studybuddy_server import calls
        calls.record(app_engine, sid, "whoami", {}, None, {"name": "Claude"})
    return client, sid


def _campus_today() -> date:
    from datetime import datetime
    from studybuddy_server.dashboard import CAMPUS
    return datetime.now(CAMPUS).date()


def test_the_free_week_opens_at_the_agents_first_call_with_no_card(owner_engine, app_engine, billing_engine, migrated_db):
    """Decision 2026-10-02 (supersedes the week at sign-up of 2026-09-29): no Stripe, no
    card, and the week starts when the student's agent first calls, not at sign-up.
    Setup is Canvas, the questions and the agent (G1, 2026-10-22); the plan row and Today say
    when the week ends and offer the subscription, and there is nothing to cancel."""
    email = f"u{uuid.uuid4().hex[:6]}@y.edu"
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, email)
    assert billing.TRIAL_DAYS == 7, "7 days free, then $4.99 a month (decision 2026-11-08)"
    assert _state(owner_engine, sid) == ("waitlist", None), "signing up starts nothing"
    page = client.get("/onboarding").text
    assert "Connect Canvas" in page and "Step 1 of 2" in page and "buy.stripe.com" not in page
    _link(client)                       # no questions step since 2026-11-26
    page = client.get("/onboarding").text
    assert "Step 2 of 2" in page and "Connect your agent" in page      # no calendar step since G1 (2026-10-22)
    assert "id=trial" not in page and "Start your free week" not in page and "buy.stripe.com" not in page
    client.get("/")
    assert _state(owner_engine, sid) == ("waitlist", None), "opening StudyBuddy starts nothing either"
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    client.post("/onboarding/calendar", data={"csrf": csrf})
    from studybuddy_server import calls
    calls.record(app_engine, sid, "whoami", {}, None, {"name": "Claude"})       # the agent's first call
    st = _state(owner_engine, sid)
    assert st.state == "active" and st.expires_on == _campus_today() + timedelta(days=billing.TRIAL_DAYS)
    calls.record(app_engine, sid, "whoami", {}, None, {"name": "Claude"})
    assert _state(owner_engine, sid) == st, "a later call never moves the week"
    settings = client.get("/?tab=settings").text
    code = billing.referral_code(app_engine, sid)
    assert "free trial until" in settings and "Subscribe, $4.99 a month" in settings
    # The Subscribe button names the account and carries no one's code (decision 2026-09-29):
    # the referrer, if any, was stored at sign-up.
    assert f"https://buy.stripe.com/test_abc?client_reference_id={sid.hex}'" in settings
    assert f"http://testserver/r/{code}" in settings
    assert "cancel your subscription" not in settings, "no card, nothing to cancel"
    today = client.get("/").text
    assert "Free until" in today and "Cancel any time" not in today and "Start your free week" not in today


def test_the_free_trial_is_seven_days_then_read_only(owner_engine, app_engine, billing_engine):
    sid = _student(owner_engine, f"d{uuid.uuid4().hex[:6]}@y.edu")
    start = date(2026, 10, 1)
    assert billing.open_week(billing_engine, sid, start) is True
    assert _state(owner_engine, sid) == ("active", date(2026, 10, 8))
    billing.expire_and_purge(billing_engine, date(2026, 10, 8))
    assert _state(owner_engine, sid).state == "active", "the seventh day after the trial opens is still free"
    billing.expire_and_purge(billing_engine, date(2026, 10, 9))
    assert _state(owner_engine, sid).state == "expired"
    assert billing.open_week(billing_engine, sid, date(2026, 10, 9)) is False, "one free week per account"
    assert _state(owner_engine, sid).state == "expired"


def test_paying_after_the_week_opens_a_month(owner_engine, app_engine, billing_engine, migrated_db):
    email = f"m{uuid.uuid4().hex[:6]}@y.edu"
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, email, agent=True)
    _link(client, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    today = client.get("/").text
    assert "Subscribe, $4.99 a month" in today and f"client_reference_id={sid.hex}" in today
    ref = f"{sid.hex}_{billing.referral_code(app_engine, sid)}"
    out = billing.handle_event(billing_engine, _event(email, code=ref), "plink_first")
    assert out.kind == "activated" and out.product == "first_month"
    assert _state(owner_engine, sid) == ("active", date.today() + MONTH)
    # The Payment Link must not still carry Stripe's own trial: a second week buys nothing,
    # so the account would stay read-only while Stripe holds a subscription.
    _, osid = _signed_in(migrated_db, app_engine, billing_engine, f"o{uuid.uuid4().hex[:6]}@y.edu", agent=True)
    assert billing.handle_event(billing_engine, _trial("x@y.edu", code=osid.hex), "plink_first").kind == "duplicate"


def test_the_week_is_granted_only_to_a_waitlist_account_under_the_lock(owner_engine, billing_engine):
    """Codex, 2026-09-29: a page reads waitlist, a paid webhook lands, then the
    page grants the week on its stale read. The state is checked in the same
    locked call, so the late grant records nothing."""
    sid = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active', expires_on = '2026-11-30' WHERE id = :s"), {"s": sid})
    assert billing.open_week(billing_engine, sid, date(2026, 10, 1)) is False
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM payments WHERE student_id = :s"), {"s": sid}).scalar_one() == 0
    assert _state(owner_engine, sid) == ("active", date(2026, 11, 30))


def test_the_week_shown_is_the_week_stored(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex, 2026-09-29: paid_at + 7 days read across the November clock change
    can land a day before the stored end. The page shows the stored end."""
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, f"s{uuid.uuid4().hex[:6]}@y.edu", agent=True)
    _link(client, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE payments SET paid_at = paid_at - interval '1 day' WHERE student_id = :s"), {"s": sid})
    from studybuddy_server.onboarding import short_date
    ends = _campus_today() + timedelta(days=billing.TRIAL_DAYS)
    assert f"free trial until {short_date(ends)}" in client.get("/?tab=settings").text


def test_a_week_that_ends_before_canvas_still_reaches_the_checkout(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex, 2026-09-29: sign up, leave before Canvas, come back after the
    week. The dashboard sends an unlinked account to setup, and setup's steps
    are writes an expired account may not make, so setup offers the
    subscription instead; still read-only. Never a card, so no cancel wording."""
    email = f"n{uuid.uuid4().hex[:6]}@y.edu"
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, email, agent=True)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    assert client.get("/").headers["location"] == "/onboarding"
    page = client.get("/onboarding").text
    assert "Your free trial has ended" in page and "Connect Canvas" not in page
    assert f"https://buy.stripe.com/test_abc?client_reference_id={sid.hex}" in page
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post("/onboarding/canvas", data={"token": "1721~abc", "university": "yu",
                                                    "csrf": csrf}).status_code == 403, "still read-only"


def test_an_ended_free_week_is_not_called_a_subscription(owner_engine, app_engine, billing_engine, migrated_db):
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, f"e{uuid.uuid4().hex[:6]}@y.edu", agent=True)
    _link(client, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    page = client.get("/?tab=settings").text
    assert "Your free trial has ended" in page and "Subscribe, $4.99 a month" in page
    assert "cancel your subscription" not in page and "card failed" not in page and "subscribe again" not in page
    # The prompt above every tab names the trial and the day it ended (decision 2026-09-30).
    from studybuddy_server import onboarding
    ended = page.split("<aside class=ended>")[1].split("</aside>")[0]
    day = onboarding.short_date(_campus_today() + timedelta(days=billing.TRIAL_DAYS))
    assert f"Your free trial ended on {day}." in ended and "Your StudyBuddy has ended" not in ended
    assert f"client_reference_id={sid.hex}'>Subscribe, $4.99 a month</a>" in ended


@pytest.mark.parametrize("gap", ["- interval '1 minute'", ""])
def test_a_payment_after_the_week_is_never_masked_by_its_timestamp(owner_engine, app_engine, billing_engine,
                                                                   migrated_db, gap):
    """Codex, 2026-09-29: paid_at is the transaction's start, so a payment
    applied after the week can carry an earlier or equal stamp. Any non-trial
    payment ends the no-card week, whatever the stamps say."""
    email = f"c{uuid.uuid4().hex[:6]}@y.edu"
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, email, agent=True)
    _link(client, app_engine)
    billing.comp(billing_engine, email, date.today() + timedelta(days=40))
    with owner_engine.begin() as c:
        c.execute(text(f"UPDATE payments SET paid_at = (SELECT paid_at FROM payments WHERE student_id = :s "
                       f"AND product = 'trial') {gap} WHERE student_id = :s AND product = 'comp'"), {"s": sid})
    page = client.get("/?tab=settings").text
    assert "free week" not in page and "cancel your subscription" in page
    assert "Free until" not in client.get("/").text


def test_a_paid_account_signing_in_gets_no_week(owner_engine, app_engine, billing_engine, migrated_db):
    email = f"p{uuid.uuid4().hex[:6]}@y.edu"
    assert billing.handle_event(billing_engine, _event(email), "plink_first").kind == "held"
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, email)
    assert _state(owner_engine, sid) == ("active", date.today() + MONTH)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM payments WHERE student_id = :s AND product = 'trial'"),
                         {"s": sid}).scalar_one() == 0


def test_an_expired_account_signing_in_again_stays_expired(owner_engine, app_engine, billing_engine, migrated_db):
    email, sub = f"x{uuid.uuid4().hex[:6]}@y.edu", uuid.uuid4().hex
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO students (google_sub, email, state, expires_on) "
                       "VALUES (:g, :e, 'expired', '2026-09-01')"), {"g": sub, "e": email})
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, email, sub=sub)
    client.get("/")
    assert _state(owner_engine, sid).state == "expired"


def test_a_waitlisted_account_gets_no_week_from_a_page_load(owner_engine, app_engine, billing_engine, migrated_db):
    """Since 2026-10-02 the week waits for the agent's first call: a page load, the
    old way in for a waitlisted account, opens nothing."""
    email = f"w{uuid.uuid4().hex[:6]}@y.edu"
    before, sid = _signed_in(migrated_db, app_engine, None, email)       # billing off: the account is waitlist
    assert _state(owner_engine, sid) == ("waitlist", None)
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda code, uri: None)
    client = TestClient(create_app(deps), follow_redirects=False, cookies={auth.COOKIE: before.cookies.get(auth.COOKIE)})
    assert client.get("/").status_code == 303
    assert _state(owner_engine, sid) == ("waitlist", None)

def test_payout_handle_admin_ledger_csv_and_mark_paid(owner_engine, app_engine, billing_engine, migrated_db):
    from dataclasses import replace
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    settings = replace(_settings(migrated_db["app"]), admin_emails=(admin_email,))
    referrer_email = f"r{uuid.uuid4().hex[:6]}@y.edu"
    referrer = _student(owner_engine, referrer_email)
    code = billing.referral_code(app_engine, referrer)
    billing.set_payout_handle(app_engine, referrer, "  Venmo   @ari ")
    assert billing.payout_handle(app_engine, referrer) == "Venmo @ari"
    friend_email = f"f{uuid.uuid4().hex[:6]}@y.edu"
    _earned_before(owner_engine, referrer, _student(owner_engine, friend_email), kind="cash")   # still paid by hand
    cents, months, people = billing.owed_summary(billing_engine)
    assert cents >= 1000 and people >= 1
    # A reward a refund voided has no paid date: the page lists it, it does not fail.
    voided_email = f"v{uuid.uuid4().hex[:6]}@y.edu"
    _earned_before(owner_engine, referrer, _student(owner_engine, voided_email), status="void")

    def make(email):
        deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                    verify=lambda c, u, e=email: auth.GoogleIdentity(uuid.uuid4().hex, e, "x"))
        cl = TestClient(create_app(deps), follow_redirects=False)
        cl.get("/auth/google")
        cl.get(f"/auth/google/callback?code=ok&state={cl.cookies.get('studybuddy_oauth_state')}")
        return cl
    student = make(f"s{uuid.uuid4().hex[:6]}@y.edu")
    assert student.get("/admin/referrals").status_code == 403
    assert student.get("/admin/referrals.csv").status_code == 403
    admin = make(admin_email)
    page = admin.get("/admin/referrals")
    assert page.status_code == 200 and referrer_email in page.text and "Venmo @ari" in page.text and "Mark paid" in page.text
    # How each reward is given, on the page that lists them (decision 2026-09-30).
    assert "Adjust balance" in page.text and "Give a free month" in page.text and "StudyBuddy does not read a credited invoice" in page.text
    assert voided_email in page.text and ">void</td>" in page.text
    csv_text = admin.get("/admin/referrals.csv").text
    line = next(l for l in csv_text.splitlines() if referrer_email in l)
    assert "Venmo @ari" in line and ",10.00,1,cash,owed," in line
    rid = line.split(",")[0]
    csrf = auth.csrf_token("csrf-secret", admin.cookies.get(auth.COOKIE))
    assert admin.post(f"/admin/referrals/{rid}/paid", data={}).status_code == 403
    assert admin.post(f"/admin/referrals/{rid}/paid", data={"csrf": csrf}).status_code == 303
    assert sorted(r["status"] for r in billing.ledger(app_engine, referrer)) == ["paid", "void"]
    assert billing.mark_paid(billing_engine, uuid.UUID(rid)) is False, "already paid stays paid once"
    # the handle is kept; with no cash owed the student's page asks for none (decision 2026-11-08)
    sc = auth.csrf_token("csrf-secret", student.cookies.get(auth.COOKIE))
    assert student.post("/settings/earn", data={"csrf": sc, "handle": "Zelle 555-0100"}).status_code == 303
    assert billing.payout_handle(app_engine, auth.resolve(app_engine, student.cookies.get(auth.COOKIE))) == "Zelle 555-0100"
    _link(student, app_engine)
    assert "Zelle 555-0100" not in student.get("/?tab=earn").text


def test_the_first_of_the_month_reminds_about_payouts(owner_engine, app_engine, billing_engine, monkeypatch):
    from datetime import datetime
    from types import SimpleNamespace
    from zoneinfo import ZoneInfo

    from studybuddy_server import alert
    monkeypatch.setenv("STUDYBUDDY_ALERT_URL", "https://ntfy.sh/studybuddy")
    sent = []
    fake = lambda url, **kw: sent.append(kw["content"].decode()) or SimpleNamespace(status_code=200)
    alert.run_check(owner_engine, now=datetime(2026, 10, 1, 7, 0, tzinfo=ZoneInfo("America/New_York")), post=fake)
    cents, months, _ = billing.owed_summary(billing_engine)
    assert (any("Referral rewards due" in m for m in sent)) == bool(cents or months)


def test_a_comp_activates_through_the_door_and_repeats_are_one_row(owner_engine, billing_engine):
    email = f"comp-{uuid.uuid4().hex[:6]}@example.edu"
    sid = _student(owner_engine, email)
    # comp refuses an expiry not after date.today(), so every date is counted from it.
    first, later, earlier = (date.today() + timedelta(days=n) for n in (35, 180, 2))
    out = billing.comp(billing_engine, email, first)
    assert (out.kind, out.student_id, out.product, out.expires_on) == ("activated", sid, "comp", first)
    assert _state(owner_engine, sid) == ("active", first)
    assert billing.comp(billing_engine, email, first).kind == "duplicate"
    with owner_engine.connect() as c:
        rows = c.execute(text("SELECT amount_cents, product, referral_code FROM payments WHERE student_id = :s"),
                         {"s": sid}).all()
    assert rows == [(0, "comp", None)]
    # A later date extends; an earlier one leaves the later expiry standing.
    assert billing.comp(billing_engine, email, later).kind == "activated"
    assert _state(owner_engine, sid) == ("active", later)
    assert billing.comp(billing_engine, "  " + email.upper() + " ", earlier).expires_on == earlier
    assert _state(owner_engine, sid) == ("active", later)


def test_a_comp_with_a_past_expiry_is_refused_before_it_can_be_purged(owner_engine, billing_engine):
    email = f"past-{uuid.uuid4().hex[:6]}@example.edu"
    sid = _student(owner_engine, email)
    today = campus.default_today()                         # the date the door checks against
    for when in (today, today - timedelta(days=40)):
        with pytest.raises(ValueError, match="not in the future"):
            billing.comp(billing_engine, email, when)
    assert _state(owner_engine, sid) == ("waitlist", None)


def test_a_comp_for_an_unknown_email_is_an_error_and_holds_nothing(owner_engine, billing_engine):
    email = f"nobody-{uuid.uuid4().hex[:6]}@example.edu"
    with pytest.raises(LookupError, match=email):
        billing.comp(billing_engine, email, date.today() + timedelta(days=35))
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM held_payments WHERE email = :e"), {"e": email}).scalar() == 0


def test_a_comp_is_judged_in_the_future_on_the_campus_date_not_the_server_clock(monkeypatch, billing_engine):
    """Codex gate pass 1 (2026-12-01): at 21:00 Eastern on 31 Dec the server's UTC date is already 1 Jan, and an
    expiry of 1 Jan, tomorrow on the admin's page, was refused. The door reads the campus date."""
    from studybuddy_server import campus
    monkeypatch.setattr(campus, "default_today", lambda: date(2099, 12, 31))
    email = f"nobody-{uuid.uuid4().hex[:6]}@example.edu"
    with pytest.raises(ValueError, match="not in the future"):
        billing.comp(billing_engine, email, date(2099, 12, 31))
    with pytest.raises(ValueError, match="not in the future"):
        billing.comp_student(billing_engine, uuid.uuid4(), date(2099, 12, 31))
    with pytest.raises(LookupError):                       # tomorrow on campus passes the date check
        billing.comp(billing_engine, email, date(2100, 1, 1))


def test_a_payout_handle_cannot_run_as_a_spreadsheet_formula() -> None:
    from datetime import datetime
    from studybuddy_server.billing import owed_csv
    row = {"referral_id": "r1", "referrer_email": "a@x.edu", "payout_handle": "=HYPERLINK(\"https://evil\")",
           "referred_email": "b@x.edu", "amount_cents": 1000, "status": "owed",
           "created_at": datetime(2026, 9, 14), "paid_at": None, "stage": 1, "kind": "cash"}
    line = owed_csv([row]).splitlines()[1]
    assert "'=HYPERLINK" in line and line.count("=HYPERLINK") == 1
    row["payout_handle"] = None
    assert owed_csv([row]).splitlines()[1].split(",")[2] == ""       # an absent handle stays blank


def test_a_payment_from_another_email_reaches_the_account_that_started_it(owner_engine, app_engine, billing_engine):
    """The trial's billing bug (2026-09-15): the student signed in with the
    school address and paid Stripe with the personal one, so the webhook
    matched nobody and the account stayed unpaid. The subscribe button now
    carries the account that pressed it, and the email is only a fallback."""
    sid = _student(owner_engine, "school@y.edu")
    code = billing.referral_code(app_engine, sid)
    link = billing.checkout_link("https://buy.stripe.com/x", sid, code)
    assert f"client_reference_id={sid.hex}_{code}" in link
    # Stripe sends back whatever the link carried, with the card's own email.
    out = billing.handle_event(billing_engine, _event("personal@gmail.com", code=f"{sid.hex}_{code}"),
                               "plink_first")
    assert out.kind == "activated" and out.student_id == sid
    assert _state(owner_engine, sid).state == "active"

    # The share link stays as it was: a code, no account, matched by email.
    assert billing.checkout_link("https://buy.stripe.com/x", sid, None) == f"https://buy.stripe.com/x?client_reference_id={sid.hex}"
    friend = _student(owner_engine, "friend@y.edu")
    out = billing.handle_event(billing_engine, _event("friend@y.edu", code=code), "plink_first")
    assert out.kind == "activated" and out.student_id == friend

    # An account id for nobody falls back to the email, and then to a hold.
    ghost = uuid.uuid4().hex
    out = billing.handle_event(billing_engine, _event("friend@y.edu", code=f"{ghost}_{code}"), "plink_first")
    assert out.kind == "activated" and out.student_id == friend
    out = billing.handle_event(billing_engine, _event("nobody@y.edu", code=f"{ghost}_{code}"), "plink_first")
    assert out.kind == "held"


def test_a_renewal_finds_the_account_by_its_stripe_customer(owner_engine, app_engine, billing_engine):
    """A renewal invoice carries no account reference and the card's own
    email, so a student who paid from another address would be held every
    month (2026-09-15). Stripe's customer id rides on the checkout and on
    every invoice: the first match writes it down, and renewals match on it."""
    tag = uuid.uuid4().hex[:8]
    sid = _student(owner_engine, f"school-{tag}@y.edu")
    out = billing.handle_event(billing_engine, _event("personal@gmail.com", code=sid.hex, customer="cus_1"),
                               "plink_first")
    assert out.kind == "activated" and _linked(owner_engine, "cus_1") == sid
    end = date.today() + timedelta(days=61)
    out = billing.handle_event(billing_engine, _invoice("personal@gmail.com", end, customer="cus_1"), "plink_first")
    assert out.kind == "activated" and out.student_id == sid and out.product == "renewal"
    assert _state(owner_engine, sid).expires_on == end + timedelta(days=billing.GRACE_DAYS)
    # A customer nobody knows falls back to the email, then to a hold that remembers the customer.
    other = _student(owner_engine, f"other-{tag}@y.edu")
    assert billing.handle_event(billing_engine, _invoice(f"other-{tag}@y.edu", end, customer="cus_2"), "plink_first").student_id == other
    assert _linked(owner_engine, "cus_2") == other
    assert billing.handle_event(billing_engine, _invoice(f"nobody-{tag}@y.edu", end, customer="cus_3"), "plink_first").kind == "held"
    with billing_engine.connect() as c:
        assert c.execute(text("SELECT customer FROM held_payments WHERE email = :e"), {"e": f"nobody-{tag}@y.edu"}).scalar_one() == "cus_3"
    # A customer already written down is not rewritten by a later payment naming someone else.
    billing.handle_event(billing_engine, _event(f"other-{tag}@y.edu", customer="cus_1"), "plink_first")
    assert _linked(owner_engine, "cus_1") == sid


def test_the_claim_command_hands_a_held_payment_to_a_named_account(owner_engine, billing_engine, capsys):
    """The trial's first payment: held under the Gmail on the card while the
    student signs in with the school address. Ari names the account; the
    held month lands there and the customer is linked, so the next renewal
    needs nobody."""
    from studybuddy_server import claim
    tag = uuid.uuid4().hex[:8]
    school, gmail = f"uri-{tag}@school.edu", f"uri-{tag}@gmail.com"
    sid = _student(owner_engine, school)
    # Held before the customer was kept; Stripe's resend of the same event fills it in.
    ev = _event(gmail)
    assert billing.handle_event(billing_engine, ev, "plink_first").kind == "held"
    ev["data"]["object"]["customer"] = "cus_u"
    assert billing.handle_event(billing_engine, ev, "plink_first").kind == "held"
    with billing_engine.connect() as c:
        assert c.execute(text("SELECT customer FROM held_payments WHERE lower(email) = :e"), {"e": gmail}).scalar_one() == "cus_u"
    assert claim.main([gmail, school], engine=billing_engine) == 0
    assert "claimed 1" in capsys.readouterr().out
    assert _state(owner_engine, sid) == ("active", date.today() + MONTH)
    assert _linked(owner_engine, "cus_u") == sid
    end = date.today() + timedelta(days=61)
    assert billing.handle_event(billing_engine, _invoice(gmail, end, customer="cus_u"), "plink_first").student_id == sid
    # Nothing held twice, and an account nobody has signed in with is an error, not a hold.
    assert claim.main([gmail, school], engine=billing_engine) == 0 and "claimed 0" in capsys.readouterr().out
    # A row claimed before its customer was known (the trial's, 2026-09-16): the
    # resend fills the customer in, and a second claim links it without paying twice.
    late = _event(gmail)
    late_sid = _student(owner_engine, f"late-{tag}@school.edu")
    assert billing.handle_event(billing_engine, late, "plink_first").kind == "held"
    assert billing.claim_held(billing_engine, late_sid, gmail) == 1
    late["data"]["object"]["customer"] = "cus_late"
    assert billing.handle_event(billing_engine, late, "plink_first").kind == "held"
    assert _linked(owner_engine, "cus_late") is None
    assert billing.claim_held(billing_engine, late_sid, gmail) == 0
    assert _linked(owner_engine, "cus_late") == late_sid
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM payments WHERE student_id = :s"), {"s": late_sid}).scalar_one() == 1
    assert claim.main([gmail, f"ghost-{tag}@school.edu"], engine=billing_engine) == 1


def test_the_reference_parses_into_an_account_and_a_code():
    sid = uuid.uuid4()
    assert billing.parse_reference(f"{sid.hex}_cabc123") == (sid, "cabc123")
    assert billing.parse_reference(sid.hex) == (sid, None)
    assert billing.parse_reference("cabc123") == (None, "cabc123")      # every link in the wild today
    assert billing.parse_reference("") == (None, None)
    assert billing.parse_reference(None) == (None, None)
    assert billing.parse_reference("not-a-uuid_cabc123") == (None, "not-a-uuid_cabc123")
    # The dot Stripe never delivered names no account: the email decides.
    assert billing.parse_reference(f"{sid.hex}.cabc123") == (None, f"{sid.hex}.cabc123")


def test_the_reference_is_one_stripe_keeps(owner_engine, app_engine):
    """Stripe silently drops a client_reference_id with anything but letters,
    digits, dashes and underscores (docs.stripe.com/payment-links/url-parameters).
    The dot the button used lost every account on 2026-09-29: the trial's
    payment was held under the card's email instead."""
    sid = _student(owner_engine, "ref@y.edu")
    link = billing.checkout_link("https://buy.stripe.com/x", sid, billing.referral_code(app_engine, sid))
    ref = link.split("client_reference_id=", 1)[1]
    assert re.fullmatch(r"[A-Za-z0-9_-]{1,200}", ref), ref
    assert billing.parse_reference(ref)[0] == sid


def test_a_comp_and_a_payment_record_the_paid_milestone(owner_engine, billing_engine, app_engine):
    from studybuddy_server import milestones
    email = f"paid-{uuid.uuid4().hex[:6]}@example.edu"
    sid = _student(owner_engine, email)
    assert billing.comp(billing_engine, email, date.today() + timedelta(days=35)).kind == "activated"
    assert list(milestones.reached(app_engine, sid)) == ["paid"]


def test_a_free_month_is_given_from_the_admin_page(owner_engine, app_engine, billing_engine, migrated_db):
    """Decision 2026-09-18: the comp command's door, as a form an admin can
    reach from a phone. A student who never signed in is refused with the
    address to send them; a second comp for the same month is one row."""
    from dataclasses import replace
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    settings = replace(_settings(migrated_db["app"]), admin_emails=(admin_email,))
    mate_email = f"mate{uuid.uuid4().hex[:6]}@mail.yu.edu"

    def make(email):
        deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                    verify=lambda c, u, e=email: auth.GoogleIdentity(uuid.uuid4().hex, e, "x"))
        cl = TestClient(create_app(deps), follow_redirects=False)
        cl.get("/auth/google")
        cl.get(f"/auth/google/callback?code=ok&state={cl.cookies.get('studybuddy_oauth_state')}")
        return cl
    student = make(f"s{uuid.uuid4().hex[:6]}@y.edu")
    assert student.get("/admin/comp").status_code == 403
    admin = make(admin_email)
    page = admin.get("/admin/comp")
    assert page.status_code == 200 and "Give a free month" in page.text and "name=email" in page.text
    csrf = auth.csrf_token("csrf-secret", admin.cookies.get(auth.COOKIE))
    assert admin.post("/admin/comp", data={"email": mate_email}).status_code == 403          # no csrf
    # Nobody has signed in as the teammate yet: refused, with where to send them.
    r = admin.post("/admin/comp", data={"csrf": csrf, "email": mate_email})
    assert r.status_code == 200 and f"no account has signed in as {mate_email}" in r.text and "sign in at http://testserver" in r.text
    # The teammate signs in (waitlist), then the comp activates them for a month.
    mate = make(mate_email)
    mate_id = auth.resolve(app_engine, mate.cookies.get(auth.COOKIE))
    r = admin.post("/admin/comp", data={"csrf": csrf, "email": f" {mate_email} "})
    until = billing.month_from()
    assert r.status_code == 200 and f"Activated: {mate_email} until {until:%-d %b %Y}." in r.text
    with owner_engine.begin() as c:
        state, expires = c.execute(text("SELECT state, expires_on FROM students WHERE id = :s"), {"s": mate_id}).one()
    assert (state, expires) == ("active", until)
    r = admin.post("/admin/comp", data={"csrf": csrf, "email": mate_email})
    assert "Already active" in r.text and "later expiry stands" in r.text
    assert "is not a date" in admin.post("/admin/comp", data={"csrf": csrf, "email": mate_email, "until": "soon"}).text
    assert "not in the future" in admin.post("/admin/comp", data={"csrf": csrf, "email": mate_email, "until": "2020-01-01"}).text


def test_one_promo_month_per_account_however_many_checkouts(owner_engine, app_engine, billing_engine):
    """Codex, 2026-09-24: Stripe's first-time rule is per Stripe customer, so a
    new checkout from another email was a second free month on the same
    account. A second promo month is refused; a paid month after one is not."""
    email = f"t{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email)
    assert billing.handle_event(billing_engine, _free(email, code=sid.hex), "plink_first").kind == "activated"
    first = _state(owner_engine, sid).expires_on
    again = billing.handle_event(billing_engine, _free("other@gmail.com", code=sid.hex, customer="cus_new"), "plink_first")
    assert again.kind == "duplicate" and _state(owner_engine, sid).expires_on == first
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM payments WHERE product = 'promo_month'")).scalar_one() == 1
    assert billing.handle_event(billing_engine, _event(email, code=sid.hex), "plink_first").kind == "activated"


def test_a_held_payment_is_claimed_once_even_after_the_account_is_deleted(owner_engine, billing_engine):
    """Codex, 2026-09-24: deleting the account cascaded its payments and set the
    hold's claimed_by to NULL, so signing in again claimed the same month again."""
    for event in (_free, _event):
        email = f"d{uuid.uuid4().hex[:6]}@y.edu"
        assert billing.handle_event(billing_engine, event(email), "plink_first").kind == "held"
        sid = _student(owner_engine, email)
        assert billing.claim_held(billing_engine, sid, email) == 1
        with owner_engine.begin() as c:
            c.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
        again = _student(owner_engine, email)
        assert billing.claim_held(billing_engine, again, email) == 0, event.__name__
        assert _state(owner_engine, again).state == "waitlist"


def test_a_redelivered_checkout_opens_nothing_after_the_account_is_deleted(owner_engine, billing_engine):
    """Codex, second pass 2026-09-24: the session's only record was the
    payments row, which the deletion cascaded, so Stripe redelivering the
    original event reopened a month on the new account. A consumed session
    stays consumed."""
    for event in (_free, _event):
        email = f"r{uuid.uuid4().hex[:6]}@y.edu"
        sid = _student(owner_engine, email)
        ev = event(email, code=sid.hex)
        assert billing.handle_event(billing_engine, ev, "plink_first").kind == "activated"
        with owner_engine.begin() as c:
            c.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
        again = _student(owner_engine, email)
        ev["data"]["object"]["client_reference_id"] = again.hex
        assert billing.handle_event(billing_engine, ev, "plink_first").kind == "duplicate", event.__name__
        assert _state(owner_engine, again).state == "waitlist"


def test_the_ledger_of_used_sessions_is_closed_to_the_app(app_engine):
    import sqlalchemy
    with pytest.raises(sqlalchemy.exc.ProgrammingError, match="permission denied"):
        with app_engine.connect() as c:
            c.execute(text("SELECT count(*) FROM consumed_sessions")).scalar()


def test_a_payment_written_during_the_deploy_is_ledgered_by_the_second_backfill(owner_engine, billing_engine):
    """Codex, third pass 2026-09-25: 0045's backfill read `payments` before it
    replaced record_payment, so a payment the old function wrote in between
    had no ledger row. 0046 backfills again once the new function is in place."""
    import importlib
    email = f"g{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email)
    session = "cs_" + uuid.uuid4().hex[:10]
    with owner_engine.begin() as c:     # the old function's write: a payment, no ledger row
        c.execute(text("INSERT INTO payments (student_id, session_id, amount_cents, product, expires_on) "
                       "VALUES (:s, :i, 1500, 'first_month', current_date + 34)"), {"s": sid, "i": session})
    mig = importlib.import_module("studybuddy_server.migrations.versions.0046_ledger_backfill_again")
    with owner_engine.begin() as c:
        c.execute(text(mig.SQL))
        c.execute(text(mig.SQL))        # idempotent
        assert c.execute(text("SELECT count(*) FROM consumed_sessions WHERE session_id = :i"),
                         {"i": session}).scalar_one() == 1
        c.execute(text("DELETE FROM students WHERE id = :s"), {"s": sid})
    again = _student(owner_engine, email)
    ev = _event(email, session=session, code=again.hex)
    assert billing.handle_event(billing_engine, ev, "plink_first").kind == "duplicate"


TRIAL = timedelta(days=billing.STRIPE_TRIAL_DAYS + billing.GRACE_DAYS)


def test_the_free_week_opens_once_and_the_first_charge_carries_it_on(owner_engine, app_engine, billing_engine):
    """Decision 2026-09-25: a card-first 7-day trial on the Payment Link.
    The $0 checkout opens the week (plus the card's grace); the first real
    charge is a subscription_cycle invoice and extends it like any renewal,
    and pays the referral the week carried; a second trial buys nothing."""
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    with owner_engine.begin() as c:     # a creator: a student referrer earns nothing from a payment (2026-11-14)
        c.execute(text("UPDATE students SET creator = true WHERE id = :s"), {"s": referrer})
    code = billing.referral_code(app_engine, referrer)
    email = f"t{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email)
    out = billing.handle_event(billing_engine, _trial(email, code=code), "plink_first")
    assert out.kind == "activated" and out.product == "trial"
    st = _state(owner_engine, sid)
    assert st.state == "active" and st.expires_on == date.today() + TRIAL
    assert billing.ledger(app_engine, referrer) == [], "nothing is paid for a free week"
    assert billing.handle_event(billing_engine, _trial(email, code=code), "plink_first").kind == "duplicate"
    assert _state(owner_engine, sid).expires_on == date.today() + TRIAL, "one free week per account"
    # The subscription's $0 first invoice is the trial's own: nothing.
    first = _invoice(email, date.today() + timedelta(days=7), reason="subscription_create", amount=0)
    assert billing.handle_event(billing_engine, first, "plink_first").kind == "ignored"
    end = date.today() + timedelta(days=38)
    out = billing.handle_event(billing_engine, _invoice(email, end), "plink_first")
    assert out.kind == "activated" and out.product == "renewal"
    assert _state(owner_engine, sid).expires_on == end + timedelta(days=billing.GRACE_DAYS)
    assert [r["amount_cents"] for r in billing.ledger(app_engine, referrer)] == [300], "the first charge pays it"


def test_a_free_month_code_on_the_trial_covers_the_first_invoice(owner_engine, app_engine, billing_engine):
    """With the trial on, a 100%-off code discounts the first invoice after
    the week, not the checkout: that $0 invoice is the free month, once per
    account, and pays no referral; the next paid one does."""
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    with owner_engine.begin() as c:     # a creator: a student referrer earns nothing from a payment (2026-11-14)
        c.execute(text("UPDATE students SET creator = true WHERE id = :s"), {"s": referrer})
    code = billing.referral_code(app_engine, referrer)
    email = f"p{uuid.uuid4().hex[:6]}@y.edu"
    sid = _student(owner_engine, email)
    billing.handle_event(billing_engine, _trial(email, code=code), "plink_first")
    end = date.today() + timedelta(days=38)
    free = _invoice(email, end, amount=0)
    free["data"]["object"].update({"subtotal": 1500, "total": 0, "total_discount_amounts": [{"amount": 1500}]})
    out = billing.handle_event(billing_engine, free, "plink_first")
    assert out.kind == "activated" and out.product == "promo_month"
    assert _state(owner_engine, sid).expires_on == end + timedelta(days=billing.GRACE_DAYS)
    assert billing.ledger(app_engine, referrer) == []
    again = _invoice(email, end + timedelta(days=30), amount=0)
    again["data"]["object"].update({"subtotal": 1500, "total": 0, "total_discount_amounts": [{"amount": 1500}]})
    assert billing.handle_event(billing_engine, again, "plink_first").kind == "duplicate", "one free month"
    part = _invoice(email, end + timedelta(days=30), amount=0)
    part["data"]["object"].update({"subtotal": 1500, "total": 0, "total_discount_amounts": [{"amount": 500}]})
    assert billing.handle_event(billing_engine, part, "plink_first").kind == "ignored"
    billing.handle_event(billing_engine, _invoice(email, end + timedelta(days=30)), "plink_first")
    assert [r["amount_cents"] for r in billing.ledger(app_engine, referrer)] == [300]


def test_a_held_free_week_is_claimed_as_the_week(owner_engine, billing_engine):
    email = f"h{uuid.uuid4().hex[:6]}@y.edu"
    assert billing.handle_event(billing_engine, _trial(email), "plink_first").kind == "held"
    sid = _student(owner_engine, email)
    assert billing.claim_held(billing_engine, sid, email) == 1
    assert _state(owner_engine, sid).expires_on == date.today() + TRIAL


def test_whoami_reports_the_week_it_just_opened(owner_engine, app_engine, billing_engine, migrated_db):
    """Live 2026-10-03: the first whoami said waitlist, because the week opened after it answered."""
    from studybuddy_server import tools
    _, sid = _signed_in(migrated_db, app_engine, billing_engine, f"w{uuid.uuid4().hex[:6]}@y.edu")
    assert _state(owner_engine, sid).state == "waitlist"
    assert tools.whoami(app_engine, sid)["account"] == "active"
    assert _state(owner_engine, sid).state == "active"


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")
