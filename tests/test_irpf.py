"""Bens e Direitos of the annual declaration, each rule hand-computed.

Source: Receita Federal, "Perguntas e Respostas IRPF 2026" (Bens e Direitos).
"""

from datetime import date
from decimal import Decimal

import pytest

from investtrack.core.fixed_income import FixedIncome, Indexer, PartialRedemption, Product
from investtrack.core.income import Income, IncomeType
from investtrack.core.irpf import (
    AssetItem,
    IncomeLine,
    Line,
    asset_items,
    exempt_stock_gains,
    fixed_income_items,
    income_lines,
    large_dividend_payers,
    possibly_missing_income,
    redemptions,
    treasury_items,
    treasury_redemptions,
    variable_income,
)
from investtrack.core.portfolio import (
    AppliedStockEvent,
    Operation,
    OpType,
    StockEvent,
    StockEventType,
)
from investtrack.core.tax import OpeningBalance, TaxClass, TaxMonth, monthly_tax
from investtrack.core.treasury import PREFIXADO_COUPON, Prices, Sale, Title, TitleKind, Treasury

YEAR = 2026
END = date(2026, 12, 31)


def b(ticker: str, iso: str, qty: str, price: str, fees: str = "0") -> Operation:
    return Operation(
        ticker, OpType.BUY, date.fromisoformat(iso), Decimal(qty), Decimal(price), Decimal(fees)
    )


def s(ticker: str, iso: str, qty: str, price: str, fees: str = "0") -> Operation:
    return Operation(
        ticker, OpType.SELL, date.fromisoformat(iso), Decimal(qty), Decimal(price), Decimal(fees)
    )


def items(
    ops: list[Operation],
    classes: dict[str, TaxClass],
    events: list[StockEvent] | None = None,
    end: date = END,
) -> list[AssetItem]:
    return asset_items(ops, events or [], classes, YEAR, end)


def test_cost_is_quantity_times_average_price_with_fees():
    ops = [b("PETR4", "2025-03-10", "100", "30", "25"), b("PETR4", "2026-02-10", "100", "32")]
    [item] = items(ops, {"PETR4": TaxClass.STOCK})
    assert item.quantity_before == Decimal("100")
    assert item.cost_before == Decimal("3025.00")
    assert item.quantity == Decimal("200")
    assert item.avg_price == Decimal("31.125")
    assert item.cost == Decimal("6225.00")


def test_position_sold_out_in_the_year_keeps_previous_value():
    ops = [b("PETR4", "2025-01-10", "100", "30"), s("PETR4", "2026-05-05", "200", "20")]
    split = StockEvent("PETR4", StockEventType.SPLIT, date(2025, 6, 30), Decimal("2"))
    [item] = items(ops, {"PETR4": TaxClass.STOCK}, [split])
    assert item.quantity_before == Decimal("200")
    assert item.cost_before == Decimal("3000")
    assert item.quantity == Decimal("0")
    assert item.cost == Decimal("0")


def test_asset_bought_after_the_year_is_left_out():
    ops = [b("PETR4", "2027-01-05", "100", "30")]
    assert items(ops, {"PETR4": TaxClass.STOCK}) == []


def test_asset_sold_before_the_year_is_left_out():
    ops = [b("PETR4", "2024-01-05", "100", "30"), s("PETR4", "2025-02-05", "100", "35")]
    assert items(ops, {"PETR4": TaxClass.STOCK}) == []


def test_codes_per_tax_class():
    classes = {
        "PETR4": TaxClass.STOCK,
        "TAEE11": TaxClass.UNIT,
        "HGLG11": TaxClass.FII,
        "BOVA11": TaxClass.ETF,
        "IMAB11": TaxClass.FIXED_INCOME_ETF,
        "AAPL34": TaxClass.BDR,
    }
    ops = [b(t, "2026-02-10", "10", "10") for t in classes]
    result = items(ops, classes)
    assert {i.ticker: (i.group, i.code) for i in result} == {
        "PETR4": ("03", "01"),
        "TAEE11": ("03", "01"),
        "HGLG11": ("07", "03"),
        "BOVA11": ("07", "09"),
        "IMAB11": ("07", "08"),
        "AAPL34": ("04", "04"),
    }
    # Sorted by (group, code, ticker).
    assert [i.ticker for i in result] == [
        "PETR4",
        "TAEE11",
        "AAPL34",
        "HGLG11",
        "IMAB11",
        "BOVA11",
    ]


