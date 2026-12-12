"""Tesouro Direto: value, custody, taxes, sales, coupons and series."""

from datetime import date
from decimal import Decimal

import pytest

from investtrack.core.treasury import (
    Prices,
    Sale,
    SaleTooLargeError,
    Title,
    TitleKind,
    Treasury,
    sale_valuations,
    valuations,
)

P = Title(TitleKind.PREFIXADO, date(2031, 1, 1))
S = Title(TitleKind.SELIC, date(2029, 3, 1))


def test_value_is_quantity_times_buy_back_price_with_custody_and_ir():
    inv = Treasury(P, date(2026, 1, 2), Decimal("2"), Decimal("800"))
    prices = Prices({P: {date(2026, 1, 2): Decimal("800"), date(2026, 7, 1): Decimal("850")}})
    v = valuations({1: inv}, prices, date(2026, 7, 1))[1]
    assert v.day == date(2026, 7, 1)
    assert v.quantity == Decimal("2")
    assert v.gross == Decimal("1700")
    assert v.principal == Decimal("1600")
    assert round(v.custody, 2) == Decimal("1.58")  # 1600 x 0.2% x 180/365
    assert v.iof == 0
    assert round(v.ir, 2) == Decimal("22.14")  # (100 - custody) x 22.5%
    assert round(v.net, 2) == Decimal("1676.28")
    assert v.gross_return == Decimal("6.25")


def test_value_on_a_day_without_price_uses_the_last_one():
    inv = Treasury(P, date(2026, 1, 2), Decimal("1"), Decimal("800"))
    prices = Prices({P: {date(2026, 1, 2): Decimal("800"), date(2026, 7, 1): Decimal("850")}})
    v = valuations({1: inv}, prices, date(2026, 7, 4))[1]  # a Saturday
    assert v.day == date(2026, 7, 1)
    assert v.gross == Decimal("850")


def test_selic_custody_only_above_ten_thousand():
    one_year = {date(2025, 1, 2): Decimal("10000"), date(2026, 1, 2): Decimal("10000")}
    big = Treasury(S, date(2025, 1, 2), Decimal("2"), Decimal("10000"))  # 20 000
    v = valuations({1: big}, Prices({S: one_year}), date(2026, 1, 2))[1]
    assert round(v.custody, 2) == Decimal("20.00")  # half of 20 000 x 0.2% x 365/365
    small = {
        1: Treasury(S, date(2025, 1, 2), Decimal("0.5"), Decimal("10000")),
        2: Treasury(S, date(2025, 1, 2), Decimal("0.3"), Decimal("10000")),
    }
    values = valuations(small, Prices({S: one_year}), date(2026, 1, 2)).values()
    assert all(v.custody == 0 for v in values)


def test_selic_exemption_is_shared_between_purchases():
    one_year = {date(2025, 1, 2): Decimal("10000"), date(2026, 1, 2): Decimal("10000")}
    both = {
        1: Treasury(S, date(2025, 1, 2), Decimal("1"), Decimal("10000")),
        2: Treasury(S, date(2025, 1, 2), Decimal("1"), Decimal("10000")),
    }
    values = valuations(both, Prices({S: one_year}), date(2026, 1, 2))
    assert round(values[1].custody + values[2].custody, 2) == Decimal("20.00")


def test_iof_within_30_days():
    inv = Treasury(P, date(2026, 1, 2), Decimal("1"), Decimal("800"))
    prices = Prices({P: {date(2026, 1, 2): Decimal("800"), date(2026, 1, 12): Decimal("810")}})
    v = valuations({1: inv}, prices, date(2026, 1, 12))[1]
    assert v.iof > 0


def test_a_loss_pays_no_tax():
    inv = Treasury(P, date(2026, 1, 2), Decimal("1"), Decimal("800"))
    prices = Prices({P: {date(2026, 1, 2): Decimal("800"), date(2026, 7, 1): Decimal("700")}})
    v = valuations({1: inv}, prices, date(2026, 7, 1))[1]
    assert v.iof == 0 and v.ir == 0
    assert v.net == Decimal("700") - v.custody


def test_purchase_after_last_price_is_worth_what_was_paid():
    inv = Treasury(P, date(2026, 12, 12), Decimal("1"), Decimal("583"))
    prices = Prices({P: {date(2026, 12, 11): Decimal("583.50")}})
    v = valuations({1: inv}, prices, date(2026, 12, 12))[1]
    assert v.gross == Decimal("583")
    assert v.ir == 0 and v.custody == 0


def test_no_price_at_all_is_unknown():
    inv = Treasury(P, date(2026, 1, 2), Decimal("1"), Decimal("800"))
    other = Prices({S: {date(2026, 7, 1): Decimal("1")}})
    assert valuations({1: inv}, other, date(2026, 7, 1))[1] is None
    assert valuations({1: inv}, Prices({}), date(2026, 7, 1))[1] is None


def test_partial_sale_takes_its_principal_and_leaves_the_rest():
    inv = Treasury(
        P,
        date(2026, 1, 2),
        Decimal("4"),
        Decimal("100"),
        (Sale(date(2026, 3, 3), Decimal("1"), Decimal("110")),),
    )
    prices = Prices({P: {date(2026, 1, 2): Decimal("100"), date(2026, 3, 3): Decimal("110")}})
    after = valuations({1: inv}, prices, date(2026, 3, 3))[1]
    assert after.quantity == Decimal("3")
    assert after.principal == Decimal("300")
    assert after.gross == Decimal("330")
    [sold] = sale_valuations({1: inv}, prices)[1]
    assert sold.gross == Decimal("110")
    assert sold.principal == Decimal("100")
    # Custody is per unit: the unit sold carries a quarter of it.
    assert sold.custody * 3 == after.custody
    assert sold.ir > 0


def test_selling_more_than_held_is_refused():
    with pytest.raises(SaleTooLargeError):
        Treasury(
            P,
            date(2026, 1, 2),
            Decimal("2"),
            Decimal("800"),
            (
                Sale(date(2026, 2, 2), Decimal("1.5"), Decimal("800")),
                Sale(date(2026, 3, 2), Decimal("1"), Decimal("800")),
            ),
        )


def test_selling_everything_ends_it():
    inv = Treasury(
        P, date(2026, 1, 2), Decimal("2"), Decimal("800"),
        (Sale(date(2026, 3, 2), Decimal("2"), Decimal("810")),),
    )  # fmt: skip
    assert inv.sold_out_on == date(2026, 3, 2)
    assert inv.held_on(date(2026, 3, 1)) == Decimal("2")
    assert inv.held_on(date(2026, 3, 2)) == 0


@pytest.mark.parametrize("day", [date(2026, 1, 2), date(2026, 1, 1), date(2031, 1, 2)])
def test_sale_outside_the_period_is_refused(day):
    with pytest.raises(ValueError):
        Treasury(
            P, date(2026, 1, 2), Decimal("1"), Decimal("800"),
            (Sale(day, Decimal("1"), Decimal("800")),),
        )  # fmt: skip


def test_quantity_must_be_in_hundredths():
    with pytest.raises(ValueError):
        Treasury(P, date(2026, 1, 2), Decimal("0.005"), Decimal("800"))


def test_purchase_must_be_before_maturity():
    with pytest.raises(ValueError):
        Treasury(P, date(2031, 1, 1), Decimal("1"), Decimal("800"))


def test_float_is_refused():
    with pytest.raises(TypeError):
        Treasury(P, date(2026, 1, 2), 1.0, Decimal("800"))
    with pytest.raises(TypeError):
        Sale(date(2026, 2, 2), Decimal("1"), 800.0)
