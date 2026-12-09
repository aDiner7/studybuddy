"""A friend buys a week (decision 2026-11-19): each counted friend moves the referrer's end date 7 days past the later
of that date and today, reopening an expired account; the third still unlocks StudyBuddy for good. A week is given once
per friend, whoever runs the pass and however often. Who counts as a friend is 0177's rule, unchanged."""
from datetime import date, timedelta

from sqlalchemy import text

from studybuddy_server import billing
from tests.server.test_free_with_friends import _school, _state


def _ends(owner_engine, sid, state, ends):
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = :st, expires_on = :e WHERE id = :s"),
                  {"st": state, "e": ends, "s": sid})


def _referrer(owner_engine, app_engine, state="active", ends=None):
    sid = _school(owner_engine, app_engine, proved=True)
    _ends(owner_engine, sid, state, ends)
    return sid, billing.referral_code(app_engine, sid)


def test_a_friend_adds_a_week_to_an_active_free_week(owner_engine, app_engine):
    today = date.today()
    referrer, code = _referrer(owner_engine, app_engine, ends=today + timedelta(days=2))
    assert billing.record_activation(app_engine, _school(owner_engine, app_engine, code)) is True
    assert _state(owner_engine, referrer)[:2] == ("active", today + timedelta(days=9))


def test_a_friend_reopens_an_expired_account_for_a_week(owner_engine, app_engine):
    today = date.today()
    referrer, code = _referrer(owner_engine, app_engine, state="expired", ends=today - timedelta(days=5))
    billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    assert _state(owner_engine, referrer) == ("active", today + timedelta(days=7), False)


def test_two_friends_add_two_weeks(owner_engine, app_engine):
    today = date.today()
    referrer, code = _referrer(owner_engine, app_engine, ends=today)
    for _ in range(2):
        billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    assert _state(owner_engine, referrer)[1] == today + timedelta(days=14)


def test_a_week_is_given_once_however_often_the_pass_runs(owner_engine, app_engine, billing_engine):
    today = date.today()
    referrer, code = _referrer(owner_engine, app_engine, ends=today + timedelta(days=1))
    billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    billing.give_months(app_engine, referrer)
    billing.give_months(billing_engine)
    billing.expire_and_purge(billing_engine, today)
    assert _state(owner_engine, referrer)[1] == today + timedelta(days=8)


def test_the_nights_pass_gives_a_week_the_friends_step_left(owner_engine, app_engine, billing_engine):
    """A friend counted while the week failed to land (a lost transaction) is given it by the night."""
    today = date.today()
    referrer, code = _referrer(owner_engine, app_engine, ends=today + timedelta(days=3))
    friend = _school(owner_engine, app_engine, code)
    billing.record_activation(app_engine, friend)
    with owner_engine.begin() as c:     # as if the friend's step had counted them and given nothing
        c.execute(text("UPDATE referral_activations SET week_given_at = NULL WHERE friend = :f"), {"f": friend})
        c.execute(text("UPDATE students SET expires_on = :e WHERE id = :s"),
                  {"e": today + timedelta(days=3), "s": referrer})
    assert billing.give_months(billing_engine) >= 1
    assert _state(owner_engine, referrer)[1] == today + timedelta(days=10)


def test_a_founding_account_has_no_end_date_to_move(owner_engine, app_engine):
    referrer, code = _referrer(owner_engine, app_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET founding = true, expires_on = NULL WHERE id = :s"), {"s": referrer})
    billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    assert _state(owner_engine, referrer)[:2] == ("active", None)


def test_the_third_friend_still_unlocks_for_good(owner_engine, app_engine, billing_engine):
    today = date.today()
    referrer, code = _referrer(owner_engine, app_engine, ends=today)
    for _ in range(3):
        billing.record_activation(app_engine, _school(owner_engine, app_engine, code))
    state, ends, unlocked = _state(owner_engine, referrer)
    assert state == "active" and unlocked is True
    billing.expire_and_purge(billing_engine, ends + timedelta(days=60))
    assert _state(owner_engine, referrer)[0] == "active"


def test_a_friend_who_had_their_own_free_week_still_reopens_the_referrer(owner_engine, app_engine):
    """Codex pass 1 (P1): a friend's own free week is the session 'week:<friend>'; the reward needs its own key."""
    today = date.today()
    referrer, code = _referrer(owner_engine, app_engine, state="expired", ends=today - timedelta(days=5))
    friend = _school(owner_engine, app_engine, code)
    with owner_engine.begin() as c:
        c.execute(text("SELECT record_payment(:f, 'week:' || :f, 0, 'trial', :e, NULL)"),
                  {"f": friend, "e": today + timedelta(days=7)})
    billing.record_activation(app_engine, friend)
    assert _state(owner_engine, referrer)[:2] == ("active", today + timedelta(days=7))


def test_a_week_left_when_the_friend_deleted_their_account_is_still_given(owner_engine, app_engine, billing_engine):
    """Codex pass 1 (P2): the activation outlives the friend (friend SET NULL), so the week is keyed by its id."""
    today = date.today()
    referrer, code = _referrer(owner_engine, app_engine, ends=today + timedelta(days=2))
    friend = _school(owner_engine, app_engine, code)
    billing.record_activation(app_engine, friend)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE referral_activations SET week_given_at = NULL WHERE friend = :f"), {"f": friend})
        c.execute(text("UPDATE students SET expires_on = :e WHERE id = :s"),
                  {"e": today + timedelta(days=2), "s": referrer})
        c.execute(text("DELETE FROM students WHERE id = :f"), {"f": friend})
    billing.give_months(billing_engine)
    assert _state(owner_engine, referrer)[1] == today + timedelta(days=9)
