"""Transient Google failures must not take the 7am run down.

On 2026-08-29 a read timed out mid-sync and calendar_fill exited 1 with a raw
traceback; the audit immediately after showed the calendar was correct. These
tests pin the retry, and -- more importantly -- pin that retrying cannot
double-book an event whose write landed but whose response was lost.
"""
import pytest

from studybuddy.calendar_sync import (
    CalendarEvent, prune_orphans, sync_events, with_retry,
)
from datetime import datetime


def _event(uid="u1"):
    return CalendarEvent(
        uid=uid, summary="COM-1320", location="F215",
        start=datetime(2026, 9, 1, 9, 0), end=datetime(2026, 9, 1, 9, 55),
    )


class FakeService:
    """Minimal stand-in that records calls and can fail on cue."""

    def __init__(self, fail_on=(), exc=TimeoutError("read timed out")):
        self.calendar = {}          # eventId -> body
        self.calls = []
        self._fail_on = list(fail_on)
        self._exc = exc
        self._next_id = 0

    def events(self):
        return self

    def _maybe_fail(self, name):
        self.calls.append(name)
        if self._fail_on and self._fail_on[0] == len(self.calls):
            self._fail_on.pop(0)
            raise self._exc

    def list(self, **params):
        prop = params.get("privateExtendedProperty")
        uid = prop.split("=", 1)[1] if prop else None
        return _Req(self, "list", uid=uid, params=params)

    def insert(self, calendarId, body):
        return _Req(self, "insert", body=body)

    def update(self, calendarId, eventId, body):
        return _Req(self, "update", body=body, event_id=eventId)

    def delete(self, calendarId, eventId):
        return _Req(self, "delete", event_id=eventId)


def _stored(event_id, body):
    """What list() returns: the body as written, plus Google's own id."""
    return {"id": event_id, **body}


def _uid(body):
    return body["extendedProperties"]["private"]["canvas_agent_uid"]


class _Req:
    def __init__(self, svc, kind, uid=None, body=None, event_id=None, params=None):
        self.svc, self.kind = svc, kind
        self.uid, self.body, self.event_id, self.params = uid, body, event_id, params

    def execute(self):
        svc = self.svc
        if self.kind == "list":
            svc._maybe_fail("list")
            items = [_stored(k, body) for k, body in svc.calendar.items()
                     if self.uid is None or _uid(body) == self.uid]
            return {"items": items}
        if self.kind == "insert":
            uid = self.body["extendedProperties"]["private"]["canvas_agent_uid"]
            svc._next_id += 1
            key = f"g{svc._next_id}"
            svc.calendar[key] = self.body          # the write LANDS...
            svc._maybe_fail("insert")              # ...then the response is lost
            return {"id": key}
        if self.kind == "update":
            svc._maybe_fail("update")
            svc.calendar[self.event_id] = self.body
            return {"id": self.event_id}
        svc._maybe_fail("delete")
        svc.calendar.pop(self.event_id, None)
        return {}


def test_a_timed_out_read_is_retried_rather_than_crashing():
    svc = FakeService(fail_on=[1])          # first list times out
    counts = sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    assert counts == {"inserted": 1, "updated": 0, "unchanged": 0}
    assert len(svc.calendar) == 1


def test_a_write_whose_response_was_lost_is_not_double_booked():
    """The dangerous case: the insert SUCCEEDED, the reply did not arrive.

    Retrying the bare request would create a second event. Retrying the whole
    read-then-write operation re-reads first and finds the one that landed.
    """
    svc = FakeService(fail_on=[2])          # list ok, insert lands then times out
    counts = sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    assert len(svc.calendar) == 1, "the retry duplicated the event"
    # The re-read finds the landed write already saying the right thing, so
    # the retry neither duplicates nor rewrites it.
    assert counts == {"inserted": 0, "updated": 0, "unchanged": 1}


def test_a_permission_error_is_not_retried():
    class Denied(Exception):
        resp = type("R", (), {"status": 403})()

    svc = FakeService(fail_on=[1], exc=Denied())
    with pytest.raises(Denied):
        sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    assert svc.calls == ["list"], "a 403 must fail on the first attempt"


