"""Referrals (decision 2026-09-29), through a StudyBuddy link that survives the no-card free trial. Since 2026-11-14
a student's months are earned by activated friends (test_activations.py), never by a friend's payment; a reward a
payment earned before then is still owed, given or refunded as before, and `_earned_before` makes one."""
import re
import uuid

from sqlalchemy import text

from studybuddy_server import auth, billing, onboarding
from tests.server.test_billing import _earned_before, _event, _link, _signed_in, _student


def _rows(owner_engine, referrer):
    with owner_engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "SELECT stage, amount_cents, status, kind FROM referrals WHERE student_id = :s ORDER BY stage, created_at"),
            {"s": referrer})]


def _pair(owner_engine, app_engine):
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    code = billing.referral_code(app_engine, referrer)
    email = f"f{uuid.uuid4().hex[:6]}@y.edu"
    return referrer, code, email, _student(owner_engine, email)


def _cash(owner_engine, referrer):
    """The referrer's rewards as cash, as one earned before 2026-11-08 is: 0166 only turns new rows into months."""
    with owner_engine.begin() as c:
        c.execute(text("UPDATE referrals SET kind = 'cash' WHERE student_id = :s"), {"s": referrer})


def test_every_reward_is_a_free_month_whatever_was_chosen(owner_engine, app_engine, billing_engine):
    """Decision 2026-11-08: no cash. A choice of cash saved before then, or sent now, earns a month."""
    referrer, code, email, _ = _pair(owner_engine, app_engine)
    billing.set_reward(app_engine, referrer, "cash")
    assert billing.reward(app_engine, referrer) == "month"
    with owner_engine.begin() as c:     # a choice saved before 0166
        c.execute(text("INSERT INTO student_facts (student_id, referral_reward) VALUES (:s, 'cash') "
                       "ON CONFLICT (student_id) DO UPDATE SET referral_reward = 'cash'"), {"s": referrer})
    assert billing.reward(app_engine, referrer) == "cash", "read as saved; 0166 turns any new cash row into a month"


def test_the_same_canvas_user_or_stripe_customer_earns_nothing(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    with owner_engine.begin() as c:
        for s in (referrer, friend):
            c.execute(text("INSERT INTO student_secrets (student_id, canvas_user_id) VALUES (:s, 4242)"), {"s": s})
    billing.handle_event(billing_engine, _event(email, code=code), "plink_first")
    assert _rows(owner_engine, referrer) == [], "one person, two Google accounts"
    referrer2, code2, email2, _ = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO stripe_customers (customer, student_id) VALUES (:c, :s)"), {"c": cus, "s": referrer2})
    billing.handle_event(billing_engine, _event(email2, code=code2, customer=cus), "plink_first")
    assert _rows(owner_engine, referrer2) == [], "the referrer paid for the friend"


def test_the_studybuddy_link_carries_the_referrer_through_the_free_trial(owner_engine, app_engine, billing_engine,
                                                                    migrated_db):
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    code = billing.referral_code(app_engine, referrer)
    assert billing.referral_link("http://testserver", code) == f"http://testserver/r/{code}"
    email = f"f{uuid.uuid4().hex[:6]}@y.edu"
    # A fresh browser: follow the link, then sign in as someone new.
    from tests.server.test_billing import _settings, LINK
    from studybuddy_server.app import Deps, create_app
    from fastapi.testclient import TestClient
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda c, uri: auth.GoogleIdentity(uuid.uuid4().hex, email, "F"))
    friend_client = TestClient(create_app(deps), follow_redirects=False)
    r = friend_client.get(f"/r/{code}")
    # Since 2026-11-17 the link opens a welcome page, and still remembers the code.
    assert r.status_code == 200 and "invited you to <span class=\"ser\">StudyBuddy</span>." in r.text and friend_client.cookies.get("studybuddy_ref") == code
    friend_client.get("/auth/google")
    friend_client.get(f"/auth/google/callback?code=ok&state={friend_client.cookies.get('studybuddy_oauth_state')}")
    friend = auth.resolve(app_engine, friend_client.cookies.get(auth.COOKIE))
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT referred_by FROM students WHERE id = :s"), {"s": friend}).scalar() == referrer
    _link(friend_client, app_engine)
    page = friend_client.get("/?tab=settings").text
    assert f"client_reference_id={friend.hex}'" in page or f"client_reference_id={friend.hex}\"" in page, \
        "the Subscribe button names the account and carries no one's code"
    # The first paid charge carries no code at all, and earns a student referrer nothing (decision 2026-11-14).
    billing.handle_event(billing_engine, _event(email, code=friend.hex), "plink_first")
    assert _rows(owner_engine, referrer) == []


