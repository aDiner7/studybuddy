"""GPA arithmetic for the Status tab's GPA card.

Arithmetic on scores that already exist in Canvas, and on a target Ari
typed in. Nothing here estimates what a score WILL be, and nothing ranks
work or suggests where to spend effort: it reports thresholds and stops.
Decision: decisions/2026-09-03-a-gpa-card-shows-the-percentage-each-class-needs.md.

A scale is a list of (letter, minimum percent) pairs, highest first. Points
map a letter to its grade points on the 4.0 scale.
"""
from __future__ import annotations

Scale = list[tuple[str, float]]


class GradePoints:
    """Yeshiva Undergraduate Catalog, 'Academic Average' (2020-2022).

    No A+. F is 0. A student's `data/gpa.json` may name its own table; a
    clone has no file, and the card still needs the catalog.
    """

    @staticmethod
    def yeshiva() -> dict[str, float]:
        return {
            "A": 4.0, "A-": 3.667, "B+": 3.333, "B": 3.0,
            "B-": 2.667, "C+": 2.333, "C": 2.0, "C-": 1.667,
            "D+": 1.333, "D": 1.0, "D-": 0.667, "F": 0.0,
        }


def letter_for(percent: float | None, scale: Scale) -> str | None:
    """The highest band `percent` clears, or None without a score or scale."""
    if percent is None:
        return None
    for letter, floor in scale:
        if percent >= floor:
            return letter
    return None


def points_for(letter: str | None, points: dict[str, float]) -> float | None:
    if letter is None:
        return None
    return points.get(letter)


def term_gpa(graded: list[tuple[float, float]]) -> float | None:
    """Credit-weighted mean of (credits, points). None with nothing to weigh."""
    credits = sum(c for c, _ in graded)
    if credits <= 0:
        return None
    return sum(c * p for c, p in graded) / credits


def cumulative(prior_gpa: float | None, prior_credits: float,
               this_gpa: float, this_credits: float) -> float | None:
    """The record after this term is folded in."""
    total = prior_credits + this_credits
    if total <= 0:
        return None
    earned = (prior_gpa or 0.0) * prior_credits + this_gpa * this_credits
    return earned / total


def max_cumulative(prior_gpa: float | None, prior_credits: float,
                   term_credits: float, top: float = 4.0) -> float | None:
    """The highest cumulative record the term can still reach: `top` in
    every credit this term, folded into the prior record. The ceiling is
    arithmetic on the credits, not a forecast."""
    if term_credits <= 0:
        return None
    return cumulative(prior_gpa, prior_credits, top, term_credits)


def needed_term_gpa(target: float, prior_gpa: float | None,
                    prior_credits: float, this_credits: float) -> float | None:
    """The term GPA that lands the cumulative record exactly on `target`."""
    if this_credits <= 0:
        return None
    total = prior_credits + this_credits
    return (target * total - (prior_gpa or 0.0) * prior_credits) / this_credits


def next_letter(percent: float | None, scale: Scale) -> tuple[str, float] | None:
    """The band directly above the current one and its threshold, or None
    at the top of the scale or without a score."""
    current = letter_for(percent, scale)
    if current is None:
        return None
    above = None
    for letter, floor in scale:
        if letter == current:
            return above
        above = (letter, floor)
    return None


def smallest_step(courses: list[tuple[str, float, float | None]], target: float,
                  scale: Scale, points: dict[str, float],
                  per_course: dict[str, Scale] | None = None,
                  ) -> tuple[str, str, float, float] | None:
    """The single one-letter rise that reaches `target` with the least
    movement: (course, letter, threshold percent, points needed). None when
    no single rise gets there. Only courses with a score and a letter count.
    A course with its own scale in `per_course` is read on that scale.
    """
    own = per_course or {}
    graded = []
    for code, credits, percent in courses:
        letter = letter_for(percent, own.get(code) or scale)
        pts = points_for(letter, points)
        if pts is None or credits <= 0:
            continue
        graded.append((code, credits, percent, pts))
    if not graded:
        return None
    best = None
    for code, credits, percent, pts in graded:
        step = next_letter(percent, own.get(code) or scale)
        if step is None:
            continue
        letter, floor = step
        raised = points_for(letter, points)
        if raised is None:
            continue
        gpa = term_gpa([(c, raised if k == code else p)
                        for k, c, _, p in graded])
        if gpa is None or gpa + 1e-9 < target:
            continue
        gap = round(floor - percent, 1)
        if best is None or gap < best[3]:
            best = (code, letter, floor, gap)
    return best
