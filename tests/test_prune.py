"""Pruning orphaned events.

Switching a course from a weekly rule to explicit dates changes its uid shape
(`...-block0@` -> `...-block0-2026-09-07@`), so the old recurring event is
orphaned rather than updated -- and sync_events() never deletes. That doubled
every Zman class on the real calendar.

Pruning is deletion, so it is narrow by construction: only events carrying this
agent's uid tag, and only uids the current extracts no longer produce.
"""
import pytest

from studybuddy.calendar_sync import class_uid_prefixes, prune_orphans


class FakeEvents:
    def __init__(self, existing):
        self.existing = existing
        self.deleted = []
        self.patched = []

    def list(self, **kw):
        self._page = {"items": self.existing}
        return self

    def delete(self, calendarId=None, eventId=None):
        self.deleted.append(eventId)
        return self

    def patch(self, calendarId=None, eventId=None, body=None):
        self.patched.append((eventId, body))
        return self

    def execute(self):
        page, self._page = getattr(self, "_page", None), None
        return page if page is not None else {}


class FakeService:
    def __init__(self, existing):
        self._events = FakeEvents(existing)

    def events(self):
        return self._events


def _ev(eid, uid=None):
    props = {"private": {"canvas_agent_uid": uid}} if uid else {}
    return {"id": eid, "summary": eid, "extendedProperties": props}


def test_orphaned_uid_is_deleted():
    svc = FakeService([_ev("a", "canvas-agent-jth-1022-block0@localhost")])
    n = prune_orphans(svc, "primary", keep_uids={"canvas-agent-jth-1022-block0-2026-09-01@localhost"})
    assert svc._events.deleted == ["a"] and n == 1


def test_current_uid_is_kept():
    uid = "canvas-agent-phy-1021-block0-2026-08-31@localhost"
    svc = FakeService([_ev("a", uid)])
    assert prune_orphans(svc, "primary", keep_uids={uid}) == 0
    assert svc._events.deleted == []


def test_events_without_our_tag_are_never_touched():
    """Someone else's calendar entries must be invisible to this."""
    svc = FakeService([_ev("mine", None), _ev("dentist", None)])
    assert prune_orphans(svc, "primary", keep_uids=set()) == 0
    assert svc._events.deleted == []


def test_empty_keep_set_still_only_touches_tagged_events():
    svc = FakeService([_ev("a", "canvas-agent-x-block0@localhost"), _ev("b", None)])
    prune_orphans(svc, "primary", keep_uids=set())
    assert svc._events.deleted == ["a"]


def test_dry_run_reports_without_deleting():
    svc = FakeService([_ev("a", "canvas-agent-old@localhost")])
    n = prune_orphans(svc, "primary", keep_uids=set(), dry_run=True)
    assert n == 1 and svc._events.deleted == []


# ---- uid_prefix scoping ----------------------------------------------------
# Study blocks and class blocks both carry this agent's tag, and each planner
# knows only its own uids. Without a prefix, the study planner pruning against
# its own keep set would delete every class on the calendar -- the failure that
# matters most, because classes are the one thing on there that is not
# reconstructible from a plan.

def test_uid_prefix_leaves_other_families_alone():
    svc = FakeService([
        _ev("class", "canvas-agent-jth-1022-block0@localhost"),
        _ev("study", "canvas-agent-study-pol-1101-20261101t2000"),
    ])
    n = prune_orphans(svc, "primary", keep_uids=set(),
                      uid_prefix="canvas-agent-study-")
    assert svc._events.deleted == ["study"] and n == 1


def test_uid_prefix_still_deletes_its_own_orphans():
    svc = FakeService([
        _ev("kept", "canvas-agent-study-pol-1101-20261101t2000"),
        _ev("moved", "canvas-agent-study-pol-1101-20261030t2000"),
    ])
    n = prune_orphans(svc, "primary",
                      keep_uids={"canvas-agent-study-pol-1101-20261101t2000"},
                      uid_prefix="canvas-agent-study-")
    assert svc._events.deleted == ["moved"] and n == 1


def test_without_prefix_behaviour_is_unchanged():
    """The existing callers pass no prefix and must keep pruning everything."""
    svc = FakeService([
        _ev("class", "canvas-agent-jth-1022-block0@localhost"),
        _ev("study", "canvas-agent-study-pol-1101-20261101t2000"),
    ])
    n = prune_orphans(svc, "primary", keep_uids=set())
    assert sorted(svc._events.deleted) == ["class", "study"] and n == 2


# ------------------------------------- the caller must scope to its own family

