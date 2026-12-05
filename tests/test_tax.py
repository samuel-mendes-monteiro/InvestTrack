"""Monthly income tax on swing-trade sales, each rule hand-computed.

Sources: Receita Federal, "Perguntas e Respostas IRPF" (renda variável) and
IN RFB 1.585/2015.
"""

from datetime import date
from decimal import Decimal

import pytest

from investtrack.core.portfolio import AssetType, Operation, OpType, StockEvent, StockEventType
from investtrack.core.tax import (
    OpeningBalance,
    TaxClass,
    TaxMonth,
    monthly_tax,
    tax_class,
)

STOCK = TaxClass.STOCK
ETF = TaxClass.ETF
FII = TaxClass.FII
FIXED_INCOME_ETF = TaxClass.FIXED_INCOME_ETF
UNIT = TaxClass.UNIT

CLASSES = {
    "PETR4": STOCK,
    "VALE3": STOCK,
    "BOVA11": ETF,
    "HGLG11": FII,
    "IMAB11": FIXED_INCOME_ETF,
    "TAEE11": UNIT,
}
UNTIL = date(2026, 12, 31)


def b(ticker: str, iso: str, qty: str, price: str, fees: str = "0") -> Operation:
    return Operation(
        ticker, OpType.BUY, date.fromisoformat(iso), Decimal(qty), Decimal(price), Decimal(fees)
    )


def s(ticker: str, iso: str, qty: str, price: str, fees: str = "0") -> Operation:
    return Operation(
        ticker, OpType.SELL, date.fromisoformat(iso), Decimal(qty), Decimal(price), Decimal(fees)
    )


def m(months: list[TaxMonth], ym: str) -> TaxMonth:
    wanted = date.fromisoformat(ym + "-01")
    return next(month for month in months if month.month == wanted)


def calc(ops, opening=None, until=UNTIL):
    return monthly_tax(ops, (), CLASSES, opening, until)


def test_tax_class_maps_asset_types_by_name():
    assert [tax_class(t) for t in AssetType] == [
        TaxClass.STOCK,
        TaxClass.FII,
        TaxClass.ETF,
        TaxClass.BDR,
    ]


def test_stock_gain_with_sales_up_to_20000_is_exempt():
    # Perguntas e Respostas IRPF (isenção até R$ 20.000 em ações); IN 1.585/2015 art. 60 I.
    months = calc([b("PETR4", "2026-01-02", "100", "100"), s("PETR4", "2026-01-10", "100", "150")])
    jan = m(months, "2026-01")
    assert jan.stock_exempt
    assert jan.comum.tax == 0
    assert jan.irrf == 0  # 15000 x 0.005% = 0.75, not withheld (<= R$ 1,00)
    assert jan.darf == 0


def test_stock_sales_above_20000_pay_15_percent():
    months = calc([b("PETR4", "2026-01-02", "200", "100"), s("PETR4", "2026-01-10", "200", "120")])
    jan = m(months, "2026-01")
    assert jan.comum.tax == 600
    assert jan.irrf == Decimal("1.20")
    assert jan.darf == Decimal("598.80")


def test_fees_raise_the_average_cost_and_reduce_the_sale_result():
    # Buy 200 x 100 + 50 fees: cost 20050. Sell 200 x 120 - 30 fees: net 23970.
    # Result 23970 - 20050 = 3920 (4000 and tax 600 without fees).
    # Tax 15% x 3920 = 588; IRRF 0.005% x 24000 = 1.20; DARF 586.80.
    months = calc(
        [b("PETR4", "2026-01-02", "200", "100", "50"), s("PETR4", "2026-01-10", "200", "120", "30")]
    )
    jan = m(months, "2026-01")
    assert jan.stock_sales == 24000
    assert jan.comum.result == Decimal("3920")
    assert jan.comum.tax == Decimal("588")
    assert jan.irrf == Decimal("1.20")
    assert jan.darf == Decimal("586.80")


