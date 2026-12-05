from datetime import date
from decimal import Decimal

from investtrack.core.goals import goal_progress

D = Decimal


def test_months_left_counts_both_months():
    assert goal_progress(D("0"), D("100"), date(2027, 12, 1), date(2026, 12, 5)).months_left == 13
    assert goal_progress(D("0"), D("100"), date(2027, 12, 1), date(2027, 12, 31)).months_left == 1
    assert goal_progress(D("0"), D("100"), date(2027, 12, 1), date(2028, 1, 1)).months_left == 0
    assert goal_progress(D("0"), D("100"), date(2027, 12, 1), date(2030, 6, 1)).months_left == 0


def test_left_and_progress():
    p = goal_progress(D("82000"), D("100000"), date(2030, 12, 1), date(2026, 12, 5))
    assert (p.current, p.left, p.progress, p.reached) == (
        D("82000"),
        D("18000"),
        D("82"),
        False,
    )
    assert p.past_deadline is False


def test_above_the_goal():
    p = goal_progress(D("120"), D("100"), date(2026, 1, 1), date(2026, 12, 5))
    assert (p.left, p.progress, p.reached, p.past_deadline) == (D("0"), D("120"), True, False)


def test_exactly_the_goal_is_reached():
    p = goal_progress(D("100"), D("100"), date(2030, 1, 1), date(2026, 12, 5))
    assert (p.left, p.progress, p.reached) == (D("0"), D("100"), True)


def test_past_deadline_only_when_not_reached():
    late = goal_progress(D("50"), D("100"), date(2026, 11, 1), date(2026, 12, 1))
    assert late.past_deadline is True and late.months_left == 0
    same_month = goal_progress(D("50"), D("100"), date(2026, 12, 1), date(2026, 12, 31))
    assert same_month.past_deadline is False


def test_unknown_current():
    p = goal_progress(None, D("100"), date(2026, 11, 1), date(2026, 12, 5))
    assert (p.current, p.left, p.progress, p.reached) == (None, None, None, False)
    assert p.past_deadline is True
    ahead = goal_progress(None, D("100"), date(2027, 1, 1), date(2026, 12, 5))
    assert ahead.past_deadline is False and ahead.months_left == 2
