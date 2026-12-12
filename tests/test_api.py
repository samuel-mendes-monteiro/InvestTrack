import re
from contextlib import ExitStack, contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import event as sa_event
from sqlalchemy import text
from sqlalchemy.orm import Session

from investtrack.api import create_app
from investtrack.api.deps import SESSION_COOKIE, get_today
from investtrack.core.cnpj import Issuer
from investtrack.core.income import IncomeEvent, IncomeType
from investtrack.core.portfolio import StockEvent, StockEventType
from investtrack.core.tax import OpeningBalance, TaxClass
from investtrack.sources.b3 import SourceDownError
from investtrack.sources.email import Email, EmailUnavailableError
from investtrack.storage import repository
from investtrack.storage.events import StaticEvents
from investtrack.storage.issuers import StaticIssuers, StoredIssuers
from investtrack.storage.market_data import StaticMarketData
from investtrack.storage.models import EventSync
from investtrack.storage.prices import StaticPriceProvider
from tests.conftest import fresh_engine
from tests.test_b3_statement import statement, trade


class FakeMailer:
    """Keeps the messages instead of sending them."""

    def __init__(self):
        self.sent: list[Email] = []

    def send(self, email: Email) -> None:
        self.sent.append(email)


PRICES = StaticPriceProvider({"PETR4": Decimal("38"), "HGLG11": Decimal("160")})


# Real Argon2id with the cheapest parameters: logging in stays fast.
FAST_HASHER = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


def log_in(c: TestClient, email: str = "ana@example.com", password: str = "long enough"):
    c.post("/auth/register", json={"email": email, "password": password})
    c.post("/auth/login", json={"email": email, "password": password})  # sets the cookie
    return c


@contextmanager
def api_client(**overrides):
    """An API with test doubles everywhere (no network), already logged in.

    In-memory database, fixed prices, no corporate events, fixed history,
    no CNPJs. Each test overrides only what it is about; `issuers_for` builds
    the issuer source from the app's engine (StaticIssuers writes into it).
    """
    make_issuers = overrides.pop("issuers_for", lambda engine: StaticIssuers({}, engine))
    own_engine = "engine" not in overrides
    settings = {
        "engine": fresh_engine() if own_engine else None,
        "price_provider": PRICES,
        "events": StaticEvents(),
        "market_data": StaticMarketData(),
        "password_hasher": FAST_HASHER,
        "mailer": FakeMailer(),
        "public_url": "https://investtrack.example",
    }
    settings.update(overrides)
    settings.setdefault("issuers", make_issuers(settings["engine"]))
    try:
        # "with" runs the lifespan; the base URL lets tests write "/health" for "/api/health".
        with TestClient(create_app(**settings), base_url="http://testserver/api") as c:
            yield log_in(c)
    finally:
        if own_engine:  # whoever creates an engine closes it
            settings["engine"].dispose()


@pytest.fixture
def shared_engine():
    """One database for two apps: two accounts using the same server."""
    engine = fresh_engine()
    yield engine
    engine.dispose()


@pytest.fixture
def client():
    with api_client() as c:
        yield c


def op(op_type="BUY", qty="100", price="30", fees="0", ticker="PETR4", day="2026-01-01", **extra):
    return {
        "ticker": ticker,
        "op_type": op_type,
        "date": day,
        "quantity": qty,
        "price": price,
        "fees": fees,
        **extra,
    }


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


# --- POST /operations --------------------------------------------------------


def test_create_operation(client):
    r = client.post("/operations", json=op(ticker="petr4", price="30.10"))
    assert r.status_code == 201
    body = r.json()
    assert body["id"] > 0
    assert body["ticker"] == "PETR4"
    assert body["price"] == "30.10"  # Decimal comes back as a string


def test_json_numbers_are_parsed_without_float_errors(client):
    r = client.post("/operations", json=op(qty=1, price=0.1, fees=0.2))
    assert r.status_code == 201
    assert Decimal(r.json()["price"]) + Decimal(r.json()["fees"]) == Decimal("0.3")


@pytest.mark.parametrize(
    "field, value",
    [
        ("quantity", "0"),
        ("quantity", "-5"),
        ("price", "-1"),
        ("fees", "-1"),
        ("op_type", "HOLD"),
        ("ticker", ""),
        ("ticker", "   "),
        ("date", "not-a-date"),
    ],
)
def test_invalid_operation_is_rejected(client, field, value):
    r = client.post("/operations", json=op(**{field: value}))
    assert r.status_code == 422


def test_future_date_is_rejected(client):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert client.post("/operations", json=op(day=tomorrow)).status_code == 422


def test_selling_more_than_owned_is_rejected(client):
    client.post("/operations", json=op(qty="100"))
    r = client.post("/operations", json=op("SELL", qty="101", day="2026-01-02"))
    assert r.status_code == 422
    assert r.json()["detail"] == {
        "code": "INSUFFICIENT_POSITION",
        "message": "Cannot sell 101 PETR4: only 100 available",
        "ticker": "PETR4",
        "available": "100",
        "requested": "101",
        "elsewhere": [],  # no other wallet holds any either
    }
    assert len(client.get("/operations").json()) == 1


# --- GET /operations ---------------------------------------------------------


def test_list_operations_ordered_and_filtered(client):
    client.post("/operations", json=op(ticker="HGLG11", day="2026-01-05"))
    client.post("/operations", json=op(day="2026-01-03"))

    all_ops = client.get("/operations").json()
    assert [o["date"] for o in all_ops] == ["2026-01-03", "2026-01-05"]

    only_fii = client.get("/operations", params={"ticker": "hglg11"}).json()
    assert [o["ticker"] for o in only_fii] == ["HGLG11"]


# --- DELETE /operations/{id} -------------------------------------------------


def test_delete_operation(client):
    created = client.post("/operations", json=op()).json()
    assert client.delete(f"/operations/{created['id']}").status_code == 204
    assert client.get("/operations").json() == []


def test_delete_unknown_operation(client):
    r = client.delete("/operations/999")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "OPERATION_NOT_FOUND"


def test_delete_that_breaks_a_later_sale_is_refused(client):
    first_buy = client.post("/operations", json=op(qty="100")).json()
    client.post("/operations", json=op("SELL", qty="80", day="2026-01-02"))
    r = client.delete(f"/operations/{first_buy['id']}")
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "DELETE_BREAKS_LATER_SALE"
    assert len(client.get("/operations").json()) == 2


# --- PUT /operations/{id} ----------------------------------------------------


def test_update_operation(client):
    created = client.post("/operations", json=op()).json()
    r = client.put(f"/operations/{created['id']}", json=op(fees="4.90"))
    assert r.status_code == 200
    assert r.json() == created | {"fees": "4.90"}
    assert client.get("/portfolio").json()["positions"][0]["avg_price"] == "30.05"


def test_update_unknown_operation(client):
    r = client.put("/operations/999", json=op())
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "OPERATION_NOT_FOUND"


def test_update_that_breaks_a_later_sale_is_refused(client):
    first_buy = client.post("/operations", json=op(qty="100")).json()
    client.post("/operations", json=op("SELL", qty="80", day="2026-01-02"))
    r = client.put(f"/operations/{first_buy['id']}", json=op(qty="50"))
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert (detail["code"], detail["available"], detail["requested"]) == (
        "EDIT_BREAKS_HISTORY",
        "50",
        "80",
    )


def test_update_with_invalid_data(client):
    created = client.post("/operations", json=op()).json()
    assert client.put(f"/operations/{created['id']}", json=op(qty="0")).status_code == 422


# --- GET /portfolio ----------------------------------------------------------


def test_portfolio_example_from_project_doc(client):
    client.post("/operations", json=op(qty="100", price="30", day="2026-01-01"))
    client.post("/operations", json=op(qty="100", price="40", day="2026-01-02"))
    client.post("/operations", json=op("SELL", qty="50", price="50", day="2026-01-03"))

    body = client.get("/portfolio").json()
    petr = body["positions"][0]
    assert petr == {
        "ticker": "PETR4",
        "quantity": "150",
        "avg_price": "35.00",
        "realized_profit": "750.00",
        "current_price": "38.00",
        "price_as_of": None,
        "price_stale": False,
        "invested": "5250.00",
        "current_value": "5700.00",
        "result": "450.00",
        "result_pct": "8.57",
        "income": "0.00",
    }
    assert body["totals"]["result"] == "450.00"
    assert body["totals"]["realized_profit"] == "750.00"


def test_portfolio_totals_across_assets(client):
    client.post("/operations", json=op(qty="100", price="30"))  # 3000 -> 3800
    client.post("/operations", json=op(ticker="HGLG11", qty="10", price="150"))  # 1500 -> 1600
    totals = client.get("/portfolio").json()["totals"]
    assert totals["invested"] == "4500.00"
    assert totals["current_value"] == "5400.00"
    assert totals["result"] == "900.00"
    assert totals["result_pct"] == "20.00"


def test_portfolio_with_unknown_price(client):
    client.post("/operations", json=op(ticker="XPTO3"))
    body = client.get("/portfolio").json()
    assert body["positions"][0]["current_price"] is None
    assert body["positions"][0]["result"] is None
    assert body["totals"]["current_value"] is None  # incomplete, so not shown


def test_empty_portfolio(client):
    body = client.get("/portfolio").json()
    assert body["positions"] == []
    assert body["totals"]["invested"] == "0.00"
    assert body["totals"]["result_pct"] is None


# --- income ------------------------------------------------------------------


def inc(kind="DIVIDEND", amount="10", tax="0", ticker="PETR4", day="2026-01-05"):
    return {"ticker": ticker, "income_type": kind, "date": day, "amount": amount, "tax": tax}


def test_create_income(client):
    client.post("/operations", json=op())
    r = client.post("/income", json=inc("JCP", amount="100", tax="15", ticker="petr4"))
    assert r.status_code == 201
    body = r.json()
    assert body["ticker"] == "PETR4"
    assert body["net"] == "85"


def test_income_before_first_buy_is_rejected(client):
    client.post("/operations", json=op(day="2026-01-10"))
    r = client.post("/income", json=inc(day="2026-01-05"))
    assert r.status_code == 422
    assert r.json()["detail"] == {
        "code": "INCOME_WITHOUT_POSITION",
        "message": "Income from PETR4 on 2026-01-05, but PETR4 was first bought on 2026-01-10",
        "ticker": "PETR4",
        "income_date": "2026-01-05",
        "first_buy": "2026-01-10",
    }


def test_income_for_unknown_ticker_is_rejected(client):
    r = client.post("/income", json=inc(ticker="PETR3"))
    assert r.status_code == 422
    assert r.json()["detail"]["first_buy"] is None


@pytest.mark.parametrize(
    "field, value",
    [("amount", "0"), ("tax", "-1"), ("tax", "10.01"), ("kind", "BONUS"), ("ticker", "")],
)
def test_invalid_income_is_rejected(client, field, value):
    client.post("/operations", json=op())
    assert client.post("/income", json=inc(**{field: value})).status_code == 422


def test_future_income_is_rejected(client):
    client.post("/operations", json=op())
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert client.post("/income", json=inc(day=tomorrow)).status_code == 422


def test_list_income_filtered(client):
    client.post("/operations", json=op())
    client.post("/operations", json=op(ticker="HGLG11"))
    client.post("/income", json=inc(day="2026-02-01"))
    client.post("/income", json=inc("DISTRIBUTION", ticker="HGLG11", day="2026-01-15"))

    assert [i["date"] for i in client.get("/income").json()] == ["2026-01-15", "2026-02-01"]
    assert len(client.get("/income", params={"ticker": "PETR4"}).json()) == 1
    assert client.get("/income", params={"year": 2025}).json() == []


