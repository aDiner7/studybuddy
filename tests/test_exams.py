"""Mock exams: what an exam covers decides which notes feed it.

The rules under test are the ones that cost marks when wrong:

  - a non-cumulative exam covers only what came AFTER the previous exam
  - coverage stated in chapters beats the date window
  - unknown coverage is said out loud, never assumed
  - a lecture recorded after the mocks were written re-stages them
  - the papers are staged one week out, at moderate / hard / extra-hard
  - material from recorded lectures is named and weighted above the slides
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
from datetime import date

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))

from studybuddy.exams import (  # noqa: E402
    LEAD_DAYS, LEVELS, Exam, brief, chapter_of, chapters_named, exam_key,
    fingerprint, parse_brief, sources_for, window,
)
from studybuddy.notes import Note  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def exam(title="Exam 2", on=date(2026, 11, 18), kind="exam", cumulative=None,
         covers=None, quote=None, course="ECO-1010"):
    return Exam(course=course, title=title, on=on, kind=kind,
                cumulative=cumulative, covers=covers, coverage_quote=quote)


def note(title, week, course="ECO-1010", body=""):
    return Note(course=course, week=week, title=title, kind="notes", body=body)


LECTURE = "Source deck: New Recording 47.m4a (lecture, 2 Nov 15:01)"
SLIDES = "Source deck: E Ch 6 Supply.pptx"


# ---- window -----------------------------------------------------------------

def test_a_non_cumulative_exam_starts_after_the_previous_exam():
    first, second = exam("Exam 1", date(2026, 10, 21)), exam("Exam 2")
    assert window(second, [first, second]) == \
        (date(2026, 10, 21), date(2026, 11, 18))


def test_the_first_exam_starts_at_term_start():
    first, second = exam("Exam 1", date(2026, 10, 21)), exam("Exam 2")
    assert window(first, [first, second]) == \
        (None, date(2026, 10, 21))


def test_a_cumulative_exam_goes_back_to_the_start_of_term():
    first = exam("Exam 1", date(2026, 10, 21))
    final = exam("Final", date(2026, 12, 15), kind="final", cumulative=True)
    assert window(final, [first, final])[0] is None


def test_a_final_with_unknown_coverage_is_NOT_assumed_cumulative():
    """A guessed 'cumulative' doubles the material and the study hours; a
    guessed 'not cumulative' drops half the exam. Neither is the tool's call,
    so the window is the conservative one and the brief SAYS it is a guess."""
    first = exam("Exam 1", date(2026, 10, 21))
    final = exam("Final", date(2026, 12, 15), kind="final")
    assert window(final, [first, final])[0] == date(2026, 10, 21)


# ---- chapters -----------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Chapters 1-7", {"1", "2", "3", "4", "5", "6", "7"}),
    ("chapters 1 to 4", {"1", "2", "3", "4"}),
    ("Ch. 5, 6 and 8", {"5", "6", "8"}),
    ("through Chapter 3", {"1", "2", "3"}),
    ("up to and including chapter 2", {"1", "2"}),
    ("everything since the midterm", set()),
    (None, set()),
])
def test_chapters_named_in_a_coverage_statement(text, expected):
    assert chapters_named(text) == expected


def test_chapter_of_a_note_title():
    assert chapter_of("Chapter 2 — Thinking Like an Economist") == "2"
    assert chapter_of("Ch 14: Monopoly") == "14"
    assert chapter_of("Syllabus and course map") is None
    # A practice set spanning chapters belongs to no single chapter.
    assert chapter_of("Practice Chapters 1-2") is None


# ---- sources ------------------------------------------------------------------

def test_notes_outside_the_window_are_excluded(tmp_path):
    notes = [note("Basics", "2026-08-31"),
             note("Trade", "2026-10-26"),
             note("Monopoly", "2026-11-23")]        # after the exam
    picked = sources_for(exam(), notes, [], start=date(2026, 10, 21),
                         end=date(2026, 11, 18))
    assert [n.title for n in picked.notes] == ["Trade"]


def test_transcripts_are_placed_by_the_date_in_their_name(tmp_path):
    t = tmp_path / "ECO-1010"
    t.mkdir()
    inside = t / "2026-11-02-new-recording-60.txt"
    before = t / "2026-10-05-new-recording-40.txt"
    undated = t / "lecture.txt"
    for p in (inside, before, undated):
        p.write_text("x")
    picked = sources_for(exam(), [], [inside, before, undated],
                         start=date(2026, 10, 21), end=date(2026, 11, 18))
    assert picked.transcripts == [inside]


def test_stated_chapters_beat_the_date_window():
    """ECO-1010 posted the whole term on day one, so every chapter note sits
    in the first week. By date, Exam 2 would see nothing; by the chapters the
    syllabus names, it sees exactly the right decks."""
    notes = [note("Chapter 1 — Basics", "2026-08-31"),
             note("Chapter 5 — Elasticity", "2026-08-31"),
             note("Chapter 7 — Consumers", "2026-08-31"),
             note("Chapter 9 — Trade policy", "2026-08-31"),
             note("Syllabus and course map", "2026-08-31")]
    picked = sources_for(exam(covers="Chapters 5-7"), notes, [],
                         start=date(2026, 10, 21), end=date(2026, 11, 18))
    assert [n.title for n in picked.notes] == ["Chapter 5 — Elasticity",
                                              "Chapter 7 — Consumers"]


def test_fingerprint_changes_when_a_source_is_added(tmp_path):
    t = tmp_path / "a.txt"
    t.write_text("x")
    one = sources_for(exam(), [note("A", "2026-11-02")], [], None, date(2026, 11, 18))
    two = sources_for(exam(), [note("A", "2026-11-02")],
                      [tmp_path / "2026-11-02-a.txt"], None, date(2026, 11, 18))
    assert fingerprint(one) != fingerprint(two)


# ---- brief --------------------------------------------------------------------

def test_the_brief_says_when_coverage_is_not_stated():
    text = brief(exam(), sources_for(exam(), [note("Trade", "2026-10-26")], [],
                                     date(2026, 10, 21), date(2026, 11, 18)),
                 start=date(2026, 10, 21))
    assert "Coverage: NOT STATED" in text
    assert "assumed" in text
    assert "since Exam 1" not in text          # the brief knows dates, not titles
    assert "2026-10-21" in text
    assert "data/notes/ECO-1010/2026-10-26-trade.md" in text


def test_the_brief_quotes_the_coverage_statement():
    e = exam(cumulative=False, covers="Chapters 5-7",
             quote="Exam 2 covers chapters 5 through 7.")
    text = brief(e, sources_for(e, [], [], None, e.on), start=None)
    assert "Coverage: Chapters 5-7" in text
    assert "not cumulative" in text
    assert "Exam 2 covers chapters 5 through 7." in text


def test_the_brief_round_trips_its_fields():
    e = exam(cumulative=False, covers="Chapters 5-7")
    picked = sources_for(e, [note("Chapter 5 — Elasticity", "2026-08-31")],
                         [], None, e.on)
    fields = parse_brief(brief(e, picked, start=None))
    assert fields["course"] == "ECO-1010"
    assert fields["title"] == "Exam 2"
    assert fields["date"] == "2026-11-18"
    assert fields["levels"] == "moderate, hard, extra-hard"
    assert fields["sources_hash"] == fingerprint(picked)


def test_the_brief_asks_for_moderate_hard_and_extra_hard_papers():
    """Ari: three mocks, starting at moderate. An easy paper is recall the
    quizzes already cover; the third paper goes past the real exam."""
    assert LEVELS == ("moderate", "hard", "extra-hard")
    text = brief(exam(), sources_for(exam(), [], [], None, exam().on), start=None)
    assert "- moderate:" in text and "- hard:" in text and "- extra-hard:" in text
    assert "easy" not in text


def test_the_brief_names_lecture_material_and_weights_it_above_slides():
    """Lecturers examine what they SAID in class more than what the slides
    say. A note written from a recording is marked as such and the papers
    are told to lean on it; a raw transcript counts the same way."""
    e = exam()
    notes = [note("Supply", "2026-11-02", body=SLIDES),
             note("Sovereignty", "2026-11-02", body=LECTURE)]
    picked = sources_for(e, notes, [], date(2026, 10, 21), e.on)
    text = brief(e, picked, start=date(2026, 10, 21))
    assert "2026-11-02-sovereignty.md — Sovereignty — from a recorded lecture" in text
    assert "2026-11-02-supply.md — Supply\n" in text
    assert "## Weighting" in text
    assert "recorded lecture" in text.split("## Weighting")[1]


def test_a_transcript_alone_turns_the_weighting_on(tmp_path):
    e = exam()
    t = tmp_path / "2026-11-02-new-recording-60.txt"
    t.write_text("x")
    picked = sources_for(e, [note("Supply", "2026-11-02", body=SLIDES)], [t],
                         date(2026, 10, 21), e.on)
    assert "## Weighting" in brief(e, picked, start=date(2026, 10, 21))


def test_without_lecture_material_the_brief_says_nothing_about_weighting():
    e = exam()
    picked = sources_for(e, [note("Supply", "2026-11-02", body=SLIDES)], [],
                         date(2026, 10, 21), e.on)
    text = brief(e, picked, start=date(2026, 10, 21))
    assert "## Weighting" not in text
    assert "recorded lecture" not in text


def test_a_note_rewritten_from_a_recording_changes_the_fingerprint():
    """Same file, now written from the lecture instead of the deck: the
    papers should be redone, so the source set counts as changed."""
    e = exam()
    slides = sources_for(e, [note("Supply", "2026-11-02", body=SLIDES)], [], None, e.on)
    spoken = sources_for(e, [note("Supply", "2026-11-02", body=LECTURE)], [], None, e.on)
    assert fingerprint(slides) != fingerprint(spoken)


def test_exam_key_is_stable_and_filesystem_safe():
    assert exam_key(exam(title="Mid-term Exam", course="POL-1301")) == \
        "POL-1301-mid-term-exam"


# ---- staging script -----------------------------------------------------------

def _env(tmp_path):
    return {"PYTHONPATH": "src", "PATH": "/usr/bin:/bin",
            "STUDYBUDDY_EXTRACT_DIR": str(tmp_path / "extracts"),
            "STUDYBUDDY_NOTES_DIR": str(tmp_path / "notes"),
            "STUDYBUDDY_TRANSCRIPT_DIR": str(tmp_path / "transcripts"),
            "STUDYBUDDY_EXAM_DIR": str(tmp_path / "exams"),
            "STUDYBUDDY_EXAM_REGISTRY": str(tmp_path / "exam-docs.json")}


def _extract(tmp_path, key_dates):
    d = tmp_path / "extracts"
    d.mkdir(exist_ok=True)
    (d / "ECO-1010.json").write_text(json.dumps({
        "course_name": "Economics", "components": [], "key_dates": key_dates, "term_start": "2026-08-26"}))


def _run(tmp_path, *args):
    return subprocess.run(
        [sys.executable, "scripts/exam_prep.py", "--today", "2026-11-06", *args],
        cwd=ROOT, capture_output=True, text=True, env=_env(tmp_path))


def test_an_exam_more_than_a_week_out_is_not_staged(tmp_path):
    """Ari: one week before. Today is the 6th; the 14th is eight days out."""
    assert LEAD_DAYS == 7
    _extract(tmp_path, [{"title": "Exam 2", "kind": "exam",
                         "date": "2026-11-14", "confidence": 1}])
    result = _run(tmp_path)
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "exams").exists() or not list((tmp_path / "exams").iterdir())


def test_an_exam_exactly_a_week_out_is_staged(tmp_path):
    _extract(tmp_path, [{"title": "Exam 2", "kind": "exam",
                         "date": "2026-11-13", "confidence": 1}])
    assert _run(tmp_path).returncode == 10
    assert (tmp_path / "exams" / "ECO-1010-exam-2.md").exists()


def test_an_exam_within_a_week_is_staged_once(tmp_path):
    _extract(tmp_path, [{"title": "Exam 1", "kind": "exam",
                         "date": "2026-10-21", "confidence": 1},
                        {"title": "Exam 2", "kind": "exam",
                         "date": "2026-11-12", "confidence": 1}])
    n = tmp_path / "notes" / "ECO-1010"
    n.mkdir(parents=True)
    (n / "2026-10-26-trade.md").write_text(
        "---\ncourse: ECO-1010\nweek: 2026-10-26\ntitle: Trade\n---\nbody\n")
    first = _run(tmp_path)
    assert first.returncode == 10, first.stderr
    path = tmp_path / "exams" / "ECO-1010-exam-2.md"
    assert path.exists()
    assert "2026-10-26-trade.md" in path.read_text()
    # Same inputs, second run: nothing to do.
    assert _run(tmp_path).returncode == 0


def test_a_tbd_exam_date_stages_nothing(tmp_path):
    _extract(tmp_path, [{"title": "Final Exam", "kind": "final",
                         "date": "TBD", "confidence": 0}])
    assert _run(tmp_path).returncode == 0


def test_a_new_transcript_re_stages_a_written_exam(tmp_path):
    """The mocks were written on the 6th; a lecture recorded on the 9th is
    on the exam too. The registry entry is marked stale and the brief is
    rewritten so the session regenerates rather than leaving a hole."""
    _extract(tmp_path, [{"title": "Exam 2", "kind": "exam",
                         "date": "2026-11-12", "confidence": 1}])
    assert _run(tmp_path).returncode == 10
    fields = parse_brief((tmp_path / "exams" / "ECO-1010-exam-2.md").read_text())
    (tmp_path / "exam-docs.json").write_text(json.dumps({"exams": {
        "ECO-1010-exam-2": {"course": "ECO-1010", "title": "Exam 2",
                            "sources_hash": fields["sources_hash"],
                            "moderate": "u", "hard": "u", "extra-hard": "u"}}}))
    assert _run(tmp_path).returncode == 0        # written and unchanged
    t = tmp_path / "transcripts" / "ECO-1010"
    t.mkdir(parents=True)
    (t / "2026-11-09-new-recording-70.txt").write_text("x")
    again = _run(tmp_path)
    assert again.returncode == 10, again.stderr
    registry = json.loads((tmp_path / "exam-docs.json").read_text())
    assert registry["exams"]["ECO-1010-exam-2"]["stale"] is True


def test_a_brief_staged_under_the_old_tiers_is_rewritten_and_its_papers_marked_stale(tmp_path):
    """ECO-1010 Exam 1 was staged on 2026-09-02 with easy / moderate / hard.
    Same sources, same coverage: only the tiers changed. That brief must
    still be rewritten, or the old papers stand forever."""
    _extract(tmp_path, [{"title": "Exam 2", "kind": "exam",
                         "date": "2026-11-12", "confidence": 1}])
    assert _run(tmp_path).returncode == 10
    path = tmp_path / "exams" / "ECO-1010-exam-2.md"
    fields = parse_brief(path.read_text())
    old = "\n".join(line for line in path.read_text().splitlines()
                    if not line.startswith("levels:")) + "\n"
    path.write_text(old)
    (tmp_path / "exam-docs.json").write_text(json.dumps({"exams": {
        "ECO-1010-exam-2": {"course": "ECO-1010", "title": "Exam 2",
                            "sources_hash": fields["sources_hash"],
                            "easy": "u", "moderate": "u", "hard": "u"}}}))
    assert _run(tmp_path).returncode == 10
    assert "levels: moderate, hard, extra-hard" in path.read_text()
    registry = json.loads((tmp_path / "exam-docs.json").read_text())
    assert registry["exams"]["ECO-1010-exam-2"]["stale"] is True


def test_coverage_recorded_after_staging_rewrites_the_brief(tmp_path):
    """ECO-1010 was staged as NOT STATED; the syllabus then turned out to say
    'Exam 1 — Chapters 1-5'. Recording that must reach the brief, or the
    papers are written against the assumption instead of the fact."""
    _extract(tmp_path, [{"title": "Exam 2", "kind": "exam",
                         "date": "2026-11-12", "confidence": 1}])
    assert _run(tmp_path).returncode == 10
    assert _run(tmp_path).returncode == 0
    _extract(tmp_path, [{"title": "Exam 2", "kind": "exam",
                         "date": "2026-11-12", "confidence": 1,
                         "cumulative": False, "covers": "Chapters 5-7"}])
    assert _run(tmp_path).returncode == 10
    text = (tmp_path / "exams" / "ECO-1010-exam-2.md").read_text()
    assert "Coverage: Chapters 5-7" in text
    assert "NOT STATED" not in text


# ---- registration -------------------------------------------------------------

QUIZ = "QUESTIONS\n1. What is opportunity cost?\n\nANSWERS\n1. The next best thing given up.\n"


def _register(tmp_path, moderate=QUIZ, hard=QUIZ, extra_hard=QUIZ):
    _extract(tmp_path, [{"title": "Exam 2", "kind": "exam",
                         "date": "2026-11-12", "confidence": 1}])
    assert _run(tmp_path).returncode == 10
    for level, text in (("moderate", moderate), ("hard", hard),
                        ("extra-hard", extra_hard)):
        (tmp_path / f"{level}.txt").write_text(text)
    return subprocess.run(
        [sys.executable, "scripts/add_exam.py", "--course", "ECO-1010",
         "--title", "Exam 2",
         "--moderate-url", "https://docs.google.com/document/d/m/edit",
         "--hard-url", "https://docs.google.com/document/d/h/edit",
         "--extra-hard-url", "https://docs.google.com/document/d/x/edit",
         "--moderate-file", str(tmp_path / "moderate.txt"),
         "--hard-file", str(tmp_path / "hard.txt"),
         "--extra-hard-file", str(tmp_path / "extra-hard.txt")],
        cwd=ROOT, capture_output=True, text=True, env=_env(tmp_path))


def test_registering_three_mocks_records_urls_and_keeps_the_text(tmp_path):
    result = _register(tmp_path)
    assert result.returncode == 0, result.stderr
    registry = json.loads((tmp_path / "exam-docs.json").read_text())
    entry = registry["exams"]["ECO-1010-exam-2"]
    assert entry["moderate"].startswith("https://docs.google.com/")
    assert entry["extra-hard"] == "https://docs.google.com/document/d/x/edit"
    assert entry["date"] == "2026-11-12"
    assert entry["stale"] is False
    assert entry["sources_hash"]
    assert (tmp_path / "exams" / "ECO-1010-exam-2-extra-hard.txt").read_text() == QUIZ


def test_a_mock_without_solutions_is_refused(tmp_path):
    """"With solutions" is the requirement. A questions-only Doc is a quiz
    Ari cannot mark, so it never gets a link on the board."""
    result = _register(tmp_path, extra_hard="QUESTIONS\n1. Why?\n\nANSWERS\n")
    assert result.returncode == 2
    assert "extra-hard" in result.stderr and "answer" in result.stderr


def test_a_mock_for_an_unstaged_exam_is_refused(tmp_path):
    _extract(tmp_path, [])
    for level in LEVELS:
        (tmp_path / f"{level}.txt").write_text(QUIZ)
    result = subprocess.run(
        [sys.executable, "scripts/add_exam.py", "--course", "ECO-1010",
         "--title", "Exam 9", "--moderate-url", "https://x", "--hard-url",
         "https://x", "--extra-hard-url", "https://x",
         "--moderate-file", str(tmp_path / "moderate.txt"),
         "--hard-file", str(tmp_path / "hard.txt"),
         "--extra-hard-file", str(tmp_path / "extra-hard.txt")],
        cwd=ROOT, capture_output=True, text=True, env=_env(tmp_path))
    assert result.returncode == 2
    assert "no brief" in result.stderr


# ---- dashboard ----------------------------------------------------------------

def test_the_board_lists_each_exam_with_coverage_and_three_links():
    import build_dashboard as bd
    bd.NAMES["ECO-1010"] = "Principles of Economics (ECO 1010)"
    html = bd.review_section([], date(2026, 9, 2), ["ECO-1010"], exams=[{
        "course": "ECO-1010", "title": "Exam 2", "date": "2026-11-12",
        "cumulative": False, "covers": "Chapters 5-7",
        "moderate": "https://m", "hard": "https://h", "extra-hard": "https://x",
        "stale": False}])
    assert "<h2>Review</h2>" in html
    assert "for=rv-0>All<span class=tabn>1<" in html
    assert "Chapters 5-7" in html
    assert "href='https://m'" in html and "href='https://x'" in html
    assert ">moderate<" in html and ">hard<" in html and ">extra hard<" in html
    assert "Thu 12 Nov" in html


def test_papers_registered_under_the_old_tiers_keep_their_links():
    import build_dashboard as bd
    html = bd.review_section([], date(2026, 9, 2), ["ECO-1010"], exams=[{
        "course": "ECO-1010", "title": "Exam 1", "date": "2026-10-21",
        "cumulative": False, "covers": "Chapters 1-5",
        "easy": "https://e", "moderate": "https://m", "hard": "https://h",
        "stale": False}])
    assert "href='https://e'" in html and ">easy<" in html


def test_a_stale_exam_says_new_material_arrived():
    import build_dashboard as bd
    html = bd.review_section([], date(2026, 9, 2), ["ECO-1010"], exams=[{
        "course": "ECO-1010", "title": "Exam 2", "date": "2026-11-12",
        "cumulative": None, "covers": None,
        "moderate": "https://m", "hard": "https://h", "extra-hard": "https://x",
        "stale": True}])
    assert "coverage not stated" in html
    assert "new material since" in html


def test_no_exams_leaves_the_review_card_to_the_weekend_quiz():
    """One Review card: the exams and the weekend quiz share a class list,
    so an empty registry is not an empty card, just no exam rows in it."""
    import build_dashboard as bd
    html = bd.review_section([], date(2026, 9, 2), ["ECO-1010"], exams=[])
    assert "<h2>Review</h2>" in html and "Nothing to review" in html
    assert "coverage" not in html
