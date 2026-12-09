"""The professor-emphasis model (decision 2026-09-07): evidence counts, no
scores anyone has to trust. Topics are the headings of the notes the
student's Claude wrote for the course; each is counted where the course
returns to it: recorded lectures, slide decks, homework prompts, and the
syllabus's key dates. The top topics go into the notes and mock-exam
briefs with the counts beside them.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import Engine, text

from studybuddy_server.db import shared_scope, student_scope
from studybuddy_server.extraction import READING

TOP = 15
WEIGHTS = {"lectures": 3, "decks": 1, "homework": 2, "syllabus": 2}
_HEADING = re.compile(r"^\s{0,3}#{1,4}\s+(.+?)\s*#*\s*$", re.M)
_STOP = {"notes", "quiz", "diagram", "answers", "questions", "summary", "overview", "introduction",
         "chapter", "week", "lecture", "review", "practice", "the", "and", "of"}


@dataclass(frozen=True)
class Topic:
    topic: str
    lectures: int
    decks: int
    homework: int
    syllabus: int

    @property
    def score(self) -> int:
        return (self.lectures * WEIGHTS["lectures"] + self.decks * WEIGHTS["decks"]
                + self.homework * WEIGHTS["homework"] + self.syllabus * WEIGHTS["syllabus"])

    def as_dict(self) -> dict:
        return {"topic": self.topic, "lectures": self.lectures, "decks": self.decks,
                "homework": self.homework, "syllabus": self.syllabus, "score": self.score}


def _norm(s: str) -> str:
    s = re.sub(r"[^a-z0-9 ]+", " ", s.lower())
    return " ".join(s.split())


def topics_from_notes(notes: list[str]) -> list[str]:
    """Headings, cleaned, deduplicated, in first-seen order. A heading that
    is only a chapter number or a section name is not a topic."""
    seen: list[str] = []
    for body in notes:
        for raw in _HEADING.findall(body):
            t = _norm(re.sub(r"^(chapter|ch\.?|week|lecture)\s*\d+\s*[:.\-–—]?\s*", "", raw, flags=re.I))
            # The stop list decides whether a heading is a topic at all; the
            # phrase itself is kept whole, or "elasticity of demand" would
            # become a phrase the lectures never say.
            meaningful = [w for w in t.split() if w not in _STOP]
            if not meaningful or len(" ".join(meaningful)) < 4 or all(w.isdigit() for w in meaningful):
                continue
            if t not in seen:
                seen.append(t)
    return seen


def _mentions(topic: str, texts: list[str]) -> int:
    """In how many of the texts the topic occurs as a phrase."""
    pattern = re.compile(r"\b" + re.escape(topic) + r"\b")
    return sum(1 for t in texts if pattern.search(_norm(t)))


def count(topics: list[str], lectures: list[str], decks: list[str], homework: list[str],
          syllabus_dates: list[str]) -> list[Topic]:
    out = [Topic(t, _mentions(t, lectures), _mentions(t, decks), _mentions(t, homework),
                 _mentions(t, syllabus_dates)) for t in topics]
    out = [t for t in out if t.score > 0]
    return sorted(out, key=lambda t: (-t.score, -t.lectures, t.topic))[:TOP]


def compute_for_student(engine: Engine, sid: uuid.UUID, today: date | None = None) -> dict[str, int]:
    """Recount every active course from this student's notes, recordings and
    the course's pooled material; store per student and course."""
    today = today or date.today()
    result: dict[str, int] = {}
    with student_scope(engine, sid) as c:
        courses = c.execute(text(
            "SELECT co.id, co.code, x.payload AS extract FROM enrolments e JOIN courses co ON co.id = e.course_id "
            f"LEFT JOIN {READING} "
            "WHERE e.student_id = :s AND e.active AND NOT e.dropped"), {"s": sid}).all()
        notes = c.execute(text(
            "SELECT w.course_id, s.content FROM submissions s JOIN work_items w ON w.id = s.item_id "
            "WHERE s.student_id = :s AND s.kind = 'notes' "
            "AND s.version = (SELECT max(version) FROM submissions x WHERE x.item_id = s.item_id)"),
            {"s": sid}).all()
        homework = c.execute(text(
            "SELECT course_id, brief->>'prompt_html' AS prompt, title FROM work_items "
            "WHERE student_id = :s AND kind = 'homework'"), {"s": sid}).all()
        recordings = c.execute(text("SELECT course_id, text FROM recordings WHERE student_id = :s"),
                               {"s": sid}).all()
    with shared_scope(engine) as c:
        materials = c.execute(text(
            "SELECT course_id, kind, text FROM course_materials WHERE course_id = ANY(:ids) AND text IS NOT NULL"),
            {"ids": [co.id for co in courses]}).all()
    for co in courses:
        topics = topics_from_notes([n.content for n in notes if n.course_id == co.id])
        if not topics:
            continue
        lectures = [r.text for r in recordings if r.course_id == co.id]
        decks = [m.text for m in materials if m.course_id == co.id and m.kind == "slides"]
        prompts = [f"{h.title} {re.sub('<[^>]+>', ' ', h.prompt or '')}" for h in homework if h.course_id == co.id]
        dates = [f"{k.get('title', '')} {k.get('covers') or ''} {k.get('coverage_quote') or ''}"
                 for k in ((co.extract or {}).get("key_dates") or [])]
        counted = count(topics, lectures, decks, prompts, dates)
        # The student's own (Codex pass B): the topics come from their notes
        # and the lecture counts from their recordings, so nothing here is
        # course data, and nothing here reaches a classmate.
        with student_scope(engine, sid) as c:
            c.execute(text(
                "INSERT INTO student_emphasis (student_id, course_id, topics, computed_on) VALUES (:s, :c, :t, :d) "
                "ON CONFLICT (student_id, course_id) DO UPDATE SET topics = EXCLUDED.topics, "
                "computed_on = EXCLUDED.computed_on"
            ), {"s": sid, "c": co.id, "t": json.dumps([t.as_dict() for t in counted]), "d": today})
        result[co.code] = len(counted)
    return result


def for_course(engine: Engine, sid: uuid.UUID, course_id: uuid.UUID) -> list[dict]:
    with student_scope(engine, sid) as c:
        return list(c.execute(text("SELECT topics FROM student_emphasis WHERE student_id = :s AND course_id = :c"),
                              {"s": sid, "c": course_id}).scalar() or [])


def brief_section(topics: list[dict]) -> dict | None:
    """What goes into a notes or mock-exam brief: the counts, and one line
    saying how to use them. None when there is nothing counted yet."""
    if not topics:
        return None
    return {
        "rule": ("Weight questions and emphasis toward the topics below, in order. Each count is where "
                 "the course itself returned to the topic: recorded lectures, slide decks, homework "
                 "prompts, syllabus dates. Do not invent a topic that is not here or in the material."),
        "topics": topics[:TOP],
    }
