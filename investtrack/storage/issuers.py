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


# The size of `assets.name`: B3's legal names can be longer, and Postgres
# refuses a value that doesn't fit.
MAX_NAME = Asset.__table__.c.name.type.length


def _assets(session: Session, tickers: Iterable[str]) -> dict[str, Asset]:
    """The known assets among `tickers`, in their order, in one query: each
    query is a round trip to the hosted database."""
    wanted = list(dict.fromkeys(t.upper() for t in tickers))
    found = {a.ticker: a for a in session.scalars(select(Asset).where(Asset.ticker.in_(wanted)))}
    return {t: found[t] for t in wanted if t in found}


def _fill(asset: Asset, issuer: Issuer) -> None:
    asset.cnpj = issuer.cnpj
    if not asset.name and issuer.name:
        asset.name = issuer.name[:MAX_NAME]


class StaticIssuers:
    """Writes fixed answers into `assets`; for tests."""

    def __init__(self, issuers: Mapping[str, Issuer], engine: Engine):
        self._issuers = {t.upper(): i for t, i in issuers.items()}
        self._engine = engine

    def ensure(self, tickers: Iterable[str]) -> None:
        with Session(self._engine) as session:
            assets = _assets(session, tickers)
            for ticker, asset in assets.items():
                if not asset.cnpj and ticker in self._issuers:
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
            assets = _assets(session, tickers)
            for asset in assets.values():  # in the order given
                if asset.cnpj or asset.asset_type is AssetType.BDR:
                    continue  # unknown, done, or not published by B3 (BDRs: typed by the user)
                if asset.cnpj_checked_on is not None and asset.cnpj_checked_on >= today:
                    continue
                if timedelta(seconds=self._monotonic() - started) >= self._budget:
                    break
                if not self._look_up(session, asset, today):
                    break

    def _look_up(self, session: Session, asset: Asset, today: date) -> bool:
        """Ask B3 and store the answer; False when B3 is down.

        Whatever goes wrong, the ticker is marked as checked, so it is
        retried tomorrow, not on every request, and the report still opens.
        B3 down stops the round: each further lookup would likely wait for
        its own timeout, and the next opening continues from here.
        """
        ticker = asset.ticker
        try:
            issuer = self._fetch_issuer(ticker, asset.asset_type in FUND_TYPES)
            if issuer is not None:
                _fill(asset, issuer)
            asset.cnpj_checked_on = today
            session.commit()
            return True
        except SourceDownError as e:
            log.warning("B3 is down, CNPJ lookups stop at %s: %s", ticker, e)
            up = False
        except EventsUnavailableError as e:
            log.warning("Could not look up the CNPJ of %s: %s", ticker, e)
            up = True
        except Exception:  # a bug or a value the database refuses: never the report's failure
            log.exception("Unexpected error looking up the CNPJ of %s", ticker)
            up = True
        session.rollback()  # drops a half-written answer; `asset` is reloaded on next access
        asset.cnpj_checked_on = today
        session.commit()
        return up