def test_delete_income(client):
    client.post("/operations", json=op())
    created = client.post("/income", json=inc()).json()
    assert client.delete(f"/income/{created['id']}").status_code == 204
    assert client.get("/income").json() == []
    r = client.delete(f"/income/{created['id']}")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "INCOME_NOT_FOUND"


def test_deleting_buy_behind_income_is_refused(client):
    buy_op = client.post("/operations", json=op()).json()
    client.post("/income", json=inc())
    r = client.delete(f"/operations/{buy_op['id']}")
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "DELETE_ORPHANS_INCOME"


def test_income_per_month(client):
    client.post("/operations", json=op())
    client.post("/income", json=inc(amount="10", day="2026-01-05"))
    client.post("/income", json=inc("JCP", amount="100", tax="15", day="2026-01-20"))
    client.post("/income", json=inc(amount="5", day="2026-03-05"))

    months = client.get("/income/monthly").json()
    assert months[0] == {
        "year": 2026,
        "month": 1,
        "dividend": "10.00",
        "jcp": "85.00",
        "distribution": "0.00",
        "tax": "15.00",
        "net": "95.00",
    }
    assert [m["month"] for m in months] == [1, 3]
    assert client.get("/income/monthly", params={"year": 2025}).json() == []


def test_portfolio_includes_net_income_without_changing_avg_price(client):
    client.post("/operations", json=op(qty="100", price="30"))
    client.post("/income", json=inc("JCP", amount="100", tax="15"))
    client.post("/income", json=inc(amount="20"))

    body = client.get("/portfolio").json()
    assert body["positions"][0]["income"] == "105.00"
    assert body["positions"][0]["avg_price"] == "30.00"  # income is not a discount on cost
    assert body["totals"]["income"] == "105.00"


# --- income computed from B3 events -----------------------------------------


def event(kind, record_day, payment_day, rate, ticker="PETR4"):
    return IncomeEvent(
        ticker,
        IncomeType(kind),
        date.fromisoformat(record_day),
        date.fromisoformat(payment_day) if payment_day else None,
        Decimal(rate),
    )


@pytest.fixture
def events_client():
    """Factory: an API whose income events are the given list."""
    with ExitStack() as stack:
        yield lambda *events: stack.enter_context(api_client(events=StaticEvents(income=events)))


def test_income_is_computed_from_shares_held_on_record_date(events_client):
    client = events_client(event("JCP", "2026-03-10", "2026-03-31", "0.50"))
    client.post("/operations", json=op(qty="100", day="2026-01-05"))
    client.post("/operations", json=op(qty="50", day="2026-03-10"))  # on the record date: counts
    client.post("/operations", json=op("SELL", qty="30", day="2026-03-11"))  # after: doesn't

    [income] = client.get("/income").json()
    assert income["source"] == "B3"
    assert income["id"] is None  # computed, so it can't be deleted
    assert income["quantity"] == "150"
    assert income["record_date"] == "2026-03-10"
    assert Decimal(income["amount"]) == Decimal("75")
    assert Decimal(income["tax"]) == Decimal("11.25")  # 15% withheld on JCP
    assert Decimal(income["net"]) == Decimal("63.75")


def test_no_income_without_shares_on_record_date(events_client):
    client = events_client(event("DIVIDEND", "2026-01-02", "2026-01-20", "1"))
    client.post("/operations", json=op(day="2026-01-03"))  # bought one day late
    assert client.get("/income").json() == []


def test_fixing_a_trade_fixes_the_income(events_client):
    client = events_client(event("DIVIDEND", "2026-02-01", "2026-02-15", "1"))
    client.post("/operations", json=op(qty="100", day="2026-01-05"))
    extra = client.post("/operations", json=op(qty="100", day="2026-01-06")).json()
    assert client.get("/income").json()[0]["quantity"] == "200"

    client.delete(f"/operations/{extra['id']}")
    assert client.get("/income").json()[0]["quantity"] == "100"


def test_pending_income_is_separate_from_received(events_client):
    future = (date.today() + timedelta(days=30)).isoformat()
    client = events_client(
        event("DIVIDEND", "2026-02-01", "2026-02-15", "1"),
        event("DIVIDEND", "2026-03-01", future, "2"),
    )
    client.post("/operations", json=op(qty="10", day="2026-01-05"))

    incomes = client.get("/income").json()
    assert [i["pending"] for i in incomes] == [False, True]

    totals = client.get("/portfolio").json()["totals"]
    assert totals["income"] == "10.00"
    assert totals["income_pending"] == "20.00"
    assert [m["net"] for m in client.get("/income/monthly").json()] == ["10.00"]


def test_portfolio_adds_manual_and_computed_income(events_client):
    client = events_client(event("DIVIDEND", "2026-02-01", "2026-02-15", "1"))
    client.post("/operations", json=op(qty="10", day="2026-01-05"))
    client.post("/income", json=inc(amount="5", day="2026-01-10"))

    sources = [i["source"] for i in client.get("/income").json()]
    assert sources == ["MANUAL", "B3"]
    assert client.get("/portfolio").json()["positions"][0]["income"] == "15.00"


def test_income_filters_apply_to_computed_income(events_client):
    client = events_client(
        event("DIVIDEND", "2025-12-01", "2025-12-15", "1"),
        event("DIVIDEND", "2026-02-01", "2026-02-15", "1"),
    )
    client.post("/operations", json=op(qty="10", day="2025-11-05"))
    assert [i["date"] for i in client.get("/income", params={"year": 2026}).json()] == [
        "2026-02-15"
    ]
    assert client.get("/income", params={"ticker": "vale3"}).json() == []


# --- stock events ------------------------------------------------------------


def split_event(day, multiplier="2", ticker="PETR4"):
    return StockEvent(ticker, StockEventType.SPLIT, date.fromisoformat(day), Decimal(multiplier))


@pytest.fixture
def split_client():
    with api_client(events=StaticEvents(stock=[split_event("2026-02-01")])) as c:
        yield c


def test_portfolio_applies_splits(split_client):
    split_client.post("/operations", json=op(qty="100", price="30", day="2026-01-05"))
    petr = split_client.get("/portfolio").json()["positions"][0]
    assert petr["quantity"] == "200"
    assert petr["avg_price"] == "15.00"
    assert petr["invested"] == "3000.00"


def test_selling_split_shares_is_accepted(split_client):
    split_client.post("/operations", json=op(qty="100", day="2026-01-05"))
    r = split_client.post("/operations", json=op("SELL", qty="200", day="2026-02-02"))
    assert r.status_code == 201


def test_deleting_is_checked_with_splits(split_client):
    first = split_client.post("/operations", json=op(qty="100", day="2026-01-05")).json()
    split_client.post("/operations", json=op(qty="100", day="2026-01-06"))
    split_client.post("/operations", json=op("SELL", qty="300", day="2026-02-02"))
    r = split_client.delete(f"/operations/{first['id']}")
    assert r.status_code == 409  # 100 x 2 = 200 left, but 300 were sold


def test_list_applied_stock_events(split_client):
    split_client.post("/operations", json=op(qty="100", day="2026-01-05"))
    assert split_client.get("/stock-events").json() == [
        {
            "ticker": "PETR4",
            "event_type": "SPLIT",
            "record_date": "2026-02-01",
            "multiplier": "2",
            "quantity_before": "100",
            "quantity_after": "200",
            "unit_cost": None,
        }
    ]


# --- attributed cost of bonus shares -----------------------------------------


@pytest.fixture
def bonus_client():
    """A 10% bonus on 2026-02-01 and a split on 2026-03-01."""
    bonus = StockEvent("PETR4", StockEventType.BONUS, date(2026, 2, 1), Decimal("1.1"))
    with api_client(events=StaticEvents(stock=[bonus, split_event("2026-03-01")])) as c:
        c.post("/operations", json=op(qty="100", price="30", day="2026-01-05"))
        yield c


COST_URL = "/stock-events/PETR4/2026-02-01/unit-cost"


def test_bonus_without_cost_counts_as_zero(bonus_client):
    petr = bonus_client.get("/portfolio").json()["positions"][0]
    assert petr["quantity"] == "220"  # 100 -> 110 -> 220
    assert petr["invested"] == "3000.00"
    assert bonus_client.get("/stock-events").json()[0]["unit_cost"] is None


def test_attributed_cost_raises_the_average_price(bonus_client):
    assert bonus_client.put(COST_URL, json={"unit_cost": "4"}).status_code == 204
    petr = bonus_client.get("/portfolio").json()["positions"][0]
    assert petr["invested"] == "3040.00"  # + 10 bonus shares x R$ 4, then split
    assert bonus_client.get("/stock-events").json()[0]["unit_cost"] == "4"


def test_attributed_cost_can_be_changed_and_removed(bonus_client):
    bonus_client.put(COST_URL, json={"unit_cost": "4"})
    bonus_client.put(COST_URL, json={"unit_cost": "5"})
    assert bonus_client.get("/portfolio").json()["positions"][0]["invested"] == "3050.00"

    assert bonus_client.delete(COST_URL).status_code == 204
    assert bonus_client.get("/portfolio").json()["positions"][0]["invested"] == "3000.00"


@pytest.mark.parametrize(
    "url",
    [
        "/stock-events/PETR4/2026-02-02/unit-cost",  # wrong date
        "/stock-events/PETR4/2026-03-01/unit-cost",  # a split, not a bonus
        "/stock-events/VALE3/2026-02-01/unit-cost",  # not in the portfolio
    ],
)
def test_cost_for_missing_bonus_is_rejected(bonus_client, url):
    r = bonus_client.put(url, json={"unit_cost": "4"})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "STOCK_EVENT_NOT_FOUND"


def test_negative_cost_is_rejected(bonus_client):
    assert bonus_client.put(COST_URL, json={"unit_cost": "-1"}).status_code == 422


def test_cost_is_used_when_validating_sales(bonus_client):
    bonus_client.put(COST_URL, json={"unit_cost": "4"})
    r = bonus_client.post("/operations", json=op("SELL", qty="220", price="20", day="2026-03-02"))
    assert r.status_code == 201
    realized = bonus_client.get("/portfolio").json()["totals"]["realized_profit"]
    assert realized == "1360.00"  # 220 x 20 - 3040


# --- performance -------------------------------------------------------------

MON, TUE = date(2026, 3, 2), date(2026, 3, 3)


def performance_client(market):
    return api_client(market_data=market)


HISTORY = StaticMarketData(
    closes={"PETR4": {MON: Decimal("10"), TUE: Decimal("11")}},
    series={
        "IBOV": {date(2026, 2, 27): Decimal("100"), MON: Decimal("110"), TUE: Decimal("121")},
        "CDI": {MON: Decimal("1")},
    },
    last_day=TUE,
)


def test_performance_against_benchmarks():
    with performance_client(HISTORY) as client:
        client.post("/operations", json=op(qty="100", price="10", day="2026-03-02"))
        body = client.get("/performance").json()

    assert body["syncing"] is False
    assert (body["start"], body["as_of"]) == ("2026-03-02", "2026-03-03")
    assert body["twr"] == "10.00"
    assert body["cdi"] == "1.00"
    assert body["ibovespa"] == "21.00"  # from the close before the first trade
    assert body["pct_of_cdi"] == "1000.00"
    assert body["points"][0] == {
        "date": "2026-03-02",
        "value": "1000.00",
        "net_worth": "1000.00",  # no fixed income: no tax to take out
        "invested": "1000.00",  # 100 x 10, the money put in
        "twr": "0.00",
        "twr_price": "0.00",
        "cdi": "0.00",
        "ibovespa": "10.00",
    }


