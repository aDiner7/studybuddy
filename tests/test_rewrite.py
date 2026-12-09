"""The rewriter swaps known AI phrases for plain ones and shows every change.

It never adds hedges or transitions, never merges or reorders sentences, and
leaves numbers, citations, maths and code alone: those are the edits that made
Turnitout's output wrong (2026-10-16 black-box test).

A clause-break dash and a connective swap (furthermore, moreover,
additionally) are suggested, never applied. A range, a compound and a
quotation are left alone.
"""
import pytest

from studybuddy.rewrite import changes, rewrite, suggestions


def test_a_stock_phrase_is_swapped_for_its_plain_form():
    assert rewrite("Students must delve into the theory.") == \
        "Students must look at the theory."


def test_a_capitalised_phrase_keeps_its_capital():
    assert rewrite("Delve into the theory first.") == "Look at the theory first."


def test_a_stock_opener_is_suggested_for_deletion_never_deleted():
    text = "Fine.\nIt is important to note that the data is limited."
    assert rewrite(text) == text
    assert suggestions(text) == [
        "line 2: consider deleting 'It is important to note that'"]


def test_an_em_dash_between_words_is_suggested_not_rewritten():
    text = "learn the principles — not formulas"
    assert rewrite(text) == text
    assert changes(text, rewrite(text)) == []
    assert suggestions(text) == [
        "line 1: dash in 'principles — not' -> "
        "try a comma, a colon or a new sentence"]


def test_an_em_dash_between_numbers_is_a_range_and_stays():
    text = "From 2020—2023 sales grew."
    assert rewrite(text) == text
    assert suggestions(text) == []


@pytest.mark.parametrize("text", [
    "The waiter serves as many people as he can.",
    "Her foster parents were kind.",
    "The union has leverage over the firm.",
    "The museum's tapestry is old.",
    "The realm of Narnia is cold.",
])
def test_a_word_with_a_second_reading_is_not_swapped(text):
    assert rewrite(text) == text


def test_an_all_caps_phrase_stays_in_caps():
    assert rewrite("DELVE INTO IT") == "LOOK AT IT"


def test_numbers_and_years_come_through_unchanged():
    text = "In 2023, 64% of universities reported adopting AI policies."
    assert rewrite(text) == text


def test_citations_maths_and_code_are_left_alone():
    text = ("See \\cite{delve_into} and $x — y$ and `delve into` here.\n"
            "```\ndelve into\n```\n")
    assert rewrite(text) == text


def test_nothing_is_added_or_reordered():
    text = "The results were analyzed by the team. We do not know if it works."
    assert rewrite(text) == text


def test_the_same_input_gives_the_same_output():
    text = ("In today's rapidly evolving digital landscape, AI plays a pivotal "
            "role in education. Furthermore, it fosters collaboration.")
    assert rewrite(text) == rewrite(text)


def test_changes_lists_each_edit_with_its_line():
    found = changes("Fine.\nStudents must delve into it.", rewrite(
        "Fine.\nStudents must delve into it."))
    assert found == ["line 2: 'delve into' -> 'look at'"]


def test_an_edit_among_repeated_lines_is_reported_on_its_own_line():
    text = ("Look at it.\nWe delve into it.\nWe look at it.\n"
            "We delve into it.")
    assert changes(text, rewrite(text)) == [
        "line 2: 'delve into' -> 'look at'",
        "line 4: 'delve into' -> 'look at'"]


@pytest.mark.parametrize("text", [
    "\\textbf{A {nested} delve into topic}",
    "``delve into `x` now``",
    "~~~python\ndelve into\n~~~",
    "\\section[delve into]{Delve into it}",
    '```python\nmessage = "```"\ndelve into\n```',
    "~~~\ndelve into",
    "````\n```\ndelve into\n```\n````",
    "  ```python\ndelve into\n  ```",
    "$x + `delve into` + delve into$",
    "\\textbf{Before `x` delve into the details}",
    "`delve into C:\\`",
    "\\textbf{A {B {C {delve into}}}}",
    "\\emph{unbalanced { delve into",
])
def test_nested_latex_and_every_code_form_are_left_alone(text):
    assert rewrite(text) == text


