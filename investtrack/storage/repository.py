"""Reading and writing each user's operations, income and fixed income.

This is the only module that talks to both the database and the
calculation core. Business rules (no selling more than you own, no income
before the first buy) are not duplicated here: every change is validated
by the calculation core before it is saved.

Every function that touches a user's data takes `user_id` right after the
session, and every query filters by it. Reading another user's row by id
behaves exactly like a missing row (NotFound), so ids reveal nothing.
Market data (assets, quotes, B3 events) is shared by everyone.

Goal wallets use two meanings of "Geral", kept apart by name:
- a read scope, `wallet_id: int | None`: a wallet, or None for everything;
- a bucket, `bucket: int | None`: where a row lives, None being Geral's own
  rows (wallet_id IS NULL). Writes are validated per bucket.
Callers check that a wallet id belongs to the user; storage trusts it.
"""

import math
from collections.abc import Collection, Iterable
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import Enum
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, contains_eager

from investtrack.core.buckets import check_buckets, share_out
from investtrack.core.cnpj import normalize_cnpj
from investtrack.core.fixed_income import FixedIncome, PartialRedemption, gross_values
from investtrack.core.income import Income, TickerEvents, check_incomes, incomes_from_events
from investtrack.core.portfolio import (
    AppliedStockEvent,
    Operation,
    Position,
    StockEvent,
    StockEventType,
    applied_stock_events,
    calculate_portfolio,
)
from investtrack.core.statement_import import PlannedRow, StatementRow, Status, plan_import
from investtrack.core.tax import OpeningBalance, TaxClass, TaxMonth, monthly_tax, tax_class
from investtrack.sources.b3_statement import guess_asset_type
from investtrack.storage.events import NO_EVENTS, EventSource
from investtrack.storage.models import (
    Asset,
    AssetType,
    AssetTypeOverride,
    BonusCost,
    CnpjOverride,
    DarfPaymentRecord,
    EventSync,
    FixedIncomeRecord,
    IncomeRecord,
    OperationRecord,
    PartialRedemptionRecord,
    TaxSettings,
)


class OperationNotFoundError(LookupError):
    def __init__(self, operation_id: int):
        self.operation_id = operation_id
        super().__init__(f"operation {operation_id} not found")


class StockEventNotFoundError(LookupError):
    def __init__(self, ticker: str, record_date: date):
        self.ticker = ticker
        self.record_date = record_date
        super().__init__(f"no bonus event for {ticker} on {record_date}")


class IncomeNotFoundError(LookupError):
    def __init__(self, income_id: int):
        self.income_id = income_id
        super().__init__(f"income {income_id} not found")


def _owned(session: Session, model, row_id: int, user_id: int):
    """The row if it exists and belongs to this user, else None."""
    record = session.get(model, row_id)
    return record if record is not None and record.user_id == user_id else None


def to_domain(record: OperationRecord) -> Operation:
    """Convert a database row into the dataclass used by the calculations."""
    return Operation(
        ticker=record.asset.ticker,
        op_type=record.op_type,
        date=record.date,
        quantity=record.quantity,
        price=record.price,
        fees=record.fees,
    )


def list_operations(
    session: Session, user_id: int, ticker: str | None = None, *, wallet_id: int | None = None
) -> list[OperationRecord]:
    """Operations ordered by (date, id): same-day operations keep entry order.

    Only that wallet's with `wallet_id`; every bucket's without it.
    """
    stmt = (
        select(OperationRecord)
        .join(OperationRecord.asset)
        .options(contains_eager(OperationRecord.asset))  # avoids one query per row
        .where(OperationRecord.user_id == user_id)
        .order_by(OperationRecord.date, OperationRecord.id)
    )
    if ticker is not None:
        stmt = stmt.where(Asset.ticker == ticker.strip().upper())
    if wallet_id is not None:
        stmt = stmt.where(OperationRecord.wallet_id == wallet_id)
    return list(session.scalars(stmt))


def get_or_create_asset(
    session: Session, ticker: str, asset_type: AssetType = AssetType.STOCK
) -> Asset:
    """Assets are shared: the first person to trade a ticker sets its type."""
    asset = session.scalar(select(Asset).where(Asset.ticker == ticker))
    if asset is None:
        asset = Asset(ticker=ticker, asset_type=asset_type)
        session.add(asset)
    return asset


def bonus_costs(session: Session, user_id: int) -> dict[tuple[str, date], Decimal]:
    costs = session.scalars(select(BonusCost).where(BonusCost.user_id == user_id))
    return {(c.ticker, c.record_date): c.unit_cost for c in costs}