def test_price_today_is_the_current_quote():
    with performance_client(HISTORY) as client:
        body = client.get("/prices/petr4").json()
    assert body == {
        "ticker": "PETR4",
        "date": date.today().isoformat(),
        "price": "38.00",
        "source": "QUOTE",
    }


def test_price_on_an_earlier_day_is_that_close_or_the_one_before():
    with performance_client(HISTORY) as client:
        on_tuesday = client.get("/prices/PETR4", params={"date": TUE.isoformat()}).json()
        weekend = TUE + timedelta(days=4)  # Saturday: Tuesday's is the last close
        saturday = client.get("/prices/PETR4", params={"date": weekend.isoformat()}).json()
        unknown = client.get("/prices/VALE3", params={"date": TUE.isoformat()})
        bad = client.get("/prices/PETR-4")
    assert (on_tuesday["price"], on_tuesday["source"]) == ("11.00", "CLOSE")
    assert (saturday["date"], saturday["price"]) == (TUE.isoformat(), "11.00")
    assert (unknown.status_code, unknown.json()["detail"]["code"]) == (404, "PRICE_NOT_FOUND")
    assert bad.status_code == 422


class OnDemandHistory(StaticMarketData):
    """History with nothing stored: a day's close arrives when asked for."""

    def __init__(self, on_demand: dict[str, dict[date, Decimal]]):
        super().__init__(last_day=TUE)
        self._on_demand = on_demand
        self.asked: list[tuple[str, date]] = []

    def load_closes_before(self, ticker: str, day: date) -> None:
        self.asked.append((ticker, day))
        for t, by_day in self._on_demand.items():
            self._closes.setdefault(t, {}).update(by_day)


def test_price_outside_the_history_is_downloaded_when_asked_for():
    old_day = date(2022, 2, 2)
    market = OnDemandHistory({"PETR4": {old_day: Decimal("33.10")}})
    with performance_client(market) as client:
        body = client.get("/prices/PETR4", params={"date": old_day.isoformat()}).json()
        unknown = client.get("/prices/XPTO3", params={"date": old_day.isoformat()})
    assert (body["date"], body["price"], body["source"]) == ("2022-02-02", "33.10", "CLOSE")
    assert unknown.status_code == 404  # B3 had nothing for it either
    assert market.asked == [("PETR4", old_day), ("XPTO3", old_day)]


def test_price_already_stored_downloads_nothing():
    market = OnDemandHistory({})
    market._closes = {"PETR4": {TUE: Decimal("11")}}
    with performance_client(market) as client:
        client.get("/prices/PETR4", params={"date": TUE.isoformat()})
    assert market.asked == []


def test_tickers_list_every_known_ticker_sorted():
    with performance_client(HISTORY) as client:
        assert client.get("/tickers").json() == ["PETR4"]


def test_price_on_a_day_before_b3s_history_is_refused():
    # 0001-01-03 used to crash: a week back from it is before year 1.
    with performance_client(HISTORY) as client:
        ancient = client.get("/prices/PETR4", params={"date": "0001-01-03"})
        first_day = client.get("/prices/PETR4", params={"date": "1986-01-01"})
    assert ancient.status_code == 422
    assert first_day.status_code == 404  # allowed, just nothing stored that far back


LONG_HISTORY = StaticMarketData(
    closes={
        "PETR4": {
            date(2026, 1, 5): Decimal("10"),
            date(2026, 2, 2): Decimal("12"),
            date(2026, 3, 2): Decimal("15"),
            date(2026, 3, 3): Decimal("18"),
        }
    },
    series={
        "IBOV": {
            date(2026, 1, 2): Decimal("100"),
            date(2026, 1, 5): Decimal("100"),
            date(2026, 2, 2): Decimal("200"),
            date(2026, 3, 2): Decimal("250"),
            date(2026, 3, 3): Decimal("300"),
        },
        "CDI": {date(2026, 1, 5): Decimal("1"), date(2026, 2, 2): Decimal("1"), MON: Decimal("1")},
    },
    last_day=TUE,
)


def test_performance_of_a_period_starts_at_zero():
    with performance_client(LONG_HISTORY) as client:
        client.post("/operations", json=op(qty="100", price="10", day="2026-01-05"))
        whole = client.get("/performance").json()
        month = client.get("/performance", params={"period": "1M"}).json()

    assert whole["twr"] == "80.00"
    # 03/03 - 1 month = 03/02 (3 Feb), which has no close: the window starts at 02/02's.
    assert month["start"] == "2026-02-02"
    assert [p["date"] for p in month["points"]] == ["2026-02-02", "2026-03-02", "2026-03-03"]
    assert month["points"][0] == {
        "date": "2026-02-02",
        "value": "1200.00",
        "net_worth": "1200.00",
        "invested": "1000.00",  # since the first trade, not since the period's start
        "twr": "0.00",
        "twr_price": "0.00",
        "cdi": "0.00",
        "ibovespa": "0.00",
    }
    assert month["twr"] == "50.00"  # 18 / 12 - 1
    assert month["ibovespa"] == "50.00"  # 300 / 200 - 1
    assert month["cdi"] == "2.01"  # the rates of 02/02 and 02/03, earned overnight
    assert month["pct_of_cdi"] == "2487.56"


def test_period_longer_than_the_history_shows_everything():
    with performance_client(LONG_HISTORY) as client:
        client.post("/operations", json=op(qty="100", price="10", day="2026-01-05"))
        year = client.get("/performance", params={"period": "1Y"}).json()
    assert year["start"] == "2026-01-05"
    assert year["twr"] == "80.00"


def test_unknown_period_is_refused():
    with performance_client(LONG_HISTORY) as client:
        assert client.get("/performance", params={"period": "2Y"}).status_code == 422


def test_fees_count_as_money_put_in_not_as_net_worth():
    # The ITUB4 case: bought at the close, plus fees. Net worth is the market
    # value; the money put in has the fees, so gain = net worth - money in.
    with performance_client(HISTORY) as client:
        client.post("/operations", json=op(qty="100", price="10", fees="7.90", day="2026-03-02"))
        body = client.get("/performance").json()
    first = body["points"][0]
    assert (first["net_worth"], first["invested"]) == ("1000.00", "1007.90")
    assert body["invested_now"] == "1007.90"


def test_money_in_now_counts_a_sale_after_the_last_close():
    with performance_client(HISTORY) as client:  # history ends on TUE
        client.post("/operations", json=op(qty="100", price="10", day="2026-03-02"))
        sale = op("SELL", qty="40", price="12", fees="1", day="2026-03-05")
        client.post("/operations", json=sale)
        body = client.get("/performance").json()
    assert body["points"][-1]["invested"] == "1000.00"  # the sale isn't in the history yet
    assert body["invested_now"] == "521.00"  # 1000 - (40 x 12 - 1)


def test_return_splits_into_prices_and_income(events_client):
    """The ITUB4 case: the TWR counts income, the price-only part doesn't."""
    market = StaticMarketData(
        closes={"PETR4": {MON: Decimal("10"), TUE: Decimal("11")}},
        series={
            "IBOV": {date(2026, 2, 27): Decimal("100"), MON: Decimal("100"), TUE: Decimal("100")}
        },
        last_day=TUE,
    )
    client = events_client(event("JCP", "2026-03-02", "2026-03-03", "0.50"))
    client.app.state.market_data = market
    client.post("/operations", json=op(qty="100", price="10", day="2026-03-02"))
    body = client.get("/performance").json()
    assert body["twr_price"] == "10.00"  # 10 -> 11
    assert [p["twr_price"] for p in body["points"]] == ["0.00", "10.00"]  # the chart's line
    # Plus 42.50 of JCP (0.50 x 100, 15% withheld) paid on a 1000 portfolio: 4.25%.
    assert body["twr"] == "14.25"


def test_performance_without_operations():
    with performance_client(HISTORY) as client:
        body = client.get("/performance").json()
    assert body["points"] == []
    assert body["twr"] is None


class UnsyncedMarket(StaticMarketData):
    def __init__(self):
        super().__init__(last_day=TUE)
        self.synced_from = []

    def is_synced(self, start, *, prices=True):
        return False

    def sync(self, start, *, prices=True):
        self.synced_from.append(start)


def test_missing_history_is_downloaded_in_the_background():
    market = UnsyncedMarket()
    with performance_client(market) as client:
        client.post("/operations", json=op(day="2026-03-02"))
        body = client.get("/performance").json()
    assert body["syncing"] is True
    assert market.synced_from == [MON]  # TestClient runs background tasks after the response


class HalfwayMarket(UnsyncedMarket):
    syncing = True
    progress = 0.4


def test_a_running_download_reports_how_far_it_got():
    with performance_client(HalfwayMarket()) as client:
        client.post("/operations", json=op(day="2026-03-02"))
        body = client.get("/performance").json()
    assert (body["syncing"], body["progress"]) == (True, 0.4)


# --- fixed income ------------------------------------------------------------

WED = date(2026, 3, 4)
ONE_PERCENT_A_DAY = StaticMarketData(
    series={
        "CDI": {MON: Decimal("1"), TUE: Decimal("1")},  # Wednesday's rate not published yet
        "IBOV": {MON: Decimal("100"), TUE: Decimal("100"), WED: Decimal("100")},
    },
    last_day=WED,
)


def fixed(product="LCI", rate="100", start="2026-03-02", maturity="2027-03-02", **extra):
    return {
        "name": "LCI Banco X",
        "product": product,
        "indexer": "CDI",
        "rate": rate,
        "start": start,
        "maturity": maturity,
        "amount": "1000",
        **extra,
    }


@pytest.fixture
def fi_client():
    with performance_client(ONE_PERCENT_A_DAY) as c:
        yield c


def test_create_fixed_income_and_value_it(fi_client):
    r = fi_client.post("/fixed-income", json=fixed())
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "ACTIVE"
    assert body["as_of"] == "2026-03-04"
    assert body["gross"] == "1020.10"  # 1000 x 1.01 x 1.01
    assert body["net"] == "1020.10"  # LCI: no tax
    assert body["gross_return"] == "2.01"
    assert body["estimated"] is False


def test_cdb_shows_taxes(fi_client):
    body = fi_client.post("/fixed-income", json=fixed(product="CDB")).json()
    assert Decimal(body["iof"]) > 0  # redeemed within 30 days
    assert Decimal(body["ir"]) > 0
    assert Decimal(body["net"]) < Decimal(body["gross"])


@pytest.mark.parametrize(
    "changes",
    [
        {"maturity": "2026-03-01"},  # before the start
        {"rate": "0"},
        {"product": "TESOURO"},
        {"start": (date.today() + timedelta(days=1)).isoformat()},
    ],
)
def test_invalid_fixed_income_is_rejected(fi_client, changes):
    assert fi_client.post("/fixed-income", json=fixed(**changes)).status_code == 422


def test_domain_error_has_a_code(fi_client):
    r = fi_client.post("/fixed-income", json=fixed(maturity="2026-03-01"))
    assert r.json()["detail"]["code"] == "INVALID_FIXED_INCOME"


