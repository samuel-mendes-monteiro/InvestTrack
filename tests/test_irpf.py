"""Bens e Direitos of the annual declaration, each rule hand-computed.

Source: Receita Federal, "Perguntas e Respostas IRPF 2026" (Bens e Direitos).
"""

from datetime import date
from decimal import Decimal

from investtrack.core.irpf import AssetItem, asset_items
from investtrack.core.portfolio import Operation, OpType, StockEvent, StockEventType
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
