"""The signed-in page is the account, not the work (decision 2026-11-09): / in a browser shows the member card, the
referral link, the people referred, whether StudyBuddy is working (Canvas, the agent, Drive, the plan), sign out and
delete. Never coursework."""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from studybuddy_server import auth, connect, inclaude
from studybuddy_server.onboarding import Setup

NOW = datetime(2026, 11, 9, 20, 0, tzinfo=timezone.utc)
HIDDEN = "<input type=hidden name=csrf value=x>"


def _account(**kw):
    base = dict(email="s@y.edu", name="Sam Rivera", member_no=27, since=date(2026, 10, 3), agent="Muse",
                last_call=NOW - timedelta(hours=5), canvas_at=NOW - timedelta(hours=3), now=NOW)
    return connect.Account(**{**base, **kw})


def _bare():
    return Setup(email="s@y.edu", state="active", base_url="https://app.studybuddy.example", hidden=HIDDEN,
                 canvas_user_id=1, canvas_origin=None)


def _setup(**kw):
    v = _bare()
    for k, val in {"referral": "https://app.studybuddy.example/r/cabc123", "plan": "free trial until Thu 12 Nov",
                   "trial_ends": date(2026, 11, 12), "no_card": True, "state": "active",
                   "checkout": "https://buy.stripe.com/x?client_reference_id=1", **kw}.items():
        setattr(v, k, val)
    return v


def _page(a=None, v=None):
    return connect.account_page(a or _account(), v or _setup(), HIDDEN)


def test_the_member_card_shows_the_number_and_name():
    page = _page()
    assert "#27" in page and "Sam Rivera" in page and "Member since 3 Oct 2026" in page


def test_no_number_yet_says_when_it_comes():
    page = _page(_account(member_no=None, since=None))
    assert "#" not in page.split("class=acard", 1)[1].split("</div></div>", 1)[0]
    assert "Your number comes with Muse's first call" in page


def test_the_link_can_be_copied_and_says_what_it_pays():
    page = _page()
    assert "<code>https://app.studybuddy.example/r/cabc123</code>" in page and "data-copy" in page
    assert "free month" in page


def test_the_people_referred_are_counted_and_listed_masked():
    v = _setup(friends=[{"email": "j•••@school.edu", "paid": 2, "rewards": [{"stage": 1, "amount_cents": 799,
                                                                              "status": "paid", "kind": "month"}]},
                        {"email": "a•••@gmail.com", "paid": 0, "rewards": []}],
               given_months=1)
    page = _page(v=v)
    people = page.split("People you brought", 1)[1].split("Is StudyBuddy working", 1)[0]
    assert "<b>2</b>signed up" in people and "<b>1</b>paying" in people and "<b>1</b>free month earned" in people
    assert "j•••@school.edu" in people and "Paying" in people and "a•••@gmail.com" in people and "Signed up" in people


def test_no_one_referred_yet():
    assert "No one yet." in _page()


def test_billing_off_shows_no_link_no_people_and_no_plan():
    page = _page(v=_bare())
    assert "Your link" not in page and "People you brought" not in page and "Subscribe" not in page
    assert "Is StudyBuddy working" in page


def _row(page, name):
    return page.split(f"<b>{name}</b>", 1)[1].split("</li>", 1)[0]


def test_canvas_fresh_is_green_stale_is_amber():
    fresh = _page()
    assert "Read 3 hours ago" in _row(fresh, "Canvas") and "dot ok" in fresh.split("<b>Canvas</b>")[0][-60:]
    stale = _page(_account(canvas_at=NOW - timedelta(days=2)))
    assert "Last read 2 days ago" in _row(stale, "Canvas") and "dot warn" in stale.split("<b>Canvas</b>")[0][-60:]
    never = _page(_account(canvas_at=None))
    assert "has not read Canvas yet" in _row(never, "Canvas")


def test_a_quiet_agent_is_amber_with_a_way_back():
    ok = _page()
    assert "Last called StudyBuddy 5 hours ago" in _row(ok, "Muse") and "/onboarding" not in _row(ok, "Muse")
    quiet = _page(_account(last_call=NOW - timedelta(days=3)))
    row = _row(quiet, "Muse")
    assert "3 days ago" in row and "href='/onboarding'" in row
    assert "dot warn" in quiet.split("<b>Muse</b>")[0][-60:]


