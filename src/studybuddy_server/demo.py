"""Sample classes and work: the onboarding sandbox's fake night, and the directory reviewer's account
(decision 2026-11-03). What a night's worker would have fetched: four classes, this week's deadlines,
staged work and three flashcards due.

The reviewer is one fixed account at a demo university of its own, so no sample course sits beside a
real school's. Its Canvas is linked by id with no token: that keeps it out of every night and every
Run now (linked_students() and jobs.request_now want a token), so nothing ever reads Canvas or calls
a model for it.

Before each submission, set a new password (the hash below, as a Fly secret), then seed or refresh
it by hand on Fly, where the owner role's URL is set (STUDYBUDDY_MIGRATION_DATABASE_URL, as the release
command's migrations use):

    fly ssh console -C "python -m studybuddy_server.demo"

The reviewer signs in at /reviewer with REVIEWER_EMAIL and the password whose auth.reviewer_hash is
the STUDYBUDDY_REVIEWER_PASSWORD_HASH secret. To make that hash, locally:

    .venv/bin/python -m studybuddy_server.demo --hash
"""
from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import Connection, Engine, text

REVIEWER_SUB = "studybuddy-reviewer"                  # never a Google sub: those are digits
REVIEWER_EMAIL = "reviewer@app.studybuddy.example"
REVIEWER_NAME = "StudyBuddy Reviewer"
MAX_FAILURES = 10                                # wrong passwords per window before the door shuts
WINDOW_SECONDS = 15 * 60
DEMO_UNIVERSITY = {"slug": "studybuddy-demo", "name": "StudyBuddy Demo University",
                   "canvas_origin": "https://demo.app.studybuddy.example", "timezone": "America/New_York"}
# Codes as Canvas writes them, SUBJ-NUMBER: helper.course_codes and the Upload page match on that shape.
REVIEWER_COURSES = ((1, "BIO-101", "Intro to Biology"), (2, "ECO-101", "Microeconomics"),
                    (3, "WRI-101", "Writing 101"), (4, "HIS-101", "US History"))
CANVAS_USER_ID = 1
MIN_PASSWORD = 24                                # the brake is per machine: length is what stops guessing


def _enrol(c: Connection, sid: uuid.UUID, university_id: uuid.UUID,
           courses: tuple[tuple[int, str, str], ...]) -> dict[str, tuple[uuid.UUID, int]]:
    """Each class and the student's place in it: {code: (course id, Canvas course id)}."""
    out = {}
    for cid, code, name in courses:
        # An upsert, so a re-seed corrects a class seeded before (the codes were "BIO 101" until 2026-11-03).
        co = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) VALUES (:u, :c, :k, :n) "
                            "ON CONFLICT (university_id, canvas_course_id) DO UPDATE SET code = EXCLUDED.code, "
                            "name = EXCLUDED.name RETURNING id"),
                       {"u": university_id, "c": cid, "k": code, "n": name}).scalar()
        c.execute(text("INSERT INTO enrolments (student_id, course_id, dropped, active, no_syllabus) "
                       "VALUES (:s, :co, false, true, false) ON CONFLICT DO NOTHING"), {"s": sid, "co": co})
        out[code] = (co, cid)
    return out


