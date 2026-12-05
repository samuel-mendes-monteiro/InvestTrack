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
    fixed_income_items,
    income_lines,
    large_dividend_payers,
    redemptions,
)
from investtrack.core.portfolio import (
    AppliedStockEvent,
    Operation,
    OpType,
    StockEvent,
    StockEventType,
)
from investtrack.core.tax import TaxClass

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
    assert lines == [IncomeLine(Line.FIXED_INCOME, "00000000000191", (), Decimal("56.35986"))]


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
    assert lines == [IncomeLine(Line.LCI_LCA, "60746948000112", (), Decimal("20.1"))]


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
    assert large_dividend_payers(exactly, payer_of, YEAR) == []
    over = [*exactly, inc("PETR4", IncomeType.DIVIDEND, "2026-03-25", "0.01")]
    assert large_dividend_payers(over, payer_of, YEAR) == [("33000167000101", d("2026-03-01"))]