def test_the_referrer_is_stored_once_never_for_oneself_and_never_after_paying(owner_engine, app_engine, billing_engine,
                                                                              migrated_db):
    a = _student(owner_engine, f"a{uuid.uuid4().hex[:6]}@y.edu")
    b = _student(owner_engine, f"b{uuid.uuid4().hex[:6]}@y.edu")
    me = _student(owner_engine, f"m{uuid.uuid4().hex[:6]}@y.edu")
    ca, cb, cme = (billing.referral_code(app_engine, s) for s in (a, b, me))
    assert billing.set_referrer(app_engine, me, cme) is False, "not oneself"
    assert billing.set_referrer(app_engine, me, "nobody") is False
    assert billing.set_referrer(app_engine, me, ca) is True
    assert billing.set_referrer(app_engine, me, cb) is False, "the first referrer stays"
    payer = _student(owner_engine, f"p{uuid.uuid4().hex[:6]}@y.edu")
    billing.handle_event(billing_engine, _event("x@y.edu", code=payer.hex), "plink_first")
    assert billing.set_referrer(app_engine, payer, ca) is False, "too late once they have paid"
    with owner_engine.connect() as c:
        got = dict(c.execute(text("SELECT id, referred_by FROM students WHERE id IN (:m, :p)"),
                             {"m": me, "p": payer}).all())
    assert got == {me: a, payer: None}


def test_a_refund_voids_what_is_owed_and_claws_back_what_was_paid(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first")
    _earned_before(owner_engine, referrer, friend)
    refund = {"type": "charge.refunded", "data": {"object": {
        "id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 1500, "currency": "usd",
        "customer": cus, "invoice": None}}}
    assert billing.handle_event(billing_engine, refund, "plink_first").kind == "refunded"
    assert _rows(owner_engine, referrer) == [(1, 1000, "void", "month")]
    # Cash paid out before the refund: a -$10 line, owed, so the next payout nets it.
    referrer2, code2, email2, friend2 = _pair(owner_engine, app_engine)
    cus2 = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email2, code=code2, customer=cus2), "plink_first")
    rid = _earned_before(owner_engine, referrer2, friend2, kind="cash")
    assert billing.mark_paid(billing_engine, rid)
    refund["data"]["object"].update({"id": "ch_" + uuid.uuid4().hex[:8], "customer": cus2})
    billing.handle_event(billing_engine, refund, "plink_first")
    billing.handle_event(billing_engine, refund, "plink_first")      # Stripe resends
    assert _rows(owner_engine, referrer2) == [(-1, -1000, "owed", "cash"), (1, 1000, "paid", "cash")]
    unknown = {"type": "charge.refunded", "data": {"object": {"refunded": True, "amount_refunded": 1500,
                                                              "currency": "usd", "customer": "cus_nobody"}}}
    assert billing.handle_event(billing_engine, unknown, "plink_first").kind == "ignored"


