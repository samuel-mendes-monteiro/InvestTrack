"""Annual income tax declaration (IRPF): what the investor reports for a year.

Pure: operations in, declaration lines out. Nothing calculated here is
stored, so an edit to an old trade fixes the report on the next call.

Sources: Receita Federal, "Programa IRPF 2026" and "Perguntas e Respostas
IRPF 2026". The codes below come from the 2026 program (CODES_YEAR) and
must be rechecked when Receita publishes the 2027 program.

Bens e Direitos: each asset held on 31/12 of the previous year or of this
one is a line, valued at its cost (quantity x average price, fees included),
the same average price the Carteira shows. The market value is not reported.

No rounding happens here; values are rounded only for display.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from investtrack.core.portfolio import (
    ZERO,
    Operation,
    Position,
    StockEvent,
    calculate_position,
)
from investtrack.core.tax import TaxClass

CODES_YEAR = 2026

# (grupo, código) in Bens e Direitos, per "Perguntas e Respostas IRPF 2026".
ASSET_CODES: dict[TaxClass, tuple[str, str]] = {
    TaxClass.STOCK: ("03", "01"),  # ações
    TaxClass.UNIT: ("03", "01"),  # units are certificates of shares: same code
    TaxClass.FII: ("07", "03"),  # fundos imobiliários
    TaxClass.ETF: ("07", "09"),  # fundos de índice (ETF)
    TaxClass.FIXED_INCOME_ETF: ("07", "08"),  # ETF de renda fixa
    TaxClass.BDR: ("04", "04"),  # BDR
}


@dataclass(frozen=True)
class AssetItem:
    ticker: str
    tax_class: TaxClass
    group: str
    code: str
    quantity_before: Decimal  # on 31/12 of the previous year
    cost_before: Decimal
    quantity: Decimal  # on `end`
    avg_price: Decimal
    cost: Decimal


def asset_items(
    operations: list[Operation],
    stock_events: Iterable[StockEvent],
    classes: Mapping[str, TaxClass],
    year: int,
    end: date,
) -> list[AssetItem]:
    """Bens e Direitos lines: positions on 31/12 of year-1 and on `end`.

    `end` is 31/12 of `year`, or today for the current year. Operations
    dated up to the day count, and so do events whose record date is up to
    it (an event applies at the end of its record date).
    """
    before_day = date(year - 1, 12, 31)
    events = list(stock_events)
    by_ticker: dict[str, list[Operation]] = {}
    for op in operations:
        by_ticker.setdefault(op.ticker, []).append(op)

    items: list[AssetItem] = []
    for ticker, ops in by_ticker.items():
        before = _position_on(ops, events, before_day)
        now = _position_on(ops, events, end)
        if before.quantity == ZERO and now.quantity == ZERO:
            continue
        tax_class = classes[ticker]
        group, code = ASSET_CODES[tax_class]
        items.append(
            AssetItem(
                ticker=ticker,
                tax_class=tax_class,
                group=group,
                code=code,
                quantity_before=before.quantity,
                cost_before=before.quantity * before.avg_price,
                quantity=now.quantity,
                avg_price=now.avg_price,
                cost=now.quantity * now.avg_price,
            )
        )
    return sorted(items, key=lambda i: (i.group, i.code, i.ticker))


def _position_on(ops: list[Operation], events: list[StockEvent], day: date) -> Position:
    until = [op for op in ops if op.date <= day]
    if not until:  # not bought yet: calculate_position needs at least one operation
        return Position(ops[0].ticker, ZERO, ZERO, ZERO)
    return calculate_position(until, [e for e in events if e.record_date <= day])