def test_partial_year_uses_end_date():
    ops = [b("PETR4", "2026-02-10", "100", "30"), b("PETR4", "2026-09-10", "100", "40")]
    [item] = items(ops, {"PETR4": TaxClass.STOCK}, end=date(2026, 6, 30))
    assert item.quantity == Decimal("100")
    assert item.cost == Decimal("3000")


def test_split_on_the_record_date_of_31_dec_is_in_quantity_before():
    ops = [b("PETR4", "2025-03-10", "100", "30")]
    split = StockEvent("PETR4", StockEventType.SPLIT, date(2025, 12, 31), Decimal("2"))
    [item] = items(ops, {"PETR4": TaxClass.STOCK}, [split])
    assert item.quantity_before == Decimal("200")
    assert item.cost_before == Decimal("3000")


def test_ticker_without_tax_class_names_the_ticker():
    ops = [b("PETR4", "2026-02-10", "10", "10")]
    with pytest.raises(ValueError, match="PETR4"):
        items(ops, {})


# ---------------------------------------------------------------------------
# Fixed income and income lines.
# Sources: Receita Federal, "Perguntas e Respostas IRPF 2026" (Rendimentos
# Isentos e Não Tributáveis: 09 lucros e dividendos, 12 LCI/LCA, 18
# bonificação, 20 ganhos até R$ 20.000, 26 FII; Tributação Exclusiva: 06
# aplicações financeiras, 10 JCP).
# ---------------------------------------------------------------------------


def d(iso: str) -> date:
    return date.fromisoformat(iso)


def inc(ticker, kind, iso, amount, tax="0") -> Income:
    return Income(ticker, kind, d(iso), Decimal(amount), Decimal(tax))


def lines_of(incomes, classes, payer_of=None, bonuses=(), reds=(), bank_of=None, exempt="0"):
    return income_lines(
        incomes,
        classes,
        payer_of or {},
        list(bonuses),
        list(reds),
        bank_of or {},
        Decimal(exempt),
        YEAR,
    )


STOCKS = {"PETR3": TaxClass.STOCK, "PETR4": TaxClass.STOCK}


def test_dividends_add_up_per_payer():
    incomes = [
        inc("PETR3", IncomeType.DIVIDEND, "2026-03-10", "100"),
        inc("PETR4", IncomeType.DIVIDEND, "2026-06-10", "50"),
        inc("PETR4", IncomeType.DIVIDEND, "2025-12-30", "999"),  # last year: left out
    ]
    cnpj = "33000167000101"
    lines, review = lines_of(incomes, STOCKS, {"PETR3": cnpj, "PETR4": cnpj})
    assert lines == [IncomeLine(Line.DIVIDENDS, cnpj, ("PETR3", "PETR4"), Decimal("150"))]
    assert review == []


def test_income_counts_by_payment_date():
    paid = Income(
        "PETR4", IncomeType.DIVIDEND, d("2026-01-15"), Decimal("80"), record_date=d("2025-12-20")
    )
    lines, _ = lines_of([paid], STOCKS)
    assert [(x.line, x.amount) for x in lines] == [(Line.DIVIDENDS, Decimal("80"))]


def test_jcp_is_net():
    jcp = inc("PETR4", IncomeType.JCP, "2026-05-05", "1000", tax="150")
    lines, _ = lines_of([jcp], STOCKS)
    assert [(x.line, x.amount) for x in lines] == [(Line.JCP, Decimal("850"))]