def test_prose_after_a_code_block_or_inline_fence_is_still_rewritten():
    assert rewrite("  ```\nx\n  ```\nDelve into it.") == \
        "  ```\nx\n  ```\nLook at it."
    assert rewrite("```delve into``` is the command.\nDelve into it.") == \
        "```delve into``` is the command.\nLook at it."
    assert rewrite("```\nx\n````\nDelve into it.") == \
        "```\nx\n````\nLook at it."


def test_an_escaped_backtick_or_another_paragraph_never_opens_code():
    assert rewrite("\\` and `delve into`") == "\\` and `delve into`"
    assert rewrite("`unclosed\n\n`delve into`") == "`unclosed\n\n`delve into`"
    assert rewrite("`unclosed\n\nWe delve into it.") == \
        "`unclosed\n\nWe look at it."


def test_a_long_run_of_backticks_is_scanned_quickly():
    import time
    start = time.perf_counter()
    rewrite("x " + "`" * 20000 + " delve into")
    assert time.perf_counter() - start < 1


@pytest.mark.parametrize("text", [
    "She fosters children.",
    "The intervention paves the way for recovery.",
    "There is a plethora of evidence.",
    "The study sheds light on the cause.",
    "It serves as a reminder that the risk remains.",
    "The seamless pipe failed.",
    "At the end of the day, the temperature fell.",
    "She plays a key role in the musical.",
    "The pivotal quantity has a known distribution.",
    "They embark on the ship at noon.",
    "Get your finances in order to avoid penalties.",
    "They acted with regard to safety.",
    "The souls remain in the realm of the dead.",
    "A deep dive into the ocean requires decompression.",
    "She asked whether it is important to note that the sample was small.",
    "She asked whether\nit is important to note that the sample was small.",
    "It is important to note that date in your calendar.",
    "In the ever-evolving landscape of the river, islands disappear.",
])
def test_a_phrase_whose_swap_changes_the_claim_is_kept(text):
    assert rewrite(text) == text


@pytest.fixture
def wordnet():
    pytest.importorskip("nltk")
    from nltk.corpus import wordnet as wn
    try:
        wn.synsets("dog")
    except LookupError:
        pytest.skip("WordNet not downloaded")


def test_synonyms_are_suggested_never_applied(wordnet):
    text = "The result is statistically significant.\nTools enhance it."
    assert rewrite(text) == text
    found = suggestions(text, synonyms=True)
    assert [f.split(":")[0] for f in found] == ["line 1", "line 2"]
    assert found[0].startswith("line 1: 'significant' -> consider ")


def test_a_word_off_the_watchlist_gets_no_suggestion(wordnet):
    assert suggestions("The core principles matter.", synonyms=True) == []


def test_code_gets_no_suggestion(wordnet):
    assert suggestions("`enhance` here", synonyms=True) == []


def _dash(snippet: str, line: int = 1) -> str:
    return (f"line {line}: dash in '{snippet}' -> "
            "try a comma, a colon or a new sentence")


@pytest.mark.parametrize("text,expected", [
    ("learn the principles—not formulas", [_dash("principles—not")]),
    ("learn the principles -- not formulas", [_dash("principles -- not")]),
    ("learn the principles--not formulas", [_dash("principles--not")]),
    ("learn the principles – not formulas", [_dash("principles – not")]),
    ("the sample—12 students stayed", [_dash("sample—12")]),
    ("12—students stayed home", [_dash("12—students")]),
    ('She said—"stop now" and left.', [_dash('said—"stop now"')]),
    ('"stop now"—she said it.', [_dash('"stop now"—she')]),
    ("'stop'—she said it.", [_dash("'stop'—she")]),
    ("The result—(see Table 1) held.", [_dash("result—(see Table 1)")]),
    ("(see Table 1)—the result held.", [_dash("(see Table 1)—the")]),
    ("the result — (see Table 1) held.",
     [_dash("result — (see Table 1)")]),
    ("The result—[see note] held.", [_dash("result—[see note]")]),
    ("(see (Table 1))—the result held.", [_dash("(see (Table 1))—the")]),
    ("“stop”—she said it.", [_dash("“stop”—she")]),
    ("She said—“stop now” and left.", [_dash("said—“stop now”")]),
    ("students'—they left early.", [_dash("students'—they")]),
    ("Fine.\nLearn the principles -- not formulas.",
     [_dash("principles -- not", line=2)]),
])
def test_a_clause_dash_is_suggested_not_rewritten(text, expected):
    assert rewrite(text) == text
    assert suggestions(text) == expected


