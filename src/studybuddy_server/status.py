"""The status card (hosted-behavior §7; its Status tab is shelved since 2026-09-29, get_grades still reads it): term GPA from the scores
Canvas holds today, the cumulative record at this pace, the ceiling the
term can still reach, one row per class with the percentage its next
letter needs, and under it the absences used and left. Arithmetic on
inputs that exist; every gap is said, never filled.

Grades honesty (2026-11-08): Canvas only fills an enrolment's
computed_current_score when the course publishes a current total. Where
it does not (totals off), the snapshot still holds every graded item, so
a course with graded items is NEVER "no score yet": the row shows the
figure StudyBuddy computes from those items (grading.course_score, Canvas's
own algorithm) and says so, or, when no figure can be computed, that
items are graded and no overall is published. The term GPA still counts
Canvas's published scores only. A course with nothing graded says when
StudyBuddy last synced it, so the absence is StudyBuddy's staleness, not a claim
about Canvas.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from studybuddy.attendance import allowance_in, attended_percent, estimated_absences, remaining
from studybuddy.gpa import Scale, cumulative, letter_for, max_cumulative, next_letter, points_for, term_gpa


@dataclass(frozen=True)
class CourseInput:
    code: str                      # bare, upper-case
    name: str
    percent: float | None          # Canvas's current score
    credits: float | None          # from the registrar timetable
    scale: Scale | None            # the course's Canvas grading standard
    max_absences: int | None       # from the extract
    attendance_policy: str | None
    roll_call: tuple[float | None, float | None]    # (score, points possible)
    held: int                      # classes held so far
    instructors: tuple[tuple[str, str | None], ...] = ()   # every Canvas teacher, with the address the syllabus gives
    # The item-level truth behind a missing Canvas total (2026-11-08): the
    # figure computed from the graded items in the snapshot, those items
    # themselves as (name, earned, possible), and when this course's
    # snapshots were last fetched.
    items_percent: float | None = None
    graded_items: tuple[tuple[str, float, float | None], ...] = ()
    synced_at: datetime | None = None


@dataclass
class Row:
    code: str
    name: str
    figure: str
    need: str
    why: list[str]
    counted: bool
    attendance: str
    attendance_detail: str
    tone: str = ""
    instructors: tuple[tuple[str, str | None], ...] = ()
    # The figures behind the words, for the bar and the dots (redesign
    # 2026-09-25): the score, its letter and that letter's floor, the next
    # letter and its floor, the absences allowed and the estimate used.
    percent: float | None = None
    letter: str | None = None
    floor: float | None = None
    step: tuple[str, float] | None = None
    allowed: int | None = None
    missed: int | None = None
    # Where the figure came from and what stands behind it (2026-11-08):
    # from_items when StudyBuddy computed it from graded items because Canvas
    # publishes no overall; the graded items; the last sync of the course.
    from_items: bool = False
    graded_items: tuple[tuple[str, float, float | None], ...] = ()
    synced_at: str | None = None


@dataclass
class Card:
    term_gpa: float | None
    cumulative_pace: float | None
    max_cumulative: float | None
    term_credits: float
    prior_gpa: float | None
    prior_credits: float
    rows: list[Row] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def build(courses: list[CourseInput], points: dict[str, float], default_scale: Scale,
          prior_gpa: float | None, prior_credits: float) -> Card:
    graded: list[tuple[float, float]] = []
    rows: list[Row] = []
    at_top = 0
    for c in courses:
        scale = c.scale or default_scale
        # The figure the row shows: Canvas's own current score when Canvas
        # publishes one, else the figure from the graded items (2026-11-08).
        # Only Canvas's own score counts toward the term GPA.
        shown = c.percent if c.percent is not None else c.items_percent
        letter = letter_for(shown, scale)
        pts = points_for(letter, points)
        counted = c.percent is not None and pts is not None and bool(c.credits)
        if counted:
            graded.append((float(c.credits), pts))
        step = None
        from_items = False
        if shown is not None:
            figure = f"{shown:.1f}%" + (f" {letter}" if letter else "")
            step = next_letter(shown, scale)
            if not scale:
                need = "scale not confirmed"
            elif step is None and letter:
                need, at_top = "top of the scale", at_top + 1
            elif step:
                need = f"{step[1]:g}% for {step[0]}"
            else:
                need = "below the scale"
            from_items = c.percent is None
        elif c.graded_items:
            # Graded work exists but no figure can be computed (e.g. only
            # zero-point extra credit): say the items, never an absence.
            figure = "items graded, no overall published"
            need = (f"{len(c.graded_items)} graded in Canvas; "
                    "Canvas publishes no course total for this class")
            from_items = True
        else:
            figure = "no score yet"
            need = (f"no score recorded — last synced {c.synced_at.day} {c.synced_at:%b}, {c.synced_at:%H:%M}"
                    if c.synced_at else "no score recorded; not synced yet")
        why = []
        if not c.credits:
            why.append("credits unknown, not counted")
        if c.percent is not None and scale:
            why.append("Canvas grading standard" if c.scale else "default scale")
        if from_items and c.percent is None:
            why.append("StudyBuddy's figure, from the graded items in Canvas; "
                       "not in the term GPA, which counts Canvas's published scores only")

        allowance = c.max_absences or allowance_in(c.attendance_policy)
        score, possible = c.roll_call
        used = estimated_absences(score, possible, c.held)
        left = remaining(allowance, used)
        if left is not None:
            tone, att = ("clear" if left > 1 else "brass"), f"{left} left"
        elif allowance is not None:
            tone, att = "", f"{allowance} allowed"
        else:
            tone, att = "", "not stated"
        detail = []
        word = "class" if c.held == 1 else "classes"
        if used is not None:
            detail.append(f"{c.held} {word} so far, " + ("none missed" if used == 0 else f"{used} missed"))
            pct = attended_percent(c.held, used)
            if pct is not None:
                detail.append(f"{pct}% attendance")
        elif c.held:
            detail.append(f"{c.held} {word} so far, no attendance record in Canvas")
        else:
            detail.append("no classes yet")
        detail.append(f"allows {allowance}" if allowance is not None
                      else "no absence limit stated in the syllabus")
        floor = next((f for name, f in scale if name == letter), None) if letter and scale else None
        rows.append(Row(c.code, c.name, figure, need, why, counted, att, " · ".join(detail), tone, c.instructors,
                        percent=shown, letter=letter, floor=floor, step=step or None,
                        allowed=allowance, missed=used, from_items=from_items,
                        graded_items=c.graded_items,
                        synced_at=c.synced_at.isoformat() if c.synced_at else None))

    term_credits = sum(cr for cr, _ in graded)
    this = term_gpa(graded)
    card = Card(term_gpa=this,
                cumulative_pace=cumulative(prior_gpa, prior_credits, this, term_credits) if this is not None else None,
                max_cumulative=max_cumulative(prior_gpa, prior_credits,
                                              sum(float(c.credits or 0) for c in courses),
                                              top=max(points.values()) if points else 4.0),
                term_credits=term_credits, prior_gpa=prior_gpa, prior_credits=prior_credits, rows=rows)
    uncounted = [r.code for r in rows if not r.counted]
    if uncounted:
        card.notes.append("Not in the term GPA (no Canvas-published score, no scale match, or credits unknown): "
                          + ", ".join(uncounted) + ".")
    if prior_gpa is None:
        card.notes.append("No prior record: the cumulative figures are this term alone. "
                          "Onboarding's GPA step reads Banner's figure.")
    scored = [r for r in rows if r.figure != "no score yet"]
    if scored:
        card.notes.append(f"{at_top} of {len(scored)} scored classes already at the top of the scale.")
    card.notes.append("Absences are inferred from the Canvas Roll Call score, not from a register: "
                      "treat the count as an estimate and the allowance as the binding number.")
    return card