def test_fii_income_line_26():
    incomes = [inc("HGLG11", IncomeType.DISTRIBUTION, "2026-02-14", "70")]
    lines, _ = lines_of(incomes, {"HGLG11": TaxClass.FII}, {"HGLG11": "11728688000147"})
    assert lines == [IncomeLine(Line.FII_INCOME, "11728688000147", ("HGLG11",), Decimal("70"))]


def test_payer_without_cnpj_uses_ticker():
    lines, _ = lines_of([inc("PETR4", IncomeType.DIVIDEND, "2026-03-10", "10")], STOCKS)
    assert lines[0].payer == "PETR4"


def test_bdr_and_etf_income_go_to_review():
    classes = {
        "AAPL34": TaxClass.BDR,
        "BOVA11": TaxClass.ETF,
        "IMAB11": TaxClass.FIXED_INCOME_ETF,
    }
    incomes = [inc(t, IncomeType.DIVIDEND, "2026-03-10", "10") for t in classes]
    lines, review = lines_of(incomes, classes)
    assert lines == []
    assert review == ["AAPL34", "BOVA11", "IMAB11"]


def test_income_of_a_ticker_without_class_names_it():
    with pytest.raises(ValueError, match="PETR4"):
        lines_of([inc("PETR4", IncomeType.DIVIDEND, "2026-03-10", "10")], {})


def bonus(iso: str, cost: str, before: str = "100", after: str = "110") -> AppliedStockEvent:
    event = StockEvent("PETR4", StockEventType.BONUS, d(iso), Decimal("1.1"), Decimal(cost))
    return AppliedStockEvent(event, Decimal(before), Decimal(after))


def test_bonus_at_attributed_cost():
    # 100 shares + 10% = 10 new shares x R$ 12.50 = R$ 125.00
    lines, _ = lines_of([], STOCKS, bonuses=[bonus("2026-04-30", "12.50")])
    assert lines == [IncomeLine(Line.BONUS, "PETR4", ("PETR4",), Decimal("125.00"))]
    lines, _ = lines_of([], STOCKS, bonuses=[bonus("2026-04-30", "0")])
    assert lines == []
    lines, _ = lines_of([], STOCKS, bonuses=[bonus("2025-04-30", "12.50")])  # other year
    assert lines == []


def test_exempt_stock_gains_line():
    lines, _ = lines_of([], {}, exempt="1234.50")
    assert lines == [IncomeLine(Line.EXEMPT_STOCK_GAINS, "", (), Decimal("1234.50"))]
    assert lines_of([], {}, exempt="0")[0] == []


def test_lines_sorted_by_line_then_payer():
    incomes = [
        inc("PETR4", IncomeType.JCP, "2026-05-05", "100"),
        inc("PETR4", IncomeType.DIVIDEND, "2026-05-05", "100"),
        inc("PETR3", IncomeType.DIVIDEND, "2026-05-05", "100"),
    ]
    lines, _ = lines_of(incomes, STOCKS)
    assert [(x.line, x.payer) for x in lines] == [
        (Line.DIVIDENDS, "PETR3"),
        (Line.DIVIDENDS, "PETR4"),
        (Line.JCP, "PETR4"),
    ]


def fi(product=Product.CDB, amount="10000", **kw) -> FixedIncome:
    return FixedIncome(
        "CDB Banco X", product, Indexer.CDI, Decimal("100"), amount=Decimal(amount), **kw
    )