def test_each_dash_mark_is_the_character_the_rule_names():
    em, en = "\u2014", "\u2013"
    text = (f"principles {em} not, principles {en} not, "
            f"principles -- not, and 2020{en}2023")
    assert rewrite(text) == text
    assert suggestions(text) == [
        _dash(f"principles {em} not"),
        _dash(f"principles {en} not"),
        _dash("principles -- not"),
    ]


@pytest.mark.parametrize("text,expected", [
    ("The result — the sample — held.",
     ["line 1: 'result — the sample — held' -> "
      "consider 'result, the sample, held'"]),
    ("The result—the sample—held.",
     ["line 1: 'result—the sample—held' -> "
      "consider 'result, the sample, held'"]),
    ("The result -- the sample -- held.",
     ["line 1: 'result -- the sample -- held' -> "
      "consider 'result, the sample, held'"]),
    ("The result – the sample – held.",
     ["line 1: 'result – the sample – held' -> "
      "consider 'result, the sample, held'"]),
    ("Hold word—aside—word still.",
     ["line 1: 'word—aside—word' -> consider 'word, aside, word'"]),
])
def test_a_paired_aside_keeps_the_comma_rewrite(text, expected):
    assert rewrite(text) == text
    assert suggestions(text) == expected


def test_dashes_in_different_sentences_stay_separate():
    text = "Learn the principles — not formulas. Stop — now."
    assert suggestions(text) == [
        _dash("principles — not"),
        _dash("Stop — now")]


def test_different_dash_marks_are_not_one_aside():
    text = "The result — the sample -- held."
    assert suggestions(text) == [
        _dash("result — the"),
        _dash("sample -- held")]


def test_a_third_dash_after_an_aside_stays_single():
    text = "The result — the sample — held — barely."
    assert suggestions(text) == [
        "line 1: 'result — the sample — held' -> "
        "consider 'result, the sample, held'",
        _dash("held — barely")]


@pytest.mark.parametrize("text", [
    "From 2020–2023 sales grew.",
    "From 2020 -- 2023 sales grew.",
    "See pages 12–15.",
    "See pages 10--20.",
    "The well-known result held.",
    "A state-of-the-art sensor failed.",
    "Please re-enter the value.",
    "A 12-person team met.",
    "The north–south route closed.",
    "COVID–19 spread.",
    "The term n – 1 is smaller.",
    "Choose A—Z as the range.",
    "Use x--y here.",
    "The difference is 5 − 3.",
    "---",
    "word---word",
    'She wrote "principles — not formulas" in the margin.',
    "She wrote “principles — not formulas” in the margin.",
    "See `a — b` and $x — y$ and then stop.",
])
def test_a_range_compound_or_quotation_dash_is_left_alone(text):
    assert rewrite(text) == text
    assert suggestions(text) == []


@pytest.mark.parametrize("text,expected", [
    ("The lab utilized the assay.", "The lab used the assay."),
    ("The lab utilizes the assay.", "The lab uses the assay."),
    ("The lab is utilizing the assay.", "The lab is using the assay."),
    ("They utilize the assay.", "They use the assay."),
    ("Utilized carefully, it works.", "Used carefully, it works."),
    ("UTILIZED CAREFULLY", "USED CAREFULLY"),
    ("We delved into the theory.", "We looked at the theory."),
    ("We delves into the theory.", "We looks at the theory."),
    ("We are delving into the theory.", "We are looking at the theory."),
    ("We delved deeper into the theory.", "We looked closer at the theory."),
    ("She delves deeper into the theory.", "She looks closer at the theory."),
    ("She is delving deeper into the theory.",
     "She is looking closer at the theory."),
])
def test_an_inflected_stock_verb_is_swapped(text, expected):
    assert rewrite(text) == expected


