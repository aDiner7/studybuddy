"""What the rewriter points at but never writes: the course's AI policy, the
sentence-shape tells from the humanize skill, and the sentences least like
Ari's own writing. Each finding is an instruction; nothing is rewritten."""
import json

from studybuddy.tells import HumanTell, policy, tells, unlike_you


def _kinds(text):
    return [t.split(": ")[1] for t in tells(text)]


def test_a_list_of_exactly_three_is_flagged():
    found = tells("Darkness came early, the cold followed me, and finals neared.")
    assert len(found) == 1 and found[0].startswith("line 1: list of three: ")


def test_a_parallel_three_with_a_long_last_item_is_flagged():
    assert _kinds("I wanted the team, the city, the chance to live alone.") \
        == ["list of three"]


def test_a_list_of_four_or_a_plain_sentence_is_not():
    assert tells("We had stadiums, parties, classes, and lawns.") == []
    assert tells("Movies gave me big football stadiums, frat parties, "
                 "co-ed classes, and lawns.") == []
    assert tells("Then, after class, I left.") == []
    assert tells("I walked home after practice.") == []


def test_three_long_sentences_of_one_length_are_flagged_once():
    text = ("I boarded the team bus with people I had only just met. "
            "We wore the same kit but that was nearly all I knew. "
            "That night I walked down the long hallway into my room.")
    assert _kinds(text) == ["same-length run"]


def test_varied_sentences_are_not_a_run():
    text = ("I boarded the team bus with people I had only just met. "
            "Nobody spoke. "
            "That night I walked down the long hallway into my room.")
    assert "same-length run" not in _kinds(text)


def test_a_trailing_ing_clause_is_flagged_but_not_a_noun():
    assert _kinds("I kept scrolling, giving myself another reason.") == \
        ["trailing -ing clause"]
    assert tells("I went out, every morning.") == []


def test_negative_parallelism_colon_reveal_and_hedges_are_flagged():
    assert _kinds("It was not a test, but a lesson.") == ["not X but Y"]
    assert _kinds("The catch: nobody came.") == ["colon reveal"]
    assert _kinds("I liked it. However, it was hard.") == ["hedge-then-retract"]
    assert _kinds("I left early. I realized I was tired.") == \
        ["explains the scene"]


def test_inflated_words_and_copula_avoidance_are_flagged():
    assert _kinds("The trip was a pivotal moment.") == ["inflated word"]
    assert _kinds("The room serves as a cell.") == ["is/has avoided"]


def test_each_finding_carries_its_own_line_and_an_instruction():
    found = tells("Fine.\nThe trip was a pivotal moment.")
    assert found[0].startswith("line 2: inflated word: 'pivotal' -> ")


def test_a_bracketed_note_and_a_preposition_are_not_tells():
    assert tells("He smiled. [Insert one exchange: what he said, how, "
                 "and why.] I left.") == []
    assert tells("There were students everywhere, including Americans.") == []


def test_code_and_a_briefs_prompt_are_not_read():
    assert tells("```\nIt was a pivotal moment.\n```") == []
    brief = ("# FYWR-1020: Essay\n\n## Assignment prompt\n\n"
             "Write a pivotal moment.\n\n## Draft\n\nI walked home.\n")
    assert tells(brief) == []


BRIEF = ("# FYWR-1020: Essay\n\n## AI policy for this course\n\n"
         "**Mode: CHECK**\n\n> You may not have an app write a draft.\n\n"
         "## Draft\n\nI walked home.\n")


def test_the_policy_comes_from_the_brief():
    lines = policy(BRIEF)
    assert lines[0] == "AI policy: CHECK"
    assert "> You may not have an app write a draft." in lines
    assert any("your own sentences" in line for line in lines)


def test_the_policy_comes_from_the_course_extract(tmp_path):
    (tmp_path / "ECO-1010.json").write_text(json.dumps(
        {"ai_policy_mode": "FULL", "ai_policy_quote": "AI is welcome."}))
    lines = policy("I walked home.", course="ECO-1010", extracts=tmp_path)
    assert lines[0] == "AI policy: FULL"
    assert any("disclose" in line for line in lines)


