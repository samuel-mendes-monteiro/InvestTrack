"""Deciding what a statement import adds. Pure: no database, HTTP or files.

Each row of the statement gets a status:
- NEW: will be added;
- DUPLICATE: operations with the same date, type, ticker and price already
  exist (imported before, or typed by hand) and their quantities cover the row;
- CONFLICT: such operations exist but cover only part of the row. It is never
  imported: adding it would double what was already entered, and guessing the
  remainder is not safe. The user resolves it by hand;
- REJECTED: the ticker's trades would sell more than owned.

Matching is by sum, not one to one: a trade can be split by hand across
goal wallets (buy 100 entered as 60 + 40), while the statement has a single
"buy 100" row. So existing operations are grouped by (date, type, ticker,
price) and each group has a quantity still unmatched; each row consumes it.
That also keeps counting right for identical trades: two identical buys on
the same day are two trades, and overlapping statements are safe to import,
since the trades present in both are matched once.

Fees don't take part in the comparison: the statement doesn't have them,
and an operation typed by hand with its fees is still the same trade.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from investtrack.core.portfolio import (
    InsufficientPositionError,
    Operation,
    OpType,
    StockEvent,
    calculate_position,
)


@dataclass(frozen=True)
class StatementRow:
    """One trade read from the statement (sources/b3_statement.py)."""

    line: int  # row number in the spreadsheet, for messages
    date: date
    op_type: OpType
    ticker: str
    quantity: Decimal
    price: Decimal


class Status(StrEnum):
    NEW = "NEW"
    DUPLICATE = "DUPLICATE"
    CONFLICT = "CONFLICT"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class PlannedRow:
    row: StatementRow
    status: Status
    error: InsufficientPositionError | None = None


def _key(date, op_type, ticker, price):
    # normalize(): 12.66 and 12.660 are the same price
    return (date, op_type, ticker, price.normalize())


def to_operation(row: StatementRow) -> Operation:
    return Operation(row.ticker, row.op_type, row.date, row.quantity, row.price)


def plan_import(
    existing: list[Operation],
    rows: list[StatementRow],
    stock_events: Iterable[StockEvent] = (),
    validate: Callable[[str, list[Operation]], None] | None = None,
) -> list[PlannedRow]:
    """The status of each row, in file order.

    `existing` is every operation of the user, in all wallets. `validate(ticker,
    new_ops)` raises InsufficientPositionError when the ticker's new rows can't
    be added; by default, the ticker's position must stay valid.
    """
    stock_events = list(stock_events)
    existing_by_ticker: dict[str, list[Operation]] = defaultdict(list)
    unmatched: dict[tuple, Decimal] = defaultdict(Decimal)
    for op in existing:
        existing_by_ticker[op.ticker].append(op)
        unmatched[_key(op.date, op.op_type, op.ticker, op.price)] += op.quantity

    if validate is None:

        def validate(ticker: str, new_ops: list[Operation]) -> None:
            calculate_position(existing_by_ticker[ticker] + new_ops, stock_events)

    statuses: list[Status] = []
    for row in rows:
        key = _key(row.date, row.op_type, row.ticker, row.price)
        left = unmatched[key]
        if left >= row.quantity:
            unmatched[key] = left - row.quantity
            statuses.append(Status.DUPLICATE)
        elif left > 0:
            # Partly entered: the group is used up, later rows start from zero.
            unmatched[key] = Decimal(0)
            statuses.append(Status.CONFLICT)
        else:
            statuses.append(Status.NEW)

    # Validate each ticker with everything it would have after the import.
    # One bad sale rejects the ticker's new rows: importing only part of a
    # ticker's history would leave an average price that matches nothing.
    new_by_ticker: dict[str, list[Operation]] = defaultdict(list)
    for row, status in zip(rows, statuses, strict=True):
        if status is Status.NEW:
            new_by_ticker[row.ticker].append(to_operation(row))

    errors: dict[str, InsufficientPositionError] = {}
    for ticker, new in new_by_ticker.items():
        try:
            validate(ticker, new)
        except InsufficientPositionError as e:
            errors[ticker] = e

    return [
        PlannedRow(row, Status.REJECTED, errors[row.ticker])
        if status is Status.NEW and row.ticker in errors
        else PlannedRow(row, status)
        for row, status in zip(rows, statuses, strict=True)
    ]