@pytest.mark.parametrize("text", [
    "The utilization of the assay is standard.",
    "The kit was unutilized.",
    "They reutilized the sample.",
])
def test_a_word_that_only_contains_an_inflection_stays(text):
    assert rewrite(text) == text


def test_a_stock_phrase_matches_without_its_trailing_comma():
    assert rewrite("In today's digital age students adapt.") == \
        "Today students adapt."
    assert rewrite("In today's digital age, students adapt.") == \
        "Today, students adapt."
    assert rewrite("IN TODAY'S DIGITAL AGE, STUDENTS ADAPT.") == \
        "TODAY, STUDENTS ADAPT."
    assert rewrite("in today's fast-paced world students adapt.") == \
        "today students adapt."
    assert rewrite(
        "in today's rapidly evolving digital landscape students adapt."
    ) == "today students adapt."


def test_a_curly_apostrophe_matches_the_straight_one():
    assert rewrite("In today’s digital age, students adapt.") == \
        "Today, students adapt."
    assert rewrite("In today’s fast-paced world students adapt.") == \
        "Today students adapt."
    assert rewrite(
        "In today’s rapidly evolving digital landscape, students adapt."
    ) == "Today, students adapt."


def test_a_longer_word_does_not_finish_a_stock_phrase():
    text = "In today's digital agency the work piled up."
    assert rewrite(text) == text


def test_an_inch_mark_does_not_hide_a_later_phrase():
    assert rewrite('A 5" sample must delve into it.') == \
        'A 5" sample must look at it.'


def test_a_quoted_stock_phrase_is_not_rewritten():
    straight = 'She wrote "delve into the theory" and we delve into it.'
    assert rewrite(straight) == (
        'She wrote "delve into the theory" and we look at it.')
    curly = "She wrote “delve into the theory” and we delve into it."
    assert rewrite(curly) == (
        "She wrote “delve into the theory” and we look at it.")
    # An apostrophe inside the quotation is not the closing quote.
    said = ('She said "in today\'s digital age, students adapt." '
            "Later we delve into it.")
    assert rewrite(said) == (
        'She said "in today\'s digital age, students adapt." '
        "Later we look at it.")
    said_curly = ("She said “in today’s digital age, students adapt.” "
                  "Later we delve into it.")
    assert rewrite(said_curly) == (
        "She said “in today’s digital age, students adapt.” "
        "Later we look at it.")


@pytest.mark.parametrize("text,expected", [
    ("Furthermore, the sample held.",
     ["line 1: 'Furthermore,' -> consider 'Also,' or cutting it"]),
    ("Furthermore the sample held.",
     ["line 1: 'Furthermore' -> consider 'Also' or cutting it"]),
    ("The sample, moreover, held.",
     ["line 1: 'moreover,' -> consider 'also,' or cutting it"]),
    ("Additionally it held.",
     ["line 1: 'Additionally' -> consider 'Also' or cutting it"]),
    ("ADDITIONALLY, it held.",
     ["line 1: 'ADDITIONALLY,' -> consider 'ALSO,' or cutting it"]),
])
def test_a_connective_swap_is_suggested_not_applied(text, expected):
    assert rewrite(text) == text
    assert changes(text, rewrite(text)) == []
    assert suggestions(text) == expected


def test_a_phrase_edit_is_applied_and_the_dash_beside_it_is_only_suggested():
    text = "Students delve into it — the theory."
    assert rewrite(text) == "Students look at it — the theory."
    assert changes(text, rewrite(text)) == [
        "line 1: 'delve into' -> 'look at'"]
    assert suggestions(text) == [
        "line 1: dash in 'it — the' -> "
        "try a comma, a colon or a new sentence"]


def test_a_connective_stays_while_the_verb_is_swapped():
    text = "Furthermore, the lab utilized the assay."
    assert rewrite(text) == "Furthermore, the lab used the assay."
    assert suggestions(text) == [
        "line 1: 'Furthermore,' -> consider 'Also,' or cutting it"]


def test_a_quoted_connective_or_one_inside_a_word_is_not_suggested():
    quoted = 'She wrote "furthermore, it held" and stopped.'
    assert rewrite(quoted) == quoted
    assert suggestions(quoted) == []
    assert suggestions("The furthermorely odd note.") == []
    assert suggestions("`furthermore,` it stands.") == []
