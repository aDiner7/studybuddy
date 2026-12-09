"""Today's Do next card and side sheet (decision 2026-09-30, Today leads
with what to do; decision 2026-10-01, Do next is the day's study): the
day's flashcards and the next exam with a mock paper written, from two
weeks out (decision 2026-09-29, two rounds), then what StudyBuddy wrote that
only the student can finish."""
import json
import re
from datetime import datetime

from sqlalchemy import text

from studybuddy_server import dashboard
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import NOW, _only, _seed, client  # noqa: F401


def _full(app_engine, sid, now=NOW):
    return dashboard.render(dashboard.load(app_engine, sid, now), now, "now", "c")


def _card(page: str, key: str) -> str:
    return page[page.index(f"<section data-page=now id={key}>"):].split("</section>")[0]


def _paper(app_engine, sid, title: str, day: str, level: str = "moderate", written: str = "2026-09-13") -> str:
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'mock_exam', :c, :h, :t, :b, 'done') RETURNING id"),
                         {"s": sid, "c": course, "h": f"e-{title}-{level}", "t": f"PHY-1021: {title}",
                          "b": json.dumps({"exam": {"date": day, "title": title}})}).scalar_one()
        return str(c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                                  "VALUES (:s, :i, 'mock_exam', 1, :h, '1. What is F?', '{}', :w) RETURNING id"),
                             {"s": sid, "i": item, "h": f"p-{title}-{level}", "w": written}).scalar_one())


def _side(page: str) -> str:
    return _card(page, "side")


def _lead(page: str) -> str:
    return page[page.index("<section class='wide tlead' data-page=now>"):].split("</section>")[0]


def test_with_nothing_to_study_do_next_is_the_draft_not_yet_handed_in(owner_engine, app_engine, client):
    """Today leads with what to do (Ari, 2026-09-30): with no cards due and no exam near, the soonest draft waiting to be read."""
    sid = _seed(owner_engine, app_engine, client)
    page = _full(app_engine, sid)
    lead = _lead(page)
    # The seed's Problem set 2 draft, due Tuesday 23:59, not handed in.
    assert "<div class='tcard tdo'><p class=tk>Do next</p><h2>Review your draft of Problem set 2</h2>" in lead
    assert "due tomorrow 23:59" in lead and "on Canvas</a>" in lead
    assert lead.index("class='tcard tnext") < lead.index("class='tcard tdo'")           # what comes next first, then Do next
    # The same draft heads Needs you, with its state; notes are for reading, not finishing.
    side = _side(page)
    assert "<div class=shead><h2>Needs you</h2><span>" in side and "<span class=tnt>Problem set 2</span>" in side
    assert "Draft ready</span>" in side and "Chapter 2" not in side.split("<details class=tdid>")[0]   # the fold lists what was written
    assert "id=ready>" not in page and "id=needs>" not in page                      # one list, where there were two


def test_a_handed_in_draft_leaves_today(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE canvas_snapshots SET payload = :p WHERE endpoint = 'assignments' AND canvas_id = 5 AND student_id = :s"),
                  {"s": sid, "p": json.dumps({"id": 5, "name": "Problem set 2", "due_at": "2026-09-16T03:59:00Z",
                                              "html_url": "https://yu.instructure.com/courses/1/assignments/5",
                                              "submission": {"workflow_state": "submitted"}})})
    page = _full(app_engine, sid)
    assert "Review your draft of Problem set 2" not in page


def test_the_next_exam_within_two_weeks_is_what_to_do_next(owner_engine, app_engine, client):
    """Ari, 2026-10-01: Do next is the day's study, ahead of the seed's draft, and Study today is gone from the sheet."""
    sid = _seed(owner_engine, app_engine, client)
    _paper(app_engine, sid, "Midterm", "2026-09-18")
    _paper(app_engine, sid, "Final", "2026-12-15")
    page = _full(app_engine, sid)
    lead = _lead(page)
    assert "<div class='tcard tdo'><p class=tk>Do next</p><h2>Midterm</h2>" in lead and "Physics I" in lead
    assert "in 4 days" in lead and "Fri 18 Sep" in lead and "Mock paper</a>" in lead and "Final" not in lead
    assert "Review your draft of" not in lead and "<span class=tnt>Problem set 2</span>" in _side(page)   # the draft waits under Needs you
    assert "Study today" not in page and "Mock paper</a>" not in _side(page)


