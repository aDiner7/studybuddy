"""Banner's Schedule Details page text becomes registrations and seeds files."""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

from studybuddy.registrar import RegistrarParseError, parse_schedule_page, seed_extract, seed_files

FIX = Path(__file__).parent / "fixtures"
FALL = (FIX / "registrar-fall-page.txt").read_text()
ZMAN = (FIX / "registrar-zman-page.txt").read_text()


def by_code(regs):
    return {(r.code, r.section): r for r in regs}


def test_fall_page_parses_every_row_and_joins_on_crn():
    regs = parse_schedule_page(FALL)
    assert [r.code for r in regs] == ["WDG-1010", "HES-1040", "ECO-1010", "ECO-1010"]
    w = by_code(regs)[("WDG-1010", "201")]
    assert w.term == "Fall 2026"
    assert w.title == "Intro to Widgets"
    assert w.crn == "90001" and w.status == "Registered" and w.credit_hours == 3
    assert w.class_begin == "2026-08-31" and w.class_end == "2027-01-05"
    assert len(w.meetings) == 1
    m = w.meetings[0]
    assert m.days == ["MO", "WE"] and m.start == "15:00" and m.end == "16:15"
    assert m.building == "Glueck Center" and m.room == "G519"
    assert m.first_day == "2026-08-31" and m.last_day == "2027-01-05"
    assert w.primary_instructor == "Pat Q. Example"
    assert w.instructors == ["Pat Q. Example", "Sam Second"]


def test_no_meeting_times_is_a_registration_without_meetings():
    h = by_code(parse_schedule_page(FALL))[("HES-1040", "JS2")]
    assert h.is_registered and h.credit_hours == 2.5
    assert h.meetings == [] and h.instructors == [] and h.primary_instructor is None


def test_waitlisted_section_is_recorded_not_registered():
    regs = by_code(parse_schedule_page(FALL))
    assert regs[("ECO-1010", "311")].status == "Waitlisted"
    assert not regs[("ECO-1010", "311")].is_registered
    assert regs[("ECO-1010", "261")].is_registered
    assert regs[("ECO-1010", "261")].meetings[0].start == "18:45"


def test_zman_page_two_blocks_and_a_room_of_none():
    regs = by_code(parse_schedule_page(ZMAN))
    s = regs[("JTH-1101", "F30")]
    assert s.is_zman and s.credit_hours == 7.5
    assert [(m.days, m.start, m.end, m.room) for m in s.meetings] == [
        (["TU", "TH"], "11:00", "12:00", None),
        (["MO", "WE"], "11:00", "13:00", "F306"),
    ]
    assert s.instructors == ["Lee Sixth", "Sam Second", "Jo Fifth"]
    p = regs[("JTH-1022", "F10")]
    assert p.meetings[0].days == ["MO", "TU", "WE", "TH"] and p.meetings[0].start == "09:00"


@pytest.mark.parametrize("mutate, message", [
    (lambda t: t.replace("Class Schedule for Fall 2026", ""), "Class Schedule for"),
    (lambda t: t.split("Intro to Widgets |")[0], "no Schedule Details"),
    (lambda t: t.replace("CRN: 90004", "CRN: 99999"), "not in the table"),
    (lambda t: t[t.index("Schedule\nSchedule Details"):], "table"),
    (lambda t: t + "\n" + ZMAN, "2 terms in one file"),
    (lambda t: t.replace("Intro to Widgets |", "Intro | to Widgets |"), "no Schedule Details block"),
    (lambda t: t.replace("Records: 4", "Intro to Widgets WDG 1010, 202 3 90001 Lecture x None 05/06/2026 Registered **Web Registered**05/06/2026\nRecords: 4"), "appears twice"),
    (lambda t: t.replace("Monday,Wednesday\nS\nM\nT\nW\nT\nF\nS\n03:00 PM", "S\nM\nT\nW\nT\nF\nS\n03:00 PM"), "no date range or days"),
    (lambda t: t.replace("Registered **Web Registered**05/06/2026\nHebrew", "Enrolled **Web Registered**05/06/2026\nHebrew"), "unknown registration status"),
])
def test_partial_pages_are_refused(mutate, message):
    with pytest.raises(RegistrarParseError, match=message):
        parse_schedule_page(mutate(FALL))


