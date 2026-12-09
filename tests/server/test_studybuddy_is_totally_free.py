"""StudyBuddy is totally free (decision 2026-11-21): with STUDYBUDDY_REFERRALS off nobody's week runs out, every account
locked by the old wall is reopened by the night, and an account the admin ended with End access stays ended."""
import json
import re
import uuid
from datetime import date

from sqlalchemy import text

from studybuddy_server import billing
from tests.server.test_dashboard import client  # noqa: F401


def _student(owner_engine, state: str, expires: str | None, ended: bool = False) -> uuid.UUID:
    with owner_engine.begin() as c:
        sid = c.execute(text("INSERT INTO students (google_sub, email, state) VALUES (:g, :e, :st) RETURNING id"),
                        {"g": uuid.uuid4().hex, "e": f"f{uuid.uuid4().hex[:6]}@y.edu", "st": state}).scalar_one()
        c.execute(text("UPDATE students SET expires_on = :x, access_ended = :a WHERE id = :s"),
                  {"x": expires, "a": ended, "s": sid})
    return sid


def _state(owner_engine, sid) -> str | None:
    with owner_engine.connect() as c:
        return c.execute(text("SELECT state FROM students WHERE id = :s"), {"s": sid}).scalar()


def test_with_referrals_off_no_week_runs_out_and_locked_accounts_reopen(owner_engine, billing_engine):
    today = date(2026, 12, 1)
    lapsing = _student(owner_engine, "active", "2026-11-30")
    locked = _student(owner_engine, "expired", "2026-10-15")       # long enough ago that the purge would take it
    ended = _student(owner_engine, "expired", "2026-11-20", ended=True)
    expired, _ = billing.expire_and_purge(billing_engine, today, referrals=False)
    assert expired == 0
    assert _state(owner_engine, lapsing) == "active", "the week ending no longer locks anyone"
    assert _state(owner_engine, locked) == "active", "an account the wall locked is open again, not purged"
    assert _state(owner_engine, ended) == "expired", "the admin's End access stays"
    billing.expire_and_purge(billing_engine, today, referrals=False)
    assert _state(owner_engine, locked) == "active", "a second night changes nothing"


def test_with_referrals_on_the_wall_still_works(owner_engine, billing_engine):
    """The way back stays tested: the flag on, the week ends as before."""
    lapsing = _student(owner_engine, "active", "2026-11-30")
    billing.expire_and_purge(billing_engine, date(2026, 12, 1), referrals=True)
    assert _state(owner_engine, lapsing) == "expired"


# The done check (decision 2026-11-21): with the flag off nothing a student or their agent reads names the friends
# rule, a free week or a price.
FRIENDS_WORDING = re.compile(r"3 friends|three friends|7 days|free week|free trial|free for good once|share_lines|"
                             r"week_ends|\$4\.99|Subscribe", re.I)


def test_with_referrals_off_no_page_names_friends_or_a_week(client):  # noqa: F811
    for path in ("/", "/how-it-works", "/about", "/terms", "/vs/aiapply", "/canvas-ai-for-students",
                 "/canvas-ai-for-students.md", "/index.md", "/setup.md", "/muse.md", "/llms.txt", "/connector",
                 "/signup", "/earn"):
        r = client.get(path, follow_redirects=True)
        assert r.status_code == 200, path
        assert not FRIENDS_WORDING.search(r.text), (path, FRIENDS_WORDING.search(r.text).group(0))
    r = client.get("/r/cabc123")
    assert r.status_code == 303 and r.headers["location"] == "/", "an invite opens the plain landing page"
    assert client.cookies.get("studybuddy_ref") == "cabc123", "and still remembers who sent it"


def test_with_referrals_off_whoami_and_the_locked_connector_name_no_friends(owner_engine, app_engine, client):  # noqa: F811
    from studybuddy_server import mcp, tools
    assert tools.REFERRALS is False, "the app built with the flag unset"
    sid = _student(owner_engine, "active", "2026-11-22")
    got = tools.whoami(app_engine, sid)
    assert "friends" not in got and not FRIENDS_WORDING.search(json.dumps(got)), json.dumps(got)[:400]
    locked = mcp.locked_text(app_engine, _student(owner_engine, "expired", "2026-11-10"))
    assert not FRIENDS_WORDING.search(locked) and "/r/" not in locked


def test_with_referrals_off_a_signed_in_student_sees_no_friends_or_week(client):  # noqa: F811
    from tests.server.test_dashboard import _sign_in
    _sign_in(client)
    for path in ("/", "/onboarding", "/earn", "/connections"):
        r = client.get(path, follow_redirects=True)
        assert r.status_code == 200, path
        assert not FRIENDS_WORDING.search(r.text), (path, FRIENDS_WORDING.search(r.text).group(0))


def _free_student(migrated_db, app_engine, billing_engine, paywall: bool = False):
    """A signed-in student, setup done, on the production shape: the Payment Link set, no Subscribe, no referrals."""
    import dataclasses

    from fastapi.testclient import TestClient

    from studybuddy_server import auth, calls
    from studybuddy_server.app import Deps, create_app
    from tests.server.test_billing import LINK, _link, _settings
    from tests.server.test_dashboard import _past_setup
    deps = Deps(settings=dataclasses.replace(_settings(migrated_db["app"]), paywall=paywall, referrals=False),
                engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, f"t{uuid.uuid4().hex[:6]}@y.edu", "T"))
    cl = TestClient(create_app(deps), follow_redirects=False)
    cl.get("/auth/google")
    cl.get(f"/auth/google/callback?code=ok&state={cl.cookies.get('studybuddy_oauth_state')}")
    sid = auth.resolve(app_engine, cl.cookies.get(auth.COOKIE))
    _link(cl, app_engine)
    _past_setup(app_engine, sid)
    calls.record(app_engine, sid, "whoami", {}, None, {"name": "Claude"})
    assert billing.open_week(billing_engine, sid, date.today()), "the agent's first call opens the week"
    return cl, sid


