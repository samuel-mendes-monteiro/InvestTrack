"""StoredIssuers tests. The B3 fetcher and both clocks are fakes."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from investtrack.core.cnpj import Issuer
from investtrack.core.portfolio import AssetType
from investtrack.sources.b3 import EventsUnavailableError, SourceDownError
from investtrack.storage.db import init_db
from investtrack.storage.issuers import StaticIssuers, StoredIssuers
from investtrack.storage.models import Asset
from tests.conftest import fresh_engine

TODAY = date(2026, 12, 5)
PETROBRAS = Issuer("33000167000101", "PETROLEO BRASILEIRO S.A. PETROBRAS")
VALE = Issuer("33592510000154", "VALE S.A.")


@pytest.fixture
def engine():
    e = fresh_engine()
    init_db(e)
    with Session(e) as s:
        s.add_all(
            [
                Asset(ticker="PETR4", asset_type=AssetType.STOCK),
                Asset(ticker="VALE3", asset_type=AssetType.STOCK, name="Vale"),
                Asset(ticker="HGLG11", asset_type=AssetType.FII),
                Asset(ticker="AAPL34", asset_type=AssetType.BDR),
            ]
        )
        s.commit()
    yield e
    e.dispose()


class Fetcher:
    """Fake fetch_issuer: answers from a dict, records calls, may advance a clock."""

    def __init__(self, answers=None, error=None, tick=None):
        self.answers = answers or {}
        self.error = error
        self.tick = tick
        self.calls: list[tuple[str, bool]] = []

    def __call__(self, ticker, is_fund):
        self.calls.append((ticker, is_fund))
        if self.tick:
            self.tick()
        if self.error:
            raise self.error
        return self.answers.get(ticker)


def asset(engine, ticker) -> Asset:
    with Session(engine) as s:
        a = s.scalar(select(Asset).where(Asset.ticker == ticker))
        s.expunge(a)
        return a


def test_ensure_fetches_only_missing_and_unchecked(engine):
    fetch = Fetcher({"PETR4": PETROBRAS, "VALE3": VALE})
    issuers = StoredIssuers(engine, fetch, today=lambda: TODAY)
    issuers.ensure(["PETR4"])
    fetch.calls.clear()

    issuers.ensure(["PETR4", "VALE3"])  # PETR4 already has its CNPJ

    assert fetch.calls == [("VALE3", False)]
    petr, vale = asset(engine, "PETR4"), asset(engine, "VALE3")
    assert (petr.cnpj, petr.name) == (PETROBRAS.cnpj, PETROBRAS.name)  # empty name filled
    assert (vale.cnpj, vale.name) == (VALE.cnpj, "Vale")  # an existing name is kept


def test_failed_lookup_is_retried_next_day_only(engine):
    day = [TODAY]
    fetch = Fetcher(error=SourceDownError("B3 is down"))
    issuers = StoredIssuers(engine, fetch, today=lambda: day[0])

    issuers.ensure(["PETR4"])  # no exception
    assert asset(engine, "PETR4").cnpj_checked_on == TODAY
    assert asset(engine, "PETR4").cnpj is None

    issuers.ensure(["PETR4"])  # same day: not asked again
    assert len(fetch.calls) == 1

    day[0] = TODAY + timedelta(days=1)
    issuers.ensure(["PETR4"])
    assert len(fetch.calls) == 2


def test_unreadable_answer_and_not_found_count_as_checked(engine):
    fetch = Fetcher(error=EventsUnavailableError("format changed"))
    issuers = StoredIssuers(engine, fetch, today=lambda: TODAY)
    issuers.ensure(["PETR4", "VALE3"])
    assert asset(engine, "PETR4").cnpj_checked_on == TODAY

    tomorrow = TODAY + timedelta(days=1)
    StoredIssuers(engine, Fetcher(), today=lambda: tomorrow).ensure(["PETR4"])  # B3 knows none
    assert asset(engine, "PETR4").cnpj_checked_on == tomorrow


def test_budget_stops_lookups(engine):
    now = [0.0]

    def tick():
        now[0] += 3  # each lookup takes 3 s

    fetch = Fetcher(tick=tick)
    issuers = StoredIssuers(
        engine, fetch, today=lambda: TODAY, monotonic=lambda: now[0], budget=timedelta(seconds=5)
    )
    with Session(engine) as s:
        s.add(Asset(ticker="ITUB4", asset_type=AssetType.STOCK))
        s.commit()

    issuers.ensure(["PETR4", "VALE3", "ITUB4"])

    assert [c[0] for c in fetch.calls] == ["PETR4", "VALE3"]
    assert asset(engine, "ITUB4").cnpj_checked_on is None  # untouched: tried on the next opening


def test_funds_are_marked_checked_and_bdrs_are_skipped(engine):
    fetch = Fetcher()
    issuers = StoredIssuers(engine, fetch, today=lambda: TODAY)
    issuers.ensure(["HGLG11", "AAPL34", "UNKNOWN3"])
    assert fetch.calls == [("HGLG11", True)]  # fund flag from the asset's own type
    assert asset(engine, "HGLG11").cnpj_checked_on == TODAY
    assert asset(engine, "AAPL34").cnpj_checked_on is None


def test_static_issuers_write_into_assets(engine):
    StaticIssuers({"PETR4": PETROBRAS}, engine).ensure(["petr4", "VALE3"])
    assert asset(engine, "PETR4").cnpj == PETROBRAS.cnpj
    assert asset(engine, "VALE3").cnpj is None