def test_windows_line_endings_and_trailing_spaces_parse_the_same():
    plain = parse_schedule_page(FALL)
    assert parse_schedule_page(FALL.replace("\n", "\r\n")) == plain
    assert parse_schedule_page("\n".join(l + "  " for l in FALL.splitlines())) == plain


def test_seed_extract_creates_a_minimal_extract():
    w = by_code(parse_schedule_page(FALL))[("WDG-1010", "201")]
    out, verdict = seed_extract(None, w, date(2026, 9, 5))
    assert verdict == "created"
    assert out["course_name"] == "Intro to Widgets (WDG 1010)"
    assert out["meeting_times"] == [{"days": ["MO", "WE"], "start": "15:00", "end": "16:15",
                                     "room": "Glueck Center G519", "label": None, "dates": []}]
    assert out["term_start"] == "2026-08-31" and out["term_end"] == "2027-01-05"
    assert out["components"] == [] and out["key_dates"] == []
    assert "registrar_import.py" in out["extracted_by"]


def test_seed_extract_keeps_syllabus_dates_on_an_agreeing_block_and_leaves_grading_alone():
    w = by_code(parse_schedule_page(FALL))[("WDG-1010", "201")]
    existing = {
        "course_name": "Widgets", "components": [{"name": "Final", "weight_pct": 100}],
        "key_dates": [{"title": "Final", "kind": "final", "date": "2026-12-20", "confidence": 1}],
        "meeting_times": [{"days": ["MO", "WE"], "start": "15:00", "end": "16:15", "room": "G519",
                           "label": None, "dates": ["2026-08-31", "2026-09-02"]}],
        "term_start": None, "term_end": None, "extracted_by": "hand",
    }
    out, verdict = seed_extract(existing, w, date(2026, 9, 5))
    assert verdict == "updated"
    assert out["meeting_times"][0]["dates"] == ["2026-08-31", "2026-09-02"]
    assert out["meeting_times"][0]["room"] == "Glueck Center G519"
    assert out["term_start"] == "2026-08-31"
    assert out["components"] == existing["components"] and out["key_dates"] == existing["key_dates"]
    assert out["extracted_by"].startswith("hand; registrar_import.py")


def test_seed_extract_replaces_a_block_the_registrar_contradicts():
    w = by_code(parse_schedule_page(FALL))[("WDG-1010", "201")]
    existing = {"course_name": "Widgets", "components": [], "key_dates": [],
                "meeting_times": [{"days": ["MO", "WE"], "start": "10:00", "end": "10:55", "room": None,
                                   "label": None, "dates": ["2026-08-31"], "dates_generated": True}]}
    out, verdict = seed_extract(existing, w, date(2026, 9, 5))
    assert verdict == "updated"
    assert out["meeting_times"] == [{"days": ["MO", "WE"], "start": "15:00", "end": "16:15",
                                     "room": "Glueck Center G519", "label": None, "dates": []}]


def test_seed_extract_never_overwrites_syllabus_term_dates():
    w = by_code(parse_schedule_page(FALL))[("WDG-1010", "201")]
    existing = {"course_name": "Widgets", "components": [], "key_dates": [],
                "meeting_times": [{"days": ["MO", "WE"], "start": "15:00", "end": "16:15",
                                   "room": "Glueck Center G519", "label": None, "dates": []}],
                "term_start": "2026-09-01", "term_end": "2026-12-23"}
    out, verdict = seed_extract(existing, w, date(2026, 9, 5))
    assert verdict == "unchanged"
    assert out["term_start"] == "2026-09-01" and out["term_end"] == "2026-12-23"


def test_seed_extract_is_unchanged_when_everything_agrees():
    w = by_code(parse_schedule_page(FALL))[("WDG-1010", "201")]
    out, _ = seed_extract(None, w, date(2026, 9, 5))
    again, verdict = seed_extract(out, w, date(2026, 9, 6))
    assert verdict == "unchanged" and again == out


