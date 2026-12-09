"""Retention for the mail panel. This deletes, so the boundaries are tested."""
from datetime import datetime, timedelta, timezone

from studybuddy.mail import KEEP_COURSE_DAYS, KEEP_OTHER_DAYS, prune

NOW = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)


def _item(days_old: float, category=None):
    when = NOW - timedelta(days=days_old)
    return {"subject": f"{days_old}d", "sender": "a@yu.edu",
            "received": when.strftime("%a, %d %b %Y %H:%M:%S %z"),
            "category": category, "message_id": "x"}


def _subjects(items):
    return [i["subject"] for i in prune(items, NOW)]


def test_course_mail_keeps_the_full_window(built_page):
    """It is the point of the panel."""
    items = [_item(0, "EXAM"), _item(13, "EXAM")]
    assert len(_subjects(items)) == 2


def test_other_mail_goes_stale_much_sooner():
    """A careers newsletter from last week is not something Ari will act on,
    and twenty of them bury the one message that matters."""
    items = [_item(1), _item(10)]
    assert _subjects(items) == ["1d"]


def test_the_boundary_day_is_kept_not_dropped():
    """Off-by-one here deletes a message on the day it was still wanted."""
    assert _subjects([_item(KEEP_OTHER_DAYS)]) == [f"{KEEP_OTHER_DAYS}d"]
    assert _subjects([_item(KEEP_OTHER_DAYS + 1)]) == []
    assert _subjects([_item(KEEP_COURSE_DAYS, "EXAM")]) == [f"{KEEP_COURSE_DAYS}d"]
    assert _subjects([_item(KEEP_COURSE_DAYS + 1, "EXAM")]) == []


def test_a_course_message_outlives_an_identical_uncategorised_one():
    items = [_item(7, "DEADLINE"), _item(7)]
    kept = prune(items, NOW)
    assert len(kept) == 1 and kept[0]["category"] == "DEADLINE"


def test_an_unparseable_date_is_KEPT():
    """Dropping it would delete something real on the strength of a
    formatting quirk, and the fetch window already bounds the age."""
    odd = {"subject": "odd", "received": "not a date", "category": None}
    assert prune([odd], NOW) == [odd]
    missing = {"subject": "none", "category": None}
    assert prune([missing], NOW) == [missing]


def test_an_empty_digest_is_a_no_op():
    assert prune([], NOW) == []


def test_writing_the_digest_applies_the_retention(tmp_path):
    """Pruned on WRITE, so the cache stays small rather than being filtered
    on the way out on every build."""
    import json
    from studybuddy.mail import MailItem, write_digest

    # Relative to the real clock, not the fixed NOW above: write_digest prunes
    # against the wall clock, so a "fresh" item dated from a frozen 31 Aug
    # was already older than the retention window by 4 September.
    now = datetime.now(timezone.utc)
    old = now - timedelta(days=10)
    fresh = now - timedelta(hours=1)
    items = [
        MailItem(message_id="1", sender="a@yu.edu", subject="stale",
                 received=old.strftime("%a, %d %b %Y %H:%M:%S %z"), category=None),
        MailItem(message_id="2", sender="a@yu.edu", subject="fresh",
                 received=fresh.strftime("%a, %d %b %Y %H:%M:%S %z"), category=None),
    ]
    path = tmp_path / "digest.json"
    write_digest(items, "now", path)
    kept = [i["subject"] for i in json.loads(path.read_text())["items"]]
    assert kept == ["fresh"]


def test_the_heading_no_longer_claims_a_single_window(mailed_page):
    """Course mail keeps 14 days and everything else a few, so "N in 14 days"
    described neither."""
    html = mailed_page
    assert "in 14 days)" not in html
    assert "about a class" in html and "other)" in html
