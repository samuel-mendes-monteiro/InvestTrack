"""Historical market data kept in the database: prices, Ibovespa, CDI, IPCA and Tesouro.

The first download for a year of trades is about 100 MB (one COTAHIST file
per month), so it must not run inside an HTTP request: the API starts it
in the background and answers with whatever is already stored. After that,
each day adds one small file.

What to download is decided by comparing the periods needed (from the
first trade until yesterday) with the periods recorded in history_loads:
- months already over: one monthly file;
- the current month: one daily file per weekday (today's is only published
  in the evening, so the history goes until yesterday);
- a weekday without a file is a holiday, recorded so it isn't asked again;
- Ibovespa, CDI and IPCA are refreshed once a day;
- the Tesouro Direto prices too, but only when asked for (`treasury=True`,
  for users with Tesouro): the file is ~15 MB with the whole history, so
  only days newer than the ones stored are inserted.
"""

import logging
import threading
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Protocol

from sqlalchemy import Engine, delete, func, insert, select
from sqlalchemy.orm import Session

from investtrack.core.treasury import Title
from investtrack.sources.history import (
    CotahistClient,
    HistoryUnavailableError,
    NotPublishedError,
    fetch_cdi,
    fetch_ibovespa_year,
    fetch_ipca,
)
from investtrack.sources.tesouro import TreasuryPriceRow, fetch_treasury_prices
from investtrack.storage.models import BenchmarkValue, DailyPrice, HistoryLoad, TreasuryPrice

log = logging.getLogger(__name__)

IBOV, CDI, IPCA, TESOURO = "IBOV", "CDI", "IPCA", "TESOURO"
TREASURY_CHUNK = 5000  # rows per INSERT: the first load is ~165 000
# After a failed Tesouro download, wait before trying again: the file is
# 15 MB, and every request of a user with Tesouro would otherwise refetch it.
TREASURY_RETRY = timedelta(minutes=20)
# The whole IPCA series since the Real stabilised is ~350 numbers: always
# downloading all of it is simpler than tracking which months are missing.
IPCA_SINCE = date(2000, 1, 1)


class MarketDataSource(Protocol):
    syncing: bool
    progress: float | None

    def is_synced(self, start: date, *, prices: bool = True, treasury: bool = False) -> bool: ...
    def sync(self, start: date, *, prices: bool = True, treasury: bool = False) -> None: ...
    def last_day(self) -> date: ...
    def load_closes_before(self, ticker: str, day: date) -> None: ...
    def tickers(self) -> list[str]: ...
    def closes(self, tickers: set[str], start: date) -> dict[str, dict[date, Decimal]]: ...
    def series(self, name: str, start: date) -> dict[date, Decimal]: ...
    def treasury_prices(
        self, titles: set[Title], start: date
    ) -> dict[Title, dict[date, Decimal]]: ...
    def treasury_quote(self, title: Title, day: date) -> TreasuryPriceRow | None: ...
    def treasury_history(self, title: Title, start: date) -> list[TreasuryPriceRow]: ...
    def treasury_titles(self, day: date) -> list[Title]: ...


def _months(start: date, end: date):
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def _weekdays(start: date, end: date):
    day = start
    while day <= end:
        if day.weekday() < 5:
            yield day
        day += timedelta(days=1)


def _month_end(year: int, month: int) -> date:
    next_month = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return next_month - timedelta(days=1)


def _day_period(day: date) -> str:
    return f"COTAHIST:D{day:%d%m%Y}"