def test_cdb_value_on_both_dates_and_redemption():
    # CDB of 10,000 at 100% CDI, 1% a day (round numbers on purpose).
    # Business days: 29/12, 30/12, 02/01, 05/01; started 29/12, redeemed 05/01.
    # 29/12: 10,000   30/12: 10,100   02/01: 10,201   05/01: 10,303.01
    # value_before (31/12, last data 30/12) = 10,100.
    # Redemption 05/01, 7 days held: gain 303.01; IOF 76% = 230.2876;
    # IR 22.5% of (303.01 - 230.2876) = 16.36254; net gain = 56.35986.
    days = [d("2025-12-29"), d("2025-12-30"), d("2026-01-02"), d("2026-01-05")]
    cdi = {x: Decimal("1") for x in days[:3]}
    inv = fi(start=d("2025-12-29"), maturity=d("2027-12-29"), redeemed_on=d("2026-01-05"))
    [item] = fixed_income_items({7: inv}, YEAR, END, days, cdi, {})
    assert (item.key, item.group, item.code) == (7, "04", "02")
    assert item.value_before == Decimal("10100")
    assert item.value == Decimal("0")  # redeemed before 31/12
    assert item.estimated is False
    [red] = redemptions({7: inv}, YEAR, END, days, cdi, {})
    assert red.day == d("2026-01-05")
    assert red.gross == Decimal("10303.01")
    assert red.principal == Decimal("10000")
    assert red.iof == Decimal("230.2876")
    assert red.ir == Decimal("16.36254")
    assert red.net_gain == Decimal("56.35986")
    lines, _ = lines_of([], {}, reds=[red], bank_of={7: "00000000000191"})
    assert lines == [IncomeLine(Line.FIXED_INCOME, "00000000000191", (), Decimal("56.35986"), (7,))]


MARCH = [d(f"2026-03-0{n}") for n in range(2, 7)]
ONE_PCT = {x: Decimal("1") for x in MARCH}


def test_cdb_without_bank_uses_fixed_key():
    inv = fi(start=MARCH[0], maturity=d("2028-03-02"), redeemed_on=MARCH[2])
    reds = redemptions({3: inv}, YEAR, END, MARCH, ONE_PCT, {})
    lines, _ = lines_of([], {}, reds=reds)
    assert lines[0].payer == "fixed:3"


def test_partial_and_final_redemption_both_count():
    # 1,000 at 1% a day. Whole: 03/03 1,010; 04/03 1,020.1; 05/03 1,030.301;
    # 06/03 1,040.60401. On 04/03 withdraw 510.05 = half: share 0.5,
    # principal of the withdrawal 500; 500 left.
    # Partial (2 days held): gain 10.05; IOF 93% = 9.3465; IR 22.5% of
    # 0.7035 = 0.1582875.
    # Final 06/03 (4 days): gross 520.302005, principal 500, gain 20.302005;
    # IOF 86% = 17.4597243; IR 22.5% of 2.8422807 = 0.6395131575.
    inv = fi(
        amount="1000",
        start=MARCH[0],
        maturity=d("2028-03-02"),
        redeemed_on=MARCH[4],
        partial=(PartialRedemption(MARCH[2], Decimal("510.05")),),
    )
    first, last = redemptions({1: inv}, YEAR, END, MARCH, ONE_PCT, {})
    assert (first.day, first.gross, first.principal) == (
        MARCH[2],
        Decimal("510.05"),
        Decimal("500"),
    )
    assert first.iof == Decimal("9.3465")
    assert first.ir == Decimal("0.1582875")
    assert (last.day, last.gross, last.principal) == (
        MARCH[4],
        Decimal("520.302005"),
        Decimal("500"),
    )
    assert last.iof == Decimal("17.4597243")
    assert last.ir == Decimal("0.6395131575")
    lines, _ = lines_of([], {}, reds=[first, last])
    assert lines[0].amount == first.net_gain + last.net_gain


def test_lci_gain_goes_to_line_12():
    # 1,000 at 1% a day for 2 days: 1,020.1, gain 20.1, no IOF or IR.
    inv = fi(Product.LCI, "1000", start=MARCH[0], maturity=d("2028-03-02"), redeemed_on=MARCH[2])
    reds = redemptions({1: inv}, YEAR, END, MARCH, ONE_PCT, {})
    lines, _ = lines_of([], {}, reds=reds, bank_of={1: "60746948000112"})
    assert lines == [IncomeLine(Line.LCI_LCA, "60746948000112", (), Decimal("20.1"), (1,))]