def _sees_no_wall(client, app_engine, sid):
    from studybuddy_server import tools
    for path in ("/", "/connections", "/earn"):
        r = client.get(path, follow_redirects=True)
        assert r.status_code == 200, path
        hit = FRIENDS_WORDING.search(r.text) or re.search(r"To cancel|Manage or cancel|free trial|/r/c", r.text)
        assert not hit, (path, hit.group(0))
    got = json.dumps(tools.whoami(app_engine, sid))
    assert '"friends"' not in got and not FRIENDS_WORDING.search(got)


def test_with_referrals_off_a_student_mid_week_sees_no_week(migrated_db, app_engine, billing_engine):
    client, sid = _free_student(migrated_db, app_engine, billing_engine)
    _sees_no_wall(client, app_engine, sid)


def test_with_referrals_off_an_active_account_past_its_date_sees_no_week(owner_engine, migrated_db, app_engine,
                                                                         billing_engine):
    client, sid = _free_student(migrated_db, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET expires_on = current_date - 3 WHERE id = :s"), {"s": sid})
    _sees_no_wall(client, app_engine, sid)


def test_with_referrals_off_a_reopened_account_is_free_with_nothing_to_cancel(owner_engine, migrated_db, app_engine,
                                                                              billing_engine):
    client, sid = _free_student(migrated_db, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', expires_on = current_date - 3 WHERE id = :s"), {"s": sid})
    billing.expire_and_purge(billing_engine, date.today(), referrals=False)
    assert _state(owner_engine, sid) == "active"
    _sees_no_wall(client, app_engine, sid)
    pages = [client.get(p, follow_redirects=True).text for p in ("/", "/connections")]
    assert any(re.search(r"StudyBuddy: free\b", t) for t in pages), "the plan says free"


def test_with_billing_off_the_night_still_reopens_locked_accounts(owner_engine, billing_engine):
    """Codex pass 1 P1: with no Payment Link the night skipped expiry entirely, so nothing was reopened."""
    locked = _student(owner_engine, "expired", "2026-10-15")
    assert billing.nightly_accounts(billing_engine, date(2026, 12, 1), billing_on=False, referrals=False) == (0, 0)
    assert _state(owner_engine, locked) == "active"


def test_with_referrals_off_the_paywall_flag_sells_nothing(owner_engine, migrated_db, app_engine, billing_engine):
    """Codex pass 1 P2: STUDYBUDDY_PAYWALL=on with referrals off still drew Subscribe and $4.99. Free mode wins."""
    client, sid = _free_student(migrated_db, app_engine, billing_engine, paywall=True)
    _sees_no_wall(client, app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired', access_ended = true WHERE id = :s"), {"s": sid})
    for path in ("/", "/onboarding"):
        r = client.get(path, follow_redirects=True)
        hit = FRIENDS_WORDING.search(r.text)
        assert not hit, (path, hit.group(0))


def test_a_stripe_subscriber_with_no_charge_yet_is_still_told_how_to_cancel():
    """Codex pass 1 P2: a card-backed trial or a 100%-off subscription has no positive payment, yet Stripe can bill it."""
    from studybuddy_server import onboarding
    v = onboarding.Setup(email="s@y.edu", state="active", base_url="http://testserver", hidden="", canvas_user_id=1,
                         canvas_origin="https://yu.instructure.com", plan="free", support="help@studybuddy.example",
                         subscribed=True)
    assert "help@studybuddy.example" in onboarding.plan_block(v)
    comp = dataclasses_replace(v, subscribed=False)
    assert "cancel" not in onboarding.plan_block(comp).lower(), "a $0 comp has nothing to cancel"


def dataclasses_replace(v, **kw):
    import dataclasses
    return dataclasses.replace(v, **kw)


def test_the_answer_page_twin_offers_no_trial():
    from studybuddy_server import answer
    assert "free trial" not in answer.markdown("https://app.studybuddy.example").lower()


def test_with_referrals_off_a_friend_completing_awards_nothing(owner_engine, app_engine, monkeypatch):
    """Codex pass 2 P1: a friend's first work called give_months at once, outside the night, so a referrer the admin
    ended could be reopened by a friend's week. With referrals off no award runs; attribution is still kept."""
    monkeypatch.setattr(billing, "REFERRALS", False)
    def no_scope(*a, **k):
        raise AssertionError("no award may run")
    monkeypatch.setattr(billing, "student_scope", no_scope)
    assert billing.give_months(app_engine, _student(owner_engine, "active", None)) == 0


def test_a_stripe_customer_after_the_no_card_week_keeps_the_cancel_line(owner_engine, migrated_db, app_engine,
                                                                       billing_engine):
    """Codex pass 2 P2: a card trial whose opening payment record_payment deduplicated leaves only the no-card week
    in payments, yet Stripe holds a subscription. The customer row is the evidence."""
    client, sid = _free_student(migrated_db, app_engine, billing_engine)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO stripe_customers (customer, student_id) VALUES (:c, :s)"),
                  {"c": f"cus_{uuid.uuid4().hex[:10]}", "s": sid})
    pages = [client.get(p, follow_redirects=True).text for p in ("/", "/connections")]
    assert any("Manage or cancel" in t for t in pages)


def test_paused_earn_names_no_friends():
    from studybuddy_server import earn
    assert "friend" not in earn.paused().lower()