def test_a_tuple_of_prefixes_scopes_the_sweep():
    """Class-block uids are per-course (`canvas-agent-eco-1010-block...`), so
    no single prefix covers them. A tuple does, and `str.startswith` takes one
    natively."""
    svc = FakeService([
        _ev("cls", "canvas-agent-eco-1010-block0-2026-09-24@localhost"),
        _ev("std", "canvas-agent-study-eco-1010-20261007t2000"),
        _ev("due", "canvas-agent-due-1234@localhost"),
    ])
    n = prune_orphans(svc, "primary", keep_uids=set(),
                      uid_prefix=("canvas-agent-eco-1010-block",
                                  "canvas-agent-jth-1022-block"))
    assert svc._events.deleted == ["cls"], svc._events.deleted
    assert n == 1


def test_calendar_fill_does_not_delete_study_blocks_or_deadlines():
    """The bug, at the level it actually bit.

    `calendar_fill.py` pruned with the class-block uids it had just generated
    and NO prefix, so every study block and every Canvas deadline looked like
    an orphan. On the real calendar that was 12 legitimate events -- 11 study
    blocks and the ECO homework deadline -- queued for deletion beside the 2
    genuinely cancelled classes.
    """
    svc = FakeService([
        _ev("std", "canvas-agent-study-eco-1010-20261007t2000"),
        _ev("due", "canvas-agent-due-1234@localhost"),
    ])
    n = prune_orphans(svc, "primary", keep_uids=set(),
                      uid_prefix=class_uid_prefixes(["ECO-1010", "POL-1301"]))
    assert svc._events.deleted == []
    assert n == 0


# ---- a dropped course ------------------------------------------------------
# roster_sync archives the extract of a course Canvas stopped serving, so the
# fill produces no events for it -- but the prune's prefix list was built from
# the live extracts only, so the dropped course's blocks were invisible to it
# and stayed on the calendar for the rest of the term. The scheduled run now
# prunes, so the list has to be right in BOTH directions: a dropped course
# is in, a live block whose extract is merely incomplete is out.

from datetime import date

from studybuddy.calendar_sync import prunable_uid_prefixes


def test_archived_course_is_prunable_as_a_whole_family(tmp_path):
    (tmp_path / "ECO-1010.json").write_text("{}")
    (tmp_path / "archived").mkdir()
    (tmp_path / "archived" / "MAT-1412.json").write_text("{}")
    got = prunable_uid_prefixes(tmp_path, {"canvas-agent-eco-1010-block0-2026-09-01@localhost"})
    assert got == ("canvas-agent-eco-1010-block0-", "canvas-agent-eco-1010-block0@",
                   "canvas-agent-mat-1412-block")


def test_live_course_with_no_events_is_not_prunable(tmp_path):
    """A live extract that yields nothing is incomplete, not cancelled."""
    (tmp_path / "ECO-1010.json").write_text("{}")
    (tmp_path / "PHY-1021.json").write_text("{}")
    got = prunable_uid_prefixes(tmp_path, {"canvas-agent-eco-1010-block0-2026-09-01@localhost"})
    assert not any("phy-1021" in prefix for prefix in got)


def test_live_block_with_no_events_is_not_prunable(tmp_path):
    """Two blocks, one temporarily without clock times: only the block that
    produced events may be pruned under. block1 keeps its calendar."""
    (tmp_path / "POL-1301.json").write_text("{}")
    got = prunable_uid_prefixes(tmp_path, {"canvas-agent-pol-1301-block0-2026-09-01@localhost"})
    assert got == ("canvas-agent-pol-1301-block0-", "canvas-agent-pol-1301-block0@")
    assert not any(uid.startswith(got) for uid in [
        "canvas-agent-pol-1301-block1-2026-09-08@localhost",
        "canvas-agent-pol-1301-block1@localhost",
        "canvas-agent-pol-1301-block10-2026-09-08@localhost",
    ])


def test_stale_archive_does_not_override_a_live_course(tmp_path):
    """Re-enrolled: the live extract is back, the archived copy was not
    cleaned up, and this run it produced nothing. Fail closed."""
    (tmp_path / "MAT-1412.json").write_text("{}")
    (tmp_path / "archived").mkdir()
    (tmp_path / "archived" / "MAT-1412.json").write_text("{}")
    assert prunable_uid_prefixes(tmp_path, set()) == ()


def test_no_events_at_all_still_prunes_archived(tmp_path):
    """The student dropped their last course: nothing to write, blocks to remove."""
    (tmp_path / "archived").mkdir()
    (tmp_path / "archived" / "FYWR-1020.json").write_text("{}")
    assert prunable_uid_prefixes(tmp_path, set()) == ("canvas-agent-fywr-1020-block",)