def test_drive_is_grey_and_opens_drive():
    page = _page()
    assert "href='https://drive.google.com/'" in _row(page, "Drive")
    assert "dot none" in page.split("<b>Drive</b>")[0][-60:]


def test_the_plan_row_offers_subscribe_in_a_trial_and_after_it():
    trial = _row(_page(), "Plan")
    assert "free trial until Thu 12 Nov" in trial and "buy.stripe.com" in trial and "Subscribe" in trial
    ended = _row(_page(v=_setup(state="expired", trial_ends=None, plan="ended")), "Plan")
    assert "Subscribe" in ended
    founder = _row(_page(v=_setup(founding=True, trial_ends=None, no_card=False,
                                  plan="free for good, as a founding member")), "Plan")
    assert "founding member" in founder and "Subscribe" not in founder


def test_the_account_is_sign_out_and_delete_only():
    page = _page()
    assert "<form method=post action='/auth/signout'>" in page and "action='/settings/delete'" in page
    assert "Download everything" not in page and "/settings/export" not in page


def test_never_coursework():
    page = _page()
    for word in ("/chapter", "/?tab=", "/review", "/work/", "Today", "Assignments", "Grades"):
        assert word not in page, word
    assert " style=" not in page and "<style" not in page, "the policy allows nothing inline"


@pytest.fixture
def gate_on(monkeypatch):
    monkeypatch.setattr(inclaude, "BROWSER_GATE", True)


def test_home_in_a_browser_is_the_account_page(gate_on, migrated_db, app_engine, billing_engine):
    from tests.server.test_billing import _link, _signed_in
    client, sid = _signed_in(migrated_db, app_engine, billing_engine, f"a{uuid.uuid4().hex[:6]}@y.edu", agent=True)
    _link(client, app_engine)
    r = client.get("/")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    page = r.text
    assert "Is StudyBuddy working" in page and "<b>Canvas</b>" in page and "<b>Drive</b>" in page
    assert "Your link" in page and "/r/" in page and "action='/auth/signout'" in page
    assert "data-page=" not in page, "not the dashboard"
    assert auth.resolve(app_engine, client.cookies.get(auth.COOKIE)) == sid


def test_a_creator_reads_the_cash_terms_and_what_they_earned():
    """Decision 2026-11-10: $3, then $1 a month for up to a year; earned is owed plus paid, net of clawbacks."""
    page = _page(v=_setup(creator=True, owed=400, paid=300))
    assert "$3 when they first pay, then $1 a month" in page and "free month" not in page
    assert "<b>$7</b>earned" in page


def test_settings_and_earn_tell_a_creator_the_cash_terms_and_ask_where_to_pay():
    from studybuddy_server import onboarding
    v = _setup(creator=True, hidden=HIDDEN, payout="", owed=0, paid=0,
               friends=[{"email": "j•••@school.edu", "paid": 2,
                         "rewards": [{"stage": 1, "amount_cents": 300, "status": "owed", "kind": "cash"},
                                     {"stage": 2, "amount_cents": 100, "status": "owed", "kind": "cash"}]}])
    block = onboarding.referrals_block(v)
    assert "$3 when they first pay" in block and "free month" not in block
    assert "name=handle" in block, "a creator is asked where to be paid before anything is owed"
    assert "2 payments · $4 earned" in block


def test_a_creators_earnings_count_cash_only_and_net_a_clawback():
    from studybuddy_server import onboarding
    v = _setup(creator=True, hidden=HIDDEN, payout="", owed=0, paid=0,
               friends=[{"email": "j•••@school.edu", "paid": 3,
                         "rewards": [{"stage": 1, "amount_cents": 1000, "status": "owed", "kind": "month"},
                                     {"stage": 2, "amount_cents": 100, "status": "paid", "kind": "cash"},
                                     {"stage": 3, "amount_cents": 100, "status": "paid", "kind": "cash"},
                                     {"stage": -3, "amount_cents": -100, "status": "owed", "kind": "cash"}]}])
    assert "3 payments · $1 earned" in onboarding.referrals_block(v)
