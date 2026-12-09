"""Two Google accounts, two tokens, two scope sets -- never merged.

Calendar writes go to owner@example.com. School mail lives in a DIFFERENT
Google account, owner1@mail.yu.edu (YU student mail is Google Workspace: the
MX for mail.yu.edu is aspmx.l.google.com; only staff on yu.edu are Microsoft).

One token cannot span two accounts, and merging the scopes would mean the mail
grant could also write my calendar. Keeping them apart is the whole design.
"""
from studybuddy import calendar_sync, mail


def test_calendar_scope_cannot_read_mail():
    assert calendar_sync.GOOGLE_SCOPES == [
        "https://www.googleapis.com/auth/calendar.events"
    ]
    assert not any("gmail" in s for s in calendar_sync.GOOGLE_SCOPES)


def test_mail_scope_is_readonly_and_cannot_touch_the_calendar():
    assert mail.GMAIL_SCOPES == ["https://www.googleapis.com/auth/gmail.readonly"]
    assert not any("calendar" in s for s in mail.GMAIL_SCOPES)
    assert not any(s.endswith("/gmail.modify") or s.endswith("/gmail.send")
                   for s in mail.GMAIL_SCOPES)


def test_the_two_token_paths_are_different_files():
    """Sharing token.json would have the second consent silently overwrite the
    first, quietly breaking calendar writes."""
    assert mail.DEFAULT_TOKEN_PATH != "./token.json"
    assert "school" in mail.DEFAULT_TOKEN_PATH


def test_query_targets_school_senders_only():
    """An automated job reading a personal inbox must be narrow by construction,
    not by convention."""
    q = mail.course_mail_query(days=30)
    assert "yu.edu" in q
    assert "newer_than:30d" in q