def _with_bonus_costs(session: Session, user_id: int, stock: list[StockEvent]) -> list[StockEvent]:
    """Stock events with the attributed costs typed by this user filled in."""
    return _apply_bonus_costs(bonus_costs(session, user_id), stock)


def _apply_bonus_costs(
    costs: dict[tuple[str, date], Decimal], stock: list[StockEvent]
) -> list[StockEvent]:
    return [
        replace(e, unit_cost=costs[(e.ticker, e.record_date)])
        if e.event_type is StockEventType.BONUS and (e.ticker, e.record_date) in costs
        else e
        for e in stock
    ]


def _stock_events(
    session: Session, user_id: int, events: EventSource, ticker: str, new_asset_type: AssetType
) -> list[StockEvent]:
    asset = session.scalar(select(Asset).where(Asset.ticker == ticker))
    stock = events.events_for(ticker, asset.asset_type if asset else new_asset_type).stock
    return _with_bonus_costs(session, user_id, stock)


def _operations_by_ticker(
    session: Session, user_id: int
) -> dict[str, tuple[AssetType, list[Operation]]]:
    by_ticker: dict[str, tuple[AssetType, list[Operation]]] = {}
    for record in list_operations(session, user_id):
        _, ops = by_ticker.setdefault(record.asset.ticker, (record.asset.asset_type, []))
        ops.append(to_domain(record))
    return by_ticker


# --- buckets -----------------------------------------------------------------

type Bucket = int | None  # a wallet's id, or None for Geral's own rows


class _Keep(Enum):
    KEEP = "keep"


# update_operation's default bucket: the operation stays where it is.
KEEP = _Keep.KEEP


def _bucket_order(bucket: Bucket) -> tuple[bool, int]:
    """Geral's own first, then the wallets by id: share_out breaks ties this way."""
    return (bucket is not None, bucket or 0)


def _by_bucket(
    records: Iterable[OperationRecord],
    *,
    without: Collection[int] = (),
    placed: Iterable[tuple[Bucket, int | None, Operation]] = (),
) -> dict[Bucket, list[Operation]]:
    """One ticker's operations grouped by bucket, each in (date, id) order.

    `without` leaves operations out by id (deleted, or about to change).
    `placed` adds (bucket, id, operation): an edited operation keeps its id,
    and so its place among same-day ones; a new one (id None) goes after
    them, as the database will give it the largest id. Empty buckets are
    left out.
    """
    timeline = [(r.date, r.id, r.wallet_id, to_domain(r)) for r in records if r.id not in without]
    timeline += [
        (op.date, math.inf if op_id is None else op_id, bucket, op) for bucket, op_id, op in placed
    ]
    timeline.sort(key=lambda t: (t[0], t[1]))
    grouped: dict[Bucket, list[Operation]] = {}
    for _, _, bucket, op in timeline:
        grouped.setdefault(bucket, []).append(op)
    return dict(sorted(grouped.items(), key=lambda item: _bucket_order(item[0])))


def _ticker_buckets(
    session: Session,
    user_id: int,
    ticker: str,
    *,
    without: Collection[int] = (),
    placed: Iterable[tuple[Bucket, int | None, Operation]] = (),
) -> dict[Bucket, list[Operation]]:
    """This ticker's operations in every bucket, as a write would leave them."""
    return _by_bucket(list_operations(session, user_id, ticker), without=without, placed=placed)


def _check_ticker(
    session: Session,
    user_id: int,
    ticker: str,
    buckets: dict[Bucket, list[Operation]],
    events: EventSource,
    new_asset_type: AssetType = AssetType.STOCK,
) -> None:
    """Raise if any bucket of the ticker would sell more than it holds
    (BucketPositionError) or have manual income before its own first buy
    (IncomeWithoutPositionError).

    Every bucket is checked, not only the written one: a bucket's share of
    a stock event depends on the others' quantities.
    """
    if buckets:
        check_buckets(buckets, _stock_events(session, user_id, events, ticker, new_asset_type))
    incomes: dict[Bucket, list[Income]] = {}
    for record in list_incomes(session, user_id, ticker):
        incomes.setdefault(record.wallet_id, []).append(income_to_domain(record))
    for bucket, bucket_incomes in incomes.items():
        check_incomes(buckets.get(bucket, []), bucket_incomes)


# --- operations ----------------------------------------------------------------


