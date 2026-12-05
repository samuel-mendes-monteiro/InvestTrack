from datetime import date
from decimal import Decimal

import pytest

from investtrack.core.buckets import BucketPositionError, check_buckets, share_out
from investtrack.core.portfolio import (
    Operation,
    OpType,
    StockEvent,
    StockEventType,
    calculate_position,
)


def buy(qty, day=5, month=1):
    return Operation("ITSA4", OpType.BUY, date(2026, month, day), Decimal(qty), Decimal("10"))


def sell(qty, day=5, month=1):
    return Operation("ITSA4", OpType.SELL, date(2026, month, day), Decimal(qty), Decimal("10"))


def bonus(multiplier, month=3):
    return StockEvent("ITSA4", StockEventType.BONUS, date(2026, month, 1), Decimal(multiplier))


def qty(by_bucket, events, key):
    return calculate_position(by_bucket[key], events[key]).quantity


def test_leftover_goes_to_the_largest_fraction():
    by_bucket = {None: [buy(15)], 3: [buy(7)]}
    events = share_out(by_bucket, [bonus("1.1")])
    assert events[None][0].extra == 0 and events[3][0].extra == 1
    total = calculate_position([buy(22)], [bonus("1.1")]).quantity
    assert qty(by_bucket, events, None) + qty(by_bucket, events, 3) == total == 24


def test_tie_goes_to_the_first_key():
    events = share_out({None: [buy(5)], 4: [buy(5)]}, [bonus("1.1")])
    assert [events[None][0].extra, events[4][0].extra] == [1, 0]


@pytest.mark.parametrize(
    "multipliers",
    [["2"], ["0.1"], ["1.1", "1.1"], ["0.3", "1.15"], ["1.33", "0.5", "2.5"]],
)
@pytest.mark.parametrize("with_sale", [False, True])
def test_buckets_always_add_up_to_the_total(multipliers, with_sale):
    a = [buy(15), buy(7, day=20)] + ([sell(3, day=10, month=2)] if with_sale else [])
    b = [buy(37)]
    c = [buy(9, month=2)]
    by_bucket = {"a": a, "b": b, "c": c}
    events = [bonus(m, month=3 + i) for i, m in enumerate(multipliers)]
    shared = share_out(by_bucket, events)
    everything = [op for ops in by_bucket.values() for op in ops]
    total = calculate_position(everything, events).quantity
    assert sum(qty(by_bucket, shared, k) for k in by_bucket) == total


def test_bucket_without_shares_on_the_record_date_gets_nothing():
    by_bucket = {None: [buy(10)], 2: [buy(10, month=4)]}
    events = share_out(by_bucket, [bonus("1.15")])
    assert events[2][0].extra == 0
    assert qty(by_bucket, events, 2) == 10


def test_events_of_other_tickers_are_ignored():
    other = StockEvent("PETR4", StockEventType.SPLIT, date(2026, 3, 1), Decimal("2"))
    assert share_out({None: [buy(5)]}, [other]) == {None: []}


def test_check_buckets_names_the_bucket_and_what_is_elsewhere():
    with pytest.raises(BucketPositionError) as e:
        check_buckets({None: [buy(40), sell(100)], 7: [buy(60)]}, [])
    assert e.value.bucket is None and e.value.elsewhere == {7: Decimal("60")}


def test_check_buckets_returns_the_shared_events_when_valid():
    shared = check_buckets({None: [buy(15)], 3: [buy(7)]}, [bonus("1.1")])
    assert shared[3][0].extra == 1