def test_split_between_buy_and_sale_adjusts_the_cost():
    # Buy 100 x 100 = 10000; 1:2 split on Jan 5 gives 200 shares at average 50.
    # Sell 200 x 110 = 22000 (over the exemption limit): result 22000 - 10000 = 12000.
    # Tax 15% x 12000 = 1800; IRRF 0.005% x 22000 = 1.10; DARF 1798.90.
    split = StockEvent("PETR4", StockEventType.SPLIT, date(2026, 1, 5), Decimal("2"))
    months = monthly_tax(
        [b("PETR4", "2026-01-02", "100", "100"), s("PETR4", "2026-01-10", "200", "110")],
        [split],
        CLASSES,
        None,
        UNTIL,
    )
    jan = m(months, "2026-01")
    assert jan.comum.result == Decimal("12000")
    assert jan.comum.tax == Decimal("1800")
    assert jan.irrf == Decimal("1.10")
    assert jan.darf == Decimal("1798.90")


def test_bonus_shares_add_their_assigned_cost():
    # Buy 1000 x 20 = 20000; 10% bonus at R$ 10 per new share adds 100 shares
    # and 1000 of cost: 1100 shares costing 21000. Sell 1100 x 25 = 27500:
    # result 6500, tax 15% = 975.
    bonus = StockEvent(
        "PETR4", StockEventType.BONUS, date(2026, 1, 5), Decimal("1.1"), Decimal("10")
    )
    months = monthly_tax(
        [b("PETR4", "2026-01-02", "1000", "20"), s("PETR4", "2026-01-10", "1100", "25")],
        [bonus],
        CLASSES,
        None,
        UNTIL,
    )
    jan = m(months, "2026-01")
    assert jan.comum.result == Decimal("6500")
    assert jan.comum.tax == Decimal("975")


def test_loss_in_an_exempt_month_offsets_later_gains():
    # Perguntas e Respostas IRPF: losses in exempt months can offset later gains.
    months = calc(
        [
            b("PETR4", "2026-01-02", "100", "100"),
            s("PETR4", "2026-01-10", "100", "90"),
            b("VALE3", "2026-02-02", "1000", "27"),
            s("VALE3", "2026-02-10", "1000", "30"),
        ]
    )
    assert m(months, "2026-01").comum.loss_after == 1000
    feb = m(months, "2026-02")
    assert feb.comum.loss_used == 1000
    assert feb.comum.tax == 300
    assert feb.irrf == Decimal("1.50")
    assert feb.darf == Decimal("298.50")


def test_fii_pays_20_percent_and_keeps_its_own_losses():
    months = calc(
        [
            b("PETR4", "2026-01-02", "100", "100"),
            s("PETR4", "2026-01-10", "100", "90"),
            b("HGLG11", "2026-01-02", "10", "100"),
            s("HGLG11", "2026-01-10", "10", "150"),
        ]
    )
    jan = m(months, "2026-01")
    assert jan.comum.loss_after == 1000
    assert jan.fii.tax == 100
    assert jan.darf == 100


def test_etf_gain_is_never_exempt_and_doesnt_count_for_the_limit():
    months = calc([b("BOVA11", "2026-01-02", "50", "100"), s("BOVA11", "2026-01-10", "50", "120")])
    jan = m(months, "2026-01")
    assert jan.stock_sales == 0
    assert jan.comum.tax == 150


def _bova_gain(month: str, sell_price: str = "104") -> list[Operation]:
    """Buy 10@100 and sell 10@sell_price in the month: gain (price - 100) x 10."""
    return [b("BOVA11", f"{month}-02", "10", "100"), s("BOVA11", f"{month}-10", "10", sell_price)]


def test_unit_gain_is_never_exempt_and_doesnt_count_for_the_limit():
    # A unit (ticker "11" of a company, ISIN "CDA") is a certificate of deposit,
    # not a share: read conservatively, the R$ 20.000 exemption (IN 1.585/2015
    # art. 60 I, "ações") doesn't cover it, as with ETFs (Cosit 145/2021).
    # Stock: 100 x (150 - 100) = 5000 gain on 15000 of sales: exempt.
    # Unit: 100 x (60 - 40) = 2000 gain on 6000 of sales. Counted with the stock
    # sales it would make 21000 and end the exemption; it doesn't count.
    # Tax 15% x 2000 = 300. IRRF per day: 0.75 and 0.30, both <= R$ 1,00: zero.
    months = calc(
        [
            b("PETR4", "2026-01-02", "100", "100"),
            b("TAEE11", "2026-01-02", "100", "40"),
            s("PETR4", "2026-01-10", "100", "150"),
            s("TAEE11", "2026-01-12", "100", "60"),
        ]
    )
    jan = m(months, "2026-01")
    assert jan.stock_sales == 15000
    assert jan.stock_exempt
    assert jan.comum.result == 2000
    assert jan.comum.tax == 300
    assert jan.fii.tax == 0  # a unit is Comum (15%), not FII (20%)
    assert jan.irrf == 0
    assert jan.darf == 300