def test_the_earn_tab_lists_friends_masked_with_their_rewards(owner_engine, app_engine, billing_engine,
                                                              migrated_db):
    email = f"r{uuid.uuid4().hex[:6]}@y.edu"
    client, referrer = _signed_in(migrated_db, app_engine, billing_engine, email)
    _link(client, app_engine)
    code = billing.referral_code(app_engine, referrer)
    friend_email = f"fr{uuid.uuid4().hex[:6]}@mail.yu.edu"
    friend = _student(owner_engine, friend_email)
    assert billing.set_referrer(app_engine, friend, code)
    billing.handle_event(billing_engine, _event(friend_email, code=friend.hex), "plink_first")
    _earned_before(owner_engine, referrer, friend)
    whole = client.get("/?tab=earn").text
    assert "id=pg-earn class=pgin checked" in whole
    # Earn is its own tab (decision 2026-09-30), in the menu above Settings and nowhere else (decision 2026-10-02).
    tabs, menu = whole.split("<div class=tabs>")[1].split("</nav>")[0].split("<div class=menu>")
    assert "for=pg-earn" not in tabs
    assert menu.index("<label class=pgbtn for=pg-earn aria-current=page>") < menu.index("for=pg-settings") and "<span>Earn</span>" in menu
    assert whole.count("data-page=earn") == 1
    page = re.search(r"<section data-page=earn class='ph-no-capture setup' id=earn>.*?</section>", whole, re.S).group(0)
    assert "<div class=pagehead><h1>Earn</h1>" in page
    assert f"http://testserver/r/{code}" in page and "buy.stripe.com/test_abc?client_reference_id=" + code not in page
    assert friend_email not in page and f"{friend_email[0]}•••@mail.yu.edu" in page
    assert onboarding.FRIEND_TERMS in page and "a free month owed" in page and "payment" not in page
    assert "name=reward" not in page and "<form" not in page, "a month is paid to nobody, so no handle is asked"
    # Cash owed from before 2026-11-08 still asks where to pay it: one form, one Save.
    _cash(owner_engine, referrer)
    page = client.get("/?tab=earn").text
    assert "$10 owed" in page and page.count("<form method=post action='/settings/earn'>") == 1
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post("/settings/earn", data={"handle": "@ref", "csrf": csrf}).status_code == 303
    assert billing.payout_handle(app_engine, referrer) == "@ref"
    assert client.post("/settings/earn", data={"handle": "@x"}).status_code == 403
    assert billing.payout_handle(app_engine, referrer) == "@ref"


def test_the_admin_page_shows_the_stage_and_the_kind(owner_engine, app_engine, billing_engine):
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    _earned_before(owner_engine, referrer, friend)
    row = next(r for r in billing.owed_referrals(billing_engine) if r["referred_email"] == email)
    assert row["stage"] == 1 and row["kind"] == "month" and row["status"] == "owed"
    assert "free month" in billing.owed_csv([row]) and ",1," in billing.owed_csv([row])


