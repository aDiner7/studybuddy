"""Spaced repetition: SM-2 arithmetic, cards built from the latest quiz
and retired with it, the review page and grades, the feed block, Anki."""
import re
import json
import uuid
from datetime import date, datetime

from sqlalchemy import text

from studybuddy_server import auth, feed, srs
from studybuddy_server.dashboard import CAMPUS
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401


def test_easy_never_returns_and_the_rest_come_back_in_days():
    """Ari, 2026-09-30: every button on a new card said "tomorrow" (SM-2's
    first interval is one day whatever the grade). Easy is done for good;
    Hard and Good come back in days, Bad tomorrow."""
    today = date(2026, 9, 8)
    bad, hard, good, easy = (srs.review(srs.Card(), g, today) for g in (1, 3, 4, 5))
    assert (bad.repetitions, bad.interval_days, bad.due_on) == (0, 1, date(2026, 9, 9))
    assert (hard.repetitions, hard.interval_days, hard.due_on) == (1, 2, date(2026, 9, 10))
    assert (good.repetitions, good.interval_days, good.due_on) == (1, 4, date(2026, 9, 12)) and good.ease == 2.5
    assert easy.due_on == srs.NEVER and easy.repetitions == 1
    # After the first: Good grows by the card's ease, Hard by a fifth and a day at the least.
    good2, hard2 = srs.review(good, 4, today), srs.review(hard, 3, today)
    assert (good2.repetitions, good2.interval_days) == (2, 10) and (hard2.repetitions, hard2.interval_days) == (2, 3)
    assert srs.review(good2, 5, today).due_on == srs.NEVER
    lapse = srs.review(good2, 1, today)
    assert (lapse.repetitions, lapse.interval_days, lapse.due_on) == (0, 1, date(2026, 9, 9))
    floor = srs.Card(ease=1.3)
    for _ in range(5):
        floor = srs.review(floor, 3, today)
    assert floor.ease == 1.3
    assert list(srs.GRADES) == ["bad", "easy", "good", "hard"], "the order Ari asked for, and the keys 1 to 4"


def test_cards_follow_the_latest_quiz(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    today = datetime.now(CAMPUS).date()
    assert srs.build_cards(app_engine, sid, today) == (1, 0)
    assert srs.build_cards(app_engine, sid, today) == (0, 0)
    cards = srs.due(app_engine, sid, today)
    assert [c["question"] for c in cards] == ["What is F?"]
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT item_id FROM submissions WHERE kind='notes'")).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 2, 'v2', '# Ch 2 again', :m)"),
                  {"s": sid, "i": item, "m": json.dumps({"chapter": "Chapter 2", "quiz": [
                      {"question": "What is F?", "answer": "ma"}, {"question": "Units of F?", "answer": "N"}]})})
    assert srs.build_cards(app_engine, sid, today) == (1, 0)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 3, 'v3', '# Ch 2 rewritten', :m)"),
                  {"s": sid, "i": item, "m": json.dumps({"chapter": "Chapter 2", "quiz": [
                      {"question": "Units of F?", "answer": "newton"}]})})
    assert srs.build_cards(app_engine, sid, today) == (0, 1)
    assert [c["question"] for c in srs.due(app_engine, sid, today)] == ["Units of F?"]


def test_new_cards_are_due_on_the_day_they_are_built(owner_engine, app_engine, client):
    # Not the database's CURRENT_DATE: that is UTC, and after 20:00 New York
    # it is already tomorrow there, so the review page found nothing due.
    sid = _seed(owner_engine, app_engine, client)
    day = date(2026, 9, 8)
    srs.build_cards(app_engine, sid, day)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT due_on FROM cards")).scalar_one() == day


