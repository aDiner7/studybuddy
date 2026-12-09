"""The edit loop: what the tool wrote vs what Ari left behind."""
from datetime import datetime
from pathlib import Path

from studybuddy.feedback import (Lesson, MAX_LESSONS_PER_COURSE, add_lesson,
                                   classify, course_of, edit_since_snapshot,
                                   lessons_for, lessons_section, load_lessons,
                                   analysis_prompt, apply_analysis, pending,
                                   record_snapshot, snapshot_path,
                                   first_draft_written, patch_snapshot)

WHEN = datetime(2026, 9, 1, 20, 0)


def _draft(tmp_path: Path, text: str, name: str = "POL-1301-991.md") -> Path:
    path = tmp_path / "drafts" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_the_tools_own_write_is_never_read_as_an_edit(tmp_path):
    """The whole loop rests on this: if writing counted as an edit, every
    draft would bank a lesson made of the tool's own words."""
    draft = _draft(tmp_path, "written by the tool\n")
    record_snapshot(draft)
    assert edit_since_snapshot(draft, WHEN) is None


PLACEHOLDER = "_Written in-session by Claude Code. Everything above is context._"
BRIEF = "# POL-1301-991: Essay\n\n- **Due:** x\n\n## Draft\n\n" + PLACEHOLDER + "\n"


def test_the_first_draft_is_not_an_edit(tmp_path):
    """The brief is snapshotted EMPTY at staging. The session then writes the
    draft, which differs from empty by the whole draft -- and four of those
    were banked as Ari's corrections in one day, each carrying the tool's own
    words under his name. A draft replacing the placeholder is the tool's
    first write, not his edit."""
    draft = _draft(tmp_path, BRIEF)
    record_snapshot(draft)
    draft.write_text(BRIEF.replace(PLACEHOLDER, "The essay argues X.\n"))
    assert edit_since_snapshot(draft, WHEN) is None


def test_the_snapshot_moves_forward_once_the_draft_is_written(tmp_path):
    """Otherwise the next sweep compares against the empty brief again, and
    Ari's real edit comes back tangled with the whole first draft."""
    draft = _draft(tmp_path, BRIEF)
    record_snapshot(draft)
    draft.write_text(BRIEF.replace(PLACEHOLDER, "The essay argues X.\nFiller.\n"))
    assert first_draft_written(draft) is True
    assert first_draft_written(draft) is False          # only once
    draft.write_text(BRIEF.replace(PLACEHOLDER, "The essay argues X.\n"))
    lesson = edit_since_snapshot(draft, WHEN)
    assert lesson is not None and lesson.removed == ("Filler.",)


def test_a_header_repair_by_the_tool_is_not_an_edit(tmp_path):
    """homework_prep adds a field to an already-staged brief in place. The
    snapshot must move with it, or the added line is banked as Ari's."""
    draft = _draft(tmp_path, "- **Canvas id:** 1\n\n## Draft\n\nwritten\n")
    record_snapshot(draft)
    draft.write_text("- **Canvas id:** 1\n- **Canvas:** https://x\n\n## Draft\n\nwritten\n")
    patch_snapshot(draft, "- **Canvas id:** 1", "- **Canvas id:** 1\n- **Canvas:** https://x")
    assert edit_since_snapshot(draft, WHEN) is None


def test_an_edit_after_the_snapshot_is_captured(tmp_path):
    draft = _draft(tmp_path, "The essay argues X.\nFiller sentence.\n")
    record_snapshot(draft)
    draft.write_text("The essay argues X.\n")
    lesson = edit_since_snapshot(draft, WHEN)
    assert lesson is not None
    assert lesson.removed == ("Filler sentence.",)
    assert lesson.added == ()
    # The course code contains a hyphen; only the last segment is the id.
    assert lesson.course == "POL-1301"


def test_a_draft_the_tool_never_wrote_yields_nothing(tmp_path):
    """No snapshot means no attributable edit -- a file we did not write is
    not evidence about our writing."""
    assert edit_since_snapshot(_draft(tmp_path, "hand written\n"), WHEN) is None


def test_whitespace_only_changes_are_not_lessons(tmp_path):
    draft = _draft(tmp_path, "Sentence.\n")
    record_snapshot(draft)
    draft.write_text("Sentence.\n\n\n")
    assert edit_since_snapshot(draft, WHEN) is None


def test_re_snapshotting_means_an_edit_is_banked_once(tmp_path):
    draft = _draft(tmp_path, "a\nb\n")
    record_snapshot(draft)
    draft.write_text("a\n")
    assert edit_since_snapshot(draft, WHEN) is not None
    record_snapshot(draft)
    assert edit_since_snapshot(draft, WHEN) is None


def test_classify_names_the_shape_of_the_change():
    assert "cut" in classify(["gone"], [])
    assert "added" in classify([], ["new"])
    assert "shortened" in classify(["a very long removed sentence here"], ["ok"])
    assert "expanded" in classify(["ok"], ["a very long added sentence here"])
    assert "section-removed" in classify(["## Conclusion"], ["x"])