def test_non_class_uids_add_no_prefix(tmp_path):
    (tmp_path / "ECO-1010.json").write_text("{}")
    assert prunable_uid_prefixes(tmp_path, {"canvas-agent-deadline-eco-1010-123@localhost",
                                            "canvas-agent-study-eco-1010-2026-09-01@localhost"}) == ()


# ---- the floor at today ----------------------------------------------------
# Applied to each event's own start, client-side. A dropped course's past
# classes happened; a finished course produces no events at all. Without the
# floor the first scheduled prune would have erased both histories.

def _timed(eid, uid, when):
    ev = _ev(eid, uid)
    ev["start"] = {"dateTime": when, "timeZone": "America/New_York"}
    return ev


def test_floor_keeps_past_and_removes_future():
    svc = FakeService([
        _timed("past", "canvas-agent-mat-1412-block0-2026-09-01@localhost", "2026-09-01T16:30:00-04:00"),
        _timed("today", "canvas-agent-mat-1412-block0-2026-09-03@localhost", "2026-09-03T16:30:00-04:00"),
        _timed("future", "canvas-agent-mat-1412-block0-2026-09-08@localhost", "2026-09-08T16:30:00-04:00"),
    ])
    n = prune_orphans(svc, "primary", keep_uids=set(),
                      uid_prefix=("canvas-agent-mat-1412-block",),
                      not_before=date(2026, 9, 3))
    assert n == 2 and svc._events.deleted == ["today", "future"]


def test_floor_converts_utc_to_campus_day():
    """23:30 New York on the 2nd arrives as 03:30Z on the 3rd. That is still
    the 2nd on campus, so it is history and kept."""
    svc = FakeService([_timed("late", "canvas-agent-x-block0-2026-09-02@localhost", "2026-09-03T03:30:00Z")])
    assert prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3)) == 0


def test_floor_reads_all_day_starts_too():
    ev = _ev("d", "canvas-agent-mat-1412-block0-2026-09-01@localhost")
    ev["start"] = {"date": "2026-09-01"}
    svc = FakeService([ev])
    assert prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3)) == 0


def test_unreadable_start_is_kept_under_the_floor():
    """The floor guards a deletion; an event it cannot date is not deleted."""
    svc = FakeService([_ev("a", "canvas-agent-old@localhost")])
    assert prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3)) == 0
    assert svc._events.deleted == []


def test_without_a_floor_behaviour_is_unchanged():
    svc = FakeService([_ev("a", "canvas-agent-old@localhost")])
    assert prune_orphans(svc, "primary", keep_uids=set()) == 1


# ---- an old recurring master -----------------------------------------------
# A weekly rule's start is its first occurrence, so the floor would keep it
# forever and a dropped weekly course would never leave the calendar; deleting
# it would take every past class with it. It is truncated at the floor instead.

def test_old_recurring_master_is_truncated_not_deleted():
    ev = _timed("m", "canvas-agent-mat-1412-block0@localhost", "2026-08-31T16:30:00-04:00")
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20261223T235959Z"]
    svc = FakeService([ev])
    n = prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3))
    assert n == 0 and svc._events.deleted == []          # cut, not removed
    assert svc._events.patched == [("m", {"recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20260903T040000Z"]})]


def test_recurring_master_dry_run_touches_nothing():
    ev = _timed("m", "canvas-agent-mat-1412-block0@localhost", "2026-08-31T16:30:00-04:00")
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO"]
    svc = FakeService([ev])
    assert prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3), dry_run=True) == 0
    assert svc._events.patched == [] and svc._events.deleted == []


def test_current_recurring_master_is_kept():
    uid = "canvas-agent-mat-1412-block0@localhost"
    ev = _timed("m", uid, "2026-08-31T16:30:00-04:00")
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO"]
    svc = FakeService([ev])
    assert prune_orphans(svc, "primary", keep_uids={uid}, not_before=date(2026, 9, 3)) == 0
    assert svc._events.patched == []


def test_truncation_is_idempotent_across_runs():
    """A master cut on an earlier run is not re-patched or re-counted."""
    ev = _timed("m", "canvas-agent-mat-1412-block0@localhost", "2026-08-31T16:30:00-04:00")
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20260903T040000Z"]
    svc = FakeService([ev])
    assert prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3)) == 0
    assert svc._events.patched == [] and svc._events.deleted == []


def test_master_already_ending_earlier_is_left_alone():
    ev = _timed("m", "canvas-agent-mat-1412-block0@localhost", "2026-08-31T16:30:00-04:00")
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL=20260901T040000Z"]
    svc = FakeService([ev])
    assert prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3)) == 0
    assert svc._events.patched == []