def test_investment_started_in_the_year_has_zero_before():
    inv = fi(amount="1000", start=MARCH[0], maturity=d("2028-03-02"))
    [item] = fixed_income_items({1: inv}, YEAR, MARCH[4], MARCH, ONE_PCT, {})
    assert item.value_before == Decimal("0")
    assert item.value == Decimal("1040.60401")
    assert redemptions({1: inv}, YEAR, MARCH[4], MARCH, ONE_PCT, {}) == []


def test_large_dividend_month_is_flagged():
    # Lei 15.270/2025: "superior a R$ 50.000,00" in a month, per payer.
    payer_of = {"PETR3": "33000167000101", "PETR4": "33000167000101"}
    exactly = [
        inc("PETR3", IncomeType.DIVIDEND, "2026-03-10", "30000"),
        inc("PETR4", IncomeType.DIVIDEND, "2026-03-20", "20000"),
    ]
    assert large_dividend_payers(exactly, STOCKS, payer_of, YEAR) == []
    over = [*exactly, inc("PETR4", IncomeType.DIVIDEND, "2026-03-25", "0.01")]
    assert large_dividend_payers(over, STOCKS, payer_of, YEAR) == [
        ("33000167000101", d("2026-03-01"))
    ]


def test_large_dividend_ignores_non_share_tickers():
    # Lei 15.270/2025 is about dividends from companies: a BDR's or ETF's
    # "dividend" is a review item, not part of the R$ 50.000 sum.
    classes = {**STOCKS, "AAPL34": TaxClass.BDR}
    payer_of = {"PETR4": "33000167000101", "AAPL34": "33000167000101"}
    incomes = [
        inc("PETR4", IncomeType.DIVIDEND, "2026-03-10", "30000"),
        inc("AAPL34", IncomeType.DIVIDEND, "2026-03-20", "30000"),
    ]
    assert large_dividend_payers(incomes, classes, payer_of, YEAR) == []


def test_bonus_of_a_non_share_ticker_has_no_line():
    fii = TaxClass.FII
    event = StockEvent(
        "HGLG11", StockEventType.BONUS, d("2026-04-30"), Decimal("1.1"), Decimal("10")
    )
    applied = AppliedStockEvent(event, Decimal("100"), Decimal("110"))
    lines, review = lines_of([], {"HGLG11": fii}, bonuses=[applied])
    assert lines == []
    assert review == ["HGLG11"]


def test_estimated_only_when_a_nonzero_value_is_an_estimate():
    # IPCA CDB held on 31/12/2025 and redeemed on 05/01/2026. The IPCA of
    # December 2025 is published, so the value before is exact; on 31/12/2026
    # it is not, but the value there is zero, so nothing is estimated.
    days = [d("2025-12-29"), d("2025-12-30"), d("2026-01-02"), d("2026-01-05")]
    inv = FixedIncome(
        "CDB IPCA",
        Product.CDB,
        Indexer.IPCA,
        Decimal("5"),
        d("2025-12-29"),
        d("2027-12-29"),
        Decimal("10000"),
        redeemed_on=d("2026-01-05"),
    )
    ipca = {d("2025-12-01"): Decimal("0.5")}
    [item] = fixed_income_items({1: inv}, YEAR, END, days, {}, ipca)
    assert item.value_before > 0
    assert item.value == 0
    assert item.estimated is False
    # Without the December IPCA the value before is an estimate.
    [item] = fixed_income_items({1: inv}, YEAR, END, days, {}, {})
    assert item.estimated is True


# ---------------------------------------------------------------------------
# Renda Variável rows: the program asks Comum and FII on separate screens.
# Sources: IN RFB 1.585/2015 (arts. 59-60, IRRF 0.005%), Perguntas e Respostas
# IRPF 2026 (Renda Variável; isenção de R$ 20.000 em ações).
# ---------------------------------------------------------------------------