def test_early_redemption_and_undo(fi_client):
    created = fi_client.post("/fixed-income", json=fixed()).json()
    url = f"/fixed-income/{created['id']}/redemption"

    redeemed = fi_client.put(url, json={"redeemed_on": "2026-03-03"}).json()
    assert (redeemed["status"], redeemed["gross"]) == ("REDEEMED", "1010.00")

    undone = fi_client.put(url, json={"redeemed_on": None}).json()
    assert undone["status"] == "ACTIVE"

    r = fi_client.put(url, json={"redeemed_on": "2026-02-01"})
    assert r.status_code == 422
    assert (
        fi_client.put("/fixed-income/99/redemption", json={"redeemed_on": None}).status_code == 404
    )


def test_delete_fixed_income(fi_client):
    created = fi_client.post("/fixed-income", json=fixed()).json()
    assert fi_client.delete(f"/fixed-income/{created['id']}").status_code == 204
    assert fi_client.get("/fixed-income").json() == []
    assert fi_client.delete(f"/fixed-income/{created['id']}").status_code == 404


def test_ipca_plus_is_valued_and_flagged_as_estimate():
    market = StaticMarketData(
        series={
            "CDI": {MON: Decimal("1"), TUE: Decimal("1")},
            "IBOV": {MON: Decimal("100"), TUE: Decimal("100"), WED: Decimal("100")},
            "IPCA": {date(2026, 2, 1): Decimal("1")},  # March not published yet
        },
        last_day=WED,
    )
    with performance_client(market) as c:
        body = c.post("/fixed-income", json=fixed(indexer="IPCA", rate="6")).json()
        assert body["indexer"] == "IPCA"
        assert body["as_of"] == WED.isoformat()
        assert body["estimated"] is True
        assert Decimal(body["gross"]) > 1000


def test_partial_redemption(fi_client):
    created = fi_client.post("/fixed-income", json=fixed(product="CDB")).json()
    url = f"/fixed-income/{created['id']}/partial-redemptions"
    r = fi_client.post(url, json={"date": "2026-03-03", "gross": "505"})  # half of 1010
    assert r.status_code == 201
    body = r.json()
    assert (body["gross"], body["principal"], body["gross_return"]) == ("510.05", "500.00", "2.01")
    [withdrawal] = body["partial_redemptions"]
    assert (withdrawal["gross"], withdrawal["iof"]) == ("505.00", "4.80")  # 96% of the 5 gain

    r = fi_client.delete(f"{url}/{withdrawal['id']}")
    assert (r.status_code, r.json()["gross"], r.json()["partial_redemptions"]) == (
        200,
        "1020.10",
        [],
    )
    assert fi_client.delete(f"{url}/{withdrawal['id']}").status_code == 404


@pytest.mark.parametrize(
    "payload, code",
    [
        ({"date": "2026-03-03", "gross": "1010"}, "REDEMPTION_TOO_LARGE"),
        ({"date": "2026-03-02", "gross": "10"}, "INVALID_PARTIAL_REDEMPTION"),  # the start
        ({"date": "2026-03-01", "gross": "10"}, "INVALID_PARTIAL_REDEMPTION"),
    ],
)
def test_partial_redemption_errors(fi_client, payload, code):
    created = fi_client.post("/fixed-income", json=fixed()).json()
    r = fi_client.post(f"/fixed-income/{created['id']}/partial-redemptions", json=payload)
    assert (r.status_code, r.json()["detail"]["code"]) == (422, code)
    assert fi_client.get("/fixed-income").json()[0]["partial_redemptions"] == []


def test_partial_redemption_on_a_day_without_value(fi_client):
    with performance_client(ONE_PERCENT_A_DAY) as c:
        created = c.post("/fixed-income", json=fixed(start="2026-02-27")).json()
        r = c.post(  # a Sunday, inside the period
            f"/fixed-income/{created['id']}/partial-redemptions",
            json={"date": "2026-03-01", "gross": "10"},
        )
        assert r.json()["detail"]["code"] == "VALUE_NOT_KNOWN"


def test_edit_fixed_income(fi_client):
    created = fi_client.post("/fixed-income", json=fixed(product="CDB")).json()
    url = f"/fixed-income/{created['id']}"
    edited = fi_client.put(url, json=fixed(product="CDB", name="CDB Banco Y", rate="110"))
    assert edited.status_code == 200
    body = edited.json()
    assert (body["name"], body["rate"], body["gross"]) == ("CDB Banco Y", "110", "1022.12")

    bad = fi_client.put(url, json=fixed(product="CDB", maturity="2026-03-01"))
    assert (bad.status_code, bad.json()["detail"]["code"]) == (422, "INVALID_FIXED_INCOME")
    assert fi_client.put("/fixed-income/99", json=fixed()).status_code == 404


def test_edit_keeps_withdrawals_and_refuses_one_that_no_longer_fits(fi_client):
    created = fi_client.post("/fixed-income", json=fixed()).json()
    url = f"/fixed-income/{created['id']}"
    fi_client.post(f"{url}/partial-redemptions", json={"date": "2026-03-03", "gross": "600"})

    # 500 applied can't have had 600 withdrawn: nothing is saved.
    smaller = fi_client.put(url, json=fixed(amount="500"))
    assert (smaller.status_code, smaller.json()["detail"]["code"]) == (422, "REDEMPTION_TOO_LARGE")
    assert fi_client.get("/fixed-income").json()[0]["amount"] == "1000.00"

    bigger = fi_client.put(url, json=fixed(amount="2000")).json()
    assert [p["gross"] for p in bigger["partial_redemptions"]] == ["600.00"]


def test_deleting_an_investment_deletes_its_withdrawals(fi_client):
    created = fi_client.post("/fixed-income", json=fixed()).json()
    url = f"/fixed-income/{created['id']}/partial-redemptions"
    fi_client.post(url, json={"date": "2026-03-03", "gross": "100"})
    fi_client.delete(f"/fixed-income/{created['id']}")
    assert fi_client.delete(f"{url}/1").status_code == 404


def test_portfolio_totals_include_fixed_income_still_invested(fi_client):
    fi_client.post("/fixed-income", json=fixed())
    redeemed = fi_client.post("/fixed-income", json=fixed()).json()
    fi_client.put(f"/fixed-income/{redeemed['id']}/redemption", json={"redeemed_on": "2026-03-03"})
    assert fi_client.get("/portfolio").json()["totals"]["fixed_income"] == "1020.10"


def test_portfolio_says_when_fixed_income_is_settled(fi_client):
    fi_client.post("/fixed-income", json=fixed())
    body = fi_client.get("/portfolio").json()
    assert (body["totals"]["fixed_income"], body["syncing"]) == ("1020.10", False)


def test_fixed_income_applied_today_counts_at_its_amount(fi_client):
    # The CDI history ends on the 4th (ONE_PERCENT_A_DAY); a CDB applied after it,
    # on a weekend or today, has no business day yet: it is worth what was applied.
    fi_client.post("/fixed-income", json=fixed(product="CDB", start="2026-03-07"))
    body = fi_client.get("/portfolio").json()
    assert (body["totals"]["fixed_income"], body["syncing"]) == ("1000.00", False)


def test_unknown_fixed_income_is_not_left_out_of_the_total():
    # No CDI yet (still downloading): the investment has no value. The total
    # is unknown rather than smaller, and the screen is told to ask again.
    with performance_client(StaticMarketData()) as client:
        client.post("/fixed-income", json=fixed())
        body = client.get("/portfolio").json()
    assert (body["totals"]["fixed_income"], body["syncing"]) == (None, True)


def test_lci_at_100_percent_of_cdi_earns_exactly_the_cdi(fi_client):
    fi_client.post("/fixed-income", json=fixed())
    body = fi_client.get("/performance").json()
    assert body["twr"] == body["cdi"] == "2.01"
    assert body["pct_of_cdi"] == "100.00"


def test_net_worth_over_time_ends_where_the_portfolio_is(fi_client):
    # A CDB two days old: IOF and income tax take most of the gain.
    fi_client.post("/fixed-income", json=fixed(product="CDB"))
    last = fi_client.get("/performance").json()["points"][-1]
    assert last["value"] == "1020.10"  # gross: what the return is measured on
    # Net: the same number the Carteira shows as fixed income, so the chart
    # ends exactly at the Patrimônio card.
    assert last["net_worth"] == fi_client.get("/portfolio").json()["totals"]["fixed_income"]
    assert last["net_worth"] < last["value"]


# --- accounts and isolation --------------------------------------------------

PUBLIC = {
    ("GET", "/health"),
    ("POST", "/auth/register"),
    ("POST", "/auth/login"),
    ("POST", "/auth/password-reset"),
    ("POST", "/auth/password-reset/confirm"),
}


def all_routes():
    """Every route of the API, read from its OpenAPI schema: the public list
    of what it answers. (app.routes no longer lists the routes of an included
    router one by one, which once made this test check nothing at all.)"""
    schema = create_app(password_hasher=FAST_HASHER).openapi()  # the lifespan never runs
    routes = {
        (method.upper(), path.removeprefix("/api"))
        for path, operations in schema["paths"].items()
        for method in operations
    }
    assert len(routes) > 20, "found no routes: this test would pass without checking anything"
    return routes


@pytest.mark.parametrize("method, path", sorted(set(all_routes()) - PUBLIC))
def test_every_endpoint_requires_login(method, path):
    """Covers endpoints added later too: forgetting the login check fails here."""
    url = path.replace("{ticker}", "PETR4").replace("{record_date}", "2026-01-05")
    url = re.sub(r"\{\w+_id\}", "1", url)
    with api_client() as c:
        c.cookies.clear()
        r = c.request(method, url, json={})
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "NOT_AUTHENTICATED"


@pytest.mark.parametrize("value", ["made-up", ""])
def test_bad_session_cookies(client, value):
    client.cookies.set(SESSION_COOKIE, value, path="/api")
    assert client.get("/portfolio").status_code == 401


def test_session_cookie_is_out_of_reach_of_scripts():
    with api_client() as c:
        r = c.post("/auth/login", json={"email": "ana@example.com", "password": "long enough"})
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Path=/api" in cookie
    assert "Secure" not in cookie  # plain http, as in development
    assert set(r.json()) == {"expires_at"}  # the token is never in the body


def test_session_cookie_is_secure_over_https():
    with api_client() as c:
        r = c.post(
            "https://testserver/api/auth/login",
            json={"email": "ana@example.com", "password": "long enough"},
        )
    assert "Secure" in r.headers["set-cookie"]


def test_users_only_see_their_own_data(shared_engine):
    engine = shared_engine
    with api_client(engine=engine) as ana:
        ana.post("/operations", json=op(qty="100"))
        ana.post("/fixed-income", json=fixed())
        with api_client(engine=engine) as bia:  # same database, another account
            log_in(bia, "bia@example.com")
            assert bia.get("/operations").json() == []
            assert bia.get("/portfolio").json()["positions"] == []
            assert bia.get("/fixed-income").json() == []
            assert bia.get("/income").json() == []

            bia.post("/operations", json=op(qty="5"))
            assert [o["quantity"] for o in ana.get("/operations").json()] == ["100"]