def test_all_day_master_gets_a_date_until():
    """RFC 5545: UNTIL takes DTSTART's value type. An all-day master's is a DATE."""
    ev = _ev("m", "canvas-agent-mat-1412-block0@localhost")
    ev["start"] = {"date": "2026-08-31"}
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO;COUNT=30"]
    svc = FakeService([ev])
    assert prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3)) == 0
    # UNTIL is inclusive, so an all-day rule ending before the 3rd ends ON the 2nd.
    assert svc._events.patched == [("m", {"recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL=20260902"]})]


def test_master_ending_later_the_same_day_is_still_cut():
    """The floor is the START of today. An UNTIL later on the cutoff day
    would keep today's class, so it is not 'already ended'."""
    ev = _timed("m", "canvas-agent-mat-1412-block0@localhost", "2026-08-31T16:30:00-04:00")
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO,TH;UNTIL=20260903T235959Z"]
    svc = FakeService([ev])
    prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3))
    assert svc._events.patched == [("m", {"recurrence": ["RRULE:FREQ=WEEKLY;BYDAY=MO,TH;UNTIL=20260903T040000Z"]})]


def test_date_until_on_a_timed_master_is_read_as_inclusive():
    """A legacy DATE-valued UNTIL on the cutoff day admits that whole day."""
    ev = _timed("m", "canvas-agent-mat-1412-block0@localhost", "2026-08-31T16:30:00-04:00")
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL=20260903"]
    svc = FakeService([ev])
    prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3))
    assert len(svc._events.patched) == 1


def test_unreadable_until_is_rewritten():
    ev = _timed("m", "canvas-agent-mat-1412-block0@localhost", "2026-08-31T16:30:00-04:00")
    ev["recurrence"] = ["RRULE:FREQ=WEEKLY;BYDAY=MO;UNTIL=garbage"]
    svc = FakeService([ev])
    prune_orphans(svc, "primary", keep_uids=set(), not_before=date(2026, 9, 3))
    assert len(svc._events.patched) == 1


# ---- an empty family --------------------------------------------------------
# Nothing archived and no live block produced an event. The prefix helper
# returns (), and () must mean "no family", never "no scoping": a falsy
# check would have swept every study block and deadline this agent owns.

def test_empty_prefix_tuple_prunes_nothing():
    svc = FakeService([
        _ev("study", "canvas-agent-study-eco-1010-2026-09-10@localhost"),
        _ev("due", "canvas-agent-deadline-eco-1010-123@localhost"),
        _ev("cls", "canvas-agent-eco-1010-block0-2026-09-10@localhost"),
    ])
    assert prune_orphans(svc, "primary", keep_uids=set(), uid_prefix=()) == 0
    assert svc._events.deleted == []


def test_none_prefix_is_still_unscoped():
    svc = FakeService([_ev("a", "canvas-agent-anything@localhost")])
    assert prune_orphans(svc, "primary", keep_uids=set(), uid_prefix=None) == 1


# ---- 410 Gone on delete ----------------------------------------------------
# A lost response means the event is already gone and Google answers the
# retry with 410. That is the state the prune wanted.

class _Gone(Exception):
    def __init__(self, status):
        self.resp = type("R", (), {"status": status})()


class GoneEvents(FakeEvents):
    def __init__(self, existing, status):
        super().__init__(existing)
        self.status = status

    def delete(self, calendarId=None, eventId=None):
        self._page = None
        self._raise = _Gone(self.status)
        return self

    def execute(self):
        exc = getattr(self, "_raise", None)
        if exc is not None:
            self._raise = None
            raise exc
        return super().execute()


def test_410_on_delete_counts_as_removed():
    svc = FakeService([])
    svc._events = GoneEvents([_ev("a", "canvas-agent-old@localhost")], 410)
    assert prune_orphans(svc, "primary", keep_uids=set()) == 1


def test_other_delete_errors_still_surface():
    svc = FakeService([])
    svc._events = GoneEvents([_ev("a", "canvas-agent-old@localhost")], 404)
    with pytest.raises(_Gone):
        prune_orphans(svc, "primary", keep_uids=set())


def test_a_second_drop_filed_under_a_dated_archive_name_is_still_prunable(tmp_path):
    """registrar_import files a repeat drop as <code>.<date>.json; the
    family prefix must name the course, not the dated stem."""
    (tmp_path / "archived").mkdir()
    (tmp_path / "archived" / "JUD-2640.2026-09-05.json").write_text("{}")
    assert prunable_uid_prefixes(tmp_path, set()) == ("canvas-agent-jud-2640-block",)