def seed(c: Connection, sid: uuid.UUID, university_id: uuid.UUID, origin: str,
         courses: tuple[tuple[int, str, str], ...]) -> None:
    """Four classes in this order: a problem set, economics (a quiz, the final paper, notes and the
    cards), a writing draft, and a chapter of notes. Run as the owner: courses are pooled."""
    _enrol(c, sid, university_id, courses)
    (c1, k1, _), (c2, k2, _), (c3, k3, _), (_, k4, _) = courses
    url = f"{origin}/courses/{{}}/assignments/{{}}".format
    for aid, cid, name, days in ((7001, c1, "Problem set 3", 1), (7002, c2, "Quiz 2", 3),
                                 (7003, c3, "Draft 2", 5), (7004, c2, "Final paper", 12)):
        due = (datetime.now(timezone.utc) + timedelta(days=days)).replace(hour=15, minute=59).isoformat()
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'assignments', :a, :c, :p) ON CONFLICT DO NOTHING"),
                  {"s": sid, "a": aid, "c": cid,
                   "p": json.dumps({"id": aid, "name": name, "due_at": due, "points_possible": 20,
                                    "html_url": url(cid, aid)})})
    # A homework item carries its assignment's Canvas link, as staging writes it: Today ties the two by it.
    for kind, title, link in (("homework", f"{k1}: Problem set 3", url(c1, 7001)),
                              ("notes", f"{k2}: Notes for Tuesday's lecture", None),
                              ("homework", f"{k3}: Draft 2", url(c3, 7003)),
                              ("notes", f"{k4}: Notes, chapter 4", None)):
        c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                       "VALUES (:s, :k, :h, :t, :b)"),
                  {"s": sid, "k": kind, "h": secrets.token_hex(8), "t": title,
                   "b": json.dumps({"canvas_url": link} if link else {})})
    # Three cards due today, so /review has something to show: one with
    # choices, one short, one a paper question with its parts.
    for n, (q, a) in enumerate((
            ("A price ceiling set below the equilibrium price causes what?\nA) A surplus\nB) A shortage\n"
             "C) No change in quantity traded\nD) A rise in price",
             "B) A shortage. At the capped price, quantity demanded exceeds quantity supplied."),
            ("What does the price elasticity of demand measure?",
             "How much quantity demanded changes when the price changes, in percentage terms."),
            ("A firm faces demand P = 100 - 2Q and has total cost TC = 20Q + 50.\n(a) Find the profit-maximising "
             "quantity.\n(b) Find the price it charges.\n(c) Find its profit.",
             "(a) MR = 100 - 4Q = MC = 20, so Q = 20.\n(b) P = 100 - 2(20) = 60.\n(c) Profit = 1200 - 450 = 750."))):
        c.execute(text("INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
                       "SELECT :s, id, :h, :q, :a, CURRENT_DATE - 1 FROM work_items "
                       "WHERE student_id = :s AND title LIKE :t"),
                  {"s": sid, "h": f"sandbox-{n}", "q": q, "a": a, "t": f"{k2}:%"})


def password_hash(password: str) -> str:
    """STUDYBUDDY_REVIEWER_PASSWORD_HASH's value. A short password is refused: the brake counts per machine,
    so a long random password is what makes guessing hopeless (security review, 2026-11-03)."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"use a random password of at least {MIN_PASSWORD} characters")
    from studybuddy_server import auth
    return auth.reviewer_hash(password)


def seed_reviewer(owner: Engine, keys: Any = None, post: Callable = httpx.post) -> uuid.UUID:
    """Make or refresh the reviewer: the account, its demo school, Canvas linked by id with no token,
    and this week's work dated from today. A refresh first signs out every browser and agent connected
    to it, then replaces the work, deadlines and cards. It does not change the password: to keep an
    earlier directory's reviewer out for good, set a new hash before the next submission."""
    u = DEMO_UNIVERSITY
    with owner.begin() as c:
        c.execute(text("INSERT INTO universities (slug, name, canvas_origin, timezone) VALUES (:slug, :name, "
                       ":canvas_origin, :timezone) ON CONFLICT (slug) DO NOTHING"), u)
        uni = c.execute(text("SELECT id FROM universities WHERE slug = :s"), {"s": u["slug"]}).scalar_one()
        sid = c.execute(text("SELECT sign_in(:sub, :email, :name)"),
                        {"sub": REVIEWER_SUB, "email": REVIEWER_EMAIL, "name": REVIEWER_NAME}).scalar_one()
    # Old access first (Codex, 2026-11-03): if revoking fails, nothing new is published to it.
    # The same three the admin's Sign out everywhere ends: agents, helper tokens, then browsers below.
    from studybuddy_server import helper, oauth
    oauth.revoke_all(owner, sid)
    helper.revoke_all(owner, sid)
    # And a Google account a reviewer connected (Codex gate pass 3): revoked at Google when the keys are here to
    # read its grant; the upsert below forgets it either way, so the next reviewer meets no one's mail or Drive.
    if keys is not None:
        from studybuddy_server import google_mirror
        google_mirror.disconnect(owner, keys, sid, post=post)
    with owner.begin() as c:
        c.execute(text("DELETE FROM sessions WHERE student_id = :s"), {"s": sid})
        c.execute(text("UPDATE students SET university_id = :u WHERE id = :s"), {"u": uni, "s": sid})
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_user_id) VALUES (:s, :c) "
                       "ON CONFLICT (student_id) DO UPDATE SET canvas_token = NULL, canvas_user_id = :c, "
                       "google_refresh = NULL, google_email = NULL, google_scopes = NULL, google_status = NULL"),
                  {"s": sid, "c": CANVAS_USER_ID})
        _clear(c, sid)
        # Preferences as at sign-up (a trigger's bare row), with a goal already chosen, so the reviewer's agent
        # and page skip the setup questions.
        c.execute(text("INSERT INTO preferences (student_id, goal) VALUES (:s, 'maintain')"), {"s": sid})
        today = datetime.now(ZoneInfo(u["timezone"])).date()
        classes = seed_term(c, sid, uni, u["canvas_origin"], today)
    # Through the code a real student's night runs, so the tools read what they always read: a reading per
    # class, and the homework staged from the Canvas assignments (no client: nothing fetched, no model asked).
    from studybuddy.extract.syllabus import SyllabusExtract
    from studybuddy_server import extraction, staging
    for code, (course, _) in classes.items():
        reading, words = _reading(code, today)
        extraction.store_reading(owner, sid, course, words, SyllabusExtract.model_validate(reading))
    staging.stage_homework(owner, sid)
    return sid


