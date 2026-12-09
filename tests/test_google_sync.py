"""Google Calendar sync logic, exercised against a fake service.

The OAuth handshake needs credentials.json and a browser, so it cannot be tested
here -- but everything that decides WHAT to write can be, and that is where the
bugs that duplicate or wipe a calendar live.
"""
import pytest

from studybuddy.calendar_sync import CalendarEvent, sync_events, to_google_event
from datetime import datetime


class FakeEvents:
    def __init__(self, existing=None):
        self.existing = existing or []
        self.inserted, self.updated = [], []

    def list(self, **kw):
        self._q = kw
        return self

    def insert(self, calendarId=None, body=None):
        self.inserted.append(body)
        return self

    def update(self, calendarId=None, eventId=None, body=None):
        self.updated.append((eventId, body))
        return self

    def execute(self):
        if hasattr(self, "_q") and self._q:
            uid = (self._q.get("privateExtendedProperty") or "").split("=", 1)[-1]
            self._q = None
            return {"items": [e for e in self.existing
                              if e["extendedProperties"]["private"]["canvas_agent_uid"] == uid]}
        return {"id": "new"}


class FakeService:
    def __init__(self, existing=None):
        self._events = FakeEvents(existing)

    def events(self):
        return self._events


def _event(uid="u1"):
    return CalendarEvent(
        uid=uid, summary="MAT-1160", location="F215",
        start=datetime(2025, 8, 26, 15, 0), end=datetime(2025, 8, 26, 16, 15),
        rrule="FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20260101T235959Z",
    )


def _existing(uid="u1"):
    return {"id": "abc123", "extendedProperties": {"private": {"canvas_agent_uid": uid}}}


def test_new_event_is_inserted():
    svc = FakeService()
    result = sync_events(svc, "primary", [_event()])
    assert len(svc._events.inserted) == 1
    assert result == {"inserted": 1, "updated": 0, "unchanged": 0}


def test_existing_event_is_updated_not_duplicated():
    """The whole point of the uid tag. Re-running must never double-book."""
    svc = FakeService(existing=[_existing()])
    result = sync_events(svc, "primary", [_event()])
    assert svc._events.inserted == []
    assert svc._events.updated[0][0] == "abc123"
    assert result == {"inserted": 0, "updated": 1, "unchanged": 0}


class PagedEvents(FakeEvents):
    """Google may answer a filtered list with an empty page and a
    nextPageToken, the match on the next page (live, 2026-09-29)."""

    def execute(self):
        if hasattr(self, "_q") and self._q:
            q, self._q = self._q, None
            if not q.get("pageToken"):
                return {"items": [], "nextPageToken": "p2"}
            return {"items": list(self.existing)}
        return {"id": "new"}


def test_a_match_on_a_later_page_is_updated_not_duplicated():
    """The duplicates of 2026-09-29: 227 copies of classes and study blocks,
    because the lookup read one empty page and inserted again."""
    svc = FakeService()
    svc._events = PagedEvents([_existing()])
    result = sync_events(svc, "primary", [_event()])
    assert svc._events.inserted == []
    assert svc._events.updated[0][0] == "abc123"
    assert result == {"inserted": 0, "updated": 1, "unchanged": 0}


def test_uid_is_carried_into_extended_properties():
    body = to_google_event(_event("mine"))
    assert body["extendedProperties"]["private"]["canvas_agent_uid"] == "mine"


def test_recurrence_is_prefixed_for_google():
    """Google wants 'RRULE:...' in a list; our CalendarEvent stores it bare."""
    assert to_google_event(_event())["recurrence"] == [
        "RRULE:FREQ=WEEKLY;BYDAY=TU,TH;UNTIL=20260101T235959Z"
    ]


def test_event_without_recurrence_omits_the_key():
    e = CalendarEvent(uid="u", summary="one-off", start=datetime(2026, 1, 1, 9, 0),
                      end=datetime(2026, 1, 1, 10, 0))
    assert "recurrence" not in to_google_event(e)


def test_timezone_is_explicit_on_both_ends():
    """A naive dateTime makes Google guess, and it guesses the calendar's zone --
    which silently shifts every class when travelling."""
    body = to_google_event(_event())
    assert body["start"]["timeZone"] == "America/New_York"
    assert body["end"]["timeZone"] == "America/New_York"


def test_empty_event_list_touches_nothing():
    svc = FakeService()
    assert sync_events(svc, "primary", []) == {"inserted": 0, "updated": 0, "unchanged": 0}
    assert svc._events.inserted == []


def test_scope_is_events_and_can_reach_primary():
    """Regression guard. An earlier edit deleted GOOGLE_SCOPES entirely and the
    whole suite still passed, because nothing imported it -- google_service()
    would have raised NameError on the first real run. Assert it exists and is
    the scope that can actually write to `primary`; calendar.app.created cannot.
    """
    from studybuddy.calendar_sync import GOOGLE_SCOPES

    assert GOOGLE_SCOPES == ["https://www.googleapis.com/auth/calendar.events"]


def test_no_calendar_creation_path_remains():
    """Switching to primary removed calendar creation. Ensure it is gone rather
    than left dead behind a flag."""
    import studybuddy.calendar_sync as mod

    assert not hasattr(mod, "ensure_calendar")
    assert not hasattr(mod, "CALENDAR_ID_FILE")


def test_dry_run_writes_nothing_but_still_classifies():
    # `--dry-run` once only covered pruning: the sync pass wrote every event
    # anyway. A dry run must do the lookups and report, and touch nothing.
    svc = FakeService(existing=[_existing("u1")])
    counts = sync_events(svc, "primary", [_event("u1"), _event("u2")],
                         dry_run=True)
    assert counts == {"inserted": 1, "updated": 1, "unchanged": 0}
    assert svc.events().inserted == []
    assert svc.events().updated == []
