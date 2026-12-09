"""A course's current percentage on the SYLLABUS's weights.

Canvas's own current score reflects whatever the professor set up in
Canvas, which at YU is often nothing: a course with one Roll Call assignment
reads 100%. The syllabus is the contract, so the GPA card scores each course
by its extracted components, with Canvas supplying only the raw marks.

Each graded Canvas assignment is matched to one component -- by its own name
first, then by its Canvas group's name -- and the components are combined by
`grading.course_score`, which reproduces Canvas's weighting and drop rules,
so the maths is the same and only the weights change. Only components with
graded work count, renormalised to their weight: the same "current score"
convention Canvas uses. Anything graded that matches nothing is reported by
name, never silently dropped: a missing mapping is a wrong grade.
"""
from __future__ import annotations

import re

from .extract.syllabus import GradeComponent
from .grading import Group, ScoredItem, course_score

# Words that mean the same component under different names.
_ALIASES = (
    {"attendance", "participation", "rollcall", "roll", "discussion"},
    {"homework", "hw", "assignments", "assignment", "problemset", "problemsets"},
    {"quiz", "quizzes"},
    {"final", "finalexam"},
    {"midterm", "midtermexam"},
    {"essay", "paper", "essays", "papers"},
    {"presentation", "presentations"},
)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _words(text: str) -> set[str]:
    return set(_norm(text).replace(" ", "|").split("|")) - {""}


def _alike(a: str, b: str) -> bool:
    """Same name, one inside the other, or sharing an alias family."""
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return False
    if na == nb or na in nb or nb in na:
        return True
    wa, wb = _words(a), _words(b)
    for family in _ALIASES:
        if wa & family and wb & family:
            return True
    return False


def match_component(assignment_name: str, group_name: str,
                    components: list[GradeComponent]) -> GradeComponent | None:
    """The component an assignment belongs to, or None rather than a guess.

    A numbered component ("Exam 1") is only matched by the assignment's own
    name, so "Exam 3" cannot fall into "Exam 1" via a shared group.
    """
    for comp in components:
        if _alike(assignment_name, comp.name):
            return comp
    for comp in components:
        if re.search(r"\d", comp.name):
            continue
        if _alike(group_name, comp.name):
            return comp
    return None


def syllabus_score(components: list[GradeComponent], assignments: list[dict]
                   ) -> tuple[float | None, dict[str, tuple[float, float]], list[str]]:
    """(percent, {component: (earned, possible)}, unmapped graded names).

    `assignments` are dicts with name, group, score, possible, and optionally
    excused / omit / grading_type -- the shape the dashboard builds from
    Canvas. None without components or without any graded, mapped work.
    """
    if not components:
        return None, {}, []
    groups = {c.name: Group(group_id=c.name, weight=c.weight_pct,
                            rules={"drop_lowest": c.drop_lowest} if c.drop_lowest else None)
              for c in components}
    unmapped: list[str] = []
    for i, a in enumerate(assignments):
        item = ScoredItem(assignment_id=str(a.get("id") or i),
                          earned=a.get("score"), possible=a.get("possible"),
                          excused=bool(a.get("excused")),
                          omit_from_final_grade=bool(a.get("omit")),
                          grading_type=a.get("grading_type") or "points")
        if not item.counts:
            continue
        comp = match_component(a.get("name") or "", a.get("group") or "", components)
        if comp is None:
            unmapped.append(a.get("name") or "?")
            continue
        groups[comp.name].items.append(item)
    percent = course_score(list(groups.values()), apply_weights=True)
    mapped = {}
    for name, g in groups.items():
        kept = [i for i in g.items if i.counts]
        if kept:
            mapped[name] = (sum(i.earned for i in kept), sum(i.points for i in kept))
    return percent, mapped, unmapped


def points_score(assignments: list[dict]) -> float | None:
    """Every graded point added up and divided -- a syllabus with no weights.

    The same convention Canvas uses when a course does not weight groups:
    one pool, earned over possible, extra credit adding to the top only.
    """
    items = [ScoredItem(assignment_id=str(a.get("id") or i),
                        earned=a.get("score"), possible=a.get("possible"),
                        excused=bool(a.get("excused")),
                        omit_from_final_grade=bool(a.get("omit")),
                        grading_type=a.get("grading_type") or "points")
             for i, a in enumerate(assignments)]
    return course_score([Group(group_id="all", weight=100.0, rules=None,
                               items=items)], apply_weights=False)