def test_review_page_grades_and_schedules(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    srs.build_cards(app_engine, sid, datetime.now(CAMPUS).date())
    page = client.get("/review")
    assert page.status_code == 200 and "What is F?" in page.text and "Show answer" in page.text
    card_id = page.text.split("/review/")[1].split("'")[0]
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post(f"/review/{card_id}", data={"grade": "good"}).status_code == 403
    assert client.post(f"/review/{card_id}", data={"csrf": csrf, "grade": "good"}).status_code == 303
    assert "Nothing due" in client.get("/review").text
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT repetitions, interval_days, last_grade, due_on FROM cards")).one()
    assert (row.repetitions, row.interval_days, row.last_grade) == (1, 4, 4)
    from datetime import timedelta
    assert row.due_on == datetime.now(CAMPUS).date() + timedelta(days=4)
    assert "Review now" not in client.get("/?tab=review").text, "nothing due for four days"
    tsv = client.get("/review/anki.txt").text
    assert tsv.startswith("What is F?\tma\tPHY-1021:_Chapter_2\n")


def test_due_cards_are_one_block_a_day_on_the_feed_and_the_now_tab(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    srs.build_cards(app_engine, sid, datetime.now(CAMPUS).date())
    today = date(2026, 9, 14)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE cards SET due_on = '2026-09-10'"))      # overdue: rolls into today
    events = [e for e in feed.events_for(app_engine, sid, today) if e.uid.startswith(srs.REVIEW_UID_PREFIX)]
    assert len(events) == 1 and events[0].start == datetime(2026, 9, 14, 20, 0)
    assert events[0].summary == "Review: PHY-1021 Chapter 2"
    assert (events[0].end - events[0].start).seconds == 15 * 60
    from studybuddy_server import dashboard
    now = datetime(2026, 9, 14, 8, 0)
    page = dashboard.render(dashboard.load(app_engine, sid, now), now, "review", "c")
    assert "<h3 class=ntitle>Chapter 2</h3>" in page and "/review" in page     # the Review tab; Today no longer repeats it


def test_cards_are_private(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    srs.build_cards(app_engine, sid, datetime.now(CAMPUS).date())
    with owner_engine.begin() as c:
        other = c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'o@y.edu') RETURNING id"),
                          {"g": uuid.uuid4().hex}).scalar_one()
    assert srs.due(app_engine, other, date.today()) == [] and srs.anki_tsv(app_engine, other) == ""


def test_at_most_twenty_new_cards_a_day(owner_engine, app_engine, client):
    """Decision 2026-09-17: the first night over a term of notes put 504
    cards due at once. New cards enter the queue twenty a day, oldest
    chapter first; a card already reviewed keeps its SM-2 date; a mock
    paper miss is due today regardless."""
    from datetime import timedelta
    sid = _seed(owner_engine, app_engine, client)
    day = date(2026, 9, 19)
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM work_items WHERE kind='notes'")).scalar_one()
        for n, (chapter, when) in enumerate((("Chapter 1", "2026-09-02 03:00"), ("Chapter 3", "2026-09-18 03:00"))):
            item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                                  "VALUES (:s, 'notes', :c, :h, :t, '{}', 'done') RETURNING id"),
                             {"s": sid, "c": course, "h": f"n{n}", "t": f"PHY-1021: {chapter}"}).scalar_one()
            quiz = [{"question": f"{chapter} Q{k}?", "answer": f"A{k}"} for k in range(22)]
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                           "VALUES (:s, :i, 'notes', 1, :h, '# notes', :m, :w)"),
                      {"s": sid, "i": item, "h": f"c{n}", "m": json.dumps({"chapter": chapter, "quiz": quiz}), "w": when})
    assert srs.build_cards(app_engine, sid, day) == (45, 0)     # 22 + 22 + the seed's one
    with student_scope(app_engine, sid) as c:
        by_day = dict(c.execute(text("SELECT due_on, count(*) FROM cards GROUP BY 1 ORDER BY 1")).all())
        first = [r[0] for r in c.execute(text(
            "SELECT question FROM cards WHERE due_on = :d ORDER BY created_at, id"), {"d": day}).all()]
    assert by_day == {day: 20, day + timedelta(days=1): 20, day + timedelta(days=2): 5}
    assert all(q.startswith("Chapter 1") for q in first), "the oldest chapter (by the week its note was written) goes first"
    assert srs.due_count(app_engine, sid, day) == 20 and srs.due_by_course(app_engine, sid, day) == [("PHY-1021", 20)]
    # Another night, nothing reviewed: the queue re-ranks from that day, so the backlog never exceeds twenty.
    assert srs.build_cards(app_engine, sid, day + timedelta(days=1)) == (0, 0)
    with student_scope(app_engine, sid) as c:
        by_day = dict(c.execute(text("SELECT due_on, count(*) FROM cards GROUP BY 1 ORDER BY 1")).all())
    assert by_day == {day + timedelta(days=1): 20, day + timedelta(days=2): 20, day + timedelta(days=3): 5}
    # A reviewed card follows SM-2 and is not re-spread; a miss is due today whatever the queue holds.
    cards = srs.due(app_engine, sid, day + timedelta(days=1), limit=1)
    assert srs.grade(app_engine, sid, cards[0]["id"], "good", day + timedelta(days=1))
    with student_scope(app_engine, sid) as c:
        paper = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                               "VALUES (:s, 'mock_exam', :c, 'e', 'PHY-1021: Midterm', '{}', 'done') RETURNING id"),
                          {"s": sid, "c": course}).scalar_one()
        sub = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                             "VALUES (:s, :i, 'mock_exam', 1, 'p', '1. Define momentum.', :m) RETURNING id"),
                        {"s": sid, "i": paper, "m": json.dumps({"answer_key": "1. p = mv"})}).scalar_one()
    assert srs.add_misses(app_engine, sid, sub, [1], day + timedelta(days=5)) == 1
    assert srs.build_cards(app_engine, sid, day + timedelta(days=5)) == (0, 0)
    with student_scope(app_engine, sid) as c:
        graded = c.execute(text("SELECT due_on FROM cards WHERE reviewed_at IS NOT NULL")).scalar_one()
        miss = c.execute(text("SELECT due_on, ease FROM cards WHERE question = 'Define momentum.'")).one()
        by_day = dict(c.execute(text("SELECT due_on, count(*) FROM cards WHERE reviewed_at IS NULL AND ease >= 2.5 "
                                     "GROUP BY 1 ORDER BY 1")).all())
    assert graded == day + timedelta(days=5)       # good on a new card: four days out, untouched since
    assert (miss.due_on, miss.ease) == (day + timedelta(days=5), 1.3)
    assert by_day == {day + timedelta(days=5): 20, day + timedelta(days=6): 20, day + timedelta(days=7): 4}