class MarketData:
    def __init__(
        self,
        engine: Engine,
        cotahist: CotahistClient | None = None,
        fetch_ibovespa: Callable[[int], list[tuple[date, Decimal]]] = fetch_ibovespa_year,
        fetch_cdi_rates: Callable[[date, date], list[tuple[date, Decimal]]] = fetch_cdi,
        fetch_ipca_rates: Callable[[date, date], list[tuple[date, Decimal]]] = fetch_ipca,
        fetch_treasury: Callable[[date | None], list[TreasuryPriceRow]] = fetch_treasury_prices,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._engine = engine
        self._cotahist = cotahist or CotahistClient()
        self._fetch_ibovespa = fetch_ibovespa
        self._fetch_cdi = fetch_cdi_rates
        self._fetch_ipca = fetch_ipca_rates
        self._fetch_treasury = fetch_treasury
        # One clock for "today" and for load timestamps, so tests control both.
        self._clock = clock
        self._lock = threading.Lock()
        # The Tesouro file has its own lock: it must not wait minutes behind
        # B3's price files, which hold `_lock` for the whole sync.
        self._treasury_lock = threading.Lock()
        # A price asked for outside the history downloads its day during the
        # request, maybe while a sync runs: one writer at a time, so both never
        # insert the same (ticker, date).
        self._write_lock = threading.Lock()
        # Files loaded / files to load in the running sync. Plain ints written by
        # the sync thread and read by requests: each assignment is atomic.
        self._done = 0
        self._total = 0
        self._treasury_failed_at: datetime | None = None

    def _today(self) -> date:
        return _day(self._clock())

    @property
    def syncing(self) -> bool:
        return self._lock.locked()

    @property
    def progress(self) -> float | None:
        """Share of the running download already stored, 0 to 1; None when idle.

        It counts files, not bytes: a closed month weighs more than a day or a
        benchmark, so the bar moves unevenly, but it only ever moves forward.
        """
        if not self.syncing or not self._total:
            return None
        return self._done / self._total

    def last_day(self) -> date:
        return self._today() - timedelta(days=1)

    # --- what is missing -----------------------------------------------------

    def _loaded(self, session: Session) -> dict[str, datetime]:
        return {r.period: r.loaded_at for r in session.scalars(select(HistoryLoad))}

    def _missing_price_periods(self, loaded: dict[str, datetime], start: date) -> list[str]:
        last, today = self.last_day(), self._today()
        missing = []
        for year, month in _months(start, last):
            first = max(start, date(year, month, 1))
            days = [_day_period(d) for d in _weekdays(first, min(_month_end(year, month), last))]
            month_over = (year, month) < (today.year, today.month)
            if month_over and f"COTAHIST:M{month:02d}{year}" in loaded:
                continue
            if all(d in loaded for d in days):
                continue
            # A closed month is one big file; the current month goes day by day.
            missing += [f"COTAHIST:M{month:02d}{year}"] if month_over else days
        return [p for p in missing if p not in loaded]

    def _missing_benchmarks(
        self, loaded: dict[str, datetime], start: date, cdi_from: date | None
    ) -> list[str]:
        today = self._today()
        missing = []
        for year in range(start.year, today.year + 1):
            period = f"{IBOV}:{year}"
            fresh = period in loaded and (year < today.year or _day(loaded[period]) == today)
            if not fresh:
                missing.append(period)
        # Loaded today is not enough: it must also go back far enough. A week of
        # slack covers a start on a weekend or holiday, which has no rate.
        covers_start = cdi_from is not None and cdi_from <= start + timedelta(days=7)
        if CDI not in loaded or _day(loaded[CDI]) != today or not covers_start:
            missing.append(CDI)
        # IPCA comes out once a month, but checking daily costs one tiny request.
        if IPCA not in loaded or _day(loaded[IPCA]) != today:
            missing.append(IPCA)
        return missing

    def missing(self, start: date, *, prices: bool = True, treasury: bool = False) -> list[str]:
        """What to download, smallest first.

        The benchmarks are a few requests and fixed income needs only them;
        B3's prices can be hundreds of MB. Downloading them first would keep
        every CDB unknown until the last COTAHIST file arrives. `prices=False`
        is for fixed income alone, which has no use for share prices at all.
        """
        with Session(self._engine) as session:
            loaded = self._loaded(session)
            cdi_from = session.scalar(
                select(func.min(BenchmarkValue.date)).where(BenchmarkValue.series == CDI)
            )
        benchmarks = self._missing_benchmarks(loaded, start, cdi_from)
        failed = self._treasury_failed_at
        waiting = failed is not None and self._clock() - failed < TREASURY_RETRY
        stale = TESOURO not in loaded or _day(loaded[TESOURO]) != self._today()
        if treasury and stale and not waiting:
            benchmarks.append(TESOURO)
        return benchmarks + (self._missing_price_periods(loaded, start) if prices else [])

    def is_synced(self, start: date, *, prices: bool = True, treasury: bool = False) -> bool:
        return not self.missing(start, prices=prices, treasury=treasury)

    # --- downloading ---------------------------------------------------------

    def load_closes_before(self, ticker: str, day: date) -> None:
        """Download now the daily files up to `day`, until `ticker` has a close.

        For a price asked for outside the synced history: a day before the
        first operation, or one the background sync hasn't reached yet. It
        walks back a week at most (a weekend plus a holiday), one file of
        ~500 KB per weekday, and stops at the first that has the ticker. The
        files are recorded like the sync's, so nobody asks for them again.
        """
        self._walk_back(
            day, lambda d: any(c <= day for c in self.closes({ticker}, d).get(ticker, {}))
        )

    def tickers(self) -> list[str]:
        """Every spot-market ticker traded on the latest day stored, sorted.

        For the ticker field's suggestions: B3's own list, downloaded with
        the prices anyway. If nothing from the last week is stored (a new
        database, or a sync that never ran), the latest daily file is
        downloaded first; with B3 down, the list is empty.
        """
        newest = self._newest_day()
        if newest is None or newest < self.last_day() - timedelta(days=7):
            self._walk_back(self.last_day(), lambda d: self._newest_day() == d)
            newest = self._newest_day()
        if newest is None:
            return []
        stmt = select(DailyPrice.ticker).where(DailyPrice.date == newest)
        with Session(self._engine) as session:
            return list(session.scalars(stmt.order_by(DailyPrice.ticker)))

    def _newest_day(self) -> date | None:
        with Session(self._engine) as session:
            return session.scalar(select(func.max(DailyPrice.date)))

    def _walk_back(self, day: date, found: Callable[[date], bool]) -> None:
        """Load the daily files from `day` back a week, until `found(day)`.

        Days already stored (alone or in their month's file) aren't asked for
        again, but still count. Today is skipped: its file comes out at night.
        """
        with Session(self._engine) as session:
            loaded = self._loaded(session)
        week = list(_weekdays(day - timedelta(days=7), min(day, self.last_day())))
        for d in reversed(week):
            stored = _day_period(d) in loaded or f"COTAHIST:M{d.month:02d}{d.year}" in loaded
            if not stored:
                try:
                    self._load(_day_period(d), d)
                except HistoryUnavailableError as e:
                    log.warning("Could not load %s: %s", _day_period(d), e)
                    return  # B3 is down or slow: the user types the value instead
            if found(d):
                return

    def sync(self, start: date, *, prices: bool = True, treasury: bool = False) -> None:
        """Download what is missing. Each part already being downloaded is skipped:
        the benchmarks and prices under `_lock`, the Tesouro file under its own."""
        if self._lock.acquire(blocking=False):
            try:
                todo = self.missing(start, prices=prices)
                self._done, self._total = 0, len(todo)
                for period in todo:
                    try:
                        self._load(period, start)
                    except HistoryUnavailableError as e:
                        log.warning("Could not load %s: %s", period, e)
                    self._done += 1  # a failed file is done too: it waits for the next sync
            finally:
                self._done = self._total = 0
                self._lock.release()
        if treasury:
            self._sync_treasury(start)

    def _sync_treasury(self, start: date) -> None:
        if not self._treasury_lock.acquire(blocking=False):
            return
        try:
            if TESOURO in self.missing(start, prices=False, treasury=True):
                self._load(TESOURO, start)
        except HistoryUnavailableError as e:
            log.warning("Could not load %s: %s", TESOURO, e)
            self._treasury_failed_at = self._clock()
        finally:
            self._treasury_lock.release()

    def _load(self, period: str, start: date) -> None:
        kind, _, key = period.partition(":")
        if kind == "COTAHIST" and key.startswith("M"):
            month, year = int(key[1:3]), int(key[3:])
            try:
                rows = self._cotahist.fetch_month(year, month)
            except NotPublishedError:
                # Monthly files appear a few days after the month ends: use daily ones.
                first = max(start, date(year, month, 1))
                for day in _weekdays(first, _month_end(year, month)):
                    self._load(_day_period(day), start)
                return
            self._save_prices(rows, date(year, month, 1), _month_end(year, month), period)
        elif kind == "COTAHIST":
            day = datetime.strptime(key[1:], "%d%m%Y").date()
            try:
                rows = self._cotahist.fetch_day(day)
            except NotPublishedError:
                if day >= self._today():
                    return  # not published yet: try again later
                rows = []  # a holiday
            self._save_prices(rows, day, day, period)
        elif kind == IBOV:
            year = int(key)
            self._save_series(IBOV, self._fetch_ibovespa(year), period)
        elif kind == CDI:
            # From the newest rate stored when that is before `start`: a sync
            # from a recent start (the Tesouro form asks for today) would
            # otherwise mark the CDI loaded and leave the days between missing.
            with Session(self._engine) as session:
                newest = session.scalar(
                    select(func.max(BenchmarkValue.date)).where(BenchmarkValue.series == CDI)
                )
            first = start if newest is None else min(start, newest)
            self._save_series(CDI, self._fetch_cdi(first, self._today()), period)
        elif kind == IPCA:
            self._save_series(IPCA, self._fetch_ipca(IPCA_SINCE, self._today()), period)
        elif kind == TESOURO:
            with Session(self._engine) as session:
                newest = session.scalar(select(func.max(TreasuryPrice.date)))
            self._save_treasury(self._fetch_treasury(newest), newest)

    def _save_prices(self, rows, first: date, last: date, period: str) -> None:
        with self._write_lock, Session(self._engine) as session:
            session.execute(delete(DailyPrice).where(DailyPrice.date.between(first, last)))
            if rows:
                session.execute(
                    insert(DailyPrice),
                    [{"ticker": t, "date": d, "close": c} for t, d, c in rows],
                )
            session.merge(HistoryLoad(period=period, loaded_at=self._clock()))
            session.commit()
        log.info("Loaded %s (%d prices)", period, len(rows))

    def _save_series(self, name: str, values: list[tuple[date, Decimal]], period: str) -> None:
        with Session(self._engine) as session:
            if values:
                first, last = values[0][0], values[-1][0]
                session.execute(
                    delete(BenchmarkValue).where(
                        BenchmarkValue.series == name, BenchmarkValue.date.between(first, last)
                    )
                )
                session.execute(
                    insert(BenchmarkValue),
                    [{"series": name, "date": d, "value": v} for d, v in values],
                )
            session.merge(HistoryLoad(period=period, loaded_at=self._clock()))
            session.commit()

    def _save_treasury(self, rows: list[TreasuryPriceRow], newest: date | None) -> None:
        """Insert the days newer than the newest stored: the file always has them all.
        Under `_write_lock`: a price sync may be writing at the same time, and
        SQLite takes one writer at a time."""
        with self._write_lock, Session(self._engine) as session:
            new = [
                {
                    "kind": r.title.kind,
                    "maturity": r.title.maturity,
                    "date": r.day,
                    "rate_buy": r.rate_buy,
                    "rate_sell": r.rate_sell,
                    "pu_buy": r.pu_buy,
                    "pu_sell": r.pu_sell,
                }
                for r in rows
                if newest is None or r.day > newest
            ]
            for i in range(0, len(new), TREASURY_CHUNK):
                session.execute(insert(TreasuryPrice), new[i : i + TREASURY_CHUNK])
            session.merge(HistoryLoad(period=TESOURO, loaded_at=self._clock()))
            session.commit()
        log.info("Loaded %s (%d new prices)", TESOURO, len(new))

    # --- reading -------------------------------------------------------------

    def closes(self, tickers: set[str], start: date) -> dict[str, dict[date, Decimal]]:
        result: dict[str, dict[date, Decimal]] = defaultdict(dict)
        with Session(self._engine) as session:
            rows = session.execute(
                select(DailyPrice.ticker, DailyPrice.date, DailyPrice.close).where(
                    DailyPrice.ticker.in_(tickers), DailyPrice.date >= start
                )
            )
            for ticker, day, close in rows:
                result[ticker][day] = close
        return dict(result)

    def series(self, name: str, start: date) -> dict[date, Decimal]:
        with Session(self._engine) as session:
            rows = session.execute(
                select(BenchmarkValue.date, BenchmarkValue.value).where(
                    BenchmarkValue.series == name, BenchmarkValue.date >= start
                )
            )
            return dict(rows.all())

    def treasury_prices(self, titles: set[Title], start: date) -> dict[Title, dict[date, Decimal]]:
        result: dict[Title, dict[date, Decimal]] = defaultdict(dict)
        kinds = {t.kind for t in titles}
        with Session(self._engine) as session:
            rows = session.execute(
                select(
                    TreasuryPrice.kind, TreasuryPrice.maturity, TreasuryPrice.date,
                    TreasuryPrice.pu_sell,
                ).where(
                    TreasuryPrice.kind.in_(kinds),
                    TreasuryPrice.date >= start,
                    TreasuryPrice.pu_sell.is_not(None),
                )
            )  # fmt: skip
            for kind, maturity, day, price in rows:
                title = Title(kind, maturity)
                if title in titles:
                    result[title][day] = price
        return dict(result)

    def treasury_history(self, title: Title, start: date) -> list[TreasuryPriceRow]:
        """One title's prices from `start`, oldest first (days with a buy-back price)."""
        with Session(self._engine) as session:
            rows = session.scalars(
                select(TreasuryPrice)
                .where(
                    TreasuryPrice.kind == title.kind,
                    TreasuryPrice.maturity == title.maturity,
                    TreasuryPrice.date >= start,
                    TreasuryPrice.pu_sell.is_not(None),
                )
                .order_by(TreasuryPrice.date)
            )
            return [_row(r) for r in rows]

    def treasury_quote(self, title: Title, day: date) -> TreasuryPriceRow | None:
        with Session(self._engine) as session:
            row = session.scalars(
                select(TreasuryPrice)
                .where(
                    TreasuryPrice.kind == title.kind,
                    TreasuryPrice.maturity == title.maturity,
                    TreasuryPrice.date <= day,
                )
                .order_by(TreasuryPrice.date.desc())
                .limit(1)
            ).first()
            return _row(row) if row else None

    def treasury_titles(self, day: date) -> list[Title]:
        """Titles on sale on the newest day with prices on or before `day`."""
        with Session(self._engine) as session:
            newest = session.scalar(
                select(func.max(TreasuryPrice.date)).where(TreasuryPrice.date <= day)
            )
            if newest is None:
                return []
            rows = session.execute(
                select(TreasuryPrice.kind, TreasuryPrice.maturity).where(
                    TreasuryPrice.date == newest, TreasuryPrice.pu_buy.is_not(None)
                )
            )
            return sorted(Title(k, m) for k, m in rows)


def _row(row: TreasuryPrice) -> TreasuryPriceRow:
    return TreasuryPriceRow(
        Title(row.kind, row.maturity),
        row.date,
        row.rate_buy,
        row.rate_sell,
        row.pu_buy,
        row.pu_sell,
    )


def _day(value: datetime) -> date:
    """Day of a timestamp in local time (SQLite drops the timezone: it is UTC)."""
    aware = value if value.tzinfo else value.replace(tzinfo=UTC)
    return aware.astimezone().date()


class StaticMarketData:
    """Fixed history (tests, offline demos): always synced, never downloads."""

    syncing = False
    progress = None

    def __init__(
        self,
        closes: dict[str, dict[date, Decimal]] | None = None,
        series: dict[str, dict[date, Decimal]] | None = None,
        last_day: date | None = None,
        treasury: dict[Title, dict[date, TreasuryPriceRow]] | None = None,
    ):
        self._closes = closes or {}
        self._series = series or {}
        self._treasury = treasury or {}
        self._last_day = last_day or date.today() - timedelta(days=1)

    def is_synced(self, start: date, *, prices: bool = True, treasury: bool = False) -> bool:
        return True

    def sync(self, start: date, *, prices: bool = True, treasury: bool = False) -> None:
        pass

    def last_day(self) -> date:
        return self._last_day

    def load_closes_before(self, ticker: str, day: date) -> None:
        pass

    def tickers(self) -> list[str]:
        return sorted(self._closes)

    def closes(self, tickers: set[str], start: date) -> dict[str, dict[date, Decimal]]:
        return {
            t: {d: v for d, v in by_day.items() if d >= start}
            for t, by_day in self._closes.items()
            if t in tickers
        }

    def series(self, name: str, start: date) -> dict[date, Decimal]:
        return {d: v for d, v in self._series.get(name, {}).items() if d >= start}

    def treasury_prices(self, titles: set[Title], start: date) -> dict[Title, dict[date, Decimal]]:
        result = {
            t: {d: r.pu_sell for d, r in rows.items() if d >= start and r.pu_sell is not None}
            for t, rows in self._treasury.items()
            if t in titles
        }
        return {t: by_day for t, by_day in result.items() if by_day}

    def treasury_history(self, title: Title, start: date) -> list[TreasuryPriceRow]:
        rows = self._treasury.get(title, {})
        return [rows[d] for d in sorted(rows) if d >= start and rows[d].pu_sell is not None]

    def treasury_quote(self, title: Title, day: date) -> TreasuryPriceRow | None:
        days = [d for d in self._treasury.get(title, {}) if d <= day]
        return self._treasury[title][max(days)] if days else None

    def treasury_titles(self, day: date) -> list[Title]:
        days = [d for rows in self._treasury.values() for d in rows if d <= day]
        if not days:
            return []
        newest = max(days)
        return sorted(
            t for t, rows in self._treasury.items() if newest in rows and rows[newest].pu_buy
        )