def test_a_rate_limit_403_is_retried():
    """Google Calendar says "slow down" with a 403 whose body carries
    reason=rateLimitExceeded, not a 429. The 19:53 sweep on 2026-09-02 died on
    that first 403 while another sweep wrote to the same calendar."""
    class RateLimited(Exception):
        resp = type("R", (), {"status": 403})()
        error_details = [{"domain": "usageLimits",
                          "reason": "rateLimitExceeded",
                          "message": "Rate Limit Exceeded"}]

    svc = FakeService(fail_on=[1], exc=RateLimited())
    counts = sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    assert counts == {"inserted": 1, "updated": 0, "unchanged": 0}
    assert svc.calls[:2] == ["list", "list"], "the list was retried after the 403"


def test_a_REAL_rate_limit_403_is_retried():
    """The fake above set error_details by hand. googleapiclient's HttpError
    leaves error_details EMPTY until something calls str() or repr() on it,
    so the classifier saw "" on a real 403 and treated it as a permission
    failure. Both sweeps on the evening of 2026-09-02 died on the first
    rate-limit 403 with no retry line in the log. This uses the real class."""
    from googleapiclient.errors import HttpError

    resp = type("R", (), {"status": 403, "reason": "Forbidden"})()
    content = (b'{"error": {"code": 403, "message": "Rate Limit Exceeded", '
               b'"errors": [{"domain": "usageLimits", '
               b'"reason": "rateLimitExceeded"}]}}')
    svc = FakeService(fail_on=[1], exc=HttpError(resp, content, uri="u"))
    counts = sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    assert counts == {"inserted": 1, "updated": 0, "unchanged": 0}
    assert svc.calls[:2] == ["list", "list"], "the list was retried after the 403"


def test_it_gives_up_and_raises_once_attempts_are_exhausted():
    slept = []
    with pytest.raises(TimeoutError):
        with_retry(_always_timeout, attempts=3, sleep=slept.append)
    assert slept == [1, 2], "exponential backoff between the retries"


def _always_timeout():
    raise TimeoutError("read timed out")


def test_prune_survives_a_transient_list_failure():
    svc = FakeService(fail_on=[1])
    svc.calendar["g9"] = {"extendedProperties": {"private": {"canvas_agent_uid": "stale"}}}
    removed = prune_orphans(svc, "primary", keep_uids=set(),
                            sleep=lambda _: None)
    assert removed == 1 and svc.calendar == {}


def test_an_event_that_already_matches_is_not_rewritten():
    """Every sweep rewrote all 296 class blocks, three times a day, for a
    calendar that had not changed. That traffic is what let two overlapping
    sweeps hit Google's rate limit on 2026-09-02."""
    svc = FakeService()
    sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    counts = sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    assert counts == {"inserted": 0, "updated": 0, "unchanged": 1}
    assert "update" not in svc.calls


def test_a_changed_room_is_still_written():
    svc = FakeService()
    sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    moved = CalendarEvent(uid="u1", summary="COM-1320", location="F301",
                          start=datetime(2026, 9, 1, 9, 0),
                          end=datetime(2026, 9, 1, 9, 55))
    counts = sync_events(svc, "primary", [moved], sleep=lambda _: None)
    assert counts == {"inserted": 0, "updated": 1, "unchanged": 0}
    assert svc.calendar["g1"]["location"] == "F301"


def test_google_s_own_time_format_counts_as_the_same_time():
    """Google returns `2026-09-01T09:00:00-04:00`; the body sends a naive
    local time plus timeZone. Comparing the strings would rewrite every
    event every run, which is the bug this exists to stop."""
    svc = FakeService()
    svc.calendar["g1"] = {
        "summary": "COM-1320", "location": "F215",
        "start": {"dateTime": "2026-09-01T09:00:00-04:00",
                  "timeZone": "America/New_York"},
        "end": {"dateTime": "2026-09-01T09:55:00-04:00",
                "timeZone": "America/New_York"},
        "extendedProperties": {"private": {"canvas_agent_uid": "u1"}},
        "etag": "\"abc\"", "creator": {"email": "x@y"},
    }
    counts = sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    assert counts == {"inserted": 0, "updated": 0, "unchanged": 1}


def test_dry_run_reports_unchanged_without_writing():
    from studybuddy.calendar_sync import _upsert
    svc = FakeService()
    sync_events(svc, "primary", [_event()], sleep=lambda _: None)
    assert _upsert(svc, "primary", _event(), dry_run=True) == "unchanged"
    assert "update" not in svc.calls
