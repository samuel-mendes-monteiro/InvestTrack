"""Brazilian business days, used to find the DARF due date.

The DARF is due on the last business day of the month after the sale, and the
project only knows past business days (from the CDI series). So the calendar is
computed: holidays that move with Easter cannot be listed per year.

The holidays here are the days banks don't open (Febraban), which is what
decides DARF due dates; they include Carnival and Corpus Christi, which are
not national holidays by law.
"""

from datetime import date, timedelta

# (month, day) holidays that fall on the same date every year.
_FIXED_HOLIDAYS = {
    (1, 1),
    (4, 21),
    (5, 1),
    (9, 7),
    (10, 12),
    (11, 2),
    (11, 15),
    (11, 20),
    (12, 25),
}


def _easter(year: int) -> date:
    """Easter Sunday by the anonymous Gregorian algorithm (Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    n = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * n) // 451
    month, day = divmod(h + n - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _holidays(year: int) -> set[date]:
    easter = _easter(year)
    movable = {easter + timedelta(days=offset) for offset in (-48, -47, -2, 60)}
    return {date(year, m, d) for m, d in _FIXED_HOLIDAYS} | movable


def is_business_day(day: date) -> bool:
    return day.weekday() < 5 and day not in _holidays(day.year)


def darf_due_date(month: date) -> date:
    """Last business day of the month after `month` (first day of the taxed month)."""
    months = month.year * 12 + month.month - 1 + 2  # first day of the month after next
    day = date(months // 12, months % 12 + 1, 1) - timedelta(days=1)
    while not is_business_day(day):
        day -= timedelta(days=1)
    return day
