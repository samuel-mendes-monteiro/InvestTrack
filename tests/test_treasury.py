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
    coupon_dates,
    coupons,
    daily_net_values,
    daily_series,
    maturity_value,
    money_in,
    price_changes,
    sale_valuations,
    status,
    valuations,
    vna,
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


# --- coupons, maturity and series --------------------------------------------

NTNF = Title(TitleKind.PREFIXADO_JS, date(2029, 1, 1))
NTNB = Title(TitleKind.IPCA_JS, date(2035, 5, 15))
FLAT_IPCA = {date(y, m, 1): Decimal("0") for y in range(2000, 2027) for m in range(1, 13)}


def test_coupon_dates():
    assert coupon_dates(P) == []
    assert date(2026, 7, 1) in coupon_dates(NTNF) and date(2029, 1, 1) in coupon_dates(NTNF)
    assert date(2029, 7, 1) not in coupon_dates(NTNF)
    aug = Title(TitleKind.IPCA_JS, date(2032, 8, 15))
    assert date(2026, 2, 15) in coupon_dates(aug) and date(2026, 8, 15) in coupon_dates(aug)
    assert date(2026, 11, 15) in coupon_dates(NTNB)


def test_prefixado_coupon_every_january_and_july():
    inv = Treasury(NTNF, date(2026, 1, 2), Decimal("3"), Decimal("930"))
    prices = Prices({NTNF: {date(2026, 1, 2): Decimal("930")}})
    [c] = coupons({1: inv}, prices, date(2026, 7, 1))
    assert c.key == 1 and c.day == date(2026, 7, 1) and c.quantity == Decimal("3")
    assert round(c.gross, 2) == Decimal("146.43")  # 3 x 1000 x (1.10^0.5 - 1)
    assert round(c.ir, 2) == Decimal("32.95")  # 180 days: 22.5%
    assert round(c.net, 2) == Decimal("113.48")
    assert c.estimated is False


def test_ipca_coupon_uses_vna_and_maturity_month():
    inv = Treasury(NTNB, date(2026, 1, 2), Decimal("2"), Decimal("4400"))
    prices = Prices({NTNB: {date(2026, 1, 2): Decimal("4400")}}, FLAT_IPCA)
    [c] = coupons({1: inv}, prices, date(2026, 6, 1))
    assert c.day == date(2026, 5, 15)
    assert round(c.gross, 2) == Decimal("59.13")  # 2 x 1000 x (1.06^0.5 - 1)
    assert c.estimated is False


def test_vna_grows_with_ipca_since_july_2000():
    ipca = FLAT_IPCA | {date(2000, 7, 1): Decimal("1"), date(2026, 4, 1): Decimal("1")}
    value, estimated = vna(date(2026, 5, 15), ipca)
    assert value == Decimal("1000") * Decimal("1.01") * Decimal("1.01")
    assert estimated is False
    # May's IPCA only counts from June 15 on.
    assert vna(date(2026, 5, 15), ipca | {date(2026, 5, 1): Decimal("5")})[0] == value


def test_vna_repeats_last_ipca_when_month_missing():
    ipca = {d: v for d, v in FLAT_IPCA.items() if d < date(2026, 3, 1)}
    ipca[date(2026, 2, 1)] = Decimal("1")
    value, estimated = vna(date(2026, 5, 15), ipca)
    assert estimated is True
    assert value == Decimal("1000") * Decimal("1.01") ** 3  # Feb, then Mar and Apr repeat it


def test_coupon_only_for_units_still_held():
    inv = Treasury(
        NTNF, date(2026, 1, 2), Decimal("3"), Decimal("930"),
        (Sale(date(2026, 3, 2), Decimal("2"), Decimal("940")),),
    )  # fmt: skip
    [c] = coupons({1: inv}, Prices({NTNF: {date(2026, 1, 2): Decimal("930")}}), date(2026, 7, 1))
    assert c.quantity == Decimal("1")


def test_no_coupon_on_the_purchase_day_nor_after_selling_out():
    inv = Treasury(
        NTNF, date(2026, 1, 1), Decimal("1"), Decimal("930"),
        (Sale(date(2026, 3, 2), Decimal("1"), Decimal("940")),),
    )  # fmt: skip
    assert (
        coupons({1: inv}, Prices({NTNF: {date(2026, 1, 2): Decimal("930")}}), date(2027, 1, 1))
        == []
    )