def test_other_users_rows_look_missing(shared_engine):
    engine = shared_engine
    with api_client(engine=engine) as ana:
        operation = ana.post("/operations", json=op()).json()
        investment = ana.post("/fixed-income", json=fixed()).json()
        with api_client(engine=engine) as bia:
            log_in(bia, "bia@example.com")
            r = bia.delete(f"/operations/{operation['id']}")
            assert r.status_code == 404  # not 403: ids reveal nothing
            assert bia.put(f"/operations/{operation['id']}", json=op()).status_code == 404
            assert bia.delete(f"/fixed-income/{investment['id']}").status_code == 404
            url = f"/fixed-income/{investment['id']}/redemption"
            assert bia.put(url, json={"redeemed_on": None}).status_code == 404
            partial = f"/fixed-income/{investment['id']}/partial-redemptions"
            assert bia.post(partial, json={"date": "2026-03-03", "gross": "1"}).status_code == 404
        assert len(ana.get("/operations").json()) == 1


def test_selling_is_checked_against_your_own_position(shared_engine):
    engine = shared_engine
    with api_client(engine=engine) as ana:
        ana.post("/operations", json=op(qty="100"))
        with api_client(engine=engine) as bia:
            log_in(bia, "bia@example.com")
            r = bia.post("/operations", json=op("SELL", qty="10", day="2026-01-02"))
            assert r.status_code == 422  # Ana's shares are not Bia's


def test_register_and_login_errors():
    with api_client() as c:  # already registered as ana@example.com
        taken = c.post(
            "/auth/register", json={"email": "ANA@example.com", "password": "long enough"}
        )
        assert (taken.status_code, taken.json()["detail"]["code"]) == (409, "EMAIL_TAKEN")
        weak = c.post("/auth/register", json={"email": "bia@example.com", "password": "short"})
        assert weak.json()["detail"]["code"] == "WEAK_PASSWORD"
        bad = c.post("/auth/register", json={"email": "bia", "password": "long enough"})
        assert bad.json()["detail"]["code"] == "INVALID_EMAIL"
        wrong = c.post("/auth/login", json={"email": "ana@example.com", "password": "wrong one"})
        assert (wrong.status_code, wrong.json()["detail"]["code"]) == (401, "INVALID_CREDENTIALS")


def test_too_many_failed_logins():
    with api_client() as c:
        wrong = {"email": "ana@example.com", "password": "wrong one"}
        for _ in range(5):
            c.post("/auth/login", json=wrong)
        r = c.post("/auth/login", json=wrong | {"password": "long enough"})
        assert r.status_code == 429
        assert r.json()["detail"]["code"] == "TOO_MANY_ATTEMPTS"
        assert r.headers["Retry-After"] == str(r.json()["detail"]["retry_after"]) == "900"


def test_me_and_logout(client):
    assert client.get("/auth/me").json()["email"] == "ana@example.com"
    token = client.cookies[SESSION_COOKIE]
    r = client.post("/auth/logout")
    assert r.status_code == 204
    assert f'{SESSION_COOKIE}=""' in r.headers["set-cookie"]  # the browser forgets it
    client.cookies.set(SESSION_COOKIE, token, path="/api")
    assert client.get("/auth/me").status_code == 401  # and the server too: a copy is useless


def test_delete_account_takes_its_data_with_it(fi_client):
    fi_client.post("/operations", json=op(qty="100", price="30", day="2026-03-02"))
    created = fi_client.post("/fixed-income", json=fixed()).json()
    fi_client.post(
        f"/fixed-income/{created['id']}/partial-redemptions",
        json={"date": "2026-03-03", "gross": "100"},
    )

    wrong = fi_client.post("/auth/delete-account", json={"password": "wrong one"})
    # 403, not 401: the session is fine, and the app must not log out.
    assert (wrong.status_code, wrong.json()["detail"]["code"]) == (403, "WRONG_PASSWORD")
    assert fi_client.get("/auth/me").status_code == 200

    gone = fi_client.post("/auth/delete-account", json={"password": "long enough"})
    assert gone.status_code == 204
    assert f'{SESSION_COOKIE}=""' in gone.headers["set-cookie"]
    assert fi_client.get("/auth/me").status_code == 401

    # The same e-mail can sign up again, and starts empty.
    log_in(fi_client)
    assert fi_client.get("/operations").json() == []
    assert fi_client.get("/fixed-income").json() == []


def test_export_has_everything_the_account_entered(fi_client):
    fi_client.post("/operations", json=op(qty="100", price="30.10", fees="4.90", day="2026-03-02"))
    fi_client.post(
        "/income",
        json={"ticker": "PETR4", "income_type": "DIVIDEND", "date": "2026-03-03", "amount": "50"},
    )
    created = fi_client.post("/fixed-income", json=fixed()).json()
    fi_client.post(
        f"/fixed-income/{created['id']}/partial-redemptions",
        json={"date": "2026-03-03", "gross": "100"},
    )

    r = fi_client.get("/auth/export")
    assert r.status_code == 200
    # A download: the browser saves it under this name instead of showing it.
    assert r.headers["content-disposition"].startswith('attachment; filename="investtrack-')
    body = r.json()
    assert body["account"]["email"] == "ana@example.com"
    assert [(o["ticker"], o["price"], o["fees"]) for o in body["operations"]] == [
        ("PETR4", "30.10", "4.90")
    ]
    assert [(i["ticker"], i["amount"]) for i in body["incomes"]] == [("PETR4", "50")]
    [investment] = body["fixed_income"]
    assert (investment["name"], investment["amount"]) == ("LCI Banco X", "1000")
    assert [(w["date"], w["gross"]) for w in investment["partial_redemptions"]] == [
        ("2026-03-03", "100")
    ]
    assert body["bonus_costs"] == []
    assert body["tax_settings"] is None
    assert body["darf_payments"] == []
    assert body["asset_type_overrides"] == []
    assert body["cnpj_overrides"] == []
    assert "password" not in r.text  # not even the hash


def test_export_and_deletion_cover_the_income_tax_tables(fi_client):
    with Session(fi_client.app.state.engine) as s:
        repository.set_opening_balance(s, 1, OpeningBalance(date(2026, 1, 1), Decimal("50")))
        repository.mark_darf_paid(s, 1, date(2026, 1, 1), date(2026, 2, 27), Decimal("99.90"))
        repository.set_tax_class(s, 1, "HGLG11", TaxClass.ETF)
    body = fi_client.get("/auth/export").json()
    assert body["tax_settings"] == {
        "start_month": "2026-01-01",
        "comum_loss": "50",
        "fii_loss": "0",
    }
    assert body["darf_payments"] == [
        {"month": "2026-01-01", "paid_on": "2026-02-27", "amount": "99.90"}
    ]
    assert body["asset_type_overrides"] == [{"ticker": "HGLG11", "tax_class": "ETF"}]

    assert (
        fi_client.post("/auth/delete-account", json={"password": "long enough"}).status_code == 204
    )
    with Session(fi_client.app.state.engine) as s:
        for table in ("tax_settings", "darf_payments", "asset_type_overrides"):
            assert s.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0


def test_export_and_deletion_cover_the_cnpj_corrections(fi_client):
    created = fi_client.post("/fixed-income", json=fixed()).json()
    with Session(fi_client.app.state.engine) as s:
        repository.set_cnpj_override(s, 1, "HGLG11", "33.000.167/0001-01")
        repository.set_issuer_cnpj(s, 1, created["id"], "33592510000154")
    body = fi_client.get("/auth/export").json()
    assert body["cnpj_overrides"] == [{"ticker": "HGLG11", "cnpj": "33000167000101"}]
    assert [i["issuer_cnpj"] for i in body["fixed_income"]] == ["33592510000154"]

    assert (
        fi_client.post("/auth/delete-account", json={"password": "long enough"}).status_code == 204
    )
    with Session(fi_client.app.state.engine) as s:
        assert s.execute(text("SELECT count(*) FROM cnpj_overrides")).scalar() == 0


def test_export_has_only_your_own_data(fi_client):
    fi_client.post("/operations", json=op(day="2026-03-02"))
    log_in(fi_client, "bia@example.com")
    body = fi_client.get("/auth/export").json()
    assert body["account"]["email"] == "bia@example.com"
    assert body["operations"] == []


def test_export_needs_a_session():
    with api_client() as c:
        c.post("/auth/logout")
        assert c.get("/auth/export").status_code == 401


def test_me_says_when_the_account_was_created(client):
    created = client.get("/auth/me").json()["created_at"]
    assert created.endswith(("Z", "+00:00"))  # UTC, even from SQLite


def test_change_password(client):
    wrong = client.post(
        "/auth/password", json={"current_password": "wrong one", "new_password": "a new one!"}
    )
    # 403, not 401: the session is fine, and the app must not log out.
    assert (wrong.status_code, wrong.json()["detail"]["code"]) == (403, "WRONG_PASSWORD")
    weak = client.post(
        "/auth/password", json={"current_password": "long enough", "new_password": "short"}
    )
    assert (weak.status_code, weak.json()["detail"]["code"]) == (422, "WEAK_PASSWORD")

    ok = client.post(
        "/auth/password", json={"current_password": "long enough", "new_password": "a new one!"}
    )
    assert ok.status_code == 204
    assert client.get("/auth/me").status_code == 200  # this session goes on
    login = {"email": "ana@example.com", "password": "a new one!"}
    assert client.post("/auth/login", json=login).status_code == 200


# --- password reset -----------------------------------------------------------


def reset_link_token(mailer: FakeMailer) -> str:
    (email,) = mailer.sent
    match = re.search(r"https://investtrack\.example/redefinir-senha#token=([\w-]+)", email.text)
    assert match, email.text
    assert match.group(0) in email.html
    return match.group(1)


def test_password_reset_by_email():
    mailer = FakeMailer()
    with api_client(mailer=mailer) as c:
        r = c.post("/auth/password-reset", json={"email": "ANA@example.com"})
        assert r.status_code == 204
        assert mailer.sent[0].to == "ana@example.com"
        token = reset_link_token(mailer)

        r = c.post("/auth/password-reset/confirm", json={"token": token, "new_password": "short"})
        assert (r.status_code, r.json()["detail"]["code"]) == (422, "WEAK_PASSWORD")
        new = {"token": token, "new_password": "a new one!"}
        assert c.post("/auth/password-reset/confirm", json=new).status_code == 204

        assert c.get("/auth/me").status_code == 401  # every session ended, this one too
        login = {"email": "ana@example.com", "password": "a new one!"}
        assert c.post("/auth/login", json=login).status_code == 200
        again = c.post("/auth/password-reset/confirm", json=new)
        assert (again.status_code, again.json()["detail"]["code"]) == (400, "INVALID_RESET_TOKEN")


def test_password_reset_answers_the_same_for_unknown_emails():
    mailer = FakeMailer()
    with api_client(mailer=mailer) as c:
        r = c.post("/auth/password-reset", json={"email": "nobody@example.com"})
    assert (r.status_code, r.content) == (204, b"")
    assert mailer.sent == []


def test_password_reset_link_ignores_the_host_header():
    mailer = FakeMailer()
    with api_client(mailer=mailer) as c:
        c.post(
            "/auth/password-reset",
            json={"email": "ana@example.com"},
            headers={"Host": "evil.example"},
        )
    reset_link_token(mailer)  # still the configured site
    assert "evil" not in mailer.sent[0].text


def test_password_reset_requests_are_throttled():
    with api_client() as c:
        for _ in range(3):
            c.post("/auth/password-reset", json={"email": "ana@example.com"})
        r = c.post("/auth/password-reset", json={"email": "ana@example.com"})
    assert (r.status_code, r.json()["detail"]["code"]) == (429, "TOO_MANY_RESET_REQUESTS")
    assert r.headers["Retry-After"]


