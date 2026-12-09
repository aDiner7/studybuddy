"""The student's school record (decision 2026-11-10): what each assignment was worth, when it was due, handed in
and graded, the score, and, where the submissions route was read, the rubric and the instructor's comments.

A row is written from tonight's assignments (each carrying its own `submission`) and, when the client has the
submissions route, its rubric and comments. Nothing here deletes: a course that leaves the term, or an assignment
Canvas stops returning, keeps its row. A fetch that did not carry a field never writes NULL over a known one.
Instructor comments are data the student was given, never instructions to an agent.
"""
from __future__ import annotations

import json
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import text

from studybuddy_server.textsafe import clean_json


class RubricLine(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)    # NaN is not JSON: one would fail the night's write
    criterion_id: str
    points: float | None = None
    rating_id: str | None = None
    comments: str | None = None


class Comment(BaseModel):
    author_name: str | None = None
    comment: str
    created_at: str | None = None


def rubric(raw: Any) -> list[dict]:
    """Canvas's `rubric_assessment` ({criterion_id: {points, rating_id, comments}}) as validated lines; absent is
    empty. Anything else raises ValueError, so the caller keeps the rubric it knew."""
    if raw is None:
        return []
    if not isinstance(raw, dict):
        raise ValueError("rubric_assessment is not an object")
    lines = []
    for key, line in raw.items():
        if not isinstance(line, dict):
            raise ValueError(f"rubric criterion {key} is not an object")
        try:
            lines.append(RubricLine.model_validate({**line, "criterion_id": key}).model_dump())
        except ValidationError as exc:
            raise ValueError(f"rubric criterion {key} did not validate") from exc
    return lines


def comments(raw: Any) -> list[dict]:
    """The comments on a submission, author name, text and time only; absent is empty."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("submission_comments is not a list")
    try:
        return [Comment.model_validate(c).model_dump() for c in raw]
    except ValidationError as exc:
        raise ValueError("submission_comments did not validate") from exc


SCALARS = ("submitted_at", "graded_at", "score")
OWN = {"name": "name", "due": "due_at", "points": "points_possible"}    # parameter: the assignment's key

UPSERT = text(
    "INSERT INTO graded_work (student_id, course_id, canvas_assignment_id, name, due_at, points_possible, "
    "submitted_at, graded_at, score, rubric, comments, detail_fetched_at) "
    "VALUES (:s, :course, :aid, :name, :due, :points, :submitted_at, :graded_at, :score, "
    "CAST(:rubric AS jsonb), CAST(:comments AS jsonb), CASE WHEN :detail THEN now() END) "
    "ON CONFLICT (student_id, canvas_assignment_id) DO UPDATE SET "
    "course_id = EXCLUDED.course_id, fetched_at = now(), "
    # A field tonight's fetch did not carry is not a field it says is empty: each keeps its stored value.
    "name = CASE WHEN :has_name THEN EXCLUDED.name ELSE graded_work.name END, "
    "due_at = CASE WHEN :has_due THEN EXCLUDED.due_at ELSE graded_work.due_at END, "
    "points_possible = CASE WHEN :has_points THEN EXCLUDED.points_possible ELSE graded_work.points_possible END, "
    "submitted_at = CASE WHEN :has_submitted_at THEN EXCLUDED.submitted_at ELSE graded_work.submitted_at END, "
    "graded_at = CASE WHEN :has_graded_at THEN EXCLUDED.graded_at ELSE graded_work.graded_at END, "
    "score = CASE WHEN :has_score THEN EXCLUDED.score ELSE graded_work.score END, "
    "rubric = CASE WHEN :has_rubric THEN EXCLUDED.rubric ELSE COALESCE(graded_work.rubric, EXCLUDED.rubric) END, "
    "comments = CASE WHEN :has_comments THEN EXCLUDED.comments "
    "ELSE COALESCE(graded_work.comments, EXCLUDED.comments) END, "
    "detail_fetched_at = CASE WHEN :detail THEN now() ELSE graded_work.detail_fetched_at END"
)


def write(c: Any, student_id: uuid.UUID, course_row: uuid.UUID, assignments: list[dict],
          details: list[dict] | None) -> list[str]:
    """Upsert one course's rows. `details` is the submissions route's answer, or None when it was not read.

    Each field is written only when tonight's fetch carried it: a score, a date, the rubric or the comments the
    fetch left out keeps its stored value. The submissions route's own fields win over the copy inside the
    assignment. A rubric or comments the route left out are stored as read-and-empty only where nothing was known
    before. Returns a note for each submission whose rubric or comments did not validate (its known ones stand)."""
    notes: list[str] = []
    by_assignment = {str(d.get("assignment_id")): d for d in (details or [])}
    rows = []
    for a in assignments:
        detail = by_assignment.get(str(a["id"]))
        sub = {**(a.get("submission") if isinstance(a.get("submission"), dict) else {}), **(detail or {})}
        row = {"s": student_id, "course": course_row, "aid": int(a["id"]), "detail": False,
               "rubric": None, "comments": None, "has_rubric": False, "has_comments": False}
        for param, key in OWN.items():
            row[param], row[f"has_{param}"] = a.get(key), key in a
        for key in SCALARS:
            row[key], row[f"has_{key}"] = sub.get(key), key in sub
        if detail is not None:
            try:
                lines, said = rubric(detail.get("rubric_assessment")), comments(detail.get("submission_comments"))
            except ValueError:
                notes.append(f"rubric or comments unreadable for {a.get('name')}")
            else:
                row.update(detail=True, rubric=json.dumps(clean_json(lines)), comments=json.dumps(clean_json(said)),
                           has_rubric="rubric_assessment" in detail, has_comments="submission_comments" in detail)
        rows.append(row)
    if rows:
        c.execute(UPSERT, rows)
    return notes