def add_operation(
    session: Session,
    user_id: int,
    op: Operation,
    asset_type: AssetType = AssetType.STOCK,
    events: EventSource = NO_EVENTS,
    *,
    bucket: int | None = None,
) -> OperationRecord:
    """Save an operation in `bucket`, refusing it if it would sell more than
    the bucket holds.

    asset_type is only used when the ticker is new. Splits and bonus shares
    from `events` count: after a 1:2 split, selling the doubled amount is fine.
    Raises InsufficientPositionError (a BucketPositionError, nothing saved),
    also when a buy before a bonus takes another bucket's leftover share.
    """
    buckets = _ticker_buckets(session, user_id, op.ticker, placed=[(bucket, None, op)])
    _check_ticker(session, user_id, op.ticker, buckets, events, asset_type)

    record = OperationRecord(
        user_id=user_id,
        wallet_id=bucket,
        asset=get_or_create_asset(session, op.ticker, asset_type),
        op_type=op.op_type,
        date=op.date,
        quantity=op.quantity,
        price=op.price,
        fees=op.fees,
    )
    session.add(record)
    session.commit()
    return record


def delete_operation(
    session: Session, user_id: int, operation_id: int, events: EventSource = NO_EVENTS
) -> None:
    """Delete an operation, refusing it if a later sale would become invalid.

    Example: buy 100, sell 80. Deleting the buy would leave a sale of 80
    shares that were never bought, so it raises InsufficientPositionError.
    """
    record = _owned(session, OperationRecord, operation_id, user_id)
    if record is None:
        raise OperationNotFoundError(operation_id)
    _check_without(session, user_id, record, events)
    session.delete(record)
    session.commit()


def update_operation(
    session: Session,
    user_id: int,
    operation_id: int,
    op: Operation,
    asset_type: AssetType = AssetType.STOCK,
    events: EventSource = NO_EVENTS,
    *,
    bucket: int | None | Literal[_Keep.KEEP] = KEEP,
) -> OperationRecord:
    """Replace an operation, keeping its id, if the history stays valid.

    An edit is a delete plus an add, so it is checked like both: the new
    values must not sell more than owned at any point, and, if the ticker
    changed, the old ticker must stay valid without it (later sales and
    income included). With `bucket`, the operation also moves there; every
    bucket of the ticker is checked, so the one it leaves too. Raises the
    same errors; nothing changes if it fails.
    """
    record = _owned(session, OperationRecord, operation_id, user_id)
    if record is None:
        raise OperationNotFoundError(operation_id)
    target = record.wallet_id if bucket is KEEP else bucket

    if op.ticker != record.asset.ticker:
        _check_without(session, user_id, record, events)

    # The edited operation keeps its id, so its place among same-day ones.
    buckets = _ticker_buckets(
        session, user_id, op.ticker, without={operation_id}, placed=[(target, operation_id, op)]
    )
    _check_ticker(session, user_id, op.ticker, buckets, events, asset_type)

    record.wallet_id = target
    record.asset = get_or_create_asset(session, op.ticker, asset_type)
    record.op_type = op.op_type
    record.date = op.date
    record.quantity = op.quantity
    record.price = op.price
    record.fees = op.fees
    session.commit()
    return record


def _check_without(
    session: Session, user_id: int, record: OperationRecord, events: EventSource
) -> None:
    """Raise if removing this operation would break its ticker's history."""
    ticker = record.asset.ticker
    buckets = _ticker_buckets(session, user_id, ticker, without={record.id})
    _check_ticker(session, user_id, ticker, buckets, events, record.asset.asset_type)


def check_tickers(
    session: Session, user_id: int, tickers: Iterable[str], events: EventSource
) -> None:
    """Raise if any bucket of these tickers is invalid as the session holds
    them now (pending changes included: the queries flush them)."""
    for ticker in tickers:
        buckets = _ticker_buckets(session, user_id, ticker)
        _check_ticker(session, user_id, ticker, buckets, events)