def test_status():
    t = Title(TitleKind.PREFIXADO, date(2026, 1, 1))
    inv = Treasury(t, date(2025, 6, 2), Decimal("1"), Decimal("930"))
    assert status(inv, date(2025, 12, 30)) == "ACTIVE"
    assert status(inv, date(2026, 1, 5)) == "MATURED"
    sold = Treasury(t, date(2025, 6, 2), Decimal("1"), Decimal("930"),
                    (Sale(date(2025, 7, 1), Decimal("1"), Decimal("940")),))  # fmt: skip
    assert status(sold, date(2026, 1, 5)) == "SOLD"


def test_matured_without_price_on_maturity_uses_last_price():
    t = Title(TitleKind.PREFIXADO, date(2026, 1, 1))
    inv = Treasury(t, date(2025, 6, 2), Decimal("1"), Decimal("930"))
    prices = Prices({t: {date(2025, 6, 2): Decimal("930"), date(2025, 12, 30): Decimal("999.80")}})
    days = [date(2025, 6, 2), date(2025, 12, 30), date(2026, 1, 2)]
    values, flows = daily_series({1: inv}, prices, days)
    assert flows[date(2025, 12, 30)] == Decimal("-999.80")
    assert date(2025, 12, 30) not in values and date(2026, 1, 2) not in values
    assert money_in({1: inv}, prices, date(2026, 1, 2)) == Decimal("930") - Decimal("999.80")


def test_series_flows_match_money_in():
    inv = Treasury(NTNF, date(2026, 1, 2), Decimal("3"), Decimal("930"))
    days = [date(2026, 1, 2), date(2026, 7, 1)]
    prices = Prices({NTNF: {d: Decimal("930") for d in days}})
    values, flows = daily_series({1: inv}, prices, days)
    assert flows[date(2026, 1, 2)] == Decimal("2790")
    assert values[date(2026, 1, 2)] == Decimal("2790")
    assert round(flows[date(2026, 7, 1)], 2) == Decimal("-146.43")
    assert values[date(2026, 7, 1)] == Decimal("2790")
    assert money_in({1: inv}, prices, date(2026, 7, 1)) == Decimal("2790") + flows[date(2026, 7, 1)]


def test_events_on_holidays_move_to_the_next_business_day():
    # 1 Jan is a holiday: that coupon is counted on the next day with data.
    inv = Treasury(NTNF, date(2025, 12, 1), Decimal("1"), Decimal("930"))
    days = [date(2025, 12, 1), date(2025, 12, 31), date(2026, 1, 2)]
    prices = Prices({NTNF: {d: Decimal("930") for d in days}})
    _, flows = daily_series({1: inv}, prices, days)
    assert flows[date(2026, 1, 2)] < 0


def test_sale_is_money_out_and_value_drops():
    inv = Treasury(
        P, date(2026, 1, 2), Decimal("4"), Decimal("100"),
        (Sale(date(2026, 3, 3), Decimal("1"), Decimal("110")),),
    )  # fmt: skip
    days = [date(2026, 1, 2), date(2026, 3, 3)]
    prices = Prices({P: {date(2026, 1, 2): Decimal("100"), date(2026, 3, 3): Decimal("110")}})
    values, flows = daily_series({1: inv}, prices, days)
    assert flows == {date(2026, 1, 2): Decimal("400"), date(2026, 3, 3): Decimal("-110")}
    assert values[date(2026, 3, 3)] == Decimal("330")
    net = daily_net_values({1: inv}, prices, days)
    assert net[date(2026, 1, 2)] == Decimal("400")
    assert net[date(2026, 3, 3)] < Decimal("330")


def test_series_skip_a_title_without_prices_yet():
    inv = Treasury(P, date(2026, 1, 2), Decimal("1"), Decimal("800"))
    assert daily_series({1: inv}, Prices({}), [date(2026, 1, 2)]) == ({}, {})


def test_money_in_unknown_when_maturity_price_unknown():
    t = Title(TitleKind.PREFIXADO, date(2026, 1, 1))
    inv = Treasury(t, date(2025, 6, 2), Decimal("1"), Decimal("930"))
    assert money_in({1: inv}, Prices({}), date(2026, 1, 2)) is None


def test_maturity_value_only_for_prefixado():
    prefixado = Treasury(P, date(2026, 1, 2), Decimal("2"), Decimal("800"))
    assert maturity_value(prefixado, date(2026, 7, 1)) == Decimal("2000")
    semiannual = Treasury(NTNF, date(2026, 1, 2), Decimal("2"), Decimal("900"))
    assert maturity_value(semiannual, date(2026, 7, 1)) is None