def test_seed_files_dry_run_writes_nothing_and_apply_writes_everything(tmp_path):
    regs = parse_schedule_page(FALL) + parse_schedule_page(ZMAN)
    (tmp_path / "data").mkdir()
    rep = seed_files(regs, tmp_path, date(2026, 9, 5), apply=False)
    assert sorted(rep.created) == ["ECO-1010", "HES-1040", "JTH-1022", "JTH-1101", "WDG-1010"]
    assert rep.skipped == ["ECO-1010 section 311: Waitlisted"]
    assert not (tmp_path / "data" / "extracts").exists()
    assert not (tmp_path / "data" / "course-credits.json").exists()

    rep = seed_files(regs, tmp_path, date(2026, 9, 5), apply=True)
    ext = tmp_path / "data" / "extracts"
    assert sorted(p.name for p in ext.iterdir()) == [
        "ECO-1010.json", "HES-1040.json", "JTH-1022.json", "JTH-1101.json", "WDG-1010.json"]
    eco = json.loads((ext / "ECO-1010.json").read_text())
    assert eco["meeting_times"][0]["start"] == "18:45", "the registered section, not the waitlisted one"
    credits = json.loads((tmp_path / "data" / "course-credits.json").read_text())
    assert credits["credits"] == {"WDG-1010": 3, "HES-1040": 2.5, "ECO-1010": 3, "JTH-1022": 5, "JTH-1101": 7.5}
    assert credits["groups"]["morning"]["courses"] == ["JTH-1022", "JTH-1101"]
    # A track, not a GPA unit: Banner grades each morning class on its own.
    assert "grade" not in credits["groups"]["morning"]
    assert "credits" not in credits["groups"]["morning"]
    instr = json.loads((tmp_path / "data" / "course-instructors.json").read_text())
    assert instr["instructors"]["WDG-1010"] == {"name": "Pat Q. Example", "email": None}
    assert "HES-1040" not in instr["instructors"]
    assert any("no meeting times" in n for n in rep.notes)


def test_trust_extract_keeps_the_students_times_and_records_the_disagreement(tmp_path):
    regs = parse_schedule_page(ZMAN)
    ext = tmp_path / "data" / "extracts"; ext.mkdir(parents=True)
    mine = {"course_name": "Survey", "components": [], "key_dates": [], "meeting_times": [{"days": ["MO", "TU", "WE", "TH"], "start": "10:00", "end": "10:55",
                               "room": "Furst Hall F306", "label": None, "dates": ["2026-08-31"], "dates_generated": True}],
            "notes": "from Ari"}
    (ext / "JTH-1101.json").write_text(json.dumps(mine))
    rep = seed_files(regs, tmp_path, date(2026, 9, 5), apply=True, trust_extract={"JTH-1101"})
    assert "JTH-1101" in rep.updated
    out = json.loads((ext / "JTH-1101.json").read_text())
    assert out["meeting_times"] == mine["meeting_times"]
    assert "Registrar disagreed on 2026-09-05 (TUTH 11:00-12:00; MOWE 11:00-13:00)" in out["notes"]
    assert out["notes"].startswith("from Ari")
    rep2 = seed_files(regs, tmp_path, date(2026, 9, 5), apply=True, trust_extract={"JTH-1101"})
    assert "JTH-1101" in rep2.unchanged, "the note is written once"


def test_seed_files_does_not_overwrite_a_known_instructor_or_group_credits(tmp_path):
    regs = parse_schedule_page(ZMAN)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "course-credits.json").write_text(json.dumps(
        {"credits": {}, "groups": {"morning": {"name": "Morning", "courses": ["JTH-1022"], "credits": 2.5, "grade": "mean"}}}))
    (tmp_path / "data" / "course-instructors.json").write_text(json.dumps(
        {"instructors": {"JTH-1022": {"name": "Known Person", "email": "k@yu.edu"}}}))
    seed_files(regs, tmp_path, date(2026, 9, 5), apply=True)
    credits = json.loads((tmp_path / "data" / "course-credits.json").read_text())
    assert credits["groups"]["morning"]["credits"] == 2.5
    assert credits["groups"]["morning"]["courses"] == ["JTH-1022", "JTH-1101"]
    instr = json.loads((tmp_path / "data" / "course-instructors.json").read_text())
    assert instr["instructors"]["JTH-1022"] == {"name": "Known Person", "email": "k@yu.edu"}
    assert instr["instructors"]["JTH-1101"]["name"] == "Lee Sixth"