# What a reseed leaves of the reviewer: who they are, their sign-in and agent grants (revoked above, kept as the
# record of it), and money records. Every other table with a student_id is the last reviewer's doing and goes
# (Codex gate passes 1 and 2: a hand-written list missed tables, and an upsert kept a hidden class hidden).
KEPT_ON_RESEED = ("students", "student_secrets", "connector_tokens", "helper_tokens", "oauth_codes",
                  "revoked_families", "client_scopes", "payments", "stripe_customers", "referrals")


def _clear(c: Connection, sid: uuid.UUID) -> None:
    """Every row of the reviewer's in the tables not kept, in whatever order their foreign keys allow: a delete a
    reference still blocks is tried again after the others, inside a savepoint so the transaction lives on."""
    from sqlalchemy.exc import IntegrityError
    left = sorted(set(c.execute(text(
        "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.tables t "
        "ON t.table_schema = c.table_schema AND t.table_name = c.table_name "
        "WHERE c.table_schema = 'public' AND c.column_name = 'student_id' AND t.table_type = 'BASE TABLE'"))
        .scalars()) - set(KEPT_ON_RESEED))
    while left:
        blocked = []
        for table in left:
            try:
                with c.begin_nested():
                    c.execute(text(f'DELETE FROM "{table}" WHERE student_id = :s'), {"s": sid})
            except IntegrityError:
                blocked.append(table)
        if len(blocked) == len(left):
            raise RuntimeError(f"reseed cannot clear {', '.join(blocked)}: a reference outside them holds them")
        left = blocked


def last_tuesday(today: date) -> date:
    """The Tuesday a student who says they missed Tuesday's lecture means: the last one before today."""
    return today - timedelta(days=(today.weekday() - 1) % 7 or 7)


def _campus_at(day: date, hour: int, minute: int = 0) -> str:
    return datetime.combine(day, time(hour, minute), ZoneInfo(DEMO_UNIVERSITY["timezone"])).isoformat()


def _reading(code: str, today: date) -> tuple[dict, str]:
    """A class's syllabus reading and the syllabus text it reads, dated from today."""
    from studybuddy_server import demo_term as t
    dates = [{"title": title, "kind": kind, "date": (today + timedelta(days=d)).isoformat(), "confidence": 0.95,
              "cumulative": False, "covers": covers} for title, kind, d, covers in t.KEY_DATES.get(code, [])]
    reading = {**t.READINGS[code], "key_dates": dates, "term_start": (today - timedelta(days=70)).isoformat(),
               "term_end": (today + timedelta(days=35)).isoformat(), "source_file": f"{code} syllabus.pdf"}
    words = "\n".join([f"{code}: {reading['course_name']}", "Grading:",
                       *(f"- {g['name']}: {g['weight_pct']:g}%" for g in reading["components"]), "Key dates:",
                       *(f"- {k['title']}: {k['date']}" for k in dates),
                       *(v for v in (reading.get("attendance_policy"), reading.get("late_policy")) if v)])
    return reading, words