def test_unit_loss_offsets_stock_gains():
    # Units share the Comum group's losses: a 1000 unit loss in January
    # offsets February's 4000 stock gain. Tax 15% x 3000 = 450;
    # IRRF 0.005% x 24000 = 1.20; DARF 448.80.
    months = calc(
        [
            b("TAEE11", "2026-01-02", "100", "50"),
            s("TAEE11", "2026-01-10", "100", "40"),
            b("PETR4", "2026-02-02", "200", "100"),
            s("PETR4", "2026-02-10", "200", "120"),
        ]
    )
    assert m(months, "2026-01").comum.loss_after == 1000
    feb = m(months, "2026-02")
    assert feb.comum.tax == 450
    assert feb.darf == Decimal("448.80")


def test_darf_under_10_is_carried_to_the_next_month():
    # IN 1.585/2015 / Perguntas e Respostas: DARF under R$ 10,00 is added to later months.
    months = calc(_bova_gain("2026-01") + _bova_gain("2026-02"))
    jan, feb = m(months, "2026-01"), m(months, "2026-02")
    assert jan.darf == 0
    assert jan.carried_out == 6
    assert feb.carried_in == 6
    assert feb.darf == 12


def test_carried_darf_crosses_the_year_but_irrf_resets():
    months = calc(
        [b("BOVA11", "2025-11-03", "400", "100"), s("BOVA11", "2025-11-10", "400", "100")]
        + _bova_gain("2025-12")
        + _bova_gain("2026-01", sell_price="110"),
        until=date(2026, 1, 31),
    )
    assert m(months, "2025-11").irrf == Decimal("2.00")
    assert m(months, "2025-12").carried_out == Decimal("4.00")  # 6 - 2
    jan = m(months, "2026-01")
    assert jan.irrf_used == 0
    assert jan.darf == Decimal("19.00")


def test_opening_balance_starts_the_calculation():
    months = calc(
        [
            b("PETR4", "2026-01-02", "100", "100"),
            s("PETR4", "2026-01-10", "100", "95"),
            b("VALE3", "2026-03-02", "1000", "27"),
            s("VALE3", "2026-03-10", "1000", "30"),
        ],
        opening=OpeningBalance(date(2026, 3, 1), comum_loss=Decimal("1000")),
    )
    assert months[0].month == date(2026, 3, 1)
    mar = m(months, "2026-03")
    assert mar.comum.loss_used == 1000
    assert mar.comum.tax == 300


def test_fixed_income_etf_is_left_out():
    months = calc(
        [b("IMAB11", "2026-01-02", "100", "100"), s("IMAB11", "2026-01-10", "100", "150")]
    )
    jan = m(months, "2026-01")
    assert jan.excluded == ["IMAB11"]
    assert jan.comum.tax == 0
    assert jan.irrf == 0


def test_flags_same_day_buy_and_sell_and_missing_fees():
    months = calc([b("PETR4", "2026-01-05", "10", "10"), s("PETR4", "2026-01-05", "10", "11")])
    jan = m(months, "2026-01")
    assert jan.same_day_trades
    assert jan.sales_without_fees


def test_editing_an_old_trade_changes_later_months():
    months = calc(_bova_gain("2026-01", sell_price="108") + _bova_gain("2026-02"))
    jan, feb = m(months, "2026-01"), m(months, "2026-02")
    assert jan.darf == 12
    assert jan.carried_out == 0
    assert feb.carried_in == 0
    assert feb.darf == 0
    assert feb.carried_out == 6


def test_no_sales_and_no_opening_means_no_months():
    assert calc([b("PETR4", "2026-01-02", "100", "100")]) == []


def test_months_run_through_until_including_empty_ones():
    months = calc(_bova_gain("2026-01"), until=date(2026, 3, 15))
    assert [x.month for x in months] == [date(2026, 1, 1), date(2026, 2, 1), date(2026, 3, 1)]
    assert months[2].sales == []
    assert months[2].carried_in == 6


def test_ticker_missing_from_classes_raises():
    ops = [b("ITSA4", "2026-01-02", "10", "10"), s("ITSA4", "2026-01-10", "10", "11")]
    with pytest.raises(KeyError, match="ITSA4"):
        calc(ops)