def test_a_recorded_disagreement_is_remembered_on_the_next_read(tmp_path):
    """The sweep re-reads Banner unattended. A disagreement Ari has already
    ruled on must not come back as "would update" every week, or the
    unattended apply would either churn his times or block on him."""
    regs = parse_schedule_page(ZMAN)
    ext = tmp_path / "data" / "extracts"; ext.mkdir(parents=True)
    mine = {"course_name": "Survey", "components": [], "key_dates": [], "meeting_times": [{"days": ["MO", "TU", "WE", "TH"], "start": "10:00", "end": "10:55",
                               "room": "Furst Hall F306", "label": None, "dates": ["2026-08-31"], "dates_generated": True}],
            "notes": "from Ari"}
    (ext / "JTH-1101.json").write_text(json.dumps(mine))
    seed_files(regs, tmp_path, date(2026, 9, 5), apply=True, trust_extract={"JTH-1101"})
    rep = seed_files(regs, tmp_path, date(2026, 9, 12), apply=True)      # no flag this time
    assert "JTH-1101" in rep.unchanged
    out = json.loads((ext / "JTH-1101.json").read_text())
    assert out["meeting_times"] == mine["meeting_times"]


def test_a_course_the_registrar_served_before_and_now_omits_is_archived(tmp_path):
    """Same provenance rule as roster.py: only a course the registrar itself
    listed as Registered before is ever touched. COM-1300 came from a
    syllabus, was never in these pages, and stays put."""
    regs = parse_schedule_page(ZMAN)
    ext = tmp_path / "data" / "extracts"; ext.mkdir(parents=True)
    (ext / "JUD-2640.json").write_text(json.dumps({"course_name": "Halachah", "meeting_times": []}))
    (ext / "COM-1300.json").write_text(json.dumps({"course_name": "Comp Sci", "meeting_times": []}))
    (tmp_path / "data" / "course-credits.json").write_text(json.dumps(
        {"credits": {"JUD-2640": 2.5, "COM-1300": 4}, "groups": {}}))
    (tmp_path / "data" / "course-instructors.json").write_text(json.dumps(
        {"instructors": {"JUD-2640": {"name": "Noah Whitfield", "email": None},
                         "COM-1300": {"name": "Judah Castellano", "email": None}}}))
    rep = seed_files(regs, tmp_path, date(2026, 9, 5), apply=False,
                     previous_codes={"JUD-2640", "JTH-1022", "JTH-1101"})
    assert rep.dropped == ["JUD-2640"]
    assert (ext / "JUD-2640.json").exists(), "a dry run moves nothing"
    rep = seed_files(regs, tmp_path, date(2026, 9, 5), apply=True,
                     previous_codes={"JUD-2640", "JTH-1022", "JTH-1101"})
    assert rep.dropped == ["JUD-2640"]
    assert not (ext / "JUD-2640.json").exists()
    assert (ext / "archived" / "JUD-2640.json").exists()
    assert (ext / "COM-1300.json").exists()
    credits = json.loads((tmp_path / "data" / "course-credits.json").read_text())
    assert "JUD-2640" not in credits["credits"] and credits["credits"]["COM-1300"] == 4
    instr = json.loads((tmp_path / "data" / "course-instructors.json").read_text())
    assert "JUD-2640" not in instr["instructors"]
    assert instr["instructors"]["COM-1300"]["name"] == "Judah Castellano"