def seed_term(c: Connection, sid: uuid.UUID, university_id: uuid.UUID, origin: str,
              today: date) -> dict[str, tuple[uuid.UUID, int]]:
    """The reviewer's invented term (2026-11-22), for the four moments a chat shows: what is due this week in all
    four classes, a practice exam from the ECO notes, the BIO lecture missed on Tuesday, and the WRI essay's prompt
    and rubric. Every word is in demo_term and made up. Run as the owner, after the old term is cleared."""
    from studybuddy_server import demo_term as t
    classes = _enrol(c, sid, university_id, REVIEWER_COURSES)
    c.execute(text("INSERT INTO student_facts (student_id, timetable) VALUES (:s, :t) "
                   "ON CONFLICT (student_id) DO UPDATE SET timetable = EXCLUDED.timetable"),
              {"s": sid, "t": json.dumps(t.TIMETABLE)})
    for aid, code, name, days, points, types, description, rubric in t.ASSIGNMENTS:
        cid = classes[code][1]
        payload = {"id": aid, "course_id": cid, "name": name, "due_at": _campus_at(today + timedelta(days=days), 23, 59),
                   "points_possible": points, "submission_types": types, "description": description,
                   "html_url": f"{origin}/courses/{cid}/assignments/{aid}", "published": True,
                   **({"rubric": rubric} if rubric else {})}
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
                       "VALUES (:s, 'assignments', :a, :c, :p)"),
                  {"s": sid, "a": aid, "c": cid, "p": json.dumps(payload)})
    tuesday = last_tuesday(today)
    for code, chapter, days, lecture, markdown, quiz in t.NOTES:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                              "VALUES (:s, 'notes', :c, :h, :t, :b, 'done') RETURNING id"),
                         {"s": sid, "c": classes[code][0], "h": f"demo:{code}:{chapter}", "t": f"{code}: {chapter}",
                          "b": json.dumps({"course": code, "chapter": chapter, "from_lecture": lecture})}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta, "
                       "created_at) VALUES (:s, :i, 'notes', 1, :h, :c, :m, :at)"),
                  {"s": sid, "i": item, "h": hashlib.sha256(markdown.encode()).hexdigest(), "c": markdown,
                   "m": json.dumps({"chapter": chapter, "quiz": quiz, "mermaid": [], "from_lecture": lecture}),
                   "at": _campus_at(tuesday + timedelta(days=days), 18)})
        if chapter == "Elasticity":
            for n, (q, a) in enumerate(t.CARDS):
                c.execute(text("INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
                               "VALUES (:s, :i, :h, :q, :a, :d)"),
                          {"s": sid, "i": item, "h": f"demo-{n}", "q": q, "a": a, "d": today})
    # The run that wrote those notes, reported: without it the queue would still be a first run's three items,
    # less the notes already written, which is none.
    c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status) "
                   "VALUES (:s, 'connector', :at, :at, 'ok')"), {"s": sid, "at": _campus_at(tuesday, 20)})
    # One lecture still to write up, so a reviewer's agent has a whole run to do (decision 2026-11-03).
    c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                   "VALUES (:s, 'notes', :c, :h, :t, :b)"),
              {"s": sid, "c": classes["HIS-101"][0], "h": "demo:HIS-101:gilded-age",
               "t": "HIS-101: The Gilded Age", "b": json.dumps({"course": "HIS-101", "chapter": "The Gilded Age"})})
    return classes


if __name__ == "__main__":
    import getpass
    import sys

    from studybuddy_server import db
    if sys.argv[1:] == ["--hash"]:
        print(password_hash(getpass.getpass("Reviewer password: ")))
    else:
        from studybuddy_server.crypto import MasterKeys
        print(f"Seeded {REVIEWER_EMAIL} ({seed_reviewer(db.migrate_engine(), keys=MasterKeys.from_env())}).")