def move_operations(
    session: Session,
    user_id: int,
    operation_ids: list[int],
    bucket: int | None,
    events: EventSource = NO_EVENTS,
) -> None:
    """Move operations (of any tickers and buckets) to `bucket`: all or none.

    A ticker's manual income rows of a source bucket go along when every
    operation of that ticker in that bucket moves; otherwise they stay.
    Every bucket of every touched ticker is then checked, the ones left
    behind included (moving a buy out can strand a later sale). Raises
    OperationNotFoundError (also for another user's id), BucketPositionError
    or IncomeWithoutPositionError; nothing moves in those cases.
    """
    if not operation_ids:
        raise ValueError("no operations to move")
    records = []
    for operation_id in operation_ids:
        record = _owned(session, OperationRecord, operation_id, user_id)
        if record is None:
            raise OperationNotFoundError(operation_id)
        records.append(record)

    moving = {r.id for r in records}
    tickers = {r.asset.ticker for r in records}
    incomes: list[IncomeRecord] = []
    for ticker, source in {(r.asset.ticker, r.wallet_id) for r in records}:
        if all(
            r.id in moving
            for r in list_operations(session, user_id, ticker)
            if r.wallet_id == source
        ):
            incomes += [i for i in list_incomes(session, user_id, ticker) if i.wallet_id == source]

    # Moved first, then checked as saved: rolled back if the check fails.
    for row in [*records, *incomes]:
        row.wallet_id = bucket
    try:
        check_tickers(session, user_id, tickers, events)
    except Exception:
        session.rollback()
        raise
    session.commit()


def _scoped_tickers(
    session: Session, user_id: int, events: EventSource, wallet_id: int | None
) -> list[tuple[list[Operation], list[StockEvent], TickerEvents]]:
    """Per ticker in scope: its operations, its stock events (with this
    user's bonus costs) and everything B3 published for it.

    In a wallet these are the wallet's operations and its share of each
    event (share_out over every bucket of the ticker); B3 is only asked
    about the wallet's tickers.
    """
    by_ticker: dict[str, tuple[AssetType, list[OperationRecord]]] = {}
    for record in list_operations(session, user_id):
        by_ticker.setdefault(record.asset.ticker, (record.asset.asset_type, []))[1].append(record)
    costs = bonus_costs(session, user_id)

    scoped = []
    for ticker, (asset_type, records) in by_ticker.items():
        if wallet_id is not None and all(r.wallet_id != wallet_id for r in records):
            continue
        ticker_events = events.events_for(ticker, asset_type)
        stock = _apply_bonus_costs(costs, ticker_events.stock)
        if wallet_id is None:
            scoped.append(([to_domain(r) for r in records], stock, ticker_events))
        else:
            buckets = _by_bucket(records)
            shared = share_out(buckets, stock)
            scoped.append((buckets[wallet_id], shared[wallet_id], ticker_events))
    return scoped


def operations_and_stock_events(
    session: Session, user_id: int, events: EventSource, *, wallet_id: int | None = None
) -> tuple[list[Operation], list[StockEvent]]:
    operations: list[Operation] = []
    stock: list[StockEvent] = []
    for ops, ticker_stock, _ in _scoped_tickers(session, user_id, events, wallet_id):
        operations += ops
        stock += ticker_stock
    return operations, stock


def get_portfolio(
    session: Session, user_id: int, events: EventSource = NO_EVENTS, *, wallet_id: int | None = None
) -> dict[str, Position]:
    return calculate_portfolio(
        *operations_and_stock_events(session, user_id, events, wallet_id=wallet_id)
    )


def get_applied_stock_events(
    session: Session, user_id: int, events: EventSource, *, wallet_id: int | None = None
) -> list[AppliedStockEvent]:
    return applied_stock_events(
        *operations_and_stock_events(session, user_id, events, wallet_id=wallet_id)
    )


def set_bonus_cost(
    session: Session,
    user_id: int,
    ticker: str,
    record_date: date,
    unit_cost: Decimal,
    events: EventSource,
) -> None:
    """Record the attributed cost of a bonus event that exists for this ticker.

    Raises StockEventNotFoundError otherwise: a cost for a date without a
    bonus would silently do nothing, so a typo in the date is refused.
    """
    ticker = ticker.strip().upper()
    asset = session.scalar(select(Asset).where(Asset.ticker == ticker))
    stock = events.events_for(ticker, asset.asset_type).stock if asset else []
    if not any(
        e.event_type is StockEventType.BONUS and e.record_date == record_date for e in stock
    ):
        raise StockEventNotFoundError(ticker, record_date)

    cost = _bonus_cost(session, user_id, ticker, record_date)
    if cost is None:
        session.add(
            BonusCost(user_id=user_id, ticker=ticker, record_date=record_date, unit_cost=unit_cost)
        )
    else:
        cost.unit_cost = unit_cost
    session.commit()


def _bonus_cost(session: Session, user_id: int, ticker: str, record_date: date) -> BonusCost | None:
    return session.scalar(
        select(BonusCost).where(
            BonusCost.user_id == user_id,
            BonusCost.ticker == ticker,
            BonusCost.record_date == record_date,
        )
    )