def test_an_unknown_course_says_so_and_reads_as_check(tmp_path):
    lines = policy("I walked home.", course="XYZ-1", extracts=tmp_path)
    assert lines[0] == "AI policy: UNKNOWN (no extract for XYZ-1)"
    assert any("could not find" in line and "your own sentences" in line
               for line in lines)
    assert not any("This course bars" in line for line in lines)


def test_no_brief_and_no_course_gives_no_banner():
    assert policy("I walked home.") == []


SAMPLE = ("I went to class. It was cold. My friend Dan came too. "
          "We ate lunch and went back. I was tired after practice.")


def test_the_sentence_least_like_the_sample_comes_first():
    draft = ("I went to class with Dan.\n"
             "The multifaceted tapestry of institutional expectations "
             "profoundly reshaped my intellectual and emotional trajectory "
             "throughout that transformative semester.\n"
             "It was cold.")
    found = unlike_you(draft, SAMPLE, n=2)
    assert found[0].startswith("line 2: ")
    assert "words you don't use: " in found[0]
    assert "yours average" in found[0]


def test_unlike_you_is_deterministic():
    draft = "I went home. The tapestry was vibrant. It was cold."
    assert unlike_you(draft, SAMPLE) == unlike_you(draft, SAMPLE)


def test_a_sentence_wrapped_across_lines_is_one_sentence():
    assert tells("The trip was a pivotal\nmoment for me.") == [
        "line 1: inflated word: 'pivotal' -> say the plain thing"]
    assert _kinds("I wanted the team,\nthe city, the chance to live.") == \
        ["list of three"]


def test_a_long_unpunctuated_line_is_quick():
    import time
    start = time.perf_counter()
    tells("word " * 20000)
    assert time.perf_counter() - start < 1


def test_a_bracketed_note_across_lines_is_skipped():
    text = "[Add a scene here:\na pivotal moment.]\nI walked home."
    assert tells(text) == []
    assert all("pivotal" not in f for f in unlike_you(text, SAMPLE))


def test_a_crlf_brief_still_starts_at_its_draft():
    brief = ("## Assignment prompt\r\nWrite a pivotal moment.\r\n\r\n"
             "## Draft\r\nThe trip was a pivotal moment.\r\n")
    assert tells(brief) == [
        "line 5: inflated word: 'pivotal' -> say the plain thing"]


def test_the_sentence_right_after_a_heading_is_read():
    assert tells("# Reflection\nThe trip was pivotal.") == [
        "line 2: inflated word: 'pivotal' -> say the plain thing"]
    assert unlike_you("# Reflection\nThe tapestry was vibrant.",
                      SAMPLE)[0].startswith("line 2: ")


def test_a_long_paragraph_of_even_sentences_is_quick():
    import time
    start = time.perf_counter()
    found = tells("I walked down the long road back home. " * 4000)
    assert time.perf_counter() - start < 1
    assert [f.split(": ")[1] for f in found] == ["same-length run"]


# A lab write-up and a close reading, the kind of prose the checker used
# to mark. None of it is a tell: "However," opens the paragraph, "Note:"
# and "Osmosis:" label, "rather than" and "not only" are plain, and
# "landscape", "crucial" and "nuanced" are the ordinary words.
HUMAN = (
    "I got to the bench late and took the later bus rather than waiting "
    "in the rain.\n\n"
    "However, the lab was already locked, so I wrote the numbers up at "
    "home. Note: the building closes at five on Fridays, which the handout "
    "never said. Osmosis: the movement of water across a membrane. That "
    "was the whole practical, and the landscape north of campus was brown "
    "on the walk back. Keeping the sample warm was a crucial step. A "
    "nuanced reading of the poem we were given took longer than the "
    "worksheet itself. Not only the first-years showed up for the review.\n\n"
    "Boiling point: the temperature at which a liquid boils. I still think "
    "the poem is about a daughter who leaves home, not about the weather."
)


def test_ordinary_human_prose_is_not_flagged():
    assert tells(HUMAN) == []


