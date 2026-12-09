"""StudyBuddy was $4.99 a month after a 7-day free trial (decision 2026-11-08); since 2026-11-16 it is free, 7 days then
three friends, and the Subscribe buttons come back only with STUDYBUDDY_PAYWALL=on. The copy gives
the rule whatever the configuration; billing itself (checkout, expiry, purge, Earn) is on only while the
Payment Link is set. Every account from before billing came back is comped for good (0166)."""
from __future__ import annotations

import dataclasses
import importlib
import uuid
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import auth, billing, legal, nightly, onboarding, site
from studybuddy_server.app import Deps, create_app

FREE = ("$4.99", "$7.99", "free community", "10 days", "$15", "$10")   # every older price


def _client(app_engine, billing_engine, migrated_db, link: bool) -> TestClient:
    from tests.server.test_billing import LINK, _settings
    settings = _settings(migrated_db["app"])
    if not link:   # the production shape until Ari sets the link
        settings = dataclasses.replace(settings, payment_link="", payment_link_id="", billing_portal="")
    deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "x@mail.yu.edu", "U"))
    return TestClient(create_app(deps), follow_redirects=False)


def test_the_signup_page_gives_the_price_and_the_trial():
    page = onboarding.signup("https://studybuddy.test")
    # Extension first since 2026-11-27: no price line; still no friends or trial wording.
    assert "Start StudyBuddy" in page and "3 friends" not in page
    assert not any(p in page for p in FREE)


def test_the_terms_say_studybuddy_is_free():
    terms = legal.terms_html("help@studybuddy.test")    # totally free, no friends (decision 2026-11-21)
    assert "StudyBuddy is free, with no end date" in terms and "<h2>Referrals</h2>" not in terms
    assert "No refunds" in terms
    assert not any(p in terms for p in FREE)


def test_llms_txt_gives_the_price():
    out = site.llms("https://app.studybuddy.example")
    assert "[Sign up]" in out and ": free;" in out and "friends" not in out and "Muse (free)" in out   # Ari, 2026-11-22
    assert not any(p in out for p in FREE)


def test_with_billing_off_earn_is_paused_and_nothing_is_sold(app_engine, billing_engine, migrated_db):
    client = _client(app_engine, billing_engine, migrated_db, link=False)
    r = client.get("/earn")
    assert r.status_code == 200 and "<h1>Referrals are paused.</h1>" in r.text and "/earn/signin" not in r.text
    assert client.get("/earn/signin").headers["location"] == "/earn"
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    for path in ("/onboarding", "/?tab=settings", "/start"):
        page = client.get(path, follow_redirects=True).text
        assert "buy.stripe.com" not in page and "Subscribe," not in page, path
        assert "pg-earn" not in page and "href='/?tab=earn'" not in page, path


def _student(c, state: str, expires: date | None) -> uuid.UUID:
    return c.execute(text("INSERT INTO students (google_sub, email, state, expires_on) VALUES (:g, :e, :st, :x) "
                          "RETURNING id"), {"g": uuid.uuid4().hex, "e": f"{uuid.uuid4().hex[:8]}@x.edu",
                                            "st": state, "x": expires}).scalar_one()


def test_the_migration_comps_every_account_so_the_sweep_ends_none(owner_engine, billing_engine):
    """0085 reopened expired accounts but kept their dates: with billing back on, the sweep would have expired
    them and, for a date over thirty days back, purged them in the same night. 0166 makes them founding
    members, and retires the follow gate."""
    mig = importlib.import_module("studybuddy_server.migrations.versions.0166_studybuddy_is_paid")
    with owner_engine.begin() as c:
        ids = {state: _student(c, state, date(2026, 9, 20)) for state in ("waitlist", "active", "expired")}
        ids["unfollowed"] = _student(c, "unfollowed", None)
        ids["deleted"] = _student(c, "deleted", date(2026, 9, 20))
        c.execute(text(mig.COMP))
    billing.expire_and_purge(billing_engine, date(2026, 11, 20))
    with owner_engine.connect() as c:
        got = {k: tuple(c.execute(text("SELECT state, expires_on, founding FROM students WHERE id = :s"),
                                  {"s": v}).one()) for k, v in ids.items()}
        comps = c.execute(text("SELECT count(*) FROM payments WHERE student_id = ANY(:i) AND product = 'comp' "
                               "AND amount_cents = 0"), {"i": list(ids.values())}).scalar_one()
    founder = ("active", None, True)
    assert got == {"waitlist": founder, "active": founder, "expired": founder, "unfollowed": founder,
                   "deleted": ("deleted", date(2026, 9, 20), False)}
    assert comps == 4, "a $0 comp each, so MRR counts a founder as comped until a real charge follows"


def test_a_founder_whose_old_subscription_renews_and_stops_never_runs_out(owner_engine, billing_engine):
    """Codex P1: a founder may still hold a Stripe subscription. A renewal dates their account again; when the
    subscription stops, the date passes, and a founder must still be neither expired nor purged."""
    from datetime import timedelta
    from tests.server.test_billing import _invoice
    email = f"{uuid.uuid4().hex[:8]}@y.edu"
    with owner_engine.begin() as c:
        sid = _student(c, "active", None)
        c.execute(text("UPDATE students SET email = :e, founding = true WHERE id = :s"), {"e": email, "s": sid})
    billing.handle_event(billing_engine, _invoice(email, date.today() + timedelta(days=20)), "plink_first")
    with owner_engine.connect() as c:
        ends = c.execute(text("SELECT expires_on FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    assert ends is not None, "the renewal dated the account, as for anyone"
    billing.expire_and_purge(billing_engine, ends + timedelta(days=60))
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar_one() == "active"


def test_with_billing_off_no_account_runs_out_and_with_it_on_the_sweep_is_back(app_engine, billing_engine,
                                                                                owner_engine):
    with owner_engine.begin() as c:
        sid = _student(c, "active", date(2026, 9, 30))

    def state() -> str:
        with owner_engine.connect() as c:
            return c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar_one()
    nightly.run_all(app_engine, None, None, today=date(2026, 10, 3), billing_db=billing_engine, paywall=False)
    assert state() == "active"
    nightly.run_all(app_engine, None, None, today=date(2026, 10, 3), billing_db=billing_engine, paywall=True)
    assert state() == "expired"


def test_a_founding_member_is_told_they_are_free_and_sold_nothing(app_engine, billing_engine, migrated_db,
                                                                  owner_engine):
    from tests.server.test_billing import _link
    client = _client(app_engine, billing_engine, migrated_db, link=True)
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    _link(client, app_engine)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'active', expires_on = NULL, founding = true WHERE id = :s"),
                  {"s": sid})
    page = client.get("/?tab=settings", follow_redirects=True).text
    assert "StudyBuddy: free for good, as a founding member." in page
    assert "Subscribe," not in page and "cancel your subscription" not in page and "To cancel" not in page
    # Codex P2: a founder who once paid may still be subscribed in Stripe, so the way to cancel stays.
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO payments (student_id, session_id, amount_cents, product, expires_on) "
                       "VALUES (:s, :x, 1500, 'renewal', DATE '2026-10-01')"), {"s": sid, "x": uuid.uuid4().hex})
    page = client.get("/?tab=settings", follow_redirects=True).text
    assert "StudyBuddy: free for good, as a founding member." in page and "Manage or cancel your subscription" in page
