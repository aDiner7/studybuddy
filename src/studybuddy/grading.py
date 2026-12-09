"""Canvas's grading algorithm, reproduced.

Written against docs/codex-review-response.md, which was verified against
Canvas's open-source `grade_calculator.rb`. The module it replaces assumed
Canvas drops assignments by individual `earned / possible` ratio. It does not,
and the divergence can approach 100 group percentage points:

    drop_lowest: 1 over A=0/1, B=100/1000000, C=1000/1000
    naive (drop A):  1100/1001000 = 0.11%
    Canvas (drop B):    1000/1001 = 99.90%

Canvas instead chooses the retained SUBSET that maximises the aggregate
sum(earned)/sum(possible) -- minimises it for drop_highest -- using Kane/Kane
fractional selection: binary-search a candidate ratio q, rank items by the
residual `earned - q * possible`, and keep the extreme ones.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

MAXIMIZE, MINIMIZE = "maximize", "minimize"


class WeightedGradingPeriodError(RuntimeError):
    """The course uses weighted grading periods, which are not implemented.

    Refusing is deliberate: an unimplemented grading period does not degrade
    gracefully, it produces a confident wrong grade.
    """


@dataclass(frozen=True)
class ScoredItem:
    assignment_id: str
    earned: float | None
    possible: float | None
    excused: bool = False
    omit_from_final_grade: bool = False
    grading_type: str = "points"

    @property
    def counts(self) -> bool:
        """Whether this item participates in the grade at all.

        NOTE `possible == 0` is NOT excluded: a zero-point assignment is extra
        credit, adding earned points without adding possible ones. Filtering it
        was one of the four defects in the original module.
        """
        if self.excused or self.omit_from_final_grade:
            return False
        if self.grading_type == "not_graded":
            return False
        if self.earned is None:          # ungraded: excluded from CURRENT score
            return False
        return True

    @property
    def points(self) -> float:
        return float(self.possible or 0.0)


@dataclass
class Group:
    group_id: str
    weight: float
    rules: dict | None
    items: list[ScoredItem] = field(default_factory=list)


def _normalise_ids(raw: Iterable) -> set[str]:
    """never_drop may arrive as ints or strings; compare as strings of ints."""
    out = set()
    for value in raw or ():
        try:
            out.add(str(int(value)))
        except (TypeError, ValueError):
            out.add(str(value))
    return out


def _sort_key(item: "ScoredItem"):
    """Deterministic tie-break. Canvas orders by numeric assignment id; fall back
    to string order rather than crashing on an id that is not a number."""
    try:
        return (0, int(item.assignment_id), "")
    except (TypeError, ValueError):
        return (1, 0, str(item.assignment_id))


def _select_extreme(candidates, fixed, keep_count, mode):
    """Kane/Kane fractional selection: the keep_count subset with the extreme
    aggregate ratio, without enumerating every combination."""
    if len(candidates) <= keep_count:
        return list(candidates)

    pointed = [i for i in list(candidates) + list(fixed) if i.points > 0]
    unpointed = [i for i in list(candidates) + list(fixed) if i.points == 0]

    if not pointed:
        ordered = sorted(candidates, key=lambda i: (i.earned, _sort_key(i)))
        return ordered[-keep_count:] if mode == MAXIMIZE else ordered[:keep_count]

    q_low = min(i.earned / i.points for i in pointed)
    if not unpointed:
        q_high = max(i.earned / i.points for i in pointed)
    else:
        pointed_possible = sum(i.points for i in pointed)
        pointed_earned = sum(i.earned for i in pointed)
        extra = sum(i.earned for i in unpointed)
        q_high = (max(pointed_possible, pointed_earned) + extra) / pointed_possible

    max_possible = max(i.points for i in list(candidates) + list(fixed)) or 1.0
    threshold = 1 / (2 * keep_count * max_possible ** 2)

    selected = list(candidates)[:keep_count]
    while q_high - q_low >= threshold:
        q = (q_low + q_high) / 2
        ranked = sorted(candidates,
                        key=lambda i: (i.earned - q * i.points, _sort_key(i)))
        selected = ranked[-keep_count:] if mode == MAXIMIZE else ranked[:keep_count]
        total = sum(i.earned - q * i.points for i in selected)
        total += sum(i.earned - q * i.points for i in fixed)
        if total < 0:
            new_high = q
            if new_high == q_high:       # floating point stalled
                break
            q_high = new_high
        else:
            new_low = q
            if new_low == q_low:
                break
            q_low = new_low
    return selected


def apply_drop_rules(items: list[ScoredItem], rules: dict | None) -> list[ScoredItem]:
    """The retained items after drop_lowest / drop_highest / never_drop.

    The two rules are applied SEQUENTIALLY, as Canvas does -- best subset after
    drop_lowest, then worst subset of that -- not as one global optimisation.
    """
    counted = [i for i in items if i.counts]
    rules = rules or {}
    low = int(rules.get("drop_lowest") or 0)
    high = int(rules.get("drop_highest") or 0)
    if not low and not high:
        return counted

    never = _normalise_ids(rules.get("never_drop"))
    fixed = [i for i in counted if i.assignment_id in never]
    candidates = [i for i in counted if i.assignment_id not in never]
    if not candidates:
        return fixed

    low = min(low, len(candidates) - 1)     # always retain one droppable item
    if low + high >= len(candidates):       # cancel rather than empty the group
        high = 0

    candidates = sorted(candidates, key=_sort_key)
    kept = _select_extreme(candidates, fixed, len(candidates) - low, MAXIMIZE)
    kept = _select_extreme(kept, fixed, len(kept) - high, MINIMIZE)
    return list(kept) + fixed


def group_score(items: list[ScoredItem], rules: dict | None) -> tuple[float, float]:
    """(earned, possible) for one assignment group after drop rules."""
    kept = apply_drop_rules(items, rules)
    return (sum(i.earned for i in kept), sum(i.points for i in kept))


def course_score(
    groups: list[Group],
    apply_weights: bool,
    weighted_grading_periods: bool = False,
) -> float | None:
    """Course percentage, or None when nothing is graded yet.

    `apply_weights` must come from the COURSE's apply_assignment_group_weights:
    group_weight is populated even in courses that do not weight, and reading it
    without checking the flag is the most common way to compute a wrong grade.
    """
    if weighted_grading_periods:
        raise WeightedGradingPeriodError(
            "course uses weighted grading periods, which are not implemented -- "
            "refusing rather than reporting a confident wrong grade."
        )

    scored = [(g, *group_score(g.items, g.rules)) for g in groups]

    if not apply_weights:
        earned = sum(e for _, e, _ in scored)
        possible = sum(p for _, _, p in scored)
        return 100.0 * earned / possible if possible else None

    active = [(g, e, p) for g, e, p in scored if p > 0]
    if not active:
        return None
    active_weight = sum(g.weight for g, _, _ in active)
    if not active_weight:
        return None

    total = sum(g.weight * (e / p) for g, e, p in active)
    # Canvas scales UP when the active weight is under 100, and leaves >= 100
    # alone -- that is how extra-credit weighting is expressed.
    if active_weight < 100.0:
        return 100.0 * total / active_weight
    return total