def test_a_term_whose_page_was_not_read_drops_nothing(tmp_path, monkeypatch):
    """The scheduled session may save one term and not the other. The Zman
    courses must not be archived because only the Fall page arrived."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "registrar_import", Path(__file__).parent.parent / "scripts" / "registrar_import.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    data = tmp_path / "data"; ext = data / "extracts"; ext.mkdir(parents=True)
    (ext / "JTH-1022.json").write_text(json.dumps({"course_name": "Prayer", "meeting_times": []}))
    data.joinpath("registrar-schedule.json").write_text(json.dumps({"read_on": "2026-09-01", "registrations": [
        {"code": "JTH-1022", "term": "Zman Stav (Fall) 2026", "status": "Registered"},
        {"code": "WDG-1010", "term": "Fall 2026", "status": "Registered"}]}))
    page = tmp_path / "fall.txt"; page.write_text(FALL)
    monkeypatch.setattr(sys, "argv", ["registrar_import.py", str(page), "--apply"])
    mod.main()
    assert (ext / "JTH-1022.json").exists(), "its term was not read this run"


def test_a_page_with_fewer_rows_than_its_records_count_is_refused():
    """A half-loaded table would read as dropped courses on the unattended path."""
    partial = ZMAN.replace("Records: 2", "Records: 3")
    with pytest.raises(RegistrarParseError, match="Records: 3"):
        parse_schedule_page(partial)


def test_a_ruled_on_disagreement_does_not_swallow_a_later_registrar_change(tmp_path):
    """The marker is keyed on what the registrar said. Banner moving the
    course AGAIN is a new disagreement and must surface as updated."""
    regs = parse_schedule_page(ZMAN)
    ext = tmp_path / "data" / "extracts"; ext.mkdir(parents=True)
    mine = {"course_name": "Survey", "components": [], "key_dates": [], "meeting_times": [{"days": ["MO"], "start": "10:00", "end": "10:55", "room": None, "label": None, "dates": []}],
            "notes": ""}
    (ext / "JTH-1101.json").write_text(json.dumps(mine))
    seed_files(regs, tmp_path, date(2026, 9, 5), apply=True, trust_extract={"JTH-1101"})
    moved = parse_schedule_page(ZMAN.replace("11:00 AM - 12:00 PM", "02:00 PM - 03:00 PM"))
    rep = seed_files(moved, tmp_path, date(2026, 9, 12), apply=False)
    assert "JTH-1101" in rep.updated


def _import_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "registrar_import", Path(__file__).parent.parent / "scripts" / "registrar_import.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def test_a_course_that_moved_terms_is_not_dropped_when_both_pages_are_read(tmp_path, monkeypatch):
    mod = _import_module()
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    data = tmp_path / "data"; ext = data / "extracts"; ext.mkdir(parents=True)
    (ext / "WDG-1010.json").write_text(json.dumps({"course_name": "Widgets", "meeting_times": []}))
    data.joinpath("registrar-schedule.json").write_text(json.dumps({"read_on": "2026-09-01", "registrations": [
        {"code": "WDG-1010", "term": "Zman Stav (Fall) 2026", "status": "Registered"}]}))
    fall = tmp_path / "fall.txt"; fall.write_text(FALL)
    zman = tmp_path / "zman.txt"; zman.write_text(ZMAN)
    monkeypatch.setattr(sys, "argv", ["registrar_import.py", str(fall), str(zman), "--apply"])
    mod.main()
    assert (ext / "WDG-1010.json").exists(), "it is registered in Fall now; that is a move, not a drop"


def test_a_page_for_a_finished_term_is_refused_before_any_write(tmp_path, monkeypatch, capsys):
    mod = _import_module()
    monkeypatch.setattr(mod, "ROOT", tmp_path)
    (tmp_path / "data").mkdir()
    old = FALL.replace("Class Begin: 08/31/2026", "Class Begin: 01/20/2026").replace("Class End: 01/05/2027", "Class End: 05/20/2026")
    page = tmp_path / "spring.txt"; page.write_text(old)
    monkeypatch.setattr(sys, "argv", ["registrar_import.py", str(page), "--apply"])
    assert mod.main() == 1
    assert not (tmp_path / "data" / "extracts").exists()
    assert "not a current term" in capsys.readouterr().err


def test_seed_extract_caps_term_end_at_the_last_regular_class_day():
    """Banner's Class End is the exam-period end; the weekly rule must stop
    where classes stop, or a fortnight of classes is invented."""
    w = by_code(parse_schedule_page(FALL))[("WDG-1010", "201")]
    out, _ = seed_extract(None, w, date(2026, 9, 5), last_class="2026-12-23")
    assert out["term_end"] == "2026-12-23" and out["term_start"] == "2026-08-31"


def test_seed_extract_fills_a_blank_term_end_with_the_capped_date():
    w = by_code(parse_schedule_page(FALL))[("WDG-1010", "201")]
    existing, _ = seed_extract(None, w, date(2026, 9, 1))
    existing["term_end"] = None
    out, verdict = seed_extract(existing, w, date(2026, 9, 5), last_class="2026-12-23")
    assert verdict == "updated" and out["term_end"] == "2026-12-23"


def test_a_last_class_day_outside_the_term_is_ignored():
    """The calendar file describes one term; a page for another term keeps Banner's date."""
    w = by_code(parse_schedule_page(FALL))[("WDG-1010", "201")]
    out, _ = seed_extract(None, w, date(2026, 9, 5), last_class="2026-05-20")
    assert out["term_end"] == "2027-01-05"