def test_however_after_a_claim_in_the_paragraph_is_still_a_retract():
    assert _kinds("I liked the lab. However, the write-up took all night.") \
        == ["hedge-then-retract"]
    assert tells("Was the lab open? However, I had the wrong key.") == []
    assert tells("I liked the lab.\n\nHowever, the door was locked.") == []


def test_a_note_and_a_definition_are_not_reveals_and_a_punchline_is():
    assert tells("Note: the building closes at five on Fridays.") == []
    assert tells("Side note: the appendix is optional.") == []
    assert tells("Photosynthesis: plants convert light into stored energy.") \
        == []
    assert tells("Opportunity cost: the value of the next best alternative.") \
        == []
    assert tells("GDP: gross domestic product.") == []
    assert _kinds("The catch: nobody came.") == ["colon reveal"]
    assert _kinds("The result: the hall was empty.") == ["colon reveal"]
    assert _kinds("Key insight: the model failed the holdout set.") \
        == ["colon reveal"]
    assert _kinds("In short: nobody came.") == ["colon reveal"]


def test_rather_than_and_a_bare_not_only_are_not_negative_parallelism():
    assert tells("I took the bus rather than the train.") == []
    assert tells("Not only the first-years showed up for the review.") == []
    assert _kinds("It was not a test, but a lesson.") == ["not X but Y"]
    assert _kinds("It was not only a drill, but a lesson.") == ["not X but Y"]
    assert _kinds("It was not merely a class, but a community.") \
        == ["not X but Y"]


def test_crucial_nuanced_and_a_real_landscape_are_not_inflated():
    assert tells("Warming the sample was a crucial step.") == []
    assert tells("A nuanced reading of the poem took an hour.") == []
    assert tells("The landscape north of campus was brown.") == []
    assert _kinds("The trip was a pivotal moment.") == ["inflated word"]
    assert _kinds("The digital landscape kept shifting.") == ["inflated word"]
    found = tells(
        "The regulatory landscape of higher education was a tapestry.")
    assert len(found) == 1
    assert found[0].startswith("line 1: 2 inflated words: ")
    assert "'tapestry'" in found[0] and "'landscape'" in found[0]


def test_a_repeated_tell_in_one_paragraph_is_counted_in_words():
    text = "The pivotal tapestry was a profound testament."
    assert tells(text) == [
        "line 1: 4 inflated words: 'pivotal', 'tapestry', 'profound', "
        "'testament' -> say the plain thing"]
    both = ("The pivotal tapestry was profound. "
            "It was not a test, but a lesson.")
    assert _kinds(both) == ["3 inflated words", "not X but Y"]


def test_a_tell_spread_over_lines_names_the_range():
    text = ("The trip was pivotal.\n"
            "The room was a tapestry.\n"
            "It felt profound.")
    assert tells(text) == [
        "lines 1-3: 3 inflated words: 'pivotal', 'tapestry', 'profound' "
        "-> say the plain thing"]


def test_each_repeated_kind_is_pluralized():
    assert _kinds(
        "Darkness came early, the cold followed me, and finals neared. "
        "We wanted the bus, the rain, and the hour.") == ["2 lists of three"]
    assert _kinds(
        "I kept scrolling, giving myself another reason. "
        "I stood there, watching the door.") == ["2 trailing -ing clauses"]
    assert _kinds(
        "It was not a test, but a lesson. "
        "It was not a drill, but a habit.") == ["2 not X but Y reversals"]
    assert _kinds(
        "The catch: nobody came. The result: the hall was empty.") == \
        ["2 colon reveals"]
    assert tells("I liked it. However, it was hard.\n"
                 "I sat down. That said, I was done.") == [
        "lines 1-2: 2 hedge-then-retracts: 'However, it was hard.', "
        "'That said, I was done.' -> keep the claim or drop it; "
        "don't take it half back"]
    assert _kinds(
        "I left early. I realized I was tired. "
        "This meant the night was over.") == ["2 explanations of the scene"]
    assert _kinds(
        "The room serves as a cell. The hall functions as a gate.") == \
        ["2 is/has avoidances"]
    assert HumanTell.plural("same-length run") == "same-length runs"


