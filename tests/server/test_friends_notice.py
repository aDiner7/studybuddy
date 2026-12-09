"""Muse tells the student when a friend joins or starts using StudyBuddy (Ari, 2026-11-16): whoami, every run's first
call, carries the count, how many more are needed, the link, and each piece of news once."""
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import billing, tools
from tests.server.test_activations import MADE, _gone, _milestones, _student  # noqa: F401
from tests.server.test_free_with_friends import _school


@pytest.fixture(autouse=True)
def _referrals_on(monkeypatch):
    """The friends rule is told only with STUDYBUDDY_REFERRALS on (decision 2026-11-21)."""
    monkeypatch.setattr(tools, "REFERRALS", True)


def _friends(app_engine, sid):
    return tools.whoami(app_engine, sid).get("friends")


def _referrer(owner_engine, app_engine):
    sid = _school(owner_engine, app_engine, proved=True)
    return sid, billing.referral_code(app_engine, sid)


def test_a_student_with_no_friends_yet_is_told_the_rule_and_no_news(owner_engine, app_engine):
    sid, code = _referrer(owner_engine, app_engine)
    got = _friends(app_engine, sid)
    assert (got["started"], got["needed"], got["joined"], got["free_for_good"], got["news"]) == (0, 3, 0, False, [])
    assert got["link"].endswith(f"/r/{code}") and "once" in got["rule"]


def test_a_friend_joining_is_news_once_with_a_masked_address(owner_engine, app_engine):
    sid, code = _referrer(owner_engine, app_engine)
    friend = _student(owner_engine, f"maria{uuid.uuid4().hex[:6]}@mail.yu.edu")
    assert billing.set_referrer(app_engine, friend, code)
    got = _friends(app_engine, sid)
    assert [(n["who"], n["did"]) for n in got["news"]] == [("m•••@mail.yu.edu", "joined")]
    assert (got["joined"], got["started"], got["needed"]) == (1, 0, 3)
    assert _friends(app_engine, sid)["news"] == [], "told once"


def test_a_friend_starting_is_news_and_counts_down(owner_engine, app_engine):
    sid, code = _referrer(owner_engine, app_engine)
    friend = _school(owner_engine, app_engine, code)
    _friends(app_engine, sid)                                   # the join, told
    assert billing.record_activation(app_engine, friend) is True
    got = _friends(app_engine, sid)
    assert [n["did"] for n in got["news"]] == ["started"]
    assert (got["started"], got["needed"]) == (1, 2)


def test_the_third_friend_makes_it_free_for_good(owner_engine, app_engine):
    sid, code = _referrer(owner_engine, app_engine)
    for _ in range(3):
        assert billing.record_activation(app_engine, _school(owner_engine, app_engine, code)) is True
    got = _friends(app_engine, sid)
    assert (got["started"], got["needed"], got["free_for_good"]) == (3, 0, True)
    assert sorted(n["did"] for n in got["news"]) == ["joined"] * 3 + ["started"] * 3


def test_a_creator_gets_no_friend_count(owner_engine, app_engine, billing_engine):
    sid, _ = _referrer(owner_engine, app_engine)
    assert billing.set_creator(billing_engine, sid, True)
    assert _friends(app_engine, sid) is None


def test_a_referral_set_after_other_news_is_still_told(owner_engine, app_engine):
    """Codex pass 5: the cursor moved past a friend whose account was older than their referral, so they were never
    told as joined. News is a row per event, written when the referral is set."""
    sid, code = _referrer(owner_engine, app_engine)
    older = _student(owner_engine, f"old{uuid.uuid4().hex[:6]}@mail.yu.edu")      # an account made first
    newer = _student(owner_engine, f"new{uuid.uuid4().hex[:6]}@mail.yu.edu")
    assert billing.set_referrer(app_engine, newer, code)
    assert [n["who"][0] for n in _friends(app_engine, sid)["news"]] == ["n"]
    assert billing.set_referrer(app_engine, older, code)
    assert [n["who"][0] for n in _friends(app_engine, sid)["news"]] == ["o"]


def test_a_creators_friends_make_no_news(owner_engine, app_engine, billing_engine):
    sid, code = _referrer(owner_engine, app_engine)
    assert billing.set_creator(billing_engine, sid, True)
    friend = _student(owner_engine, f"c{uuid.uuid4().hex[:6]}@mail.yu.edu")
    assert billing.set_referrer(app_engine, friend, code)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM friend_news WHERE referrer = :s"), {"s": sid}).scalar() == 0


def test_becoming_a_creator_clears_friend_news(owner_engine, app_engine, billing_engine):
    """Codex pass 6: a creator's news was never taken, and waited for months."""
    sid, code = _referrer(owner_engine, app_engine)
    friend = _student(owner_engine, f"w{uuid.uuid4().hex[:6]}@mail.yu.edu")
    assert billing.set_referrer(app_engine, friend, code)
    assert billing.set_creator(billing_engine, sid, True)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM friend_news WHERE referrer = :s"), {"s": sid}).scalar() == 0


def test_free_for_good_follows_the_unlock_not_the_count(owner_engine, app_engine, monkeypatch):
    """Codex pass 6: with the unlock left for the night, the agent must not say free for good yet."""
    sid, code = _referrer(owner_engine, app_engine)
    monkeypatch.setattr(billing, "give_months", lambda engine, sid=None: 0)
    for _ in range(3):
        assert billing.record_activation(app_engine, _school(owner_engine, app_engine, code)) is True
    got = _friends(app_engine, sid)
    assert (got["started"], got["free_for_good"], got["needed"]) == (3, False, 0)


def test_the_rule_says_what_three_of_three_before_the_unlock_means():
    """Codex pass 7: "0 more needed" while the account was still read-only until the night's unlock."""
    assert "When needed is 0 and free_for_good is false, say StudyBuddy unlocks for good tonight." in tools.FRIENDS_RULE


def test_news_taken_comes_with_the_counts_it_was_taken_with(owner_engine, app_engine, monkeypatch):
    """Codex pass 9: whoami read the counts in one statement and took the news in another, so a third friend counted
    between them was told with "2 of 3". The take returns the counts from its own statement."""
    from studybuddy_server import db
    sid, code = _referrer(owner_engine, app_engine)
    for _ in range(2):
        assert billing.record_activation(app_engine, _school(owner_engine, app_engine, code)) is True
    _friends(app_engine, sid)                                   # the first two told
    third = _school(owner_engine, app_engine, code)
    real = tools._friends

    def between(c, s, got, code_, *rest):
        assert billing.record_activation(app_engine, third) is True     # counted after the read, before the take
        return real(c, s, got, code_, *rest)
    monkeypatch.setattr(tools, "_friends", between)
    got = tools.whoami(app_engine, sid)["friends"]
    assert "started" in [n["did"] for n in got["news"]]
    assert (got["started"], got["needed"], got["free_for_good"]) == (3, 0, True)


def test_a_student_with_no_code_yet_gets_their_own_link(owner_engine, app_engine):
    """Train 79 review: a student who came straight from Muse had no code, and was handed /earn, which credits
    nobody. whoami makes the code."""
    sid = _school(owner_engine, app_engine, proved=True)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET referral_code = NULL WHERE id = :s"), {"s": sid})
    link = _friends(app_engine, sid)["link"]
    with owner_engine.connect() as c:
        code = c.execute(text("SELECT referral_code FROM students WHERE id = :s"), {"s": sid}).scalar()
    assert code and link.endswith(f"/r/{code}")