VCLASSES = {
    "PETR4": TaxClass.STOCK,
    "VALE3": TaxClass.STOCK,
    "HGLG11": TaxClass.FII,
    "TAEE11": TaxClass.UNIT,
    "IMAB11": TaxClass.FIXED_INCOME_ETF,
}


def tax_months(ops, opening=None, until=END) -> list[TaxMonth]:
    return monthly_tax(ops, (), VCLASSES, opening, until)


def row(rows, month: int):
    return next(r for r in rows if r.month == date(YEAR, month, 1))


def test_rows_take_results_from_monthly_tax():
    # March: PETR4 200 x 100 -> 200 x 105 = +1,000 (sales 21,000: over the
    # R$ 20,000 limit, so taxed); HGLG11 100 x 100 -> 100 x 98 = -200.
    ops = [
        b("PETR4", "2026-03-02", "200", "100"),
        s("PETR4", "2026-03-10", "200", "105"),
        b("HGLG11", "2026-03-02", "100", "100"),
        s("HGLG11", "2026-03-10", "100", "98"),
    ]
    rows = variable_income(tax_months(ops), VCLASSES, {}, YEAR)
    assert len(rows) == 12
    mar = row(rows, 3)
    assert mar.calculated
    assert mar.comum_result == Decimal("1000")
    assert mar.fii_result == Decimal("-200")


def test_exempt_stock_gain_is_not_in_the_comum_result():
    # Sales 2,000 (exempt): the gain of 1,000 goes to the exempt sheet instead.
    ops = [b("PETR4", "2026-03-02", "100", "10"), s("PETR4", "2026-03-10", "100", "20")]
    mar = row(variable_income(tax_months(ops), VCLASSES, {}, YEAR), 3)
    assert mar.comum_result == Decimal("0")


def test_irrf_split_by_sale_value():
    # Same day: PETR4 sale 30,000 and HGLG11 sale 10,000 -> day total 40,000,
    # IRRF 0.005% = 2.00. Comum 2.00 x 30,000 / 40,000 = 1.50; FII 0.50.
    ops = [
        b("PETR4", "2026-03-02", "300", "100"),
        b("HGLG11", "2026-03-02", "100", "100"),
        s("PETR4", "2026-03-10", "300", "100"),
        s("HGLG11", "2026-03-10", "100", "100"),
    ]
    mar = row(variable_income(tax_months(ops), VCLASSES, {}, YEAR), 3)
    assert (mar.comum_irrf, mar.fii_irrf) == (Decimal("1.50"), Decimal("0.50"))


def test_irrf_split_ignores_fixed_income_etf_sales():
    # The IMAB11 sale (20,000) is out of IRRF; only PETR4 30,000 is taxed:
    # IRRF 1.50 goes entirely to Comum.
    ops = [
        b("PETR4", "2026-03-02", "300", "100"),
        b("IMAB11", "2026-03-02", "200", "100"),
        s("PETR4", "2026-03-10", "300", "100"),
        s("IMAB11", "2026-03-10", "200", "100"),
    ]
    mar = row(variable_income(tax_months(ops), VCLASSES, {}, YEAR), 3)
    assert (mar.comum_irrf, mar.fii_irrf) == (Decimal("1.50"), Decimal("0"))


def test_paid_split_by_tax():
    # March: Comum gain 3,000 on 30,000 sold -> tax 450 (15%);
    # FII gain 500 -> tax 100 (20%). Paid 550 = 450 / 100 (the DARF is the
    # sum of both taxes, less IRRF; the user types what was paid).
    ops = [
        b("PETR4", "2026-03-02", "300", "90"),
        s("PETR4", "2026-03-10", "300", "100"),
        b("HGLG11", "2026-03-02", "100", "100"),
        s("HGLG11", "2026-03-10", "100", "105"),
    ]
    paid = {date(YEAR, 3, 1): Decimal("550")}
    mar = row(variable_income(tax_months(ops), VCLASSES, paid, YEAR), 3)
    assert (mar.comum_paid, mar.fii_paid) == (Decimal("450"), Decimal("100"))