def test_sign_ups_are_throttled_per_address():
    with api_client() as c:  # its own sign-up (ana) is the first of the 10 per hour
        for i in range(8):
            assert (
                c.post(
                    "/auth/register",
                    json={"email": f"user{i}@example.com", "password": "long enough"},
                ).status_code
                == 201
            )
        # A taken email counts too: probing must cost the same as creating.
        taken = c.post(
            "/auth/register", json={"email": "ana@example.com", "password": "long enough"}
        )
        assert taken.status_code == 409
        r = c.post("/auth/register", json={"email": "new@example.com", "password": "long enough"})
    assert (r.status_code, r.json()["detail"]["code"]) == (429, "TOO_MANY_SIGNUPS")
    assert r.headers["Retry-After"]


def test_a_failing_mailer_does_not_change_the_answer():
    class Down:
        def send(self, email):
            raise EmailUnavailableError("provider down")

    with api_client(mailer=Down()) as c:
        r = c.post("/auth/password-reset", json={"email": "ana@example.com"})
    assert r.status_code == 204


# --- B3 statement import -----------------------------------------------------

XLSX = {"Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
FILE = statement(
    trade(day="05/01/2026", qty=100, price=30),
    trade(day="05/01/2026", market="Mercado Fracionário", ticker="PETR4F", qty=5, price=30),
    trade(day="10/03/2026", kind="Venda", qty=50, price=50),
    trade(day="10/03/2026", market="Opção de Compra", ticker="PETRK300"),
)


def test_preview_saves_nothing(client):
    body = client.post("/imports/b3/preview", content=FILE, headers=XLSX).json()
    assert (body["imported"], body["new"], body["skipped"]) == (False, 3, 1)
    assert [r["ticker"] for r in body["rows"]] == ["PETR4"] * 3
    assert body["skipped_rows"][0]["reason"] == "UNSUPPORTED_MARKET"
    assert client.get("/operations").json() == []


def test_import_and_import_again(client):
    first = client.post("/imports/b3", content=FILE, headers=XLSX).json()
    assert first["imported"] is True
    assert [r["status"] for r in first["rows"]] == ["IMPORTED"] * 3
    petr = client.get("/portfolio").json()["positions"][0]
    assert (petr["quantity"], petr["avg_price"]) == ("55", "30.00")
    assert client.get("/operations").json()[0]["fees"] == "0"  # the statement has no fees

    again = client.post("/imports/b3", content=FILE, headers=XLSX).json()
    assert (again["new"], again["duplicates"]) == (0, 3)
    assert len(client.get("/operations").json()) == 3


def test_typed_operation_is_recognized(client):
    client.post("/operations", json=op(qty="100", price="30", fees="4.90", day="2026-01-05"))
    body = client.post("/imports/b3/preview", content=FILE, headers=XLSX).json()
    assert [r["status"] for r in body["rows"]] == ["DUPLICATE", "NEW", "NEW"]


def test_sale_without_shares_is_rejected_with_the_reason(client):
    sale = statement(trade(day="20/10/2026", kind="Venda", ticker="RECV3F", qty=9, price=12.66))
    body = client.post("/imports/b3", content=sale, headers=XLSX).json()
    assert body["rejected"] == 1
    assert body["rows"][0]["error"]["code"] == "INSUFFICIENT_POSITION"
    assert body["rows"][0]["error"]["available"] == "0"
    assert client.get("/operations").json() == []


def test_new_ticker_gets_a_guessed_type(client):
    fii = statement(trade(ticker="HGLG11", qty=10, price=158.4))
    client.post("/imports/b3", content=fii, headers=XLSX)
    assert client.get("/operations").json()[0]["ticker"] == "HGLG11"


def test_invalid_statement(client):
    r = client.post("/imports/b3/preview", content=b"not a spreadsheet", headers=XLSX)
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "INVALID_STATEMENT")


def test_too_large_is_refused_before_reading(client):
    big = b"x" * (5 * 1024 * 1024 + 1)
    r = client.post("/imports/b3/preview", content=big, headers=XLSX)
    assert (r.status_code, r.json()["detail"]["code"]) == (413, "FILE_TOO_LARGE")


# --- serving the web app -----------------------------------------------------


