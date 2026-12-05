"""Progress of a wallet's goal: how far along, how much is left, how long.

Only facts are computed. The user decided against any "will I make it"
judgement (pace, needed contribution), so there is none here.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class GoalProgress:
    current: Decimal | None
    left: Decimal | None  # max(goal - current, 0)
    progress: Decimal | None  # current / goal * 100, not capped
    months_left: int  # goal month and current month both counted; 0 once past
    reached: bool  # current >= goal
    past_deadline: bool  # goal month before the current month and not reached


def goal_progress(
    current: Decimal | None, goal_amount: Decimal, goal_month: date, today: date
) -> GoalProgress:
    """`current` is None when a quote or fixed income value is unknown."""
    months = (goal_month.year - today.year) * 12 + goal_month.month - today.month
    months_left = max(months + 1, 0)
    if current is None:
        return GoalProgress(None, None, None, months_left, False, months < 0)
    reached = current >= goal_amount
    return GoalProgress(
        current=current,
        left=max(goal_amount - current, Decimal(0)),
        progress=current / goal_amount * 100,
        months_left=months_left,
        reached=reached,
        past_deadline=months < 0 and not reached,
    )