def delete_bonus_cost(session: Session, user_id: int, ticker: str, record_date: date) -> None:
    """Back to zero cost. Deleting a cost that isn't there is not an error."""
    cost = _bonus_cost(session, user_id, ticker.strip().upper(), record_date)
    if cost is not None:
        session.delete(cost)
        session.commit()


# --- income ------------------------------------------------------------------


def income_to_domain(record: IncomeRecord) -> Income:
    return Income(
        ticker=record.asset.ticker,
        income_type=record.income_type,
        date=record.date,
        amount=record.amount,
        tax=record.tax,
    )


def list_incomes(
    session: Session,
    user_id: int,
    ticker: str | None = None,
    year: int | None = None,
    *,
    wallet_id: int | None = None,
) -> list[IncomeRecord]:
    """Income ordered by (date, id), optionally filtered by ticker, year and wallet."""
    stmt = (
        select(IncomeRecord)
        .join(IncomeRecord.asset)
        .options(contains_eager(IncomeRecord.asset))
        .where(IncomeRecord.user_id == user_id)
        .order_by(IncomeRecord.date, IncomeRecord.id)
    )
    if ticker is not None:
        stmt = stmt.where(Asset.ticker == ticker.strip().upper())
    if year is not None:
        # A date range, not extract(year): an index can serve a range, not a function.
        stmt = stmt.where(
            IncomeRecord.date >= date(year, 1, 1), IncomeRecord.date < date(year + 1, 1, 1)
        )
    if wallet_id is not None:
        stmt = stmt.where(IncomeRecord.wallet_id == wallet_id)
    return list(session.scalars(stmt))


def add_income(
    session: Session, user_id: int, income: Income, *, bucket: int | None = None
) -> IncomeRecord:
    """Save income in `bucket`, refusing it if the bucket hadn't bought the
    ticker by then.

    Raises IncomeWithoutPositionError (nothing is saved in that case). The
    asset is never created here: an unknown ticker is almost always a typo.
    """
    buckets = _ticker_buckets(session, user_id, income.ticker)
    check_incomes(buckets.get(bucket, []), [income])

    asset = session.scalar(select(Asset).where(Asset.ticker == income.ticker))
    record = IncomeRecord(
        user_id=user_id,
        wallet_id=bucket,
        asset=asset,
        income_type=income.income_type,
        date=income.date,
        amount=income.amount,
        tax=income.tax,
    )
    session.add(record)
    session.commit()
    return record


def delete_income(session: Session, user_id: int, income_id: int) -> None:
    """Income depends on nothing, so deleting it is always allowed."""
    record = _owned(session, IncomeRecord, income_id, user_id)
    if record is None:
        raise IncomeNotFoundError(income_id)
    session.delete(record)
    session.commit()


def move_income(session: Session, user_id: int, income_id: int, bucket: int | None) -> None:
    """Move a manual income row, if `bucket` had bought its ticker by then.

    Raises IncomeNotFoundError or IncomeWithoutPositionError. The bucket it
    leaves can't break: income doesn't hold up anything.
    """
    record = _owned(session, IncomeRecord, income_id, user_id)
    if record is None:
        raise IncomeNotFoundError(income_id)
    buckets = _ticker_buckets(session, user_id, record.asset.ticker)
    check_incomes(buckets.get(bucket, []), [income_to_domain(record)])
    record.wallet_id = bucket
    session.commit()


def computed_incomes(
    session: Session, user_id: int, events: EventSource, *, wallet_id: int | None = None
) -> list[Income]:
    """Income from published events, given the operations. Never stored.

    In a wallet, from the wallet's quantity on each record date.
    """
    incomes = []
    for ops, stock, ticker_events in _scoped_tickers(session, user_id, events, wallet_id):
        incomes += incomes_from_events(ops, ticker_events.income, stock_events=stock)
    return incomes


# --- fixed income ------------------------------------------------------------


class FixedIncomeNotFoundError(LookupError):
    def __init__(self, investment_id: int):
        self.investment_id = investment_id
        super().__init__(f"fixed income {investment_id} not found")


def fixed_income_to_domain(record: FixedIncomeRecord) -> FixedIncome:
    return FixedIncome(
        name=record.name,
        product=record.product,
        indexer=record.indexer,
        rate=record.rate,
        start=record.start,
        maturity=record.maturity,
        amount=record.amount,
        redeemed_on=record.redeemed_on,
        partial=tuple(PartialRedemption(p.date, p.gross) for p in record.partial_redemptions),
    )