# --- maturity (final review) ---------------------------------------------------


def test_last_coupon_is_in_the_maturity_price_not_paid_twice():
    # The last PU of an NTN-F (1048.40) already has the final coupon in it.
    t = Title(TitleKind.PREFIXADO_JS, date(2027, 1, 1))
    inv = Treasury(t, date(2026, 12, 1), Decimal("1"), Decimal("1048"))
    days = [date(2026, 12, 1), date(2026, 12, 30), date(2027, 1, 4)]
    prices = Prices(
        {t: {date(2026, 12, 1): Decimal("1048"), date(2026, 12, 30): Decimal("1048.40")}}
    )
    assert coupons({1: inv}, prices, date(2027, 1, 4)) == []
    _, flows = daily_series({1: inv}, prices, days)
    assert flows[date(2026, 12, 30)] == Decimal("-1048.40")
    assert date(2027, 1, 4) not in flows
    assert money_in({1: inv}, prices, date(2027, 1, 4)) == Decimal("-0.40")


def test_matured_by_the_calendar_even_without_later_prices():
    # The file stops before the maturity; a user holding only this title never
    # sees a price after it.
    t = Title(TitleKind.PREFIXADO, date(2026, 1, 1))
    inv = Treasury(t, date(2025, 6, 2), Decimal("1"), Decimal("930"))
    assert status(inv, date(2025, 12, 31)) == "ACTIVE"
    assert status(inv, date(2026, 1, 1)) == "MATURED"


def test_nothing_is_held_after_the_maturity():
    t = Title(TitleKind.PREFIXADO, date(2026, 1, 1))
    inv = Treasury(t, date(2025, 6, 2), Decimal("2"), Decimal("930"))
    assert inv.held_on(date(2026, 1, 1)) == Decimal("2")
    assert inv.held_on(date(2026, 1, 2)) == 0


def test_a_matured_selic_does_not_use_the_custody_exemption():
    old = Title(TitleKind.SELIC, date(2025, 3, 1))
    new = Treasury(S, date(2026, 1, 2), Decimal("0.5"), Decimal("15000"))
    gone = Treasury(old, date(2024, 1, 2), Decimal("2"), Decimal("15000"))
    prices = Prices({
        old: {date(2024, 1, 2): Decimal("15000"), date(2025, 2, 27): Decimal("15000")},
        S: {date(2026, 1, 2): Decimal("15000"), date(2026, 6, 1): Decimal("15000")},
    })  # fmt: skip
    alone = valuations({2: new}, prices, date(2026, 6, 1))[2]
    both = valuations({1: gone, 2: new}, prices, date(2026, 6, 1))[2]
    assert alone.custody == 0
    assert both.custody == 0


def test_educa_and_renda_are_named_by_the_year_payments_start():
    # The file's maturity is the last of the monthly payments: Educa+ pays 5
    # years (60 months), Renda+ 20 years (240 months), from January of the
    # year in the product's name.
    assert Title(TitleKind.EDUCA, date(2030, 12, 15)).label == "Tesouro Educa+ 2026"
    assert Title(TitleKind.RENDA, date(2049, 12, 15)).label == "Tesouro Renda+ 2030"
    assert Title(TitleKind.IPCA, date(2035, 5, 15)).label == "Tesouro IPCA+ 2035"


def test_price_changes_over_a_day_a_month_and_a_year():
    points = [
        (date(2025, 6, 2), Decimal("800")),  # more than a year before: the 12 months use it
        (date(2025, 12, 1), Decimal("900")),
        (date(2026, 5, 4), Decimal("950")),  # exactly 30 days before
        (date(2026, 6, 2), Decimal("990")),
        (date(2026, 6, 3), Decimal("1000")),
    ]
    changes = price_changes(points)
    assert round(changes["day"], 4) == Decimal("1.0101")  # 1000 / 990 - 1, %
    assert round(changes["month"], 4) == Decimal("5.2632")  # 1000 / 950
    assert changes["year"] == Decimal("25")  # 1000 / 800


def test_price_changes_unknown_without_enough_history():
    assert price_changes([]) == {"day": None, "month": None, "year": None}
    one = price_changes([(date(2026, 6, 3), Decimal("1000"))])
    assert one == {"day": None, "month": None, "year": None}
