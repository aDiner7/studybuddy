"""A grammar pass over the drafted work before it goes to Drive.

Harper only flags mistakes; it writes nothing. So it is the one automated check
that applies even in a course whose policy bans AI-written drafts.
"""
import shutil

import pytest

from studybuddy.proofread import proofread

HARPER = pytest.mark.skipif(not shutil.which("harper-cli"),
                            reason="harper-cli not on PATH")

BRIEF = ("# FYWR-1020: Essay\n\n- **Due:** soon\n\n## AI policy for this course\n\n"
         "> You may not have an app write a draft.\n\n## Assignment prompt\n\n"
         "Write about a true episode.\n\n## Draft\n\n")


@HARPER
def test_a_misspelling_in_the_draft_is_reported_with_its_file_line():
    brief = BRIEF + "I recieve the package yesterday.\n"
    findings = proofread(brief)
    assert len(findings) == 1
    # Line 15 of the FILE, not of the Draft section, so the number matches
    # what an editor shows when Ari opens the brief.
    assert findings[0].startswith("line 15:")
    assert "recieve" in findings[0]
    assert "receive" in findings[0]


@HARPER
def test_a_clean_draft_has_no_findings():
    assert proofread(BRIEF + "I received the package yesterday.\n") == []


@HARPER
def test_only_the_draft_is_checked_not_the_prompt_or_the_policy():
    """The prompt is the instructor's text and the policy is a quoted
    syllabus. Neither is Ari's to correct, so a slip there is not reported."""
    brief = BRIEF.replace("Write about a true episode.",
                          "Write about a true episode you recieve.")
    assert proofread(brief + "A clean sentence.\n") == []


@HARPER
def test_names_acronyms_table_spacing_and_style_opinions_are_not_findings():
    """On the first six real drafts, Harper's output was ten parts noise to
    one part mistake: markdown table alignment, en-dash advice, Oxford
    commas, and the names and acronyms of the course. Only mistakes are
    reported, or the one typo drowns."""
    body = ("Csikszentmihalyi says Freedonia's PPF is bowed out, and the\n"
            "cars, lawns and boats it can make follow a very long sentence "
            "that goes on and on and on about the same point without stopping "
            "for breath at any moment along the way at all.\n\n"
            "| a  | b |\n|----|---|\n| 1  | 2 |\n\n"
            "Pages 3-7 recieve the rest.\n")
    findings = proofread(BRIEF + body)
    assert len(findings) == 1 and "recieve" in findings[0]


def test_a_missing_checker_says_so_rather_than_passing_silently(monkeypatch):
    monkeypatch.setattr("studybuddy.proofread.shutil.which", lambda _: None)
    assert proofread(BRIEF + "I recieve it.\n") == [
        "not proofread, no harper-cli on PATH"]


def test_a_brief_with_no_draft_has_nothing_to_check():
    assert proofread("# X: Y\n\nnotes\n") == []