def test_the_exam_comes_with_the_first_paper_up_to_two_weeks_out(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    assert "Mock paper</a>" not in _lead(_full(app_engine, sid)), "no paper, no exam"
    _paper(app_engine, sid, "Final", "2026-09-29")
    assert "Mock paper</a>" not in _lead(_full(app_engine, sid)), "fifteen days out"
    later = datetime(2026, 9, 15, 9, 0)
    assert "Mock paper</a>" in _lead(_full(app_engine, sid, later)), "fourteen days out, with round one written"


def test_the_exam_opens_the_newest_paper_and_is_there_once(owner_engine, app_engine, client):
    """In-house review 2026-09-30: two rounds of three levels made six identical rows."""
    sid = _seed(owner_engine, app_engine, client)
    _paper(app_engine, sid, "Midterm", "2026-09-18", "easy", "2026-09-04")
    newest = _paper(app_engine, sid, "Midterm", "2026-09-18", "advanced-moderate", "2026-09-11")
    lead = _lead(_full(app_engine, sid))
    assert f"/exam/{newest}'" in lead and lead.count("Mock paper</a>") == 1


def test_do_next_has_the_days_flashcards_and_last_night_what_was_written():
    """Ari, 2026-09-30: the flashcards due with about how long they take, and one line of what the agent wrote.
    Ari, 2026-10-01: the flashcards are what to do next, ahead of a draft, with the next exam's paper beside Start."""
    import uuid
    from datetime import timedelta
    clock = NOW.replace(tzinfo=None)
    wrote = lambda kind, sub: {"id": uuid.uuid4(), "kind": kind, "sub_kind": sub, "title": "PHY-1021: x", "status": "done",  # noqa: E731
                               "needs_you": None, "canvas_url": None, "submission_id": uuid.uuid4(), "meta": {}, "exam": None,
                               "written_at": clock - timedelta(hours=5), "agent_at": clock - timedelta(hours=5)}
    view = dashboard.View(student={"state": "active", "connected": True, "agents": {"claude"}, "connector_runs_3d": 1},
                          prefs={}, courses=[], events=[], last_run={"status": "ok", "finished_at": None}, token_expires=None,
                          items=[wrote("homework", "doc"), wrote("notes", "notes"), wrote("notes", "notes"),
                                 dict(wrote("notes", "notes"), written_at=clock - timedelta(days=3), agent_at=clock - timedelta(days=3))],
                          cards_due=12, cards_by_lecture=[(uuid.uuid4(), "PHY-1021", "Chapter 5", 12)])
    page = dashboard.render(view, NOW, "now", "c")
    side, lead = _side(page), _lead(page)
    assert "<p class=tk>Do next</p><h2>Review 12 flashcards</h2>" in lead and "Review your draft" not in lead
    assert "<span>about 5 minutes</span><span>PHY-1021</span>" in lead
    assert "<p class=tact><a href='/review?back=now'>Start</a></p>" in lead
    assert "flashcards due" not in side and "Study today" not in side
    did = _card(page, "lastnight")
    assert ("<h2>What Finn did</h2><span>last night 03:30</span></div>"
            "<p class=tnight>Wrote 1 draft and notes for 2 lectures.</p>") in did and "What Finn did" not in side
    # An exam within two weeks with a paper written: its paper is beside Start, so it is never off Today.
    paper = dict(wrote("mock_exam", "mock_exam"), title="PHY-1021: Midterm", exam={"date": "2026-09-18", "title": "Midterm"})
    view.items.append(paper)
    lead = _lead(dashboard.render(view, NOW, "now", "c"))
    assert ("<p class=tact><a href='/review?back=now'>Start</a>"
            f"<a href='/exam/{paper['submission_id']}'>Mock paper</a></p>") in lead and "<h2>Review 12 flashcards</h2>" in lead
    view.items.pop()
    # With no cards due and no exam near, the draft is what to do next; with nothing at all, no card.
    view.cards_due = 0
    assert "<p class=tk>Do next</p><h2>Review your draft of x</h2>" in _lead(dashboard.render(view, NOW, "now", "c"))
    view.items = view.items[1:]
    assert "Do next" not in _lead(dashboard.render(view, NOW, "now", "c"))
    assert dashboard._card_minutes(1) == 1 and dashboard._card_minutes(60) == 25


def test_what_the_agent_did_is_last_nights_work_only_and_clears_itself_at_six_in_the_evening():
    """Ari, 2026-10-03: What Finn did reports last night only and cleans itself: work from 18:00 yesterday
    on; at 18:00 today the sheet starts over for the coming night."""
    import uuid
    from datetime import datetime, timedelta

    def wrote(title, at):
        return {"id": uuid.uuid4(), "kind": "notes", "sub_kind": "notes", "title": title, "status": "done", "needs_you": None,
                "canvas_url": None, "submission_id": uuid.uuid4(), "meta": {}, "exam": None, "written_at": at, "agent_at": at}

    def did(clock, items, run=None):
        view = dashboard.View(student={"state": "active", "connected": True, "agents": {"claude"}, "connector_runs_3d": 1},
                              prefs={}, courses=[], events=[], last_run={"status": "ok", "finished_at": None},
                              token_expires=None, items=items, agent_run=run)
        return _card(dashboard.render(view, clock, "now", "c"), "lastnight")
    morning = datetime(2026, 9, 16, 9, 0)
    items = [wrote("PHY-1021: Tonight", datetime(2026, 9, 16, 2, 0)), wrote("PHY-1021: Evening", datetime(2026, 9, 15, 19, 0)),
             wrote("PHY-1021: Afternoon before", datetime(2026, 9, 15, 15, 0))]
    s = did(morning, items)
    assert "Tonight" in s and "Evening" in s and "Afternoon before" not in s, "only since 18:00 yesterday"
    # An older run's sentence is not last night's.
    old = {"finished_at": datetime(2026, 9, 15, 16, 0), "changes": {"summary": "From the afternoon."}}
    assert "From the afternoon" not in did(morning, items, old)
    # At 18:00 the night starts over: nothing yet, said as tonight.
    evening = did(datetime(2026, 9, 16, 19, 0), items)
    assert "<p class=tnight>Nothing yet tonight.</p>" in evening and "<li" not in evening
    assert "<p class=tnight>Nothing written last night.</p>" in did(morning, items[2:])


def test_what_the_agent_did_shows_four_rows_and_the_rest_behind_show_all():
    """Ari, 2026-10-03: a heavy night stretched the page. The four newest show; the rest open in place behind
    Show all, and Show less closes them. Four or fewer, no button."""
    import uuid
    from datetime import datetime, timedelta
    clock = datetime(2026, 9, 16, 9, 0)

    def wrote(n):
        return {"id": uuid.uuid4(), "kind": "notes", "sub_kind": "notes", "title": f"PHY-1021: Chapter {n}", "status": "done",
                "needs_you": None, "canvas_url": None, "submission_id": uuid.uuid4(), "meta": {}, "exam": None,
                "written_at": clock - timedelta(hours=1, minutes=n),
                "agent_at": clock - timedelta(hours=1, minutes=n)}

    def did(items):
        view = dashboard.View(student={"state": "active", "connected": True, "agents": {"claude"}, "connector_runs_3d": 1},
                              prefs={}, courses=[], events=[], last_run={"status": "ok", "finished_at": None},
                              token_expires=None, items=items)
        page = dashboard.render(view, clock, "now", "c")
        return page[page.index("<section data-page=now id=lastnight>"):page.index("<section data-page=now id=side>")]
    s = did([wrote(n) for n in range(1, 11)])
    shown, rest = s.split("<details class=tall>")
    assert shown.count("<li class=tn>") == 4 and "Chapter 1<" in shown and "Chapter 4<" in shown, "the four newest first"
    assert rest.count("<li class=tn>") == 6 and "Chapter 10<" in rest
    assert "<summary><span class=rd>Show all 10</span><span class=cl>Show less</span></summary>" in rest
    assert "<details" not in did([wrote(n) for n in range(1, 5)])
    # Five: one behind the button, and the order is newest first across the fold (Codex, 2026-10-03).
    s = did([wrote(n) for n in (3, 5, 1, 4, 2)])
    assert re.findall(r"Chapter (\d)<", s) == ["1", "2", "3", "4", "5"] and "Show all 5" in s
    assert s.split("<details class=tall>")[1].count("<li class=tn>") == 1


def test_what_the_agent_did_unfolds_to_its_own_words_and_a_row_for_each_thing_written():
    """Ari, 2026-10-02 (What the agent did is a fold on Today): the last day's work, a row each with its way in,
    under the sentence the agent closed its run with. A run that died before report_run still lists what it
    wrote; an older run's sentence is not this one's. Ari, 2026-10-03: its own sheet above Needs you, not a
    fold, and with nothing written it says so."""
    import uuid
    from datetime import timedelta
    clock = NOW.replace(tzinfo=None)

    def wrote(kind, sub, title, ago, meta=None):
        return {"id": uuid.uuid4(), "kind": kind, "sub_kind": sub, "title": title, "status": "done", "needs_you": None,
                "canvas_url": None, "submission_id": uuid.uuid4(), "meta": meta or {}, "exam": None,
                "written_at": clock - timedelta(hours=ago), "agent_at": clock - timedelta(hours=ago)}

    def side(items, run=None, prefs=None):
        view = dashboard.View(student={"state": "active", "connected": True, "agents": {"claude"}, "connector_runs_3d": 1},
                              prefs=prefs or {}, courses=[], events=[], last_run={"status": "ok", "finished_at": None},
                              token_expires=None, items=items, agent_run=run)
        return _card(dashboard.render(view, NOW, "now", "c"), "lastnight")

    draft = wrote("homework", "doc", "PHY-1021: Problem set 3", 9)
    notes = wrote("notes", "notes", "PHY-1021: Chapter 6", 10, {"doc_url": "https://docs.google.com/document/d/abc"})
    paper = wrote("mock_exam", "mock_exam", "PHY-1021: Midterm", 11)
    old = wrote("notes", "notes", "PHY-1021: Chapter 1", 72)
    run = {"finished_at": clock - timedelta(hours=8), "changes": {"summary": "Wrote <b>three</b> things.\n" + "x" * 400}}
    s = side([old, paper, notes, draft], run)
    fold = s
    assert "<h2>What Finn did</h2><span>last night 00:30</span></div>" in fold          # when the run closed
    assert "<p class=tnight>Wrote 1 draft, notes for 1 lecture and 1 mock paper.</p>" in fold and "<details" not in fold
    # Its own sentence, escaped, one line, cut short.
    said = fold[fold.index("<p class=tsaid>"):].split("</p>")[0]
    assert "Wrote &lt;b&gt;three&lt;/b&gt; things. xxx" in said and said.endswith("…") and len(said) < 320
    # Newest first, each with one way in: the Doc where there is one, else StudyBuddy's own page.
    rows = fold.split("<li class=tn>")[1:]
    assert [r.split("</span>")[0] for r in rows] == ["<span class=tnt>Problem set 3", "<span class=tnt>Chapter 6",
                                                      "<span class=tnt>Midterm"]
    assert f"<span class=tna><a href='/work/{draft['submission_id']}'>Read</a></span>" in rows[0] and "<span>Draft</span>" in rows[0]
    assert "<a href='https://docs.google.com/document/d/abc' target=_blank rel='noopener noreferrer'>Doc</a>" in rows[1]
    assert "<span>Notes</span>" in rows[1]
    assert f"<a href='/exam/{paper['submission_id']}'>Open</a>" in rows[2] and "<span>Mock paper</span>" in rows[2]
    assert "Chapter 1" not in s                                                      # three days old
    # The student's own name for the agent.
    assert "<h2>What Ada did</h2><span>" in side([draft], run, {"agent_name": "Ada"})
    # Nothing written in the day: the sheet says so, whatever the run said.
    for empty in (side([old], run), side([], None)):
        assert "<p class=tnight>Nothing written last night.</p>" in empty and "<li" not in empty
    # The run died before report_run: the work is listed, dated by the last thing written, with no sentence.
    s = side([draft, notes], None)
    assert "<h2>What Finn did</h2><span>last night 23:30</span></div>" in s and "tsaid" not in s and s.count("<li class=tn>") >= 2
    # An older run's sentence is not about this work.
    stale = {"finished_at": clock - timedelta(hours=30), "changes": {"summary": "Two days ago."}}
    assert "Two days ago" not in side([draft], stale)
    # A run closed without a word of summary has no empty line.
    assert "tsaid" not in side([draft], {"finished_at": clock - timedelta(hours=8), "changes": {"summary": "  "}})


def test_the_next_card_gives_a_meeting_link_as_join_never_as_text(owner_engine, app_engine, client):
    """In-house review 2026-09-30: the band printed a Zoom URL, password and all."""
    from studybuddy.calendar_sync import CalendarEvent
    sid = _seed(owner_engine, app_engine, client)
    zoom = "https://zoom.us/j/123?pwd=SECRET"
    own = [CalendarEvent(uid="own-z", summary="Advising", start=datetime(2026, 9, 14, 9, 0), end=datetime(2026, 9, 14, 9, 30),
                         location=zoom)]
    page = dashboard.render(dashboard.load(app_engine, sid, NOW, own), NOW, "now", "c")
    card = page[page.index("<div class='tcard tnext next-own'>"):].split("</div>")[0]
    assert "pwd=SECRET" not in card.split("href=")[0] and "zoom.us" not in card.split("<a ")[0]
    assert "<p class=tact><a href='https://zoom.us/j/123?pwd=SECRET' target=_blank rel='noopener noreferrer'>Join</a></p>" in card


def test_phone_notices_stay_with_the_band_and_all_classes_never_goes_blank():
    """In-house review 2026-09-30: on a phone the token warning and the exam strip fell below
    the day's grid; All classes with a notes tab still checked hid every list."""
    import pathlib
    css = pathlib.Path("src/studybuddy_server/static/studybuddy.css").read_text()
    assert ".cols>.hello,.cols>.lead,.cols>.examcd,.cols>section.wide:has(>.note){order:-2}" in css
    assert "#cl-all:checked~.cols #cl .list.f-assignments{display:flex}" in css
    js = pathlib.Path("src/studybuddy_server/static/studybuddy.js").read_text()
    assert 'if (tab === "classes" && cl && cl.id === "cl-all") tab = "assignments";' in js


def test_your_day_counts_classes_not_review_or_study_sessions():
    """Ari's live Today, 2026-09-30: campus closed, and "1 class" was the day's flashcard review."""
    from studybuddy.calendar_sync import CalendarEvent
    at = lambda h, m=0: NOW.replace(hour=h, minute=m, tzinfo=None)  # noqa: E731
    events = [CalendarEvent(uid="r", summary="Review: POL-1301 Levels of Analysis (+5 more)", start=at(13), end=at(13, 15)),
              CalendarEvent(uid="s", summary="Study: ECO-1010 — Exam 1", start=at(15), end=at(16))]
    view = dashboard.View(student={"state": "active", "connected": True, "agents": {"claude"}, "connector_runs_3d": 1},
                          prefs={}, courses=[], events=events, items=[], last_run={"status": "ok", "finished_at": None},
                          token_expires=None)
    day = _card(dashboard.render(view, NOW, "now", "c"), "yourday")
    assert "class ·" not in day and "classes ·" not in day and "Review: POL-1301" in day          # still on the day, not counted
    view.events = events + [CalendarEvent(uid="c", summary="PHY-1021", start=at(17), end=at(18))]
    assert "<span>1 class · " in _card(dashboard.render(view, NOW, "now", "c"), "yourday")


def test_what_finn_did_dates_work_by_finns_own_version_not_an_edit(owner_engine, app_engine, client):
    """Ari, 2026-10-08: items from days ago stayed in What Finn did. The sheet dated each item by its newest
    version, and the Google Docs read-back (or an edit on the site) saves a new one, so days-old work read
    as written last night. An item counts from the newest version Finn wrote; an edit never brings it back."""
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        def item(title, versions, brief="{}"):
            i = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                               "VALUES (:s, 'notes', :h, :t, :b, 'done') RETURNING id"),
                          {"s": sid, "h": f"did-{title}", "t": f"PHY-1021: {title}", "b": brief}).scalar_one()
            for n, (meta, at) in enumerate(versions, 1):
                c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, created_at) "
                               "VALUES (:s, :i, 'notes', :v, :h, 'x', :m, :a)"),
                          {"s": sid, "i": i, "v": n, "h": f"{title}-{n}", "m": json.dumps(meta), "a": at})
        days_ago, last_night, this_morning = "2026-09-10 03:00-04", "2026-09-14 02:00-04", "2026-09-14 07:00-04"
        item("Read back from Docs", [({}, days_ago), ({"edited_in_docs": True}, this_morning)])
        item("Edited on the site", [({}, days_ago), ({"edited_on_site": True}, this_morning)])
        item("Rewritten by Finn", [({}, days_ago), ({}, last_night)])
        # Ari, 2026-10-09: import_local stamps a note with its week, months ahead for a future reading,
        # so it read as written last night every night. An imported version is never Finn's.
        imported = json.dumps({"imported_from": "notes/x.md"})
        item("Imported for a later week", [({}, "2026-11-15 19:00-05")], imported)
        item("Imported, then rewritten by Finn", [({}, "2026-11-15 19:00-05"), ({}, last_night)], imported)
    did = _card(dashboard.render(dashboard.load(app_engine, sid, NOW), NOW, "now", "c"), "lastnight")
    assert "Read back from Docs" not in did and "Edited on the site" not in did, "an edit is not Finn's work"
    assert "Rewritten by Finn" in did
    assert "Imported for a later week" not in did, "an imported note is not Finn's work"
    assert "Imported, then rewritten by Finn" in did
