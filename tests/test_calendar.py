from datetime import date

import pytest

from investtrack.core.calendar import darf_due_date, is_business_day


@pytest.mark.parametrize(
    "day",
    [
        "2026-01-01",
        "2026-02-16",
        "2026-02-17",
        "2026-04-03",
        "2026-04-21",
        "2026-05-01",
        "2026-06-04",
        "2026-09-07",
        "2026-10-12",
        "2026-11-02",
        "2026-11-15",
        "2026-11-20",
        "2026-12-25",
    ],
)
def test_national_bank_holidays_are_not_business_days(day):
    assert not is_business_day(date.fromisoformat(day))


def test_weekend_is_not_a_business_day():
    assert not is_business_day(date(2026, 2, 28)) and is_business_day(date(2026, 2, 27))


@pytest.mark.parametrize(
    "month, due",
    [("2026-01-01", "2026-02-27"), ("2026-02-01", "2026-03-31"), ("2026-12-01", "2027-01-29")],
)
def test_darf_is_due_on_the_last_business_day_of_the_next_month(month, due):
    assert darf_due_date(date.fromisoformat(month)) == date.fromisoformat(due)