def test_the_count_does_not_cross_a_paragraph():
    text = "The trip was pivotal.\n\nThe room was a tapestry."
    assert tells(text) == [
        "line 1: inflated word: 'pivotal' -> say the plain thing",
        "line 3: inflated word: 'tapestry' -> say the plain thing",
    ]


def test_true_tells_are_still_caught():
    assert "list of three" in _kinds(
        "Darkness came early, the cold followed me, and finals neared.")
    assert "same-length run" in _kinds(
        "I boarded the team bus with people I had only just met. "
        "We wore the same kit but that was nearly all I knew. "
        "That night I walked down the long hallway into my room.")
    assert "trailing -ing clause" in _kinds(
        "I kept scrolling, giving myself another reason.")
    assert "not X but Y" in _kinds("It was not a test, but a lesson.")
    assert "colon reveal" in _kinds("The catch: nobody came.")
    assert "hedge-then-retract" in _kinds("I liked it. However, it was hard.")
    assert "hedge-then-retract" in _kinds("I sat down. That said, I was done.")
    assert "explains the scene" in _kinds(
        "I left early. I realized I was tired.")
    assert "inflated word" in _kinds("The trip was a pivotal moment.")
    assert "is/has avoided" in _kinds("The room serves as a cell.")
    assert _kinds("Still, I went home after that.") == ["hedge-then-retract"]


def test_common_words_in_a_human_paragraph_are_not_off_voice():
    draft = (
        "I stayed late because another class ran long during the afternoon. "
        "Before I could leave, the rain started, so I waited and read the "
        "chapter again. The walk home was cold."
    )
    found = unlike_you(draft, SAMPLE)
    assert all("words you don't use" not in line for line in found)


def test_a_term_from_the_assignment_brief_is_not_off_voice():
    brief = (
        "# BIO-1010: Lab 3\n\n"
        "## Assignment prompt\n\n"
        "Explain photosynthesis and what a chloroplast does in a leaf. "
        "Keep it in your own words.\n\n"
        "## Draft\n\n"
        "I stayed late because another class ran long during the afternoon.\n"
        "Photosynthesis happens inside the chloroplasts of the leaf.\n"
        "The walk home was cold.\n"
    )
    found = unlike_you(brief, SAMPLE)
    named = " ".join(line.split("words you don't use: ", 1)[1]
                     for line in found if "words you don't use: " in line)
    assert "photosynthesis" not in named
    assert "chloroplast" not in named
    assert named == ""


def test_an_uncommon_word_the_brief_never_uses_is_still_off_voice():
    brief = (
        "## Assignment prompt\n\n"
        "Explain photosynthesis in one paragraph.\n\n"
        "## Draft\n\n"
        "The tapestry was vibrant and the semester felt long.\n"
    )
    found = unlike_you(brief, SAMPLE)
    assert found and "words you don't use: " in found[0]
    named = found[0].split("words you don't use: ", 1)[1]
    assert "tapestry" in named and "vibrant" in named
    # "semester" is ordinary academic English, "long" is everyday, and
    # "photosynthesis" is the assignment's own word.
    assert "semester" not in named
    assert "long" not in named
    assert "photosynthesis" not in named


def test_without_a_brief_a_new_course_word_still_counts():
    found = unlike_you("Photosynthesis happens in the chloroplast.", SAMPLE)
    assert any("photosynthesis" in line for line in found)


def test_many_short_lines_and_many_new_words_are_quick():
    import time
    start = time.perf_counter()
    found = tells("I walked home.\n" * 32000)
    assert time.perf_counter() - start < 2
    assert found == []
    start = time.perf_counter()
    letters = "abcdefghijklmnopqrstuvwxyz"
    words = ["zq" + letters[i // 676] + letters[i // 26 % 26] + letters[i % 26]
             for i in range(16000)]
    unlike_you(" ".join(words), SAMPLE)
    assert time.perf_counter() - start < 1