def test_a_class_row_opens_that_class_cards(owner_engine, app_engine, client):
    # Every row linked the one /review queue, so a class's row opened
    # whichever class had the oldest card due (Ari, 2026-09-17).
    sid = _seed(owner_engine, app_engine, client)
    today = datetime.now(CAMPUS).date()
    srs.build_cards(app_engine, sid, today)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', 'n-bio', 'BIO-1011: Chapter 1', '{}', 'done') RETURNING id"),
                         {"s": sid}).scalar_one()
        c.execute(text("INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
                       "VALUES (:s, :i, 'bio', 'What is a cell?', 'A unit of life', '2026-09-01')"),
                  {"s": sid, "i": item})
    tab = client.get("/?tab=review").text
    assert f"/review?item={item}" in tab and "<h3 class=ntitle>Chapter 1</h3>" in tab
    page = client.get("/review?course=PHY-1021")
    assert "What is F?" in page.text and "What is a cell?" not in page.text and "1 of 1" in page.text
    assert "What is a cell?" in client.get("/review?course=BIO-1011").text
    card_id = page.text.split("/review/")[1].split("'")[0].split("?")[0]
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    r = client.post(f"/review/{card_id}?course=PHY-1021", data={"csrf": csrf, "grade": "good"}, follow_redirects=False)
    assert r.headers["location"] == "/review?course=PHY-1021&done=1"
    assert "Nothing due" in client.get("/review?course=PHY-1021").text


def _second_lecture(app_engine, sid, cards=2):
    """PHY-1021 Chapter 3 with `cards` cards overdue, and its item id."""
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', 'n-ch3', 'PHY-1021: Chapter 3', '{}', 'done') RETURNING id"),
                         {"s": sid}).scalar_one()
        for n in range(cards):
            c.execute(text("INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
                           "VALUES (:s, :i, :h, :q, 'p', '2026-09-01')"),
                      {"s": sid, "i": item, "h": f"ch3-{n}", "q": f"Momentum {n}?"})
    return item


