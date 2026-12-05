"""Where issuers' CNPJs come from: B3, kept on the asset.

The IRPF report needs the CNPJ of each asset's issuer. The API depends on
the IssuerSource interface, like prices and events:
- StaticIssuers: fixed answers (tests, offline demos)
- StoredIssuers: lookups at B3, remembered in the database

The CNPJ belongs to the asset, so it is shared; the user's corrections live
apart (cnpj_overrides). A lookup that fails is remembered too
(cnpj_checked_on): without that, a ticker B3 can't answer would hit B3 on
every opening of the report.
"""

import logging
import time
from collections.abc import Callable, Iterable, Mapping
from datetime import date, timedelta
from typing import Protocol

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from investtrack.core.cnpj import Issuer
from investtrack.core.portfolio import AssetType
from investtrack.sources.b3 import EventsUnavailableError, SourceDownError
from investtrack.storage.events import FUND_TYPES
from investtrack.storage.models import Asset

log = logging.getLogger(__name__)


class IssuerSource(Protocol):
    def ensure(self, tickers: Iterable[str]) -> None:
        """Fill in the CNPJ of every ticker that can be had; never raises for B3's failures."""
        ...


def _fill(asset: Asset, issuer: Issuer) -> None:
    asset.cnpj = issuer.cnpj
    if not asset.name and issuer.name:
        asset.name = issuer.name


class StaticIssuers:
    """Writes fixed answers into `assets`; for tests."""

    def __init__(self, issuers: Mapping[str, Issuer], engine: Engine):
        self._issuers = {t.upper(): i for t, i in issuers.items()}
        self._engine = engine

    def ensure(self, tickers: Iterable[str]) -> None:
        with Session(self._engine) as session:
            for ticker in {t.upper() for t in tickers}:
                asset = session.scalar(select(Asset).where(Asset.ticker == ticker))
                if asset is not None and not asset.cnpj and ticker in self._issuers:
                    _fill(asset, self._issuers[ticker])
            session.commit()


class StoredIssuers:
    """Looks up the tickers still without a CNPJ at B3 and stores the answer.

    Two clocks: `today` decides the once-a-day retry, `monotonic` the time
    budget. The budget keeps a first opening with many unknown tickers from
    hanging the report: the lookups that don't fit are left untouched, so
    the next opening continues where this one stopped.
    """

    def __init__(
        self,
        engine: Engine,
        fetch_issuer: Callable[[str, bool], Issuer | None],
        today: Callable[[], date] = date.today,
        monotonic: Callable[[], float] = time.monotonic,
        budget: timedelta = timedelta(seconds=5),
    ):
        self._engine = engine
        self._fetch_issuer = fetch_issuer
        self._today = today
        self._monotonic = monotonic
        self._budget = budget

    def ensure(self, tickers: Iterable[str]) -> None:
        today = self._today()
        started = self._monotonic()
        with Session(self._engine) as session:
            for ticker in dict.fromkeys(t.upper() for t in tickers):  # in order, once each
                asset = session.scalar(select(Asset).where(Asset.ticker == ticker))
                if asset is None or asset.cnpj or asset.asset_type is AssetType.BDR:
                    continue  # unknown, done, or not published by B3 (BDRs: typed by the user)
                if asset.cnpj_checked_on is not None and asset.cnpj_checked_on >= today:
                    continue
                if timedelta(seconds=self._monotonic() - started) >= self._budget:
                    break
                self._look_up(asset, today)
                session.commit()

    def _look_up(self, asset: Asset, today: date) -> None:
        try:
            issuer = self._fetch_issuer(asset.ticker, asset.asset_type in FUND_TYPES)
        except (SourceDownError, EventsUnavailableError) as e:
            # Down or unreadable: marked as checked all the same, so it is
            # retried tomorrow, not on every request.
            log.warning("Could not look up the CNPJ of %s: %s", asset.ticker, e)
            issuer = None
        if issuer is not None:
            _fill(asset, issuer)
        asset.cnpj_checked_on = today