@pytest.fixture
def web_client(tmp_path):
    """The API plus a fake build of the web app, as deployed."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>InvestTrack</title>")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log(1)")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path.parent / "secret.txt").write_text("outside the build")
    engine = fresh_engine()
    app = create_app(
        engine=engine,
        price_provider=PRICES,
        events=StaticEvents(),
        market_data=StaticMarketData(),
        password_hasher=FAST_HASHER,
        web_dir=tmp_path,
    )
    with TestClient(app) as c:
        yield c
    engine.dispose()


@pytest.mark.parametrize("path", ["/", "/proventos", "/renda-fixa", "/rentabilidade?periodo=6M"])
def test_every_page_of_the_app_gets_index_html(web_client, path):
    r = web_client.get(path)
    assert r.status_code == 200
    assert "<title>InvestTrack</title>" in r.text
    assert r.headers["cache-control"] == "no-cache"  # always the newest build


def test_cnpj_lookups_wait_little_for_b3(web_client):
    """The report waits for them: a slow B3 must not hold it for long."""
    fetch_issuer = web_client.app.state.issuers._fetch_issuer
    assert fetch_issuer.__self__.timeout == 3


def test_built_assets_are_cached_forever(web_client):
    r = web_client.get("/assets/index-abc123.js")
    assert r.text == "console.log(1)"
    assert "immutable" in r.headers["cache-control"]
    assert web_client.get("/favicon.svg").text == "<svg/>"


def test_api_is_not_hidden_by_the_app(web_client):
    assert web_client.get("/api/health").json() == {"status": "ok"}
    r = web_client.get("/api/no-such-route")
    assert r.status_code == 404  # a typo in the API is an error, not the app's HTML
    assert r.headers["content-type"] == "application/json"


@pytest.mark.parametrize(
    "path", ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"]
)
def test_no_file_outside_the_build_is_served(web_client, path):
    assert "outside the build" not in web_client.get(path).text


def test_without_a_build_only_the_api_answers(client):
    assert client.get("http://testserver/").status_code == 404


# --- /tax --------------------------------------------------------------------


def sell_for_gain(
    c, ticker="PETR4", month="2026-01", buy_price="30", sell_price="50", qty="1000", **extra
):
    """Buy on the 2nd and sell on the 10th: a R$ 20,000 gain by default."""
    buy = c.post(
        "/operations",
        json=op(
            qty=qty,
            price=buy_price,
            ticker=ticker,
            day=f"{month}-02",
            asset_type="FII" if ticker.endswith("11") else "STOCK",
            **extra,
        ),
    )
    sale = c.post(
        "/operations",
        json=op("SELL", qty=qty, price=sell_price, ticker=ticker, day=f"{month}-10"),
    )
    assert buy.status_code == 201 and sale.status_code == 201
    return sale.json()["id"]


def fix_today(c, day: date):
    c.app.dependency_overrides[get_today] = lambda: day


def months_by_start(c, year=2026):
    return {m["month"]: m for m in c.get(f"/tax/{year}").json()["months"]}


def test_tax_needs_login():
    with api_client() as c:
        c.cookies.clear()
        assert c.get("/tax/2026").status_code == 401
        assert c.get("/tax/settings").status_code == 401
        assert c.put("/tax/darf/2026/1", json={"paid_on": "2026-02-20"}).status_code == 401


def test_tax_year_without_sales_is_empty(client):
    r = client.get("/tax/2026")
    assert r.status_code == 200
    assert r.json() == {
        "year": 2026,
        "months": [],
        "comum_loss_end": "0.00",
        "fii_loss_end": "0.00",
        "start_month": None,
    }


def test_tax_year_months_and_status(client):
    fix_today(client, date(2026, 3, 15))
    sell_for_gain(client, month="2026-01")  # R$ 3,000 tax, due 2026-02-27
    # FII gain of R$ 20: R$ 4 of tax, under R$ 10, carried to March.
    sell_for_gain(
        client, ticker="HGLG11", month="2026-02", buy_price="100", sell_price="100.2", qty="100"
    )
    sell_for_gain(client, month="2026-03")  # still within its due date
    body = client.get("/tax/2026").json()
    assert body["start_month"] == "2026-01-01"
    jan, feb, mar = body["months"]
    assert (jan["month"], jan["status"], jan["due_date"]) == ("2026-01-01", "OVERDUE", "2026-02-27")
    assert (jan["stock_sales"], jan["comum_result"], jan["comum_tax"]) == (
        "50000.00",
        "20000.00",
        "3000.00",
    )
    assert (jan["irrf"], jan["darf"], jan["carried_out"]) == ("2.50", "2997.50", "0.00")
    assert (feb["status"], feb["fii_result"], feb["fii_tax"]) == ("CARRIED", "20.00", "4.00")
    assert (feb["darf"], feb["carried_out"]) == ("0.00", "4.00")
    assert (mar["status"], mar["darf"]) == ("DUE", "3001.50")  # R$ 4 carried in
    assert all(m["paid_on"] is None and m["paid_amount"] is None for m in body["months"])


def test_months_are_limited_to_the_requested_year(client):
    fix_today(client, date(2026, 1, 31))
    sell_for_gain(client, month="2025-12")
    sell_for_gain(client, month="2026-01")
    assert [m["month"] for m in client.get("/tax/2025").json()["months"]] == ["2025-12-01"]
    assert [m["month"] for m in client.get("/tax/2026").json()["months"]] == ["2026-01-01"]


def test_mark_paid_then_edit_trade_shows_paid_amount_differs(client):
    fix_today(client, date(2026, 2, 1))
    sale_id = sell_for_gain(client)
    r = client.put("/tax/darf/2026/1", json={"paid_on": "2026-02-20"})
    assert r.status_code == 200
    jan = months_by_start(client)["2026-01-01"]
    assert (jan["status"], jan["paid_on"], jan["paid_amount"]) == ("PAID", "2026-02-20", "2997.50")
    assert jan["warnings"] == ["SALES_WITHOUT_FEES"]

    # Selling for less afterwards: the DARF is now smaller than what was paid.
    edit = client.put(
        f"/operations/{sale_id}", json=op("SELL", qty="1000", price="45", day="2026-01-10")
    )
    assert edit.status_code == 200
    jan = months_by_start(client)["2026-01-01"]
    assert jan["status"] == "PAID"
    assert jan["darf"] == "2247.75"
    assert jan["paid_amount"] == "2997.50"
    assert jan["warnings"] == ["SALES_WITHOUT_FEES", "PAID_AMOUNT_DIFFERS"]

    assert client.delete("/tax/darf/2026/1").status_code == 204
    jan = months_by_start(client)["2026-01-01"]
    assert (jan["status"], jan["paid_on"]) == ("DUE", None)
    assert jan["warnings"] == ["SALES_WITHOUT_FEES"]


def test_cannot_mark_paid_a_month_with_nothing_to_pay(client):
    fix_today(client, date(2026, 3, 1))
    sell_for_gain(
        client, ticker="HGLG11", month="2026-02", buy_price="100", sell_price="100.2", qty="100"
    )
    r = client.put("/tax/darf/2026/2", json={"paid_on": "2026-03-10"})
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "NOTHING_TO_PAY")
    r = client.put("/tax/darf/2026/6", json={"paid_on": "2026-07-10"})
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "MONTH_NOT_CALCULATED")
    assert client.put("/tax/darf/2026/13", json={"paid_on": "2026-07-10"}).status_code == 422


def test_tax_detail_lists_sales_with_group(client):
    fix_today(client, date(2026, 2, 1))
    sell_for_gain(client)
    sell_for_gain(client, ticker="HGLG11", buy_price="100", sell_price="110")
    r = client.get("/tax/2026/1")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "DUE"
    sales = {s["ticker"]: s for s in body["sales"]}
    assert sales["PETR4"] == {
        "ticker": "PETR4",
        "tax_class": "STOCK",
        "date": "2026-01-10",
        "quantity": "1000",
        "sale_value": "50000.00",
        "cost": "30000.00",
        "fees": "0.00",
        "result": "20000.00",
        "group": "COMUM",
    }
    assert (sales["HGLG11"]["tax_class"], sales["HGLG11"]["group"]) == ("FII", "FII")
    assert body["comum"] == {
        "result": "20000.00",
        "loss_before": "0.00",
        "loss_used": "0.00",
        "loss_after": "0.00",
        "tax": "3000.00",
    }
    assert body["fii"]["result"] == "10000.00"
    assert body["stock_exempt"] is False
    assert {"irrf_used", "irrf_carry", "carried_in"} <= body.keys()


def test_tax_detail_outside_calculated_months_is_404(client):
    fix_today(client, date(2026, 3, 1))
    sell_for_gain(client)
    for url in ("/tax/2025/12", "/tax/2026/6", "/tax/2026/1"):
        expected = 200 if url.endswith("/1") else 404
        r = client.get(url)
        assert r.status_code == expected, url
        if expected == 404:
            assert r.json()["detail"]["code"] == "MONTH_NOT_CALCULATED"
    assert client.get("/tax/2026/13").status_code == 422


def test_settings_round_trip_and_validation(client):
    r = client.get("/tax/settings")
    assert r.json() == {"start_month": None, "comum_loss": "0.00", "fii_loss": "0.00"}
    body = {"start_month": "2026-02-01", "comum_loss": "100.50", "fii_loss": "7"}
    r = client.put("/tax/settings", json=body)
    assert r.status_code == 200
    expected = {"start_month": "2026-02-01", "comum_loss": "100.50", "fii_loss": "7.00"}
    assert r.json() == expected
    assert client.get("/tax/settings").json() == expected
    # The opening loss shows in the year.
    fix_today(client, date(2026, 3, 1))
    year = client.get("/tax/2026").json()
    assert year["comum_loss_end"] == "100.50"
    assert [m["month"] for m in year["months"]] == ["2026-02-01", "2026-03-01"]

    for bad in (
        {**body, "start_month": "2026-02-15"},
        {**body, "comum_loss": "-1"},
        {**body, "fii_loss": "-0.01"},
    ):
        r = client.put("/tax/settings", json=bad)
        assert (r.status_code, r.json()["detail"]["code"]) == (422, "INVALID_TAX_SETTINGS")
    assert client.get("/tax/settings").json() == expected


def test_tax_class_correction_changes_the_tax(client):
    fix_today(client, date(2026, 2, 1))
    sell_for_gain(client)
    assert months_by_start(client)["2026-01-01"]["darf"] == "2997.50"

    r = client.put("/tax/classes/petr4", json={"tax_class": "FII"})
    assert r.status_code == 200
    assert r.json() == {"ticker": "PETR4", "tax_class": "FII"}
    jan = months_by_start(client)["2026-01-01"]
    assert (jan["fii_tax"], jan["comum_tax"], jan["darf"]) == ("4000.00", "0.00", "3997.50")

    # Fixed-income ETFs are taxed by the fund: out of the calculation, with a warning.
    client.put("/tax/classes/PETR4", json={"tax_class": "FIXED_INCOME_ETF"})
    jan = months_by_start(client)["2026-01-01"]
    assert (jan["status"], jan["darf"]) == ("NO_TAX", "0.00")
    assert "EXCLUDED_ASSETS" in jan["warnings"]

    # Back to its type: the correction is gone.
    client.put("/tax/classes/PETR4", json={"tax_class": "STOCK"})
    assert months_by_start(client)["2026-01-01"]["darf"] == "2997.50"


def test_tax_class_of_a_ticker_never_traded_is_404(client):
    r = client.put("/tax/classes/VALE3", json={"tax_class": "ETF"})
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "TICKER_NOT_TRADED")


def test_warnings_for_same_day_trades_and_sales_without_fees(client):
    fix_today(client, date(2026, 2, 1))
    client.post("/operations", json=op(qty="100", price="30", day="2026-01-10"))
    client.post("/operations", json=op("SELL", qty="100", price="31", day="2026-01-10"))
    jan = months_by_start(client)["2026-01-01"]
    assert set(jan["warnings"]) == {"SAME_DAY_TRADES", "SALES_WITHOUT_FEES"}


# --- /tax/{year}/declaration -------------------------------------------------

PETROBRAS = Issuer("33000167000101", "PETROLEO BRASILEIRO S.A. PETROBRAS")
HGLG = Issuer("11728688000147", "CSHG LOGISTICA FII")
BANK = "60701190000104"


def declaration_client(**overrides):
    """One stock, one FII, a CDB and an LCI in 2026, with dividends, a JCP
    and an FII distribution; B3 knows both CNPJs; 2026 is over."""
    settings = {
        "market_data": ONE_PERCENT_A_DAY,
        "events": StaticEvents(
            income=[
                event("DIVIDEND", "2026-03-10", "2026-03-31", "1.00"),  # 100 x 1 = 100
                event("JCP", "2026-06-10", "2026-06-30", "0.50"),  # 50, 42.50 net
                event("DISTRIBUTION", "2026-02-10", "2026-02-14", "1.10", ticker="HGLG11"),
            ]
        ),
        "issuers_for": lambda engine: StaticIssuers({"PETR4": PETROBRAS, "HGLG11": HGLG}, engine),
        **overrides,
    }
    return api_client(**settings)


def hold_the_portfolio(c) -> tuple[int, int]:
    """The trades of declaration_client; returns the CDB's and the LCI's ids."""
    fix_today(c, date(2027, 1, 15))
    petr = op(qty="100", price="30", day="2025-12-01")
    assert c.post("/operations", json=petr).status_code == 201
    fii = op(qty="10", price="160", ticker="HGLG11", day="2026-01-05", asset_type="FII")
    assert c.post("/operations", json=fii).status_code == 201
    cdb = c.post("/fixed-income", json=fixed(product="CDB", name="CDB Banco X")).json()
    lci = c.post("/fixed-income", json=fixed()).json()
    redeem = c.put(f"/fixed-income/{lci['id']}/redemption", json={"redeemed_on": "2026-03-04"})
    assert redeem.status_code == 200
    return cdb["id"], lci["id"]


def warnings_by_code(body) -> dict[str, dict]:
    return {w["code"]: w for w in body["warnings"]}


def test_declaration_has_every_section():
    with declaration_client() as c:
        cdb_id, lci_id = hold_the_portfolio(c)
        assert c.put(f"/fixed-income/{cdb_id}/cnpj", json={"cnpj": BANK}).status_code == 200
        r = c.get("/tax/2026/declaration")
        assert r.status_code == 200
        body = r.json()
    assert (body["year"], body["partial"], body["end"], body["codes_year"]) == (
        2026,
        False,
        "2026-12-31",
        2026,
    )
    assets = {a["ticker"]: a for a in body["assets"]}
    assert assets["PETR4"] == {
        "ticker": "PETR4",
        "tax_class": "STOCK",
        "group": "03",
        "code": "01",
        "quantity_before": "100",
        "cost_before": "3000.00",
        "quantity": "100",
        "avg_price": "30.00",
        "cost": "3000.00",
        "cnpj": "33000167000101",  # raw: the page formats it
        "cnpj_corrected": False,  # B3's
        "name": "PETROLEO BRASILEIRO S.A. PETROBRAS",
    }
    assert (assets["HGLG11"]["group"], assets["HGLG11"]["code"]) == ("07", "03")
    assert (assets["HGLG11"]["quantity_before"], assets["HGLG11"]["cost"]) == ("0", "1600.00")
    assert assets["HGLG11"]["cnpj"] == HGLG.cnpj

    # The LCI was redeemed during 2026: it was not held on either 31/12.
    [cdb] = body["fixed_income"]
    assert cdb == {
        "id": cdb_id,
        "name": "CDB Banco X",
        "product": "CDB",
        "group": "04",
        "code": "02",
        "value_before": "0.00",
        "value": "1020.10",  # gross, 1000 x 1.01 x 1.01
        "estimated": False,
        "cnpj": BANK,
    }

    def lines(section):
        return [
            (x["line"], x["cnpj"], x["name"], x["tickers"], x["fixed_income_ids"], x["amount"])
            for x in section
        ]

    assert lines(body["isentos"]) == [
        ("09", PETROBRAS.cnpj, PETROBRAS.name, ["PETR4"], [], "100.00"),
        ("12", None, "LCI Banco X", [], [lci_id], "20.10"),  # gain of the redemption
        ("26", HGLG.cnpj, HGLG.name, ["HGLG11"], [], "11.00"),
    ]
    assert lines(body["exclusiva"]) == [
        ("10", PETROBRAS.cnpj, PETROBRAS.name, ["PETR4"], [], "42.50")
    ]

    assert len(body["variable_income"]) == 12
    assert not any(m["calculated"] for m in body["variable_income"])  # no sales
    # Only the LCI misses its bank's CNPJ; no sale, so no BEFORE_START.
    assert body["warnings"] == [
        {
            "code": "MISSING_CNPJ",
            "tickers": [],
            "fixed_income_ids": [lci_id],
            "treasury_ids": [],
            "months": [],
            "monthly_warning": None,
        }
    ]


def test_declaration_names_the_investment_of_a_cdb_opened_and_redeemed_in_the_year():
    """Not held on either 31/12, so no Bens e Direitos item: the income line
    carries the investment's id, so the page can still ask its bank's CNPJ."""
    with declaration_client() as c:
        fix_today(c, date(2027, 1, 15))
        cdb = c.post("/fixed-income", json=fixed(product="CDB", name="CDB Banco Y")).json()
        redeem = c.put(f"/fixed-income/{cdb['id']}/redemption", json={"redeemed_on": "2026-03-04"})
        assert redeem.status_code == 200
        body = c.get("/tax/2026/declaration").json()
        assert c.put(f"/fixed-income/{cdb['id']}/cnpj", json={"cnpj": BANK}).status_code == 200
        with_bank = c.get("/tax/2026/declaration").json()

    assert body["fixed_income"] == []
    [line] = body["exclusiva"]
    assert (line["line"], line["cnpj"], line["name"], line["fixed_income_ids"]) == (
        "06",
        None,
        "CDB Banco Y",
        [cdb["id"]],
    )
    assert warnings_by_code(body)["MISSING_CNPJ"]["fixed_income_ids"] == [cdb["id"]]

    # With the bank's CNPJ, the line is the bank's and still names the investment.
    [line] = with_bank["exclusiva"]
    assert (line["cnpj"], line["name"], line["fixed_income_ids"]) == (
        BANK,
        "CDB Banco Y",
        [cdb["id"]],
    )
    assert "MISSING_CNPJ" not in warnings_by_code(with_bank)


def test_declaration_without_cnpjs_from_b3():
    def b3_down(ticker: str, is_fund: bool):
        raise SourceDownError("B3 is down")

    with declaration_client(issuers_for=lambda engine: StoredIssuers(engine, b3_down)) as c:
        cdb_id, lci_id = hold_the_portfolio(c)
        r = c.get("/tax/2026/declaration")
    assert r.status_code == 200
    body = r.json()
    assert [a["cnpj"] for a in body["assets"]] == [None, None]
    # Without a CNPJ, one line per ticker.
    assert [(x["line"], x["cnpj"], x["tickers"]) for x in body["isentos"]][0] == (
        "09",
        None,
        ["PETR4"],
    )
    missing = warnings_by_code(body)["MISSING_CNPJ"]
    assert missing["tickers"] == ["HGLG11", "PETR4"]
    assert missing["fixed_income_ids"] == sorted([cdb_id, lci_id])


def test_declaration_of_a_user_with_nothing(client):
    fix_today(client, date(2027, 1, 15))
    r = client.get("/tax/2026/declaration")
    assert r.status_code == 200
    body = r.json()
    assert body["assets"] == body["fixed_income"] == body["isentos"] == body["exclusiva"] == []
    assert body["warnings"] == []
    rows = body["variable_income"]
    assert [m["month"] for m in rows] == [f"2026-{n:02}-01" for n in range(1, 13)]
    assert rows[0] == {
        "month": "2026-01-01",
        "calculated": False,
        "comum_result": "0.00",
        "fii_result": "0.00",
        "comum_irrf": "0.00",
        "fii_irrf": "0.00",
        "comum_paid": None,
        "fii_paid": None,
        "comum_loss_before": "0.00",
        "fii_loss_before": "0.00",
    }


def test_current_year_is_a_preview_until_today():
    with declaration_client() as c:
        hold_the_portfolio(c)
        fix_today(c, date(2026, 3, 20))
        body = c.get("/tax/2026/declaration").json()
    assert (body["partial"], body["end"]) == (True, "2026-03-20")
    # The dividend is paid on 31/03 and the JCP in June: not yet.
    assert [x["line"] for x in body["isentos"]] == ["12", "26"]
    assert body["exclusiva"] == []


def test_declaration_carries_the_months_before_the_start_and_monthly_warnings(client):
    fix_today(client, date(2027, 1, 15))
    sell_for_gain(client, month="2026-03")  # a sale without fees
    client.put(
        "/tax/settings",
        json={"start_month": "2026-02-01", "comum_loss": "0", "fii_loss": "0"},
    )
    client.put("/tax/darf/2026/3", json={"paid_on": "2026-04-20"})
    body = client.get("/tax/2026/declaration").json()
    rows = {m["month"]: m for m in body["variable_income"]}
    assert rows["2026-01-01"]["calculated"] is False
    march = rows["2026-03-01"]
    assert (march["calculated"], march["comum_result"]) == (True, "20000.00")
    # The IRRF and the DARF paid are all Comum's: no FII sale.
    assert (march["comum_irrf"], march["fii_irrf"]) == ("2.50", "0.00")
    assert (march["comum_paid"], march["fii_paid"]) == ("2997.50", "0.00")
    warnings = warnings_by_code(body)
    assert warnings["BEFORE_START"]["months"] == ["2026-01-01"]
    assert warnings["MONTHLY"]["monthly_warning"] == "SALES_WITHOUT_FEES"
    assert warnings["MONTHLY"]["months"] == ["2026-03-01"]


def test_declaration_warns_of_income_maybe_missing():
    with declaration_client() as c:
        hold_the_portfolio(c)
        with Session(c.app.state.engine) as s:
            # Events first synced in 2027: B3's year of history doesn't reach 2026-01-01.
            synced = datetime(2027, 1, 10, tzinfo=UTC)
            s.add(EventSync(ticker="PETR4", synced_at=synced, first_synced_at=synced))
            s.commit()
        body = c.get("/tax/2026/declaration").json()
    assert warnings_by_code(body)["INCOME_MAYBE_MISSING"]["tickers"] == ["PETR4"]


def test_cnpj_correction(shared_engine):
    issuers = StaticIssuers({"PETR4": PETROBRAS}, shared_engine)
    events = StaticEvents(income=[event("DIVIDEND", "2026-03-10", "2026-03-31", "1.00")])
    with (
        api_client(engine=shared_engine, issuers=issuers, events=events) as ana,
        api_client(engine=shared_engine, issuers=issuers, events=events) as bia,
    ):
        log_in(bia, "bia@example.com")
        for c in (ana, bia):
            fix_today(c, date(2027, 1, 15))
            c.post("/operations", json=op(day="2026-01-05"))

        r = ana.put("/tax/cnpj/petr4", json={"cnpj": "60.746.948/0001-12"})
        assert r.status_code == 200
        assert r.json() == {"ticker": "PETR4", "cnpj": "60746948000112"}

        def cnpj(c):
            return c.get("/tax/2026/declaration").json()["assets"][0]["cnpj"]

        def corrected(c):
            """Whether the asset's and its income line's CNPJ are the user's own."""
            body = c.get("/tax/2026/declaration").json()
            return body["assets"][0]["cnpj_corrected"], body["isentos"][0]["cnpj_corrected"]

        assert (cnpj(ana), cnpj(bia)) == ("60746948000112", PETROBRAS.cnpj)
        assert (corrected(ana), corrected(bia)) == ((True, True), (False, False))

        r = ana.put("/tax/cnpj/PETR4", json={"cnpj": "60.746.948/0001-13"})
        assert (r.status_code, r.json()["detail"]["code"]) == (422, "INVALID_CNPJ")
        for ticker in ("VALE3", "A" * 13):
            r = ana.put(f"/tax/cnpj/{ticker}", json={"cnpj": PETROBRAS.cnpj})
            assert (r.status_code, r.json()["detail"]["code"]) == (404, "TICKER_NOT_TRADED")

        assert ana.delete("/tax/cnpj/PETR4").status_code == 204
        assert cnpj(ana) == PETROBRAS.cnpj  # back to B3's
        assert corrected(ana) == (False, False)