def list_fixed_income(
    session: Session, user_id: int, *, wallet_id: int | None = None
) -> list[FixedIncomeRecord]:
    stmt = (
        select(FixedIncomeRecord)
        .where(FixedIncomeRecord.user_id == user_id)
        .order_by(FixedIncomeRecord.start, FixedIncomeRecord.id)
    )
    if wallet_id is not None:
        stmt = stmt.where(FixedIncomeRecord.wallet_id == wallet_id)
    return list(session.scalars(stmt))


def add_fixed_income(
    session: Session, user_id: int, investment: FixedIncome, *, bucket: int | None = None
) -> FixedIncomeRecord:
    record = FixedIncomeRecord(
        user_id=user_id,
        wallet_id=bucket,
        name=investment.name,
        product=investment.product,
        indexer=investment.indexer,
        rate=investment.rate,
        start=investment.start,
        maturity=investment.maturity,
        amount=investment.amount,
        redeemed_on=investment.redeemed_on,
    )
    session.add(record)
    session.commit()
    return record


def get_fixed_income(session: Session, user_id: int, investment_id: int) -> FixedIncomeRecord:
    record = _owned(session, FixedIncomeRecord, investment_id, user_id)
    if record is None:
        raise FixedIncomeNotFoundError(investment_id)
    return record


def redeem_fixed_income(
    session: Session, user_id: int, investment_id: int, day: date | None
) -> FixedIncomeRecord:
    """Early redemption on `day` (None undoes it). Validated by the domain class."""
    record = get_fixed_income(session, user_id, investment_id)
    replace(fixed_income_to_domain(record), redeemed_on=day)  # raises if out of range
    record.redeemed_on = day
    session.commit()
    return record


class PartialRedemptionNotFoundError(LookupError):
    def __init__(self, redemption_id: int):
        self.redemption_id = redemption_id
        super().__init__(f"partial redemption {redemption_id} not found")


class ValueNotKnownError(ValueError):
    """No value for that day: not a business day, or its CDI isn't out yet."""

    def __init__(self, day: date):
        self.day = day
        super().__init__(f"the value on {day} is not known (not a business day, or no CDI yet)")


def add_partial_redemption(
    session: Session,
    user_id: int,
    investment_id: int,
    redemption: PartialRedemption,
    business_days: list[date],
    cdi: dict[date, Decimal],
    ipca: dict[date, Decimal] | None = None,
) -> FixedIncomeRecord:
    """Withdraw part of an investment, if there is that much on that day.

    Needs the market data because the limit is the value on that day. Raises
    ValueError (outside the period), ValueNotKnownError, or
    RedemptionTooLargeError, also when an earlier withdrawal leaves too
    little for a later one. Nothing is saved in those cases.
    """
    record = get_fixed_income(session, user_id, investment_id)
    current = fixed_income_to_domain(record)
    candidate = replace(current, partial=current.partial + (redemption,))  # validates dates
    values = gross_values(candidate, business_days, cdi, ipca)  # raises if too large
    if redemption.day not in values:
        raise ValueNotKnownError(redemption.day)
    record.partial_redemptions.append(
        PartialRedemptionRecord(date=redemption.day, gross=redemption.gross)
    )
    session.commit()
    return record


def delete_partial_redemption(
    session: Session, user_id: int, investment_id: int, redemption_id: int
) -> FixedIncomeRecord:
    """Always allowed: withdrawing less never leaves too little for later."""
    record = get_fixed_income(session, user_id, investment_id)
    match = [p for p in record.partial_redemptions if p.id == redemption_id]
    if not match:
        raise PartialRedemptionNotFoundError(redemption_id)
    record.partial_redemptions.remove(match[0])  # delete-orphan deletes the row
    session.commit()
    return record


def update_fixed_income(
    session: Session,
    user_id: int,
    investment_id: int,
    edited: FixedIncome,
    business_days: list[date],
    cdi: dict[date, Decimal],
    ipca: dict[date, Decimal] | None = None,
) -> FixedIncomeRecord:
    """Change what was typed (name, product, rate, dates, amount).

    The redemption and the partial withdrawals stay, and must still fit:
    the domain class checks their dates, and valuing it checks that each
    withdrawal is smaller than the value that day (RedemptionTooLargeError).
    Nothing is saved when either fails.
    """
    record = get_fixed_income(session, user_id, investment_id)
    current = fixed_income_to_domain(record)
    candidate = replace(edited, redeemed_on=current.redeemed_on, partial=current.partial)
    gross_values(candidate, business_days, cdi, ipca)  # raises if a withdrawal no longer fits
    for field in ("name", "product", "indexer", "rate", "start", "maturity", "amount"):
        setattr(record, field, getattr(candidate, field))
    session.commit()
    return record


