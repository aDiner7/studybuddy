"""The sweep cannot read Banner; it says when the snapshot is old enough that somebody should."""
import json
import pathlib
import sys
from datetime import date

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

import registrar_check as rc


def snapshot(tmp_path, read_on):
    p = tmp_path / "registrar-schedule.json"
    p.write_text(json.dumps({"read_on": read_on, "registrations": []}))
    return p


def test_a_fresh_snapshot_is_current(tmp_path):
    code, msg = rc.check(snapshot(tmp_path, "2026-09-05"), date(2026, 9, 8), max_age=7, roster_changed=False)
    assert code == 0 and "3 day(s) old" in msg


def test_a_week_old_snapshot_asks_for_a_re_read(tmp_path):
    code, msg = rc.check(snapshot(tmp_path, "2026-09-01"), date(2026, 9, 8), max_age=7, roster_changed=False)
    assert code == 10 and "re-read" in msg


def test_an_enrolment_change_on_canvas_asks_regardless_of_age(tmp_path):
    """Canvas lags Banner; when Canvas finally shows the change, Banner has
    had it for a day. But the reverse also holds: the sweep noticing a
    Canvas change is the best signal that the snapshot is behind."""
    code, msg = rc.check(snapshot(tmp_path, "2026-09-08"), date(2026, 9, 8), max_age=7, roster_changed=True)
    assert code == 10 and "enrolment changed" in msg


def test_no_snapshot_at_all_is_reported_not_crashed(tmp_path):
    code, msg = rc.check(tmp_path / "missing.json", date(2026, 9, 8), max_age=7, roster_changed=False)
    assert code == 10 and "no registrar snapshot" in msg


def test_the_canvas_signal_outlives_the_sweep_until_an_apply_answers_it(tmp_path):
    """The sweep runs at 07:00 and prints to a log nobody reads; the session
    that can re-read Banner runs at 02:00 the next day and must still see it."""
    marker = tmp_path / "reread-requested"
    s = snapshot(tmp_path, "2026-09-08")
    code, _ = rc.check(s, date(2026, 9, 8), max_age=7, roster_changed=True, marker=marker)
    assert code == 10 and marker.exists()
    code, msg = rc.check(s, date(2026, 9, 9), max_age=7, roster_changed=False, marker=marker)
    assert code == 10 and "enrolment changed" in msg
    marker.unlink()                                  # what registrar_import --apply does
    code, _ = rc.check(s, date(2026, 9, 9), max_age=7, roster_changed=False, marker=marker)
    assert code == 0


def test_an_unreadable_snapshot_is_an_error_not_a_re_read(tmp_path):
    p = tmp_path / "registrar-schedule.json"; p.write_text("[]")
    code, msg = rc.check(p, date(2026, 9, 8), max_age=7, roster_changed=False)
    assert code == 1