def test_flashcards_are_labelled_by_class_and_lecture(owner_engine, app_engine, client):
    # Ari, 2026-09-23: a row read "23 card(s) due" and named neither the
    # lecture nor, on the calendar, the class.
    sid = _seed(owner_engine, app_engine, client)
    today = datetime.now(CAMPUS).date()
    srs.build_cards(app_engine, sid, today)
    ch3 = _second_lecture(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        ch2 = c.execute(text("SELECT id FROM work_items WHERE title = 'PHY-1021: Chapter 2'")).scalar_one()
    assert srs.due_by_lecture(app_engine, sid, today) == [
        (ch3, "PHY-1021", "Chapter 3", 2), (ch2, "PHY-1021", "Chapter 2", 1)]
    tab = client.get("/?tab=review").text
    assert "<h3 class=ntitle>Chapter 3</h3><span class='cname ncourse'>Physics I</span>" in tab
    assert "<h3 class=ntitle>Chapter 2</h3><span class='cname ncourse'>Physics I</span>" in tab
    assert "2 cards · 2 due" in tab and "1 card · 1 due" in tab and "card(s)" not in tab
    assert f"/review?item={ch3}" in tab and f"/review?item={ch2}" in tab
    page = client.get(f"/review?item={ch3}")
    assert "Momentum" in page.text and "What is F?" not in page.text and "1 of 2" in page.text
    assert "What is F?" in client.get(f"/review?item={ch2}").text
    card_id = page.text.split("/review/")[1].split("'")[0].split("?")[0]
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    r = client.post(f"/review/{card_id}?item={ch3}", data={"csrf": csrf, "grade": "good"}, follow_redirects=False)
    assert r.headers["location"] == f"/review?item={ch3}&done=1"


def test_a_calendar_block_names_the_lecture_most_due_and_lists_the_rest(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    srs.build_cards(app_engine, sid, datetime.now(CAMPUS).date())
    _second_lecture(app_engine, sid)
    today = date(2026, 9, 14)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE cards SET due_on = '2026-09-10'"))
    events = [e for e in feed.events_for(app_engine, sid, today) if e.uid.startswith(srs.REVIEW_UID_PREFIX)]
    assert len(events) == 1, "still one block a day"
    assert events[0].summary == "Review: PHY-1021 Chapter 3 (+1 more)"
    assert "PHY-1021 Chapter 3: 2 cards" in events[0].description
    assert "PHY-1021 Chapter 2: 1 card\n" in events[0].description


def test_cards_from_a_recorded_lecture_enter_the_queue_first(owner_engine, app_engine, client):
    """Ari, 2026-09-17: what the lecturer said in class is what gets
    examined, so a lecture note's cards go ahead of an older slide note's."""
    sid = _seed(owner_engine, app_engine, client)
    day = date(2026, 9, 19)
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM work_items WHERE kind='notes'")).scalar_one()
        for n, (chapter, when, live) in enumerate((("Chapter 1", "2026-09-02 03:00", False),
                                                   ("Lecture of 17 September", "2026-09-18 03:00", True))):
            item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                                  "VALUES (:s, 'notes', :c, :h, :t, '{}', 'done') RETURNING id"),
                             {"s": sid, "c": course, "h": f"l{n}", "t": f"PHY-1021: {chapter}"}).scalar_one()
            quiz = [{"question": f"{chapter} Q{k}?", "answer": f"A{k}"} for k in range(15)]
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                           "VALUES (:s, :i, 'notes', 1, :h, '# notes', :m, :w)"),
                      {"s": sid, "i": item, "h": f"lc{n}", "w": when,
                       "m": json.dumps({"chapter": chapter, "quiz": quiz, "from_lecture": live})})
    srs.build_cards(app_engine, sid, day)
    with student_scope(app_engine, sid) as c:
        today = [r[0] for r in c.execute(text("SELECT question FROM cards WHERE due_on = :d"), {"d": day}).all()]
    assert len(today) == 20 and sum(q.startswith("Lecture of") for q in today) == 15


# ------------------------------------ a card is read alone (decision 2026-09-30)

