"""Share stock events out across buckets of the same ticker.

A bucket is one slice of a ticker's operations (for instance one goal of
the investor). B3 applies a split, reverse split or bonus to the CPF's
total, rounding down; it knows nothing about buckets. If each bucket
rounded alone, shares would be lost (15 and 7 shares after a 10% bonus give
16 + 7 = 23, while the total of 22 gives 24) and the missing share could
never be sold from anywhere. So the buckets share out the total's new
quantity: each gets the floor of its own exact quantity, and the leftover
shares go one at a time to the largest fractional parts.

Keys are opaque: this module only needs them to be hashable, and uses the
mapping's order to break ties (the earlier key wins).
"""

from collections.abc import Hashable, Iterable, Mapping
from dataclasses import replace
from datetime import date
from decimal import ROUND_FLOOR, Decimal

from investtrack.core.portfolio import (
    ZERO,
    InsufficientPositionError,
    Operation,
    OpType,
    StockEvent,
    apply_stock_event,
    calculate_position,
)


class BucketPositionError[K: Hashable](InsufficientPositionError):
    """A sale larger than its own bucket's position.

    `elsewhere` is what the other buckets held at the end of the sale's
    date (empty ones left out), so the caller can tell "sell from another
    bucket" apart from "you really don't have it".
    """

    def __init__(self, error: InsufficientPositionError, bucket: K, elsewhere: dict[K, Decimal]):
        super().__init__(error.ticker, error.available, error.requested)
        self.bucket = bucket
        self.elsewhere = elsewhere


def _quantity_on(operations: list[Operation], events: list[StockEvent], day: date) -> Decimal:
    """Shares held at the end of `day`, with `events` applied.

    Like calculate_position, trades come before the events of the same day.
    It never raises on an oversold bucket (it floors at zero): check_buckets
    reports that with the bucket's name.
    """
    timeline = [(op.date, 0, op) for op in operations if op.date <= day] + [
        (e.record_date, 1, e) for e in events if e.record_date <= day
    ]
    quantity = ZERO
    for _, _, item in sorted(timeline, key=lambda t: (t[0], t[1])):
        if isinstance(item, StockEvent):
            quantity, _ = apply_stock_event(quantity, ZERO, item)
        elif item.op_type is OpType.BUY:
            quantity += item.quantity
        else:
            quantity = max(ZERO, quantity - item.quantity)
    return quantity


def share_out[K: Hashable](
    by_bucket: Mapping[K, list[Operation]], stock_events: Iterable[StockEvent]
) -> dict[K, list[StockEvent]]:
    """Each bucket's copy of the ticker's events, with `extra` set.

    `by_bucket` holds one ticker's operations per bucket. Events are walked
    in record-date order; for each, a bucket's quantity before it is its
    position at the end of the record date with the earlier events already
    shared out. Events of other tickers are ignored.
    """
    tickers = {op.ticker for ops in by_bucket.values() for op in ops}
    events = sorted((e for e in stock_events if e.ticker in tickers), key=lambda e: e.record_date)
    shared: dict[K, list[StockEvent]] = {key: [] for key in by_bucket}

    for event in events:
        exact = {
            key: _quantity_on(ops, shared[key], event.record_date) * event.multiplier
            for key, ops in by_bucket.items()
        }
        floors = {key: q.to_integral_value(rounding=ROUND_FLOOR) for key, q in exact.items()}
        leftover = int(sum(exact.values(), ZERO).to_integral_value(rounding=ROUND_FLOOR)) - int(
            sum(floors.values(), ZERO)
        )
        # sorted is stable, so equal fractions keep the mapping's key order.
        by_fraction = sorted(exact, key=lambda key: floors[key] - exact[key])
        winners = set(by_fraction[:leftover])
        for key in by_bucket:
            extra = Decimal(1) if key in winners else ZERO
            shared[key].append(replace(event, extra=extra))
    return shared


def check_buckets[K: Hashable](
    by_bucket: Mapping[K, list[Operation]], stock_events: Iterable[StockEvent]
) -> dict[K, list[StockEvent]]:
    """Share the events out, then check every non-empty bucket on its own.

    Raises BucketPositionError for the first bucket that sells more than it
    holds. Returns the shared-out events for the caller to reuse.
    """
    shared = share_out(by_bucket, stock_events)
    for key, ops in by_bucket.items():
        if not ops:
            continue
        try:
            calculate_position(ops, shared[key])
        except InsufficientPositionError as error:
            day = _failing_date(ops, shared[key])
            elsewhere = {
                other: q
                for other, other_ops in by_bucket.items()
                if other != key and (q := _quantity_on(other_ops, shared[other], day)) > 0
            }
            raise BucketPositionError(error, key, elsewhere) from error
    return shared


def _failing_date(operations: list[Operation], events: list[StockEvent]) -> date:
    """Date of the first sale that exceeds its position."""
    ordered = sorted(operations, key=lambda op: op.date)  # stable, like the replay
    for i, op in enumerate(ordered):
        if op.op_type is not OpType.SELL:
            continue
        try:
            calculate_position(ordered[: i + 1], events)
        except InsufficientPositionError:
            return op.date
    raise AssertionError("the bucket failed but no sale does")