def test_the_migration_goes_down_and_back_up(pg_cluster):
    """0054 on a database of its own: down to 0053 and up again, with a
    two-stage ledger in between, so the downgrade's clean-up really runs."""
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
    owner = create_engine(url)
    with owner.begin() as c:
        a, b = (c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, :e) RETURNING id"),
                          {"g": uuid.uuid4().hex, "e": f"{uuid.uuid4().hex[:6]}@y.edu"}).scalar_one() for _ in range(2))
        for stage, sess in ((1, "cs_1"), (3, "in_3"), (-1, "refund:ch")):
            c.execute(text("INSERT INTO referrals (student_id, referred_student_id, session_id, stage) VALUES (:a, :b, :s, :t)"),
                      {"a": a, "b": b, "s": sess, "t": stage})
    cfg = Config()
    cfg.set_main_option("script_location", str(db.MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", url)
    command.downgrade(cfg, "0053")
    with owner.connect() as c:
        assert c.execute(text("SELECT count(*) FROM referrals")).scalar() == 1
        assert c.execute(text("SELECT has_function_privilege('studybuddy_billing', "
                              "'record_payment(uuid,text,integer,text,date,text)', 'EXECUTE')")).scalar()
    command.upgrade(cfg, "head")
    with owner.connect() as c:
        assert c.execute(text("SELECT stage FROM referrals")).scalar() == 1
    owner.dispose()


def test_one_refund_voids_one_reward_and_a_resend_voids_nothing_more(owner_engine, app_engine, billing_engine):
    """A refund is one charge: it voids the latest owed reward only, and Stripe
    resending the same refund changes nothing."""
    referrer, code, email, friend = _pair(owner_engine, app_engine)
    cus = "cus_" + uuid.uuid4().hex[:10]
    billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first")
    for stage in (1, 3):
        _earned_before(owner_engine, referrer, friend, stage=stage)
    refund = {"type": "charge.refunded", "data": {"object": {
        "id": "ch_" + uuid.uuid4().hex[:8], "refunded": True, "amount_refunded": 1500, "currency": "usd",
        "customer": cus}}}
    billing.handle_event(billing_engine, refund, "plink_first")
    billing.handle_event(billing_engine, refund, "plink_first")
    assert _rows(owner_engine, referrer) == [(1, 1000, "owed", "month"), (3, 1000, "void", "month")]


def test_a_held_payment_from_the_referrers_own_stripe_customer_earns_nothing(owner_engine, app_engine,
                                                                            billing_engine):
    # The held path is the same door: a card the referrer paid with, under an
    # address nobody had yet, claimed at the friend's sign-in, earns nothing.
    # The card is held first and matched to the referrer later (a second
    # checkout of theirs), so at the claim it is already the referrer's.
    referrer = _student(owner_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    code = billing.referral_code(app_engine, referrer)
    cus = "cus_" + uuid.uuid4().hex[:10]
    email = f"f{uuid.uuid4().hex[:6]}@y.edu"
    assert billing.handle_event(billing_engine, _event(email, code=code, customer=cus), "plink_first").kind == "held"
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO stripe_customers (customer, student_id) VALUES (:c, :s)"), {"c": cus, "s": referrer})
    friend = _student(owner_engine, email)
    assert billing.claim_held(billing_engine, friend, email) == 1
    assert _rows(owner_engine, referrer) == [], "the referrer paid for the friend"


def test_the_inbox_tells_the_referrer_when_a_friend_joins_and_what_each_reward_was(owner_engine, app_engine,
                                                                                  billing_engine, migrated_db):
    """Decision 2026-09-30: lines From StudyBuddy, worked out from the friends Earn already lists, so each is masked,
    each has Done, and none is stored. Since 2026-11-14 a month comes from the third activated friend; a month a
    payment earned before then is still announced as it was."""
    client, referrer = _signed_in(migrated_db, app_engine, billing_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    _link(client, app_engine)
    inbox = lambda: client.get("/?tab=inbox").text     # noqa: E731
    assert "with your link" not in inbox() and "name=key value='ref:" not in inbox()
    friend_email = f"fr{uuid.uuid4().hex[:6]}@mail.yu.edu"
    friend = _student(owner_engine, friend_email)
    assert billing.set_referrer(app_engine, friend, billing.referral_code(app_engine, referrer))
    mask = f"{friend_email[0]}•••@mail.yu.edu"
    page = inbox()
    assert f"<b>{mask}</b> signed up with your link. Once 3 friends start using StudyBuddy, it is free for good." in page
    assert friend_email not in page and str(friend) not in page and friend.hex not in page   # masked, and no id either
    billing.handle_event(billing_engine, _event(friend_email, code=friend.hex), "plink_first")
    assert "You earned" not in inbox(), "a payment earns a student nothing now"
    _earned_before(owner_engine, referrer, friend, stage=1)
    page = inbox()
    assert "signed up with your link" not in page, "the first line goes by itself once the friend pays"
    assert f"<b>{mask}</b> started paying. You earned a free month: <label class=golab for=pg-earn>Earn</label>." in page
    # Done hides it, and only it.
    key = re.search(r"name=key value='(ref:[A-Za-z0-9._-]+)'", page).group(1)
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post("/inbox/done", data={"csrf": csrf, "key": key}).status_code == 303
    assert "started paying" not in inbox()
    _earned_before(owner_engine, referrer, friend, stage=3)
    page = inbox()
    assert f"<b>{mask}</b> made a third payment. You earned a free month: <label class=golab for=pg-earn>Earn</label>." in page
    assert "started paying" not in page, "the line marked Done stays done"
    _earned_before(owner_engine, referrer, friend, stage=0)
    # Codex pass 10: free for good is said only once the unlock is applied; until then, tonight.
    page = inbox()
    assert (f"<b>{mask}</b> is your third friend using StudyBuddy. StudyBuddy unlocks for good tonight: "
            "<label class=golab for=pg-earn>Earn</label>.") in page and "StudyBuddy is free for good" not in page
    with owner_engine.begin() as c:
        # What the unlock does (give_activation_months): the account open, with no end date.
        c.execute(text("UPDATE students SET unlocked_at = now(), state = 'active' WHERE id = :s"), {"s": referrer})
    assert (f"<b>{mask}</b> is your third friend using StudyBuddy. StudyBuddy is free for good: "
            "<label class=golab for=pg-earn>Earn</label>.") in inbox()


def test_a_friend_who_earns_the_referrer_nothing_is_not_announced_as_paying(owner_engine, app_engine, billing_engine,
                                                                           migrated_db):
    """A refunded first charge voids its reward: the Inbox does not say it was earned."""
    client, referrer = _signed_in(migrated_db, app_engine, billing_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    _link(client, app_engine)
    friend_email = f"fr{uuid.uuid4().hex[:6]}@mail.yu.edu"
    friend = _student(owner_engine, friend_email)
    assert billing.set_referrer(app_engine, friend, billing.referral_code(app_engine, referrer))
    billing.handle_event(billing_engine, _event(friend_email, code=friend.hex), "plink_first")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE referrals SET status = 'void', voided_at = now() WHERE student_id = :s"), {"s": referrer})
    page = client.get("/?tab=inbox").text
    assert "You earned" not in page and "signed up with your link" not in page


def test_a_free_month_is_counted_as_a_month_and_given_not_paid(owner_engine, app_engine, billing_engine, migrated_db):
    """Decision 2026-09-30: a free month is not $10. Earn, the admin page and
    the monthly reminder count it as a month, and once Ari gives it, it is given."""
    from dataclasses import replace
    from studybuddy_server.app import Deps, create_app
    from fastapi.testclient import TestClient
    from tests.server.test_billing import LINK, _settings
    client, referrer = _signed_in(migrated_db, app_engine, billing_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    _link(client, app_engine)
    billing.set_reward(app_engine, referrer, "month")
    friend_email = f"fr{uuid.uuid4().hex[:6]}@mail.yu.edu"
    friend = _student(owner_engine, friend_email)
    assert billing.set_referrer(app_engine, friend, billing.referral_code(app_engine, referrer))
    cents0, months0, _ = billing.owed_summary(billing_engine)
    _earned_before(owner_engine, referrer, friend, stage=0)        # a month three activated friends earned
    cents1, months1, _ = billing.owed_summary(billing_engine)
    assert (cents1, months1) == (cents0, months0 + 1)
    page = client.get("/?tab=earn").text
    assert "it is free for good. Free months: 1 owed, 0 given.</p>" in page and "a free month owed" in page
    # The admin page: no dollar figure on a month, and it is given, not paid.
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    deps = Deps(settings=replace(_settings(migrated_db["app"]), admin_emails=(admin_email,)), engine=app_engine,
                billing=billing_engine, **LINK, verify=lambda c, u: auth.GoogleIdentity(uuid.uuid4().hex, admin_email, "x"))
    admin = TestClient(create_app(deps), follow_redirects=False)
    admin.get("/auth/google")
    admin.get(f"/auth/google/callback?code=ok&state={admin.cookies.get('studybuddy_oauth_state')}")
    listing = admin.get("/admin/referrals").text
    assert "<td>free month</td>" in listing and "free month $" not in listing and "<button>Mark given</button>" in listing
    with owner_engine.connect() as c:
        rid = c.execute(text("SELECT id FROM referrals WHERE student_id = :s"), {"s": referrer}).scalar_one()
    assert billing.mark_paid(billing_engine, rid)
    page = client.get("/?tab=earn").text
    assert "Free months: 0 owed, 1 given.</p>" in page and "a free month given" in page and "a free month paid" not in page


def test_nothing_earned_says_no_sums(owner_engine, app_engine, billing_engine, migrated_db):
    client, _ = _signed_in(migrated_db, app_engine, billing_engine, f"r{uuid.uuid4().hex[:6]}@y.edu")
    _link(client, app_engine)
    page = client.get("/?tab=earn").text
    assert "it is free for good.</p>" in page and "Cash owed" not in page
    assert "Free months" not in page


def test_a_creator_with_no_canvas_account_reaches_their_link_at_earn(owner_engine, app_engine, billing_engine,
                                                                     migrated_db):
    """Decision 2026-10-01, a creator who is not a student can hold a referral link: home is the wizard for
    an account with no Canvas link, so Earn is also a page at its own address, which the gate lets through."""
    client, creator = _signed_in(migrated_db, app_engine, billing_engine, f"c{uuid.uuid4().hex[:6]}@gmail.com")
    assert client.get("/").headers["location"] == "/onboarding"
    code = billing.referral_code(app_engine, creator)
    r = client.get("/earn")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    page = r.text
    assert "<h1>Earn</h1>" in page and f"http://testserver/r/{code}" in page
    # The marketing site's look, not the dashboard's (Ari, 2026-10-01): its stylesheet and Earn's own, and no studybuddy.css.
    assert "/static/site.css?v=" in page and "/static/earn.css?v=" in page and "/static/earn.js?v=" in page
    assert "studybuddy.css" not in page and "studybuddy.js" not in page and "<style" not in page and " style=" not in page
    assert "No friends yet." in page and "name=reward" not in page
    # A way back in the bar (Ari, 2026-10-01). /about redirects home, so the link goes to /,
    # which for this account is the wizard.
    assert "<div class=nav-cta><a href='/'><span aria-hidden=true>←</span> Back to StudyBuddy</a></div>" in page
    about = client.get("/about")
    assert about.status_code == 301 and about.headers["location"] == "/"
    # Nothing owed, nothing to be paid to: no form. A Save still comes back here, not to a dashboard this
    # account cannot open.
    assert "<form method=post action='/settings/earn'>" not in page
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    r = client.post("/settings/earn", data={"handle": "@creator", "csrf": csrf, "back": "earn"})
    assert r.status_code == 303 and r.headers["location"] == "/earn?saved=1"
    assert billing.payout_handle(app_engine, creator) == "@creator"
    # A friend who signs up with the link is listed, masked, as on the tab.
    friend_email = f"fr{uuid.uuid4().hex[:6]}@mail.yu.edu"
    assert billing.set_referrer(app_engine, _student(owner_engine, friend_email), code)
    page = client.get("/earn").text
    assert friend_email not in page and f"{friend_email[0]}•••@mail.yu.edu" in page
    client.cookies.clear()
    assert client.get("/earn").status_code == 200 and code not in client.get("/earn").text


def test_earn_is_a_public_page_that_says_what_a_referral_pays(app_engine, billing_engine, migrated_db):
    """Ari, 2026-10-01: Earn is on the marketing site. Signed out it says what a friend's payments earn and
    offers one button; it shows nobody's link and holds no form."""
    from fastapi.testclient import TestClient

    from studybuddy_server.app import Deps, create_app
    from tests.server.test_billing import LINK, _settings
    from tests.server.test_perf import _counted
    deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "x@gmail.com", "U"))
    client = TestClient(create_app(deps), follow_redirects=False)
    r = client.get("/earn")
    assert r.status_code == 200
    page = r.text
    assert "<h1>Bring 3 friends. StudyBuddy is free for good.</h1>" in page and onboarding.FRIEND_TERMS in page
    assert "$10" not in page and "Referring yourself earns nothing." in page
    assert "<a class='btn btn-light' href='/earn/signin'>Sign in with Google to get your link</a>" in page
    assert "<div class=nav-cta><a href='/'><span aria-hidden=true>←</span> Back to StudyBuddy</a><a href='/earn/signin'>" in page
    assert "/static/site.css?v=" in page and "/static/earn.css?v=" in page and "studybuddy.css" not in page
    assert "<form" not in page and "/r/c" not in page and "<style" not in page and " style=" not in page
    assert _counted(app_engine, lambda: client.get("/earn")) == 0          # nobody's page: nothing is read
    for name, media in (("earn.css", "text/css"), ("earn.js", "text/javascript")):   # the policy allows nothing inline
        got = client.get(re.search(rf"/static/{name}\?v=[0-9a-f]+", page).group())
        assert got.status_code == 200 and got.headers["content-type"].startswith(media), name
    # With billing off there is no link to hand out, so there is no page either.
    off = TestClient(create_app(Deps(settings=_settings(migrated_db["app"]), engine=app_engine, **LINK,
                                     verify=deps.verify)), follow_redirects=False)
    assert off.get("/earn").headers["location"] == "/" and off.get("/earn/signin").headers["location"] == "/"


def test_signing_in_from_earn_comes_back_to_earn_and_from_nowhere_else(app_engine, billing_engine, migrated_db):
    """A creator has no Canvas link, so home is the wizard: the button on Earn has to land them on their
    link. One exact address is honoured after sign-in, never a prefix of it or another site's."""
    from fastapi.testclient import TestClient

    from studybuddy_server.app import Deps, create_app
    from tests.server.test_billing import LINK, _settings

    def fresh():
        deps = Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine, **LINK,
                    verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, f"e{uuid.uuid4().hex[:6]}@gmail.com", "U"))
        return TestClient(create_app(deps), follow_redirects=False)

    def back(c):
        c.get("/auth/google")
        return c.get(f"/auth/google/callback?code=ok&state={c.cookies.get('studybuddy_oauth_state')}").headers["location"]
    c = fresh()
    r = c.get("/earn/signin")
    assert r.status_code == 303 and r.headers["location"] == "/auth/google"
    assert "studybuddy_after_login=" in r.headers["set-cookie"] and "httponly" in r.headers["set-cookie"].lower()
    assert back(c) == "/earn"
    assert c.get("/earn").status_code == 200 and "/r/c" in c.get("/earn").text
    assert c.get("/earn/signin").headers["location"] == "/earn"            # signed in already: straight there
    assert back(fresh()) == "/"                                            # an ordinary sign-in is as it was
    for forged in ("https://evil.example/earn", "http://testserver/earn?next=//evil.example",
                   "http://testserver/earnings", "/earn"):
        c = fresh()
        c.cookies.set("studybuddy_after_login", forged)
        assert back(c) == "/", forged


def test_the_payout_box_shows_only_while_cash_is_owed() -> None:
    """A free month is paid to nobody (decision 2026-11-08: the only reward), so the handle is asked for only
    while cash earned before then is still owed."""
    from types import SimpleNamespace

    from studybuddy_server import onboarding
    v = SimpleNamespace(reward="month", friends=[], owed=0, paid=0, owed_months=1, given_months=0,
                        referral="http://testserver/r/abc", hidden="", payout="@me", creator=False)
    block = onboarding.referrals_block(v)
    assert "name=handle" not in block and "Free months: 1 owed, 0 given." in block and "Cash owed" not in block
    v.owed = 1000
    block = onboarding.referrals_block(v)
    assert "Cash owed $10, paid $0." in block and "<div class=payout><input name=handle" in block
    assert "value='@me'" in block and "name=reward" not in block