def test_a_question_that_leans_on_its_note_is_caught():
    for q in ("In the worked example above, what is the firm's profit?",
              "Using the diagram, explain why output falls.",
              "What analogy did the professor use for entropy?",
              "According to the lecture, why did Rome fall?",
              "What does Figure 3.2 show?", "What is on slide 12?",
              "Which case did we discuss in class?", "Using the data below, find the mean."):
        assert srs.leans_on(q), q
    for q in ("A monopolist faces P = 100 - 2Q and MC = 20. What quantity maximises profit?",
              "Why does a monopoly have no supply curve?",
              "Explain, using the example of a lemonade stand, what a fixed cost is.",
              "Compare mitosis and meiosis in one line each.",
              "What does a table of random numbers let a researcher do?",
              "Why should the teacher use formative assessment before a unit test?",
              "What may a method in this class hierarchy override?"):
        assert srs.leans_on(q) is None, q


def test_a_multiple_choice_card_carries_its_choices():
    assert srs.front({"question": "Which is a vector?", "choices": ["Speed", "Velocity"]}) == \
        "Which is a vector?\nA) Speed\nB) Velocity"
    assert srs.front({"question": "What is F?"}) == "What is F?"


def test_a_paper_question_keeps_its_data_and_parts():
    paper = ("# Mock paper\n\n1. A firm faces the demand below.\n\n   | P | Q |\n   | 10 | 2 |\n\n"
             "   (a) Find revenue.\n   (b) Find MR.\n2. Define work.\n   Steps:\n   1. name it\n   3. check it\n\n---\n\n"
             "## Answers\n")
    got = srs.numbered(paper)
    assert set(got) == {1, 2}
    assert got[1].splitlines()[0] == "A firm faces the demand below."
    assert "| 10 | 2 |" in got[1] and "(b) Find MR." in got[1]
    assert got[2] == "Define work.\n   Steps:\n   1. name it\n   3. check it"
    inline = srs.numbered("QUESTIONS\n1. Define work.\n\nANSWERS\n1. Force times distance.\n")
    assert inline == {1: "Define work."}, "an answer section is never read into the last question"


def test_submit_notes_refuses_a_question_the_card_cannot_answer():
    import pytest
    from pydantic import ValidationError
    from studybuddy_server.tools import SubmitNotes
    base = {"id": str(uuid.uuid4()), "chapter": "Ch 2", "notes_markdown": "## Takeaway\nx",
            "mermaid": ["graph TD\n  A[Force] -->|causes| B[Acceleration]\n  B -->|scaled by| C[Mass]"]}
    good = [{"question": f"What is F{k}?", "answer": "ma"} for k in range(5)]
    SubmitNotes(**base, quiz=good)
    with pytest.raises(ValidationError, match="question 2 leans on"):
        SubmitNotes(**base, quiz=[good[0], {"question": "What did the lecturer say about F?", "answer": "x"}, *good[1:]])
    with pytest.raises(ValidationError, match="no `choices`"):
        SubmitNotes(**base, quiz=[{"question": "Which of the following is a vector?", "answer": "velocity"}, *good[1:]])


def test_cards_carry_choices_and_drop_questions_that_lean_on_the_note(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    today = datetime.now(CAMPUS).date()
    assert srs.build_cards(app_engine, sid, today) == (1, 0)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT item_id FROM submissions WHERE kind='notes'")).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 2, 'v2', '# Ch 2 again', :m)"),
                  {"s": sid, "i": item, "m": json.dumps({"chapter": "Chapter 2", "quiz": [
                      {"question": "What is F?", "answer": "ma", "choices": ["ma", "mv"]},
                      {"question": "In the worked example above, what is a?", "answer": "2"}]})})
    assert srs.build_cards(app_engine, sid, today) == (0, 0), "the example-above question never becomes a card"
    assert [c["question"] for c in srs.due(app_engine, sid, today)] == ["What is F?\nA) ma\nB) mv"]


def _card_page(owner_engine, app_engine, client, quiz):
    """A signed-in student with one notes item whose quiz is `quiz`, built into cards."""
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT item_id FROM submissions WHERE kind='notes'")).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                       "VALUES (:s, :i, 'notes', 2, 'v2', '# Ch 2 again', :m)"),
                  {"s": sid, "i": item, "m": json.dumps({"chapter": "Chapter 2", "quiz": quiz})})
    srs.build_cards(app_engine, sid, datetime.now(CAMPUS).date())
    return sid