def move_fixed_income(
    session: Session, user_id: int, investment_id: int, bucket: int | None
) -> None:
    """Always allowed: a fixed income investment depends on nothing else."""
    get_fixed_income(session, user_id, investment_id).wallet_id = bucket
    session.commit()


def delete_fixed_income(session: Session, user_id: int, investment_id: int) -> None:
    session.delete(get_fixed_income(session, user_id, investment_id))
    session.commit()


# --- monthly income tax --------------------------------------------------------


def get_opening_balance(session: Session, user_id: int) -> OpeningBalance | None:
    row = session.get(TaxSettings, user_id)
    return OpeningBalance(row.start_month, row.comum_loss, row.fii_loss) if row else None


def set_opening_balance(session: Session, user_id: int, opening: OpeningBalance) -> None:
    """Save where the tax calculation starts; a second call replaces the first."""
    if opening.start.day != 1:
        raise ValueError("the start must be the first day of a month")
    if opening.comum_loss < 0 or opening.fii_loss < 0:
        raise ValueError("losses cannot be negative")
    row = session.get(TaxSettings, user_id)
    if row is None:
        row = TaxSettings(user_id=user_id)
        session.add(row)
    row.start_month = opening.start
    row.comum_loss = opening.comum_loss
    row.fii_loss = opening.fii_loss
    session.commit()


def darf_payments(session: Session, user_id: int) -> dict[date, DarfPaymentRecord]:
    rows = session.scalars(select(DarfPaymentRecord).where(DarfPaymentRecord.user_id == user_id))
    return {r.month: r for r in rows}


def mark_darf_paid(
    session: Session, user_id: int, month: date, paid_on: date, amount: Decimal
) -> None:
    """Record the payment of a month's DARF; marking again keeps the last."""
    row = session.get(DarfPaymentRecord, (user_id, month))
    if row is None:
        row = DarfPaymentRecord(user_id=user_id, month=month)
        session.add(row)
    row.paid_on = paid_on
    row.amount = amount
    session.commit()


def unmark_darf_paid(session: Session, user_id: int, month: date) -> None:
    session.execute(
        delete(DarfPaymentRecord).where(
            DarfPaymentRecord.user_id == user_id, DarfPaymentRecord.month == month
        )
    )
    session.commit()


def tax_overrides(session: Session, user_id: int) -> dict[str, TaxClass]:
    rows = session.scalars(select(AssetTypeOverride).where(AssetTypeOverride.user_id == user_id))
    return {r.ticker: r.tax_class for r in rows}


def tax_classes(session: Session, user_id: int) -> dict[str, TaxClass]:
    """How each ticker the user traded is taxed: its asset type, unless corrected.

    Has every traded ticker, because the calculation fails on a sold ticker
    it knows nothing about.
    """
    overrides = tax_overrides(session, user_id)
    return {
        ticker: overrides.get(ticker, tax_class(asset_type))
        for ticker, (asset_type, _) in _operations_by_ticker(session, user_id).items()
    }


def set_tax_class(session: Session, user_id: int, ticker: str, new_class: TaxClass) -> None:
    """Correct how a ticker is taxed. A correction equal to the default is
    no correction, so it is deleted rather than kept."""
    ticker = ticker.upper()
    asset = session.scalar(select(Asset).where(Asset.ticker == ticker))
    row = session.get(AssetTypeOverride, (user_id, ticker))
    if asset is not None and tax_class(asset.asset_type) is new_class:
        if row is not None:
            session.delete(row)
    elif row is None:
        session.add(AssetTypeOverride(user_id=user_id, ticker=ticker, tax_class=new_class))
    else:
        row.tax_class = new_class
    session.commit()


def cnpj_overrides(session: Session, user_id: int) -> dict[str, str]:
    rows = session.scalars(select(CnpjOverride).where(CnpjOverride.user_id == user_id))
    return {r.ticker: r.cnpj for r in rows}


def cnpjs(session: Session, user_id: int) -> dict[str, str | None]:
    """The CNPJ of each ticker the user traded: their own, else B3's, else None.

    Has every traded ticker, so the report can list the ones still missing.
    """
    overrides = cnpj_overrides(session, user_id)
    traded = list(_operations_by_ticker(session, user_id))
    # One query for every ticker: each is a round trip to the hosted database.
    rows = session.execute(select(Asset.ticker, Asset.cnpj).where(Asset.ticker.in_(traded)))
    found = {ticker: cnpj for ticker, cnpj in rows}
    return {ticker: overrides.get(ticker) or found.get(ticker) for ticker in traded}