def test_paid_with_no_tax_goes_to_comum():
    ops = [b("PETR4", "2026-03-02", "100", "10"), s("PETR4", "2026-03-10", "100", "20")]
    paid = {date(YEAR, 3, 1): Decimal("12.34")}
    rows = variable_income(tax_months(ops), VCLASSES, paid, YEAR)
    mar = row(rows, 3)
    assert (mar.comum_paid, mar.fii_paid) == (Decimal("12.34"), Decimal("0"))
    apr = row(rows, 4)
    assert (apr.comum_paid, apr.fii_paid) == (None, None)


def test_months_before_the_start_are_not_calculated():
    ops = [b("PETR4", "2026-07-02", "100", "10"), s("PETR4", "2026-07-10", "100", "9")]
    opening = OpeningBalance(date(2026, 7, 1), comum_loss=Decimal("700"), fii_loss=Decimal("50"))
    rows = variable_income(tax_months(ops, opening), VCLASSES, {}, YEAR)
    for n in range(1, 7):
        r = row(rows, n)
        assert not r.calculated
        assert (r.comum_result, r.fii_result, r.comum_irrf, r.fii_irrf) == (0, 0, 0, 0)
        assert (r.comum_paid, r.fii_paid) == (None, None)
        assert (r.comum_loss_before, r.fii_loss_before) == (0, 0)
    jul = row(rows, 7)
    assert jul.calculated
    assert jul.comum_loss_before == Decimal("700")
    assert jul.fii_loss_before == Decimal("50")
    assert jul.comum_result == Decimal("-100")
    assert row(rows, 8).comum_loss_before == Decimal("800")


def test_other_years_months_are_ignored():
    ops = [b("PETR4", "2025-12-02", "100", "10"), s("PETR4", "2025-12-10", "100", "9")]
    rows = variable_income(tax_months(ops, until=END), VCLASSES, {}, YEAR)
    assert row(rows, 1).calculated
    assert row(rows, 1).comum_loss_before == Decimal("100")


def test_exempt_gains_sum_only_exempt_months_with_gain():
    # IN RFB 1.585/2015 art. 59; Perguntas e Respostas IRPF.
    # Feb: sales 15,000, gain 2,000 -> exempt, counts.
    # Mar: sales 15,000, loss -500 -> exempt but no gain: not counted.
    # Apr: sales 25,000, gain 3,000 -> over R$ 20,000, taxed: not counted.
    ops = [
        b("PETR4", "2026-02-02", "100", "130"),
        s("PETR4", "2026-02-10", "100", "150"),
        b("VALE3", "2026-03-02", "100", "155"),
        s("VALE3", "2026-03-10", "100", "150"),
        b("PETR4", "2026-04-02", "100", "220"),
        s("PETR4", "2026-04-10", "100", "250"),
    ]
    # Mar: cost 15,500, sale 15,000 -> -500. Apr: cost 22,000, sale 25,000 -> +3,000
    # (PETR4 was sold out in February, so April starts a new average price).
    assert exempt_stock_gains(tax_months(ops), VCLASSES, YEAR) == Decimal("2000")


def test_units_and_etfs_are_not_exempt_stock_gains():
    ops = [b("TAEE11", "2026-02-02", "100", "100"), s("TAEE11", "2026-02-10", "100", "120")]
    assert exempt_stock_gains(tax_months(ops), VCLASSES, YEAR) == Decimal("0")


def test_possibly_missing_income():
    first_held = {
        "PETR4": d("2024-01-10"),  # held 2 years before the first sync: flagged
        "VALE3": d("2025-06-01"),  # synced 364 days later: not flagged
        "ITSA4": d("2025-06-01"),  # exactly 365 days: not flagged
        "WEGE3": d("2026-01-10"),  # bought after the sync: not flagged
        "BBAS3": d("2020-01-01"),  # never synced: not flagged
    }
    first_synced = {
        "PETR4": d("2026-06-01"),
        "VALE3": d("2026-05-31"),
        "ITSA4": d("2026-06-01"),
        "WEGE3": d("2026-06-01"),
    }
    assert possibly_missing_income(first_held, first_synced) == ["PETR4"]