def test_a_card_keeps_its_lines_under_the_strict_policy(owner_engine, app_engine, client):
    """Ari, 2026-09-30: the choices fix of the same day never showed. The
    card's line breaks were an inline style, and the Content-Security-Policy
    allows no inline style, so the options ran together on one line."""
    from pathlib import Path
    import re
    _card_page(owner_engine, app_engine, client,
               [{"question": "What is F?", "answer": "ma\nNewton's second law.", "choices": ["ma", "mv"]}])
    page = client.get("/review").text
    assert "style=" not in page, "the policy blocks an inline style"
    assert "<p class=fcq>What is F?</p>" in page
    assert "<ol class=fccs><li><b>A</b>ma</li><li><b>B</b>mv</li></ol>" in page, "each choice is its own row"
    css = (Path(srs.__file__).parent / "static" / "studybuddy.css").read_text()
    for rule in (r"\.fcq\b[^{]*\{[^}]*white-space:pre-line", r"\.fca p\b[^{]*\{[^}]*white-space:pre-line"):
        assert re.search(rule, css), rule


def test_the_card_is_one_sheet_with_its_place_and_plain_grades(owner_engine, app_engine, client):
    sid = _card_page(owner_engine, app_engine, client, [{"question": "What is F?", "answer": "ma"},
                                                        {"question": "Units of F?", "answer": "N"}])
    page = client.get("/review").text
    assert "<section class=fcsheet><p class=fcfrom>PHY-1021 · Chapter 2</p>" in page
    assert "<span class=fcn>1 of 2</span></div><progress class=fcbar value=0 max=2>" in page
    assert "</summary><div class=fca><h2>Answer</h2><p>ma</p></div></details>" in page
    # Bad, Easy, Good, Hard, with no word of when the card returns (Ari, 2026-09-30); the way back reads Back.
    assert ("<button name=grade value=bad class=bad><b>Bad</b></button>"
            "<button name=grade value=easy class=easy><b>Easy</b></button>"
            "<button name=grade value=good class=good><b>Good</b></button>"
            "<button name=grade value=hard class=hard><b>Hard</b></button>") in page
    assert "tomorrow" not in page and "not again" not in page and " days<" not in page
    assert "<a href='/?tab=review'>‹ Back</a>" in page and "‹ Flashcards" not in page
    card_id = page.split("/review/")[1].split("'")[0]
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    graded = client.post(f"/review/{card_id}", data={"csrf": csrf, "grade": "good"}, follow_redirects=False)
    assert graded.headers["location"] == "/review?done=1"
    second = client.get("/review?done=1").text
    assert "<span class=fcn>2 of 2</span></div><progress class=fcbar value=1 max=2>" in second and "Units of F?" in second
    # The second time round a Good is ten days out, and the place is kept on the way.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE cards SET repetitions = 1, interval_days = 4 WHERE question = 'Units of F?'"))
    again = client.get("/review?done=1").text
    last = again.split("/review/")[1].split("'")[0]
    assert last.endswith("?done=1")
    assert client.post(f"/review/{last}", data={"csrf": csrf, "grade": "easy"},
                       follow_redirects=False).headers["location"] == "/review?done=2"
    done = client.get("/review?done=2").text
    assert "Done for today" in done and "2 cards reviewed" in done and "Nothing due" not in done
    # Easy does not come back, and the card stays in its deck to be gone through.
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT due_on, retired FROM cards WHERE question = 'Units of F?'")).one() == (srs.NEVER, False)
    assert srs.decks(app_engine, sid, datetime.now(CAMPUS).date())[0][3:] == (2, 0)
    assert "Nothing due" in client.get("/review?done=-4").text


def test_a_card_the_student_cannot_answer_is_retired_for_good(owner_engine, app_engine, client):
    """Ari, 2026-09-30: the phrase test misses some questions that lean on the
    note. The student says so on the card; it leaves the queue, and the
    nightly build does not bring it back while the question reads the same."""
    sid = _card_page(owner_engine, app_engine, client, [{"question": "What is F?", "answer": "ma"},
                                                        {"question": "Why did it fall?", "answer": "gravity"}])
    today = datetime.now(CAMPUS).date()
    page = client.get("/review").text
    assert ">Can&#x27;t answer this</button>" in page
    card_id = page.split("/review/")[1].split("'")[0]
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    assert client.post(f"/review/{card_id}/cant").status_code == 403
    gone = client.post(f"/review/{card_id}/cant", data={"csrf": csrf}, follow_redirects=False)
    assert gone.status_code == 303 and gone.headers["location"] == "/review"
    assert [c["question"] for c in srs.due(app_engine, sid, today)] == ["Why did it fall?"]
    assert srs.build_cards(app_engine, sid, today) == (0, 0)
    assert [c["question"] for c in srs.due(app_engine, sid, today)] == ["Why did it fall?"], "the night does not revive it"
    assert "What is F?" not in client.get("/review/anki.txt").text