def test_lessons_are_capped_per_course(tmp_path):
    """A store that grows forever ends up pasting a novel into every brief."""
    store = tmp_path / "lessons.json"
    for i in range(MAX_LESSONS_PER_COURSE + 5):
        add_lesson(Lesson("POL", f"d{i}.md", "2026-09-01 20:00", ("cut",),
                          removed=(f"line {i}",)), store)
    kept = [l for l in load_lessons(store) if l.course == "POL"]
    assert len(kept) == MAX_LESSONS_PER_COURSE
    assert kept[-1].draft == f"d{MAX_LESSONS_PER_COURSE + 4}.md"


def test_capping_one_course_does_not_drop_another(tmp_path):
    store = tmp_path / "lessons.json"
    add_lesson(Lesson("PHY", "phy.md", "w", ("cut",)), store)
    for i in range(MAX_LESSONS_PER_COURSE + 3):
        add_lesson(Lesson("POL", f"d{i}.md", "w", ("cut",)), store)
    assert [l.course for l in load_lessons(store)].count("PHY") == 1


def test_lessons_for_returns_the_most_recent_of_that_course(tmp_path):
    store = tmp_path / "lessons.json"
    add_lesson(Lesson("POL", "old.md", "w", ("cut",)), store)
    add_lesson(Lesson("PHY", "other.md", "w", ("cut",)), store)
    add_lesson(Lesson("POL", "new.md", "w", ("cut",)), store)
    got = lessons_for("POL", store, limit=1)
    assert [l.draft for l in got] == ["new.md"]


def test_a_corrupt_store_does_not_stop_a_sweep(tmp_path):
    """Losing feedback is recoverable; a crashed nightly run is not."""
    store = tmp_path / "lessons.json"
    store.write_text("{not json")
    assert load_lessons(store) == []


def test_an_unanalysed_edit_is_never_rendered_into_a_brief():
    """A raw diff in the brief is exactly what Ari said he did not want: it
    answers neither why it changed nor what it became."""
    raw = Lesson("POL-1301", "d.md", "2026-09-01 20:00", ("cut",),
                 removed=("Filler sentence.",))
    assert not raw.analysed
    assert lessons_section([raw]) == ""


def test_an_analysed_lesson_renders_the_reason_and_the_rule():
    done = Lesson("POL-1301", "d.md", "2026-09-01 20:00", ("cut",),
                  removed=("Throughout history, scholars have debated...",),
                  why="The opener restated the question instead of answering it.",
                  instead="Open with the claim the essay defends.",
                  scope="structure", confidence="high")
    text = lessons_section([done])
    assert "Why he changed it: The opener restated" in text
    assert "Do instead: Open with the claim" in text
    assert "**structure** (high confidence)" in text


def test_only_one_line_of_evidence_is_carried_not_the_whole_diff():
    done = Lesson("POL-1301", "d.md", "w", ("cut",),
                  removed=tuple(f"line {i}" for i in range(8)),
                  why="w", instead="i", scope="tone", confidence="low")
    assert lessons_section([done]).count("He cut:") == 1


def test_no_lessons_means_no_section():
    assert lessons_section([]) == ""


def test_the_snapshot_hides_from_the_draft_glob(tmp_path):
    """A snapshot sitting in data/drafts as a .md would be staged as a draft."""
    draft = _draft(tmp_path, "x\n")
    snap = snapshot_path(draft)
    assert snap.suffix != ".md"
    assert snap.parent.name.startswith(".")


def test_the_course_code_survives_its_own_hyphen():
    """POL-1301-991.md is course POL-1301, assignment 991. Splitting on the
    first hyphen files every lesson under "POL", where nothing reads it."""
    assert course_of(Path("POL-1301-991.md")) == "POL-1301"
    assert course_of(Path("PHY-1021-5.md")) == "PHY-1021"


def test_pending_is_what_has_been_seen_but_not_explained():
    seen = Lesson("POL-1301", "a.md", "w", ("cut",), removed=("x",))
    done = Lesson("POL-1301", "b.md", "w", ("cut",), removed=("y",),
                  why="w", instead="i")
    assert [l.draft for l in pending([seen, done])] == ["a.md"]


def test_the_prompt_asks_for_a_rule_and_permits_low_confidence():
    """Asking for a description of the diff would just restate it, and
    forcing a rule out of a trivial edit teaches the next draft something
    false."""
    text = analysis_prompt(Lesson("POL-1301", "d.md", "w", ("cut",),
                                  removed=("Throughout history...",)))
    assert "the rule the next draft should follow" in text
    assert "not a description of the diff" in text
    assert "confidence to low" in text
    assert "- Throughout history..." in text


def test_apply_analysis_drops_a_scope_outside_the_closed_list():
    """Free-text scopes defeat the point of having a list to group by."""
    seen = Lesson("POL-1301", "d.md", "w", ("cut",), removed=("x",))
    got = apply_analysis(seen, {"why": "w", "instead": "i",
                                "scope": "vibes", "confidence": "high"})
    assert got.scope == ""
    assert got.analysed


def test_apply_analysis_keeps_the_evidence_it_was_given():
    seen = Lesson("POL-1301", "d.md", "w", ("cut",), removed=("x",))
    got = apply_analysis(seen, {"why": "w", "instead": "i",
                                "scope": "tone", "confidence": "bogus"})
    assert got.removed == ("x",) and got.confidence == ""


def test_an_analysis_missing_the_rule_is_not_counted_as_analysed():
    seen = Lesson("POL-1301", "d.md", "w", ("cut",), removed=("x",))
    assert not apply_analysis(seen, {"why": "w"}).analysed