def test_declaration_warns_of_bonus_shares_without_cost():
    """Their cost would go in as zero and line 18 would be left out."""
    bonus = StockEvent("PETR4", StockEventType.BONUS, date(2026, 2, 1), Decimal("1.1"))
    old_bonus = StockEvent("VALE3", StockEventType.BONUS, date(2024, 6, 3), Decimal("1.1"))
    with api_client(events=StaticEvents(stock=[bonus, old_bonus])) as c:
        fix_today(c, date(2026, 1, 20))
        c.post("/operations", json=op(qty="100", price="30", day="2026-01-05"))
        # VALE3 was sold out before 2026: not in this declaration.
        c.post("/operations", json=op(ticker="VALE3", day="2024-01-05"))
        c.post("/operations", json=op("SELL", qty="110", ticker="VALE3", day="2024-12-02"))
        before_the_bonus = c.get("/tax/2026/declaration").json()
        fix_today(c, date(2027, 1, 15))
        missing = c.get("/tax/2026/declaration").json()
        c.put("/stock-events/PETR4/2026-02-01/unit-cost", json={"unit_cost": "4"})
        with_cost = c.get("/tax/2026/declaration").json()

    assert "BONUS_COST_MISSING" not in warnings_by_code(before_the_bonus)  # a preview's future
    assert warnings_by_code(missing)["BONUS_COST_MISSING"]["tickers"] == ["PETR4"]
    assert "BONUS_COST_MISSING" not in warnings_by_code(with_cost)


def test_fixed_income_cnpj(fi_client):
    created = fi_client.post("/fixed-income", json=fixed()).json()
    assert created["issuer_cnpj"] is None
    url = f"/fixed-income/{created['id']}/cnpj"
    r = fi_client.put(url, json={"cnpj": "60.701.190/0001-04"})
    assert r.status_code == 200
    assert (r.json()["issuer_cnpj"], r.json()["gross"]) == (BANK, created["gross"])
    r = fi_client.put(url, json={"cnpj": "60.701.190/0001-05"})
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "INVALID_CNPJ")
    assert fi_client.put(url, json={"cnpj": None}).json()["issuer_cnpj"] is None
    r = fi_client.put("/fixed-income/999/cnpj", json={"cnpj": BANK})
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "FIXED_INCOME_NOT_FOUND")


def test_declaration_warns_of_large_dividends_and_income_to_review():
    events = StaticEvents(
        income=[
            event("DIVIDEND", "2026-03-10", "2026-03-31", "1.00"),  # R$ 60,000 in one month
            event("DIVIDEND", "2026-03-10", "2026-03-31", "1.00", ticker="AAPL34"),  # a BDR
        ]
    )
    with api_client(events=events) as c:
        fix_today(c, date(2027, 1, 15))
        c.post("/operations", json=op(qty="60000", price="30", day="2026-01-05"))
        bdr = op(qty="10", price="50", ticker="AAPL34", day="2026-01-05", asset_type="BDR")
        assert c.post("/operations", json=bdr).status_code == 201
        warnings = warnings_by_code(c.get("/tax/2026/declaration").json())
    assert (warnings["LARGE_DIVIDENDS"]["tickers"], warnings["LARGE_DIVIDENDS"]["months"]) == (
        ["PETR4"],
        ["2026-03-01"],
    )
    assert warnings["INCOME_TO_REVIEW"]["tickers"] == ["AAPL34"]
    assert warnings["MISSING_CNPJ"]["tickers"] == ["AAPL34", "PETR4"]  # BDRs too


def test_declaration_of_a_year_not_started_is_refused(client):
    fix_today(client, date(2026, 12, 5))
    for year in (2027, 2028):
        r = client.get(f"/tax/{year}/declaration")
        assert (r.status_code, r.json()["detail"]["code"]) == (422, "YEAR_NOT_STARTED")
    assert client.get("/tax/2026/declaration").status_code == 200


def declaration_queries(tickers: int) -> int:
    """SQL statements of one opening of the declaration, CNPJs already looked up."""
    engine = fresh_engine()
    count = 0

    def counted(*_):
        nonlocal count
        count += 1

    def fetch(ticker, is_fund):
        return PETROBRAS

    try:
        issuers = lambda e: StoredIssuers(e, fetch)  # noqa: E731
        with api_client(engine=engine, issuers_for=issuers) as c:
            fix_today(c, date(2027, 1, 15))
            for i in range(tickers):
                buy = op(ticker=f"TST{i}3", day="2025-06-01")
                assert c.post("/operations", json=buy).status_code == 201
            assert c.get("/tax/2026/declaration").status_code == 200  # looks the CNPJs up
            sa_event.listen(engine, "before_cursor_execute", counted)
            assert c.get("/tax/2026/declaration").status_code == 200
            sa_event.remove(engine, "before_cursor_execute", counted)
    finally:
        engine.dispose()
    return count


def test_declaration_queries_do_not_grow_with_the_portfolio():
    # Each statement is a round trip to the hosted database: one per asset
    # would make a large portfolio's report slow to open.
    assert declaration_queries(12) == declaration_queries(2)


@pytest.mark.parametrize("path", ["/api/docs", "/api/openapi.json"])
def test_api_docs_are_hidden_by_default(monkeypatch, path):
    """The schema maps every route: in production nobody outside needs it."""
    monkeypatch.delenv("API_DOCS", raising=False)
    assert TestClient(create_app(password_hasher=FAST_HASHER)).get(path).status_code == 404


@pytest.mark.parametrize("path", ["/api/docs", "/api/openapi.json"])
def test_api_docs_show_when_asked(monkeypatch, path):
    monkeypatch.setenv("API_DOCS", "1")
    assert TestClient(create_app(password_hasher=FAST_HASHER)).get(path).status_code == 200