def test_the_card_wears_the_saved_theme_and_the_answer_hides_again(owner_engine, app_engine, client, monkeypatch):
    """Ari, on the live page, 2026-09-30: dark on an account set to light (the
    page took the machine's theme, not the saved one), no way to hide the
    answer once shown, and slow from card to card."""
    from pathlib import Path
    import re
    sid = _card_page(owner_engine, app_engine, client, [{"question": "What is F?", "answer": "ma"}])
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO preferences (student_id, theme, text_size) VALUES (:s, 'light', 0) "
                       "ON CONFLICT (student_id) DO UPDATE SET theme = 'light'"), {"s": sid})
    page = client.get("/review").text
    assert "<html lang=en data-theme=light>" in page
    assert "<summary><span class=sa>Show answer</span><span class=ha>Hide answer</span></summary>" in page
    css = (Path(srs.__file__).parent / "static" / "studybuddy.css").read_text()
    assert not re.search(r"\.fcd\[open\]>summary\{display:none", css), "the summary is what hides the answer again"
    # The day is assembled for the no-calendar-block note on the first card only: it says
    # the same thing on every card after, and it is most of what the page costs.
    calls = []
    monkeypatch.setattr(feed, "review_gaps", lambda *a, **k: calls.append(1) or [])
    client.get("/review")
    client.get("/review?done=1")
    assert len(calls) == 1
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE cards SET retired = true"))
    assert "<html lang=en data-theme=light>" in client.get("/review?done=1").text, "Done for today too"


def test_a_deck_stays_on_the_tab_and_can_be_gone_through_again(owner_engine, app_engine, client):
    """Ari, 2026-09-30: cards should not disappear when done. The tab listed
    only lectures with cards due, so a finished deck was gone until its cards
    came round; and the Done page offered an Anki export for no reason."""
    sid = _card_page(owner_engine, app_engine, client, [{"question": "What is F?", "answer": "ma"},
                                                        {"question": "Units of F?", "answer": "N"}])
    today = datetime.now(CAMPUS).date()
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("SELECT id FROM work_items WHERE title = 'PHY-1021: Chapter 2'")).scalar_one()
        (first, q1), (second, q2) = c.execute(text("SELECT id, question FROM cards ORDER BY created_at, id")).all()
    assert srs.decks(app_engine, sid, today) == [(item, "PHY-1021", "Chapter 2", 2, 2)]
    tab = client.get("/?tab=review").text
    assert "<span class=blurb>2 cards · 2 due</span>" in tab and f"<a href='/review?item={item}&amp;back=PHY-1021'>Review now ›</a>" in tab
    assert "again=1" not in tab, "every card is due: Review now is the whole deck"
    # The row's when is the deck's state (the Flashcards tab is a dated list, 2026-09-30).
    assert re.search(r"<article class='wk due k\d+ [^']*'><div class=wkwhen>Due today</div>", tab)
    srs.grade(app_engine, sid, first, "good", today)
    tab = client.get("/?tab=review").text
    assert "<span class=blurb>2 cards · 1 due</span>" in tab and "Review now ›" in tab
    assert f"<a href='/review?item={item}&amp;again=1&amp;back=PHY-1021'>All 2 ›</a>" in tab
    srs.grade(app_engine, sid, second, "good", today)
    tab = client.get("/?tab=review").text
    assert "<h3 class=ntitle>Chapter 2</h3>" in tab and "<span class=blurb>2 cards · none due today</span>" in tab
    assert f"<a href='/review?item={item}&amp;again=1&amp;back=PHY-1021'>Go through ›</a>" in tab and "Review now" not in tab
    assert "<div class=wkwhen>Not due</div>" in tab and "class='wk due " not in tab
    # Gone through again, in the order they were made: Show answer, Previous and Next, and
    # no grades. A card is graded when it is due and not again (Ari, the same evening).
    page = client.get(f"/review?item={item}&again=1").text
    assert "<span class=fcn>1 of 2</span>" in page and q1 in page and "Show answer" in page
    assert "name=grade" not in page and "Previous" not in page
    assert f"<a class=fcnext href='/review?item={item}&amp;again=1&amp;done=1'>Next ›</a>" in page
    page = client.get(f"/review?item={item}&again=1&done=1").text
    assert "<span class=fcn>2 of 2</span>" in page and q2 in page and "name=grade" not in page
    assert f"<a class=fcprev href='/review?item={item}&amp;again=1'>‹ Previous</a>" in page
    assert f"<a class=fcnext href='/review?item={item}&amp;again=1&amp;done=2'>Next ›</a>" in page
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT last_grade, due_on FROM cards WHERE id = :i"), {"i": first}).one() == (
            4, today + __import__("datetime").timedelta(days=4)), "going through a deck leaves the schedule alone"
    done = client.get(f"/review?item={item}&again=1&done=2").text
    assert "That is the deck" in done and "2 cards" in done and "Anki export" not in done
    assert "Anki export" not in client.get("/review").text, "the export is on the Flashcards tab"
    assert srs.due_count(app_engine, sid, today, every=True) == 2 and srs.due_count(app_engine, sid, today) == 0