def test_seed_files_reads_the_last_class_days_per_track(tmp_path):
    regs = parse_schedule_page(FALL) + parse_schedule_page(ZMAN)
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "yu-no-class-days.json").write_text(json.dumps(
        {"last_regular_class_day": {"uts": "2026-12-17", "general": "2026-12-23"}}))
    seed_files(regs, tmp_path, date(2026, 9, 5), apply=True)
    ext = tmp_path / "data" / "extracts"
    assert json.loads((ext / "WDG-1010.json").read_text())["term_end"] == "2026-12-23"
    assert json.loads((ext / "JTH-1101.json").read_text())["term_end"] == "2026-12-17"


def _reg(meetings, code="WDG-1010"):
    from studybuddy.registrar import MeetingBlock, Registration
    return Registration(term="Fall 2026", code=code, title="Intro to Widgets", section="201", crn="90001",
                        status="Registered", credit_hours=3, class_begin="2026-08-31", class_end="2027-01-05",
                        meetings=[MeetingBlock(**m) for m in meetings])


FULL = dict(days=["MO", "WE"], start="15:00", end="16:15", building="Glueck", room="G519",
            first_day="2026-08-31", last_day="2027-01-05")


def test_a_block_meeting_for_part_of_the_term_keeps_its_own_dates():
    """Banner gives each block a range; a half-term block must not run all term."""
    half = {**FULL, "first_day": "2026-08-31", "last_day": "2026-10-16"}
    out, _ = seed_extract(None, _reg([half]), date(2026, 9, 5))
    assert out["meeting_times"][0]["first_day"] == "2026-08-31"
    assert out["meeting_times"][0]["last_day"] == "2026-10-16"
    out, _ = seed_extract(None, _reg([FULL]), date(2026, 9, 5))
    assert "first_day" not in out["meeting_times"][0]      # full term: nothing to say


def test_a_mid_term_room_change_is_two_blocks_not_one_twice():
    """Same days and times, two ranges, two rooms: one old block must not be kept twice."""
    before = {**FULL, "last_day": "2026-10-16", "room": "G519"}
    after = {**FULL, "first_day": "2026-10-19", "room": "G601"}
    old, _ = seed_extract(None, _reg([FULL]), date(2026, 9, 1))
    out, verdict = seed_extract(old, _reg([before, after]), date(2026, 9, 5))
    assert verdict == "updated"
    blocks = out["meeting_times"]
    assert len(blocks) == 2 and blocks[0] != blocks[1]
    assert [b["room"] for b in blocks] == ["Glueck G519", "Glueck G601"]
    assert [(b.get("first_day"), b.get("last_day")) for b in blocks] == [
        ("2026-08-31", "2026-10-16"), ("2026-10-19", "2027-01-05")]


def test_the_report_shows_the_old_and_new_times_of_a_disagreement(tmp_path):
    """The student rules on JTH-1101 from the dry run, not by opening the JSON."""
    regs = parse_schedule_page(FALL)
    (tmp_path / "data").mkdir()
    seed_files(regs, tmp_path, date(2026, 9, 1), apply=True)
    p = tmp_path / "data" / "extracts" / "WDG-1010.json"
    ext = json.loads(p.read_text())
    ext["meeting_times"][0]["start"], ext["meeting_times"][0]["end"] = "14:00", "15:15"
    p.write_text(json.dumps(ext))
    rep = seed_files(regs, tmp_path, date(2026, 9, 5), apply=False)
    assert rep.updated == ["WDG-1010"]
    assert rep.changes == ["WDG-1010: extract has MOWE 14:00-15:15; registrar says MOWE 15:00-16:15"]
