"""Adding and dropping courses -- especially the not-dropping."""
from studybuddy.roster import (ABSENT_RUNS_BEFORE_REMOVAL, dropped_codes,
                                 load_roster, reconcile, save_roster)

KNOWN = {"POL-1101", "PHY-1021", "FYWR-1020"}


def test_a_new_canvas_course_is_reported():
    got = reconcile(["POL-1101", "ECO-1010"], {"POL-1101": {"missing": 0}}, KNOWN)
    assert got.added == ["ECO-1010"]
    assert got.removed == []


def test_a_course_the_repo_already_has_is_not_reported_every_run():
    got = reconcile(["POL-1101"], {"POL-1101": {"missing": 0}}, KNOWN)
    assert got.added == []


def test_a_course_canvas_NEVER_served_is_never_removed():
    """The rule that matters. FYWR-1020 has never been in Canvas -- its
    schedule came from the registrar -- so "not in Canvas" is its normal
    state, not evidence Ari dropped it. A naive rule deletes his current
    writing class on the first run."""
    roster = {"POL-1101": {"missing": 0}}          # FYWR was never seen
    for _ in range(ABSENT_RUNS_BEFORE_REMOVAL + 3):
        got = reconcile(["POL-1101"], roster, KNOWN)
        roster = got.roster
        assert "FYWR-1020" not in got.removed


def test_a_course_canvas_served_and_then_stopped_is_removed_after_two_runs():
    roster = {"POL-1101": {"missing": 0}, "ECO-1010": {"missing": 0}}
    first = reconcile(["POL-1101"], roster, KNOWN | {"ECO-1010"})
    assert first.removed == []
    assert first.pending == {"ECO-1010": 1}
    second = reconcile(["POL-1101"], first.roster, KNOWN | {"ECO-1010"})
    assert second.removed == ["ECO-1010"]


def test_one_missing_run_does_not_remove_anything():
    """A single partial page from the API must not delete a term's work."""
    roster = {"ECO-1010": {"missing": 0}}
    got = reconcile(["POL-1101"], roster, KNOWN | {"ECO-1010"})
    assert got.removed == []


def test_reappearing_before_the_threshold_resets_the_count():
    roster = {"ECO-1010": {"missing": 0}}
    once = reconcile(["POL-1101"], roster, KNOWN | {"ECO-1010"})
    assert once.pending == {"ECO-1010": 1}
    back = reconcile(["POL-1101", "ECO-1010"], once.roster, KNOWN | {"ECO-1010"})
    assert back.removed == [] and back.roster["ECO-1010"]["missing"] == 0


def test_a_failed_fetch_decides_nothing():
    """An expired token and "dropped every class" look identical from here."""
    got = reconcile(None, {"ECO-1010": {"missing": 5}}, KNOWN)
    assert got.removed == [] and got.added == []
    assert "could not be reached" in got.refused


def test_an_empty_canvas_response_decides_nothing():
    got = reconcile([], {"ECO-1010": {"missing": 5}}, KNOWN)
    assert got.removed == [] and got.added == []
    assert "no courses at all" in got.refused


def test_the_roster_round_trips(tmp_path):
    path = tmp_path / "roster.json"
    save_roster({"ECO-1010": {"missing": 1}}, path)
    assert load_roster(path) == {"ECO-1010": {"missing": 1}}


def test_an_unreadable_roster_is_empty_which_removes_nothing(tmp_path):
    path = tmp_path / "roster.json"
    path.write_text("{not json")
    assert load_roster(path) == {}
    got = reconcile(["POL-1101"], load_roster(path), KNOWN)
    assert got.removed == []


# ------------------------------------------------------------ dropped_codes

def test_an_archived_extract_with_no_live_twin_is_dropped(tmp_path):
    (tmp_path / "ECO-1010.json").write_text("{}")
    (tmp_path / "archived").mkdir()
    (tmp_path / "archived" / "JUD-2640.json").write_text("{}")
    assert dropped_codes(tmp_path) == {"JUD-2640"}


def test_a_re_enrolled_course_is_not_dropped(tmp_path):
    """The archived copy stays behind when a course comes back; live wins."""
    (tmp_path / "MAT-1412.json").write_text("{}")
    (tmp_path / "archived").mkdir()
    (tmp_path / "archived" / "MAT-1412.json").write_text("{}")
    assert dropped_codes(tmp_path) == set()


def test_a_second_drop_filed_under_a_dated_name_still_names_the_course(tmp_path):
    (tmp_path / "archived").mkdir()
    (tmp_path / "archived" / "JUD-2640.2026-09-05.json").write_text("{}")
    assert dropped_codes(tmp_path) == {"JUD-2640"}


def test_no_archive_dir_means_nothing_dropped(tmp_path):
    assert dropped_codes(tmp_path) == set()


# ------------------------------------------------------------ roster_sync HELD

def test_roster_sync_names_a_held_course_and_does_not_ask_for_its_extract(tmp_path, monkeypatch, capsys):
    """Canvas still serves JUD-2640 the day after the registrar archived it.
    The sweep must not report it NEW (that asks for the extract to be written
    again), and it must SAY the course is held -- an archive made by mistake
    has no other way to be noticed."""
    import sys
    sys.path.insert(0, "scripts")
    import roster_sync
    ext = tmp_path / "extracts"; ext.mkdir(); (ext / "archived").mkdir()
    (ext / "TAN-1051.json").write_text("{}")
    (ext / "archived" / "JUD-2640.json").write_text("{}")
    monkeypatch.setattr(roster_sync, "EXTRACT_DIR", ext)
    monkeypatch.setattr(roster_sync, "ARCHIVE", ext / "archived")
    monkeypatch.setattr(roster_sync, "ROSTER", tmp_path / "roster.json")
    monkeypatch.setattr(roster_sync, "canvas_courses",
                        lambda: [("JUD-2640", "79885", "Halachah"), ("TAN-1051", "1", "Parsha")])
    rc = roster_sync.main([])
    out = capsys.readouterr().out
    assert "HELD JUD-2640" in out and "archived/JUD-2640.json" in out
    assert "NEW" not in out
    assert rc == 0
    # The held course is not in the roster either: when Canvas finally drops
    # it there is nothing to count down and nothing left to archive.
    assert "JUD-2640" not in load_roster(tmp_path / "roster.json")
