"""MarketData tests: what gets downloaded, and when. All sources are fakes."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest

from investtrack.core.treasury import Title, TitleKind
from investtrack.sources.history import HistoryUnavailableError, NotPublishedError
from investtrack.sources.tesouro import TreasuryPriceRow
from investtrack.storage.db import init_db
from investtrack.storage.market_data import CDI, IBOV, TESOURO, MarketData, StaticMarketData
from tests.conftest import fresh_engine

TODAY = date(2026, 11, 14)  # a Saturday


@pytest.fixture
def engine():
    e = fresh_engine()
    init_db(e)
    yield e
    e.dispose()


def fake_cotahist(missing_months=(), holidays=()):
    client = Mock()

    def month(year, m):
        if (year, m) in missing_months:
            raise NotPublishedError("not yet")
        return [("PETR4", date(year, m, 2), Decimal("30"))]

    def day(d):
        if d in holidays:
            raise NotPublishedError("holiday")
        return [("PETR4", d, Decimal("31")), ("VALE3", d, Decimal("60"))]

    client.fetch_month.side_effect = month
    client.fetch_day.side_effect = day
    return client


SELIC = Title(TitleKind.SELIC, date(2029, 3, 1))
IPCA35 = Title(TitleKind.IPCA, date(2035, 5, 15))


def treasury_row(title, day, pu_sell, pu_buy=None, rate_buy=None):
    return TreasuryPriceRow(title, day, rate_buy, None, pu_buy, pu_sell)


TREASURY_ROWS = [
    treasury_row(SELIC, date(2026, 11, 12), Decimal("17000"), Decimal("17010"), Decimal("0.05")),
    treasury_row(SELIC, date(2026, 11, 13), Decimal("17005"), Decimal("17015"), Decimal("0.06")),
    treasury_row(IPCA35, date(2026, 11, 12), Decimal("2500"), Decimal("2520"), Decimal("7.4")),
    # no longer on sale: only bought back
    treasury_row(IPCA35, date(2026, 11, 13), Decimal("2501")),
]


def market(engine, cotahist, today=TODAY, treasury=None):
    # Noon UTC: the same calendar day in Brazil and on a UTC machine (CI).
    noon = datetime(today.year, today.month, today.day, 15, tzinfo=UTC)
    return MarketData(
        engine,
        cotahist=cotahist,
        fetch_ibovespa=Mock(return_value=[(date(2026, 9, 30), Decimal("170000"))]),
        fetch_cdi_rates=Mock(return_value=[(date(2026, 10, 1), Decimal("0.05"))]),
        fetch_ipca_rates=Mock(return_value=[(date(2026, 10, 1), Decimal("0.14"))]),
        fetch_treasury=treasury or Mock(return_value=list(TREASURY_ROWS)),
        clock=lambda: noon,
    )


def test_closed_months_by_file_current_month_by_day(engine):
    november = [2, 3, 4, 5, 6, 9, 10, 11, 12, 13]  # weekdays until Friday 13
    assert market(engine, fake_cotahist()).missing(date(2026, 9, 15)) == [
        "IBOV:2026",  # the benchmarks first: a few small requests
        "CDI",
        "IPCA",
        "COTAHIST:M092026",
        "COTAHIST:M102026",
        *[f"COTAHIST:D{d:02d}112026" for d in november],
    ]


def test_fixed_income_alone_downloads_no_prices(engine):
    cotahist = fake_cotahist()
    m = market(engine, cotahist)
    m.sync(date(2026, 10, 1), prices=False)
    assert m.is_synced(date(2026, 10, 1), prices=False)
    cotahist.fetch_month.assert_not_called()
    cotahist.fetch_day.assert_not_called()
    assert not m.is_synced(date(2026, 10, 1))  # the prices are still missing


def test_sync_downloads_everything_once(engine):
    cotahist = fake_cotahist()
    m = market(engine, cotahist)
    m.sync(date(2026, 10, 20))
    assert m.is_synced(date(2026, 10, 20))
    assert cotahist.fetch_month.call_count == 1  # October
    assert cotahist.fetch_day.call_count == 10  # weekdays of November until Friday 13

    m.sync(date(2026, 10, 20))
    assert cotahist.fetch_month.call_count == 1
    assert cotahist.fetch_day.call_count == 10


def test_stored_prices_and_series(engine):
    m = market(engine, fake_cotahist())
    m.sync(date(2026, 11, 12))
    assert m.closes({"PETR4"}, date(2026, 11, 1)) == {
        "PETR4": {date(2026, 11, 12): Decimal("31"), date(2026, 11, 13): Decimal("31")}
    }
    assert m.series(IBOV, date(2026, 1, 1)) == {date(2026, 9, 30): Decimal("170000")}
    assert m.series(CDI, date(2026, 1, 1)) == {date(2026, 10, 1): Decimal("0.05")}
    assert m.last_day() == date(2026, 11, 13)


def test_holiday_is_recorded_and_not_asked_again(engine):
    holiday = date(2026, 11, 2)
    cotahist = fake_cotahist(holidays={holiday})
    m = market(engine, cotahist)
    m.sync(date(2026, 11, 2))
    assert "COTAHIST:D02112026" not in m.missing(date(2026, 11, 2))
    assert date(2026, 11, 2) not in m.closes({"PETR4"}, date(2026, 11, 1))["PETR4"]


def test_month_not_published_yet_falls_back_to_daily_files(engine):
    cotahist = fake_cotahist(missing_months={(2026, 10)})
    m = market(engine, cotahist, today=date(2026, 11, 3))
    m.sync(date(2026, 10, 28))
    days = {c.args[0] for c in cotahist.fetch_day.call_args_list}
    assert {date(2026, 10, 28), date(2026, 10, 29), date(2026, 10, 30)} <= days
    assert m.is_synced(date(2026, 10, 28))


def test_today_is_never_requested(engine):
    cotahist = fake_cotahist()
    m = market(engine, cotahist, today=date(2026, 11, 13))
    m.sync(date(2026, 11, 12))
    assert [c.args[0] for c in cotahist.fetch_day.call_args_list] == [date(2026, 11, 12)]


def test_benchmarks_of_the_current_year_are_refreshed_daily(engine):
    m = market(engine, fake_cotahist())
    m.sync(date(2026, 11, 12))
    assert m.is_synced(date(2026, 11, 12))
    tomorrow = market(engine, fake_cotahist(), today=date(2026, 11, 15))
    assert tomorrow.missing(date(2026, 11, 12)) == ["IBOV:2026", "CDI", "IPCA"]


def test_failed_download_is_retried_later(engine):
    cotahist = fake_cotahist()
    cotahist.fetch_day.side_effect = HistoryUnavailableError("timeout")
    m = market(engine, cotahist)
    m.sync(date(2026, 11, 12))  # logs, doesn't raise
    assert "COTAHIST:D12112026" in m.missing(date(2026, 11, 12))


def test_sync_running_is_not_started_twice(engine):
    m = market(engine, fake_cotahist())
    m._lock.acquire()
    try:
        assert m.syncing
        m.sync(date(2026, 11, 12))  # returns at once
        assert not m.is_synced(date(2026, 11, 12))
    finally:
        m._lock.release()


def test_cdi_is_fetched_again_when_the_start_moves_back(engine):
    m = market(engine, fake_cotahist())
    m.sync(date(2026, 10, 1))  # the fake CDI starts on Oct 1
    assert "CDI" not in m.missing(date(2026, 10, 1))
    assert "CDI" in m.missing(date(2025, 6, 2))  # loaded today, but not that far back


def test_cdi_refresh_with_a_later_start_leaves_no_gap(engine):
    # The Tesouro form asks for today's titles: a sync from today must still
    # fetch the CDI from the newest rate stored, or the days between go missing
    # for every user until the next day (and the CDI looks loaded meanwhile).
    market(engine, fake_cotahist()).sync(date(2026, 10, 1), prices=False)  # CDI until Oct 1
    later = market(engine, fake_cotahist(), today=date(2026, 11, 17))
    later.sync(date(2026, 11, 17), prices=False)
    later._fetch_cdi.assert_called_once_with(date(2026, 10, 1), date(2026, 11, 17))


def test_ipca_is_downloaded_whole_and_stored(engine):
    m = market(engine, fake_cotahist())
    m.sync(date(2026, 11, 12))
    m._fetch_ipca.assert_called_once_with(date(2000, 1, 1), TODAY)
    assert m.series("IPCA", date(2026, 1, 1)) == {date(2026, 10, 1): Decimal("0.14")}


def test_progress_counts_the_files_loaded(engine):
    seen = []
    cotahist = fake_cotahist()
    m = market(engine, cotahist)
    day = cotahist.fetch_day.side_effect

    def record(d):
        seen.append(m.progress)
        return day(d)

    cotahist.fetch_day.side_effect = record
    assert m.progress is None  # nothing downloading
    m.sync(date(2026, 11, 12))  # IBOV, CDI, IPCA, then Nov 12 and 13
    assert seen == [3 / 5, 4 / 5]
    assert m.progress is None


def test_closes_before_a_day_outside_the_history_are_fetched_on_demand(engine):
    # Asked for Friday 2022-02-04, years before any sync: its daily file is enough.
    cotahist = fake_cotahist()
    m = market(engine, cotahist)
    m.load_closes_before("PETR4", date(2022, 2, 4))
    assert [c.args[0] for c in cotahist.fetch_day.call_args_list] == [date(2022, 2, 4)]
    assert m.closes({"PETR4"}, date(2022, 2, 1)) == {"PETR4": {date(2022, 2, 4): Decimal("31")}}

    m.load_closes_before("VALE3", date(2022, 2, 4))  # same day, already stored
    assert cotahist.fetch_day.call_count == 1


def test_on_demand_closes_walk_back_over_a_weekend_and_holiday(engine):
    holiday = date(2022, 2, 28)  # a Monday (Carnival)
    cotahist = fake_cotahist(holidays={holiday})
    m = market(engine, cotahist)
    m.load_closes_before("PETR4", holiday)
    assert [c.args[0] for c in cotahist.fetch_day.call_args_list] == [holiday, date(2022, 2, 25)]
    assert m.closes({"PETR4"}, date(2022, 2, 21)) == {"PETR4": {date(2022, 2, 25): Decimal("31")}}


def test_on_demand_closes_stop_after_a_week_for_an_unknown_ticker(engine):
    cotahist = fake_cotahist()
    m = market(engine, cotahist)
    m.load_closes_before("XPTO3", date(2022, 2, 4))
    assert cotahist.fetch_day.call_count == 6  # the weekdays from Friday 28 to Friday 4

    m.load_closes_before("XPTO3", date(2022, 2, 4))  # all recorded: nothing asked again
    assert cotahist.fetch_day.call_count == 6


def test_on_demand_closes_never_ask_for_today(engine):
    cotahist = fake_cotahist()
    m = market(engine, cotahist, today=date(2026, 11, 13))
    m.load_closes_before("PETR4", date(2026, 11, 13))
    assert [c.args[0] for c in cotahist.fetch_day.call_args_list] == [date(2026, 11, 12)]


def test_on_demand_closes_give_up_when_b3_fails(engine):
    cotahist = fake_cotahist()
    cotahist.fetch_day.side_effect = HistoryUnavailableError("down")
    m = market(engine, cotahist)
    m.load_closes_before("PETR4", date(2022, 2, 4))  # no exception
    assert m.closes({"PETR4"}, date(2022, 1, 1)) == {}

    cotahist.fetch_day.side_effect = fake_cotahist().fetch_day.side_effect
    m.load_closes_before("PETR4", date(2022, 2, 4))  # not recorded: asked again
    assert m.closes({"PETR4"}, date(2022, 1, 1)) == {"PETR4": {date(2022, 2, 4): Decimal("31")}}


def test_tickers_are_the_ones_traded_on_the_last_stored_day(engine):
    cotahist = fake_cotahist()
    m = market(engine, cotahist)
    m.load_closes_before("PETR4", date(2026, 11, 12))
    calls = cotahist.fetch_day.call_count
    assert m.tickers() == ["PETR4", "VALE3"]
    assert cotahist.fetch_day.call_count == calls  # a recent day is stored: nothing downloaded


def test_tickers_download_the_latest_day_when_nothing_recent_is_stored(engine):
    cotahist = fake_cotahist(holidays={date(2026, 11, 13)})
    m = market(engine, cotahist)  # today is Saturday 14
    m.load_closes_before("PETR4", date(2022, 2, 4))  # only an old day stored
    cotahist.fetch_day.reset_mock()
    assert m.tickers() == ["PETR4", "VALE3"]
    # Friday was a holiday: Thursday's file is the latest with trades.
    asked = [c.args[0] for c in cotahist.fetch_day.call_args_list]
    assert asked == [date(2026, 11, 13), date(2026, 11, 12)]


def test_tickers_are_empty_when_b3_is_down(engine):
    cotahist = fake_cotahist()
    cotahist.fetch_day.side_effect = HistoryUnavailableError("down")
    assert market(engine, cotahist).tickers() == []


# --- Tesouro Direto -----------------------------------------------------------


def test_treasury_prices_are_loaded_once_a_day(engine):
    m = market(engine, fake_cotahist())
    assert TESOURO in m.missing(date(2026, 11, 12), prices=False, treasury=True)
    m.sync(date(2026, 11, 12), prices=False, treasury=True)
    m.sync(date(2026, 11, 12), prices=False, treasury=True)
    m._fetch_treasury.assert_called_once_with(None)
    assert TESOURO not in m.missing(date(2026, 11, 12), prices=False, treasury=True)
    assert m.treasury_prices({SELIC}, date(2026, 1, 1)) == {
        SELIC: {date(2026, 11, 12): Decimal("17000"), date(2026, 11, 13): Decimal("17005")}
    }
    assert m.treasury_prices({SELIC}, date(2026, 11, 13)) == {
        SELIC: {date(2026, 11, 13): Decimal("17005")}
    }


def test_treasury_reload_inserts_only_new_days(engine):
    market(engine, fake_cotahist()).sync(date(2026, 11, 12), prices=False, treasury=True)
    newer = treasury_row(SELIC, date(2026, 11, 16), Decimal("17020"))
    later = market(
        engine,
        fake_cotahist(),
        today=date(2026, 11, 17),
        treasury=Mock(return_value=[*TREASURY_ROWS, newer]),
    )
    later.sync(date(2026, 11, 12), prices=False, treasury=True)
    later._fetch_treasury.assert_called_once_with(date(2026, 11, 13))  # newest stored
    prices = later.treasury_prices({SELIC, IPCA35}, date(2026, 1, 1))
    assert len(prices[SELIC]) == 3 and len(prices[IPCA35]) == 2


def test_treasury_failure_does_not_stop_other_downloads(engine):
    failing = Mock(side_effect=HistoryUnavailableError("down"))
    m = market(engine, fake_cotahist(), treasury=failing)
    m.sync(date(2026, 10, 1), prices=False, treasury=True)
    assert m.series(CDI, date(2026, 10, 1)) == {date(2026, 10, 1): Decimal("0.05")}
    assert TESOURO not in m.missing(date(2026, 10, 1), prices=False, treasury=True)


def test_treasury_failure_waits_before_trying_again(engine):
    # A slow or failing Tesouro site must not be fetched on every request.
    now = [datetime(2026, 11, 13, 15, tzinfo=UTC)]
    m = market(engine, fake_cotahist(), treasury=Mock(side_effect=HistoryUnavailableError("down")))
    m._clock = lambda: now[0]
    m.sync(date(2026, 10, 1), prices=False, treasury=True)
    assert TESOURO not in m.missing(date(2026, 10, 1), prices=False, treasury=True)
    now[0] += timedelta(minutes=30)
    assert TESOURO in m.missing(date(2026, 10, 1), prices=False, treasury=True)


def test_treasury_titles_on_a_day(engine):
    m = market(engine, fake_cotahist())
    m.sync(date(2026, 11, 12), prices=False, treasury=True)
    # On the 13th only the Selic is on sale; a Sunday uses the Friday before.
    assert m.treasury_titles(date(2026, 11, 15)) == [SELIC]
    assert m.treasury_titles(date(2026, 11, 12)) == [
        IPCA35,
        SELIC,
    ]  # sorted: by kind, then maturity
    assert m.treasury_titles(date(2026, 1, 1)) == []


def test_treasury_history_of_one_title(engine):
    m = market(engine, fake_cotahist())
    m.sync(date(2026, 11, 12), prices=False, treasury=True)
    history = m.treasury_history(SELIC, date(2026, 11, 13))
    assert [(r.day, r.pu_sell) for r in history] == [(date(2026, 11, 13), Decimal("17005"))]
    assert [r.day for r in m.treasury_history(SELIC, date(2026, 1, 1))] == [
        date(2026, 11, 12),
        date(2026, 11, 13),
    ]


def test_treasury_quote_uses_last_day_before(engine):
    m = market(engine, fake_cotahist())
    m.sync(date(2026, 11, 12), prices=False, treasury=True)
    quote = m.treasury_quote(SELIC, date(2026, 11, 15))
    assert quote.day == date(2026, 11, 13) and quote.pu_buy == Decimal("17015")
    assert quote.rate_buy == Decimal("0.06")
    assert m.treasury_quote(SELIC, date(2026, 1, 1)) is None


def test_static_market_data_serves_treasury():
    row = treasury_row(SELIC, date(2026, 11, 12), Decimal("17000"), Decimal("17010"))
    m = StaticMarketData(treasury={SELIC: {row.day: row}})
    assert m.treasury_prices({SELIC}, date(2026, 1, 1)) == {SELIC: {row.day: Decimal("17000")}}
    assert m.treasury_quote(SELIC, date(2026, 11, 13)) == row
    assert m.treasury_titles(date(2026, 11, 13)) == [SELIC]


def test_treasury_prices_are_downloaded_only_when_asked(engine):
    m = market(engine, fake_cotahist())
    assert TESOURO not in m.missing(date(2026, 10, 1), prices=False)
    m.sync(date(2026, 10, 1), prices=False)
    m._fetch_treasury.assert_not_called()


def test_treasury_is_not_held_up_by_a_running_price_sync(engine):
    # B3's price files can take minutes; the Tesouro file must not wait for them.
    m = market(engine, fake_cotahist())
    m._lock.acquire()  # a price sync is running
    try:
        m.sync(date(2026, 11, 12), prices=False, treasury=True)
    finally:
        m._lock.release()
    m._fetch_treasury.assert_called_once_with(None)
    assert TESOURO not in m.missing(date(2026, 11, 12), prices=False, treasury=True)


def test_treasury_sync_running_is_not_started_twice(engine):
    m = market(engine, fake_cotahist())
    m._treasury_lock.acquire()
    try:
        m.sync(date(2026, 11, 12), prices=False, treasury=True)  # returns at once
    finally:
        m._treasury_lock.release()
    m._fetch_treasury.assert_not_called()