# --- Tesouro Direto -----------------------------------------------------------

LTN = Title(TitleKind.PREFIXADO, date(2031, 1, 1))
NTNF_27 = Title(TitleKind.PREFIXADO_JS, date(2027, 1, 1))


def test_fixed_income_cannot_be_tesouro():
    with pytest.raises(ValueError):
        fi(product=Product.TESOURO, start=d("2026-01-02"), maturity=d("2027-01-04"))


def test_treasury_items_at_cost():
    inv = Treasury(
        LTN, d("2025-06-02"), Decimal("3"), Decimal("500"),
        (Sale(d("2026-03-02"), Decimal("1"), Decimal("600")),),
    )  # fmt: skip
    prices = Prices({LTN: {d("2025-06-02"): Decimal("500"), d("2026-03-02"): Decimal("600")}})
    [item] = treasury_items({4: inv}, YEAR, END, prices)
    assert (item.key, item.product, item.group, item.code) == (-4, Product.TESOURO, "04", "02")
    assert item.name == "Tesouro Prefixado 2031"
    assert item.value_before == Decimal("1500")  # 3 x 500 paid, not the market value
    assert item.value == Decimal("1000")
    assert item.estimated is False


def test_treasury_sale_and_coupon_go_to_the_fixed_income_line():
    inv = Treasury(
        NTNF_27, d("2025-06-02"), Decimal("2"), Decimal("950"),
        (Sale(d("2026-03-02"), Decimal("1"), Decimal("1000")),),
    )  # fmt: skip
    prices = Prices({NTNF_27: {d("2025-06-02"): Decimal("950"), d("2026-03-02"): Decimal("1000")}})
    reds = treasury_redemptions({4: inv}, YEAR, END, prices)
    # The coupon of 01/01/2026 (2 units), the sale (1 unit) and the coupon of 01/07 (1 unit).
    assert [r.day for r in reds] == [d("2026-01-01"), d("2026-03-02"), d("2026-07-01")]
    coupon, sale, _ = reds
    assert coupon.principal == 0 and coupon.iof == 0
    assert coupon.gross == 2 * PREFIXADO_COUPON
    assert sale.gross == Decimal("1000") and sale.principal == Decimal("950")
    assert sale.custody > 0
    assert sale.net_gain == sale.gross - sale.principal - sale.custody - sale.iof - sale.ir
    lines, _ = lines_of([], {}, reds=reds, bank_of={-4: "02332886000104"})
    [line] = lines
    assert line.line is Line.FIXED_INCOME and line.fixed_income == (-4,)
    assert line.amount == sum(r.net_gain for r in reds)


def test_treasury_maturity_counts_as_a_redemption():
    t = Title(TitleKind.PREFIXADO, date(2026, 1, 1))
    inv = Treasury(t, d("2025-06-02"), Decimal("1"), Decimal("930"))
    prices = Prices({t: {d("2025-06-02"): Decimal("930"), d("2025-12-30"): Decimal("999.80")}})
    [red] = treasury_redemptions({4: inv}, YEAR, END, prices)
    assert (red.day, red.gross, red.principal) == (
        d("2026-01-01"),
        Decimal("999.80"),
        Decimal("930"),
    )


def test_a_matured_treasury_is_not_listed_in_later_years():
    t = Title(TitleKind.PREFIXADO, date(2025, 1, 1))
    inv = Treasury(t, d("2024-06-03"), Decimal("1"), Decimal("930"))
    prices = Prices({t: {d("2024-06-03"): Decimal("930"), d("2024-12-30"): Decimal("999.80")}})
    assert treasury_items({4: inv}, YEAR, END, prices) == []