def test_back_returns_to_where_the_cards_were_opened_from(owner_engine, app_engine, client):
    """Ari, 2026-09-30: Back went to the first class's Flashcards whatever opened the cards.
    From Today it is Today; from a class's deck it is that class's Flashcards; and the way
    back is carried from card to card, through a grade and a Can't answer."""
    _card_page(owner_engine, app_engine, client, [{"question": "What is F?", "answer": "ma"},
                                                  {"question": "Units of F?", "answer": "N"}])
    assert "<div class=fctop><a href='/'>‹ Back</a>" in client.get("/review?back=now").text
    page = client.get("/review?back=PHY-1021").text
    assert "<div class=fctop><a href='/?tab=cards&amp;cl=PHY-1021'>‹ Back</a>" in page
    card_id = page.split("/review/")[1].split("?")[0].split("'")[0]
    assert f"action='/review/{card_id}?back=PHY-1021'" in page and f"action='/review/{card_id}/cant?back=PHY-1021'" in page
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    graded = client.post(f"/review/{card_id}?back=PHY-1021", data={"csrf": csrf, "grade": "good"}, follow_redirects=False)
    assert graded.headers["location"] == "/review?done=1&back=PHY-1021"
    nxt = client.get("/review?done=1&back=now").text
    cant = client.post("/review/" + nxt.split("/review/")[1].split("/cant")[0].split("?")[0] + "/cant?done=1&back=now",
                       data={"csrf": csrf}, follow_redirects=False)
    assert cant.headers["location"] == "/review?done=1&back=now"
    assert "<div class=fctop><a href='/'>‹ Back</a>" in client.get("/review?done=1&back=now").text      # the Done page too
    # Anything else is no way back at all: the plain link, never an address of someone's choosing.
    for bad in ("https://evil.example", "//evil.example", "a b", "x" * 40):
        assert "<div class=fctop><a href='/?tab=review'>‹ Back</a>" in client.get("/review", params={"back": bad}).text
    # The class named in the address is the one the page opens on.
    home = client.get("/?tab=cards&cl=PHY-1021").text
    assert "id=clf-cards class=foldin checked" in home and re.search(r"<input type=radio name=cl id=cl-\d+ class=railin checked data-code='[^']*'>", home)


def test_a_miss_card_names_the_papers_figure_instead_of_its_json():
    # Ari, 2026-11-12: a paper's graph is drawn on the paper; on a card its JSON would read as text.
    graph = ('```figure\n{"caption": "Figure 2", "x": {"max": 10}, "y": {"max": 10}, '
             '"lines": [{"points": [[0, 10], [10, 0]]}]}\n```')
    got = srs.numbered(f"**1.** Define work.\n\n**2.** Refer to Figure 2.\n\n{graph}\n\n- (a) B + D\n- (b) C + E\n")
    assert got[1] == "Define work."
    assert "(Figure 2 is on the paper.)" in got[2] and "- (b) C + E" in got[2] and "points" not in got[2]