def asset_names(session: Session, tickers: Iterable[str]) -> dict[str, str]:
    """The company or fund name of each ticker that has one."""
    rows = session.execute(
        select(Asset.ticker, Asset.name).where(
            Asset.ticker.in_([t.upper() for t in tickers]), Asset.name.is_not(None)
        )
    )
    return {t: name for t, name in rows}


def set_cnpj_override(session: Session, user_id: int, ticker: str, cnpj: str) -> None:
    """Save the user's CNPJ for a ticker (ValueError if it isn't valid)."""
    cnpj = normalize_cnpj(cnpj)
    ticker = ticker.upper()
    row = session.get(CnpjOverride, (user_id, ticker))
    if row is None:
        session.add(CnpjOverride(user_id=user_id, ticker=ticker, cnpj=cnpj))
    else:
        row.cnpj = cnpj
    session.commit()


def delete_cnpj_override(session: Session, user_id: int, ticker: str) -> None:
    session.execute(
        delete(CnpjOverride).where(
            CnpjOverride.user_id == user_id, CnpjOverride.ticker == ticker.upper()
        )
    )
    session.commit()


def set_issuer_cnpj(session: Session, user_id: int, investment_id: int, cnpj: str | None) -> None:
    """Save (or clear, with None) the issuing bank's CNPJ of a fixed income investment."""
    record = get_fixed_income(session, user_id, investment_id)
    record.issuer_cnpj = None if cnpj is None else normalize_cnpj(cnpj)
    session.commit()


def first_synced(session: Session, tickers: Iterable[str]) -> dict[str, datetime]:
    """Since when each ticker's events are known (only those ever synced), in UTC."""
    rows = session.execute(
        select(EventSync.ticker, EventSync.first_synced_at).where(
            EventSync.ticker.in_([t.upper() for t in tickers])
        )
    )
    # SQLite drops the timezone when storing datetimes; put UTC back.
    return {t: at if at.tzinfo else at.replace(tzinfo=UTC) for t, at in rows}


def get_monthly_tax(
    session: Session, user_id: int, events: EventSource, until: date
) -> list[TaxMonth]:
    """The tax month by month. The override only reaches the classes: the
    events are looked up by the asset's own type, as everywhere else."""
    operations, stock = operations_and_stock_events(session, user_id, events)
    return monthly_tax(
        operations,
        stock,
        tax_classes(session, user_id),
        get_opening_balance(session, user_id),
        until,
    )


# --- statement import --------------------------------------------------------


def _asset_type(session: Session, ticker: str) -> AssetType:
    asset = session.scalar(select(Asset).where(Asset.ticker == ticker))
    return asset.asset_type if asset else guess_asset_type(ticker)


def plan_statement_import(
    session: Session,
    user_id: int,
    rows: list[StatementRow],
    events: EventSource = NO_EVENTS,
    *,
    bucket: int | None = None,
) -> list[PlannedRow]:
    """What importing these rows into `bucket` would do, without saving anything.

    Duplicates are looked for among all the user's operations, in every
    bucket; the new rows of a ticker are checked as placed in `bucket`,
    with every bucket of the ticker (see _check_ticker).
    """
    existing = [to_domain(r) for r in list_operations(session, user_id)]

    def validate(ticker: str, new_ops: list[Operation]) -> None:
        buckets = _ticker_buckets(
            session, user_id, ticker, placed=[(bucket, None, op) for op in new_ops]
        )
        _check_ticker(session, user_id, ticker, buckets, events, _asset_type(session, ticker))

    return plan_import(existing, rows, validate=validate)


def import_statement(
    session: Session,
    user_id: int,
    rows: list[StatementRow],
    events: EventSource = NO_EVENTS,
    *,
    bucket: int | None = None,
) -> list[PlannedRow]:
    """Save the NEW rows in `bucket`, all in one transaction: all of them or none."""
    plan = plan_statement_import(session, user_id, rows, events, bucket=bucket)
    for planned in plan:
        if planned.status is Status.NEW:
            row = planned.row
            session.add(
                OperationRecord(
                    user_id=user_id,
                    wallet_id=bucket,
                    asset=get_or_create_asset(
                        session, row.ticker, _asset_type(session, row.ticker)
                    ),
                    op_type=row.op_type,
                    date=row.date,
                    quantity=row.quantity,
                    price=row.price,
                    fees=Decimal("0"),  # the statement has no fees
                )
            )
            session.flush()  # the next row of the same new ticker finds the asset
    session.commit()
    return plan
