"""Canvas's grading algorithm.

Rewritten against docs/codex-review-response.md, which was verified against
Canvas's open-source grade_calculator.rb. The old leverage.py assumed Canvas
drops assignments by individual earned/possible ratio. It does not, and the
divergence can approach 100 group percentage points.
"""
import pytest

from studybuddy.grading import (
    Group,
    ScoredItem,
    WeightedGradingPeriodError,
    apply_drop_rules,
    course_score,
    group_score,
)


def item(aid, earned, possible, **kw):
    return ScoredItem(assignment_id=str(aid), earned=earned, possible=possible, **kw)


# ------------------------------------------------------- the counterexample

def test_drop_lowest_maximises_the_aggregate_not_the_worst_ratio():
    """The finding that justified the rewrite. With drop_lowest:1 over
    A=0/1, B=100/1000000, C=1000/1000, sorting by individual ratio drops A and
    yields 0.11%. Canvas drops B and yields 99.90%."""
    items = [item("A", 0, 1), item("B", 100, 1_000_000), item("C", 1000, 1000)]
    kept = apply_drop_rules(items, {"drop_lowest": 1})
    assert {k.assignment_id for k in kept} == {"A", "C"}
    earned, possible = group_score(items, {"drop_lowest": 1})
    assert earned / possible == pytest.approx(1000 / 1001, abs=1e-9)


def test_drop_highest_minimises_the_aggregate():
    items = [item("A", 0, 1), item("B", 100, 100), item("C", 50, 100)]
    kept = apply_drop_rules(items, {"drop_highest": 1})
    assert "B" not in {k.assignment_id for k in kept}


# ------------------------------------------------------------- drop guards

def test_at_least_one_droppable_item_is_always_retained():
    items = [item("A", 5, 10), item("B", 6, 10)]
    assert len(apply_drop_rules(items, {"drop_lowest": 5})) == 1


def test_drop_highest_is_cancelled_rather_than_dropping_everything():
    """Canvas cancels drop_highest when low+high would empty the group."""
    items = [item("A", 5, 10), item("B", 6, 10)]
    kept = apply_drop_rules(items, {"drop_lowest": 1, "drop_highest": 1})
    assert len(kept) == 1


def test_never_drop_items_are_fixed_in_the_retained_set():
    items = [item("A", 0, 100), item("B", 100, 100), item("C", 90, 100)]
    kept = apply_drop_rules(items, {"drop_lowest": 1, "never_drop": ["A"]})
    assert "A" in {k.assignment_id for k in kept}


def test_never_drop_ids_are_normalised_numerically():
    """Canvas returns ids as strings under json+canvas-string-ids; a never_drop
    list of ints must still match."""
    items = [item("101", 0, 100), item("102", 100, 100)]
    kept = apply_drop_rules(items, {"drop_lowest": 1, "never_drop": [101]})
    assert "101" in {k.assignment_id for k in kept}


def test_no_rules_returns_everything():
    items = [item("A", 1, 2), item("B", 3, 4)]
    assert len(apply_drop_rules(items, {})) == 2
    assert len(apply_drop_rules(items, None)) == 2


# ------------------------------------------------------- what counts at all

def test_zero_point_assignments_are_extra_credit_not_exclusions():
    """The old code filtered points_possible == 0. Those items ADD earned
    points without adding possible ones."""
    plain = group_score([item("A", 90, 100)], {})
    with_extra = group_score([item("A", 90, 100), item("B", 5, 0)], {})
    assert plain == (90, 100)
    assert with_extra == (95, 100)


def test_excused_items_are_ignored_entirely():
    assert group_score([item("A", 90, 100), item("B", 0, 100, excused=True)], {}) == (90, 100)


def test_omit_from_final_grade_is_ignored():
    assert group_score([item("A", 90, 100),
                        item("B", 0, 100, omit_from_final_grade=True)], {}) == (90, 100)


def test_not_graded_items_are_ignored():
    assert group_score([item("A", 90, 100),
                        item("B", 0, 100, grading_type="not_graded")], {}) == (90, 100)


def test_ungraded_items_are_excluded_from_current_score():
    """A submission with no score yet is not a zero -- that is final_score."""
    assert group_score([item("A", 90, 100), item("B", None, 100)], {}) == (90, 100)


# ------------------------------------------------------------ course level

def test_unweighted_course_is_total_earned_over_total_possible():
    groups = [Group("g1", 0, {}, [item("A", 90, 100)]),
              Group("g2", 0, {}, [item("B", 30, 100)])]
    assert course_score(groups, apply_weights=False) == pytest.approx(60.0)


def test_weighted_course_uses_group_weights():
    groups = [Group("g1", 25.0, {}, [item("A", 100, 100)]),
              Group("g2", 75.0, {}, [item("B", 0, 100)])]
    assert course_score(groups, apply_weights=True) == pytest.approx(25.0)


def test_weights_below_100_are_scaled_up():
    """Canvas renormalises when the ACTIVE weight is under 100."""
    groups = [Group("g1", 25.0, {}, [item("A", 100, 100)]),
              Group("g2", 25.0, {}, [item("B", 0, 100)])]
    assert course_score(groups, apply_weights=True) == pytest.approx(50.0)


def test_weights_at_or_above_100_are_not_scaled_down():
    """>=100 is left alone -- it is how Canvas expresses extra-credit weighting."""
    groups = [Group("g1", 100.0, {}, [item("A", 100, 100)]),
              Group("g2", 20.0, {}, [item("B", 100, 100)])]
    assert course_score(groups, apply_weights=True) == pytest.approx(120.0)


def test_a_group_with_no_graded_items_drops_out_of_the_weighting():
    groups = [Group("g1", 50.0, {}, [item("A", 80, 100)]),
              Group("g2", 50.0, {}, [])]
    assert course_score(groups, apply_weights=True) == pytest.approx(80.0)


def test_weighted_grading_periods_refuse_rather_than_guess():
    groups = [Group("g1", 100.0, {}, [item("A", 80, 100)])]
    with pytest.raises(WeightedGradingPeriodError):
        course_score(groups, apply_weights=True, weighted_grading_periods=True)
