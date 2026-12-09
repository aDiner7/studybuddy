"""What the mail panel shows first.

Two orderings matter and they are not the same. Among course mail, an EXAM
outranks a room change outranks a deadline move -- an order the module
already encodes in CATEGORY_PATTERNS, where the comment says "the first match
wins, and an exam date beats a generic mention of an assignment". Within one
kind, newest wins.

Nothing was sorting. The panel rendered whatever order Gmail's list happened
to return, which on the real cache was 2 Sep, 31 Aug, 31 Aug, 2 Sep.
"""
from studybuddy.mail import by_importance, received_at, CATEGORY_RANK


def item(subject, category=None, received="Tue, 1 Sep 2026 12:00:00 -0400"):
    return {"subject": subject, "category": category, "received": received,
            "sender": "x@yu.edu", "message_id": subject}


def subjects(rows):
    return [r["subject"] for r in rows]


# ------------------------------------------------------------------ recency

def test_newest_first_within_one_kind():
    rows = by_importance([
        item("older", "EXAM", "Mon, 31 Aug 2026 08:00:00 -0400"),
        item("newest", "EXAM", "Wed, 2 Sep 2026 10:00:00 -0400"),
        item("middle", "EXAM", "Tue, 1 Sep 2026 09:00:00 -0400"),
    ])
    assert subjects(rows) == ["newest", "middle", "older"]


def test_the_date_is_parsed_not_compared_as_a_string():
    """`sorted(key=lambda i: i.received)` compared RFC-2822 strings, so
    "Wed, 2 Sep" sorted against "Mon, 31 Aug" by the letter W against M. The
    day of the week decided the order."""
    assert received_at({"received": "Wed, 2 Sep 2026 10:00:00 -0400"}) > \
           received_at({"received": "Mon, 31 Aug 2026 08:00:00 -0400"})


def test_a_naive_date_does_not_explode_against_an_aware_one():
    rows = by_importance([item("naive", "EXAM", "1 Sep 2026 12:00:00"),
                          item("aware", "EXAM", "Wed, 2 Sep 2026 10:00:00 -0400")])
    assert subjects(rows) == ["aware", "naive"]


def test_an_unreadable_date_sinks_rather_than_raising():
    rows = by_importance([item("broken", "EXAM", "not a date"),
                          item("fine", "EXAM", "Wed, 2 Sep 2026 10:00:00 -0400")])
    assert subjects(rows) == ["fine", "broken"]


# --------------------------------------------------------------- importance

def test_an_exam_outranks_a_newer_room_change():
    """Importance beats recency. A room change that arrived this morning does
    not belong above an exam date, which is the message with a deadline
    attached to it."""
    rows = by_importance([
        item("room change today", "SCHEDULE", "Wed, 2 Sep 2026 10:00:00 -0400"),
        item("exam last week", "EXAM", "Mon, 24 Aug 2026 08:00:00 -0400"),
    ])
    assert subjects(rows) == ["exam last week", "room change today"]


def test_the_rank_follows_the_pattern_order_rather_than_a_second_list():
    """A separate ranking would drift from CATEGORY_PATTERNS the first time
    one of them was reordered."""
    assert CATEGORY_RANK["EXAM"] < CATEGORY_RANK["SCHEDULE"]
    assert CATEGORY_RANK["SCHEDULE"] < CATEGORY_RANK["DEADLINE"]
    assert CATEGORY_RANK["DEADLINE"] < CATEGORY_RANK["ASSIGNMENT"]


def test_unclassified_mail_sorts_below_every_category():
    rows = by_importance([
        item("newsletter", None, "Wed, 2 Sep 2026 10:00:00 -0400"),
        item("assignment", "ASSIGNMENT", "Mon, 24 Aug 2026 08:00:00 -0400"),
    ])
    assert subjects(rows) == ["assignment", "newsletter"]


def test_ordering_an_empty_list_is_safe():
    assert by_importance([]) == []
