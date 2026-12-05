"""Goal wallets over the API: CRUD, the `wallet` scope of every page, where
rows go when written and moved, and the tax that ignores all of it."""

from datetime import date
from decimal import Decimal

import pytest

from investtrack.storage.events import StaticEvents
from investtrack.storage.market_data import StaticMarketData
from investtrack.storage.prices import StaticPriceProvider
from tests.conftest import fresh_engine
from tests.test_api import (
    XLSX,
    api_client,
    event,
    fix_today,
    fixed,
    log_in,
    op,
    split_event,
)
from tests.test_b3_statement import statement, trade

MON, TUE, WED = date(2026, 3, 2), date(2026, 3, 3), date(2026, 3, 4)

# Closes for PETR4 and the CDI and Ibovespa, so performance and fixed income have values.
MARKET = StaticMarketData(
    closes={"PETR4": {MON: Decimal("30"), TUE: Decimal("30"), WED: Decimal("30")}},
    series={
        "CDI": {MON: Decimal("1"), TUE: Decimal("1")},
        "IBOV": {MON: Decimal("100"), TUE: Decimal("100"), WED: Decimal("100")},
    },
    last_day=WED,
)


@pytest.fixture
def client():
    with api_client() as c:
        yield c


@pytest.fixture
def shared_engine():
    engine = fresh_engine()
    yield engine
    engine.dispose()


def new_wallet(c, name="Viagem", **goal) -> int:
    r = c.post("/wallets", json={"name": name, **goal})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def code(r) -> tuple[int, str]:
    return r.status_code, r.json()["detail"]["code"]


def income(amount, day="2026-03-03", **extra):
    return {"ticker": "PETR4", "income_type": "DIVIDEND", "date": day, "amount": amount, **extra}


# --- CRUD ----------------------------------------------------------------------


def test_wallet_crud_and_errors(client):
    r = client.post(
        "/wallets", json={"name": " Viagem ", "goal_amount": "1000", "goal_month": "2027-12-15"}
    )
    assert r.status_code == 201
    wallet = r.json()
    assert (wallet["name"], wallet["goal_amount"], wallet["goal_month"]) == (
        "Viagem",
        "1000.00",
        "2027-12-01",  # any day of the month is the month
    )
    assert Decimal(wallet["current"]) == 0  # an empty wallet is worth nothing, not unknown

    assert code(client.post("/wallets", json={"name": "viagem"})) == (409, "WALLET_NAME_TAKEN")
    assert code(client.post("/wallets", json={"name": "Geral"})) == (409, "WALLET_NAME_TAKEN")
    only_amount = {"name": "Casa", "goal_amount": "1000"}
    assert code(client.post("/wallets", json=only_amount)) == (422, "INVALID_GOAL")
    zero = {"name": "Casa", "goal_amount": "0", "goal_month": "2027-01-01"}
    assert code(client.post("/wallets", json=zero)) == (422, "INVALID_GOAL")
    assert code(client.post("/wallets", json={"name": "   "})) == (422, "INVALID_WALLET")
    assert client.post("/wallets", json={"name": "x" * 41}).status_code == 422

    other = new_wallet(client, "Casa")
    assert [w["name"] for w in client.get("/wallets").json()] == ["Viagem", "Casa"]

    # Renaming and clearing the goal.
    r = client.put(f"/wallets/{wallet['id']}", json={"name": "Férias"})
    assert r.status_code == 200
    assert (r.json()["name"], r.json()["goal_amount"], r.json()["progress"]) == (
        "Férias",
        None,
        None,
    )
    taken = client.put(f"/wallets/{wallet['id']}", json={"name": "casa"})
    assert code(taken) == (409, "WALLET_NAME_TAKEN")

    # Deleting moves the content to Geral.
    client.post("/operations", json=op(wallet_id=other))
    assert client.delete(f"/wallets/{other}").status_code == 204
    assert [o["wallet_id"] for o in client.get("/operations").json()] == [None]
    assert code(client.delete(f"/wallets/{other}")) == (404, "WALLET_NOT_FOUND")
    assert code(client.put(f"/wallets/{other}", json={"name": "x"})) == (404, "WALLET_NOT_FOUND")
    assert code(client.get("/portfolio", params={"wallet": other})) == (404, "WALLET_NOT_FOUND")
    assert [w["name"] for w in client.get("/wallets").json()] == ["Férias"]


# --- the pages, scoped ---------------------------------------------------------


@pytest.fixture
def spread():
    """Geral holds 100 PETR4, an LCI and a dividend; the wallet 20 PETR4, an
    LCI and a smaller dividend. A 2-for-1 split on Wednesday."""
    events = StaticEvents(stock=[split_event("2026-03-04")])
    with api_client(market_data=MARKET, events=events) as c:
        fix_today(c, date(2026, 3, 10))
        wallet = new_wallet(c)
        assert c.post("/operations", json=op(qty="100", day="2026-03-02")).status_code == 201
        in_wallet = op(qty="20", day="2026-03-02", wallet_id=wallet)
        assert c.post("/operations", json=in_wallet).status_code == 201
        assert c.post("/income", json=income("50")).status_code == 201
        assert c.post("/income", json=income("10", wallet_id=wallet)).status_code == 201
        assert c.post("/fixed-income", json=fixed()).status_code == 201
        assert (
            c.post("/fixed-income", json=fixed(amount="500", wallet_id=wallet)).status_code == 201
        )
        yield c, wallet


# What each page shows of the setup above: everything, then the wallet only.
PAGES = {
    "/portfolio": (
        lambda b: [p["quantity"] for p in b["positions"]] + [b["totals"]["fixed_income"]],
        ["240", "1530.15"],  # 1020.10 + 510.05
        ["40", "510.05"],
    ),
    "/performance": (lambda b: b["points"][-1]["invested"], "5100.00", "1100.00"),
    "/income": (lambda b: [i["amount"] for i in b], ["50", "10"], ["10"]),
    "/income/monthly": (lambda b: [m["dividend"] for m in b], ["60.00"], ["10.00"]),
    "/operations": (lambda b: [o["quantity"] for o in b], ["100", "20"], ["20"]),
    "/stock-events": (
        lambda b: [(e["quantity_before"], e["quantity_after"]) for e in b],
        [("120", "240")],
        [("20", "40")],
    ),
    "/fixed-income": (lambda b: [f["amount"] for f in b], ["1000.00", "500.00"], ["500.00"]),
}


@pytest.mark.parametrize("path", PAGES)
def test_each_read_endpoint_with_and_without_wallet(spread, path):
    c, wallet = spread
    extract, everything, only_wallet = PAGES[path]
    all_rows = c.get(path)
    assert all_rows.status_code == 200, all_rows.text
    assert extract(all_rows.json()) == everything
    scoped = c.get(path, params={"wallet": wallet})
    assert scoped.status_code == 200, scoped.text
    assert extract(scoped.json()) == only_wallet


def test_rows_say_which_wallet_they_are_in(spread):
    c, wallet = spread
    assert [o["wallet_id"] for o in c.get("/operations").json()] == [None, wallet]
    assert [f["wallet_id"] for f in c.get("/fixed-income").json()] == [None, wallet]
    assert [i["wallet_id"] for i in c.get("/income").json()] == [None, wallet]


def test_computed_income_has_no_wallet():
    dividend = event("DIVIDEND", "2026-01-10", "2026-01-20", "1")
    with api_client(events=StaticEvents(income=[dividend])) as c:
        wallet = new_wallet(c)
        c.post("/operations", json=op(qty="10", day="2026-01-05", wallet_id=wallet))
        [computed] = c.get("/income", params={"wallet": wallet}).json()
        assert (computed["source"], computed["wallet_id"], computed["amount"]) == (
            "B3",
            None,
            "10",
        )


# --- another user's wallet ----------------------------------------------------


def test_other_users_wallet_is_not_found_everywhere(shared_engine):
    with api_client(engine=shared_engine) as ana:
        anas = new_wallet(ana)
        with api_client(engine=shared_engine) as bia:
            log_in(bia, "bia@example.com")
            not_found = (404, "WALLET_NOT_FOUND")
            for path in PAGES:
                assert code(bia.get(path, params={"wallet": anas})) == not_found, path
            for path in ("/imports/b3/preview", "/imports/b3"):
                r = bia.post(
                    path, params={"wallet": anas}, content=statement(trade()), headers=XLSX
                )
                assert code(r) == not_found, path

            assert code(bia.post("/operations", json=op(wallet_id=anas))) == not_found
            assert code(bia.post("/fixed-income", json=fixed(wallet_id=anas))) == not_found
            own = bia.post("/operations", json=op(day="2026-01-01")).json()
            assert code(bia.post("/income", json=income("1", wallet_id=anas))) == not_found
            edit = bia.put(f"/operations/{own['id']}", json=op(wallet_id=anas))
            assert code(edit) == not_found
            move = bia.post("/operations/move", json={"ids": [own["id"]], "wallet_id": anas})
            assert code(move) == not_found
            paid = bia.post("/income", json=income("1")).json()
            assert code(bia.put(f"/income/{paid['id']}/wallet", json={"wallet_id": anas})) == (
                not_found
            )
            lci = bia.post("/fixed-income", json=fixed()).json()
            assert code(bia.put(f"/fixed-income/{lci['id']}/wallet", json={"wallet_id": anas})) == (
                not_found
            )
            assert code(bia.put(f"/wallets/{anas}", json={"name": "Minha"})) == not_found
            assert code(bia.delete(f"/wallets/{anas}")) == not_found
            assert bia.get("/wallets").json() == []
        assert [w["id"] for w in ana.get("/wallets").json()] == [anas]


# --- goal progress ----------------------------------------------------------------


def test_wallet_progress():
    with api_client(price_provider=StaticPriceProvider({"PETR4": Decimal("41")})) as c:
        fix_today(c, date(2026, 12, 5))
        wallet = new_wallet(c, goal_amount="1000", goal_month="2027-12-01")
        c.post("/operations", json=op(qty="20", day="2026-01-05", wallet_id=wallet))
        c.post("/operations", json=op(qty="500", day="2026-01-05"))  # Geral: not the wallet's
        [w] = c.get("/wallets").json()
    assert Decimal(w["current"]) == Decimal("820")  # 20 x 41
    assert Decimal(w["progress"]) == Decimal("82")
    assert Decimal(w["left"]) == Decimal("180")
    assert (w["months_left"], w["reached"], w["past_deadline"]) == (13, False, False)


def test_wallet_progress_unknown_while_quote_missing(client):
    fix_today(client, date(2026, 12, 5))
    wallet = new_wallet(client, goal_amount="1000", goal_month="2026-12-01")
    no_goal = new_wallet(client, "Casa")
    client.post("/operations", json=op(ticker="VALE3", day="2026-01-05", wallet_id=wallet))
    client.post("/operations", json=op(qty="10", day="2026-01-05", wallet_id=no_goal))
    w, other = client.get("/wallets").json()
    assert (w["current"], w["left"], w["progress"]) == (None, None, None)
    assert (w["months_left"], w["reached"], w["past_deadline"]) == (1, False, False)
    # Without a goal there is no progress, but the value is still there.
    assert Decimal(other["current"]) == Decimal("380")  # 10 x 38
    assert (other["left"], other["progress"], other["months_left"]) == (None, None, None)
    assert (other["reached"], other["past_deadline"]) == (None, None)


def test_wallet_names_without_progress():
    """progress=false lists the wallets without valuing them: no quote is asked for."""

    asked: list[str] = []

    class CountingPrices(StaticPriceProvider):
        def get_quote(self, ticker):
            asked.append(ticker)
            return super().get_quote(ticker)

    with api_client(price_provider=CountingPrices({"PETR4": Decimal("41")})) as c:
        fix_today(c, date(2026, 12, 5))
        wallet = new_wallet(c, goal_amount="1000", goal_month="2027-12-01")
        c.post("/operations", json=op(qty="20", day="2026-01-05", wallet_id=wallet))
        asked.clear()
        [w] = c.get("/wallets", params={"progress": "false"}).json()
        assert asked == []
        c.get("/wallets")  # the full list does value it
        assert asked
    assert (w["id"], w["name"], w["goal_amount"], w["goal_month"]) == (
        wallet,
        "Viagem",
        "1000.00",
        "2027-12-01",
    )
    assert (w["current"], w["left"], w["progress"], w["months_left"]) == (None,) * 4
    assert (w["reached"], w["past_deadline"]) == (False, False)


# --- writing and moving ---------------------------------------------------------


def test_sale_error_says_where_the_shares_are(client):
    wallet = new_wallet(client, "Aposentadoria")
    client.post("/operations", json=op(qty="40", day="2026-01-05"))
    client.post("/operations", json=op(qty="60", day="2026-01-05", wallet_id=wallet))
    r = client.post("/operations", json=op("SELL", qty="100", day="2026-01-06"))
    assert code(r) == (422, "INSUFFICIENT_POSITION")
    detail = r.json()["detail"]
    assert (detail["available"], detail["requested"]) == ("40", "100")
    assert detail["elsewhere"] == [{"wallet_id": wallet, "quantity": "60"}]
    sale = op("SELL", qty="60", day="2026-01-06", wallet_id=wallet)
    assert client.post("/operations", json=sale).status_code == 201


def test_editing_moves_only_when_asked(client):
    wallet = new_wallet(client)
    created = client.post("/operations", json=op(wallet_id=wallet)).json()
    assert created["wallet_id"] == wallet
    kept = client.put(f"/operations/{created['id']}", json=op(fees="1")).json()
    assert (kept["wallet_id"], kept["fees"]) == (wallet, "1")
    moved = client.put(f"/operations/{created['id']}", json=op(wallet_id=None)).json()
    assert moved["wallet_id"] is None


def test_moving_rows(client):
    wallet = new_wallet(client)
    buy = client.post("/operations", json=op(qty="100", day="2026-01-05")).json()
    sale = client.post("/operations", json=op("SELL", qty="50", day="2026-01-06")).json()
    paid = client.post("/income", json=income("10", day="2026-01-07")).json()
    lci = client.post("/fixed-income", json=fixed()).json()

    # Moving only the buy would leave the sale without shares: nothing moves.
    r = client.post("/operations/move", json={"ids": [buy["id"]], "wallet_id": wallet})
    assert code(r) == (422, "INSUFFICIENT_POSITION")
    assert r.json()["detail"]["ticker"] == "PETR4"
    ids = [buy["id"], sale["id"]]
    unknown = client.post("/operations/move", json={"ids": [*ids, 999], "wallet_id": wallet})
    assert code(unknown) == (404, "OPERATION_NOT_FOUND")
    assert client.post("/operations/move", json={"ids": [], "wallet_id": wallet}).status_code == 422

    r = client.post("/operations/move", json={"ids": ids, "wallet_id": wallet})
    assert r.status_code == 204
    assert [o["wallet_id"] for o in client.get("/operations").json()] == [wallet, wallet]
    # The income went along: every operation of the ticker left Geral.
    assert [i["wallet_id"] for i in client.get("/income").json()] == [wallet]

    # Back to Geral one by one; income can't go where the ticker wasn't bought.
    r = client.post("/operations/move", json={"ids": [sale["id"]], "wallet_id": None})
    assert code(r) == (422, "INSUFFICIENT_POSITION")
    r = client.put(f"/income/{paid['id']}/wallet", json={"wallet_id": None})
    assert code(r) == (422, "INCOME_WITHOUT_POSITION")
    assert code(client.put("/income/999/wallet", json={"wallet_id": None})) == (
        404,
        "INCOME_NOT_FOUND",
    )

    r = client.put(f"/fixed-income/{lci['id']}/wallet", json={"wallet_id": wallet})
    assert (r.status_code, r.json()["wallet_id"]) == (200, wallet)
    assert code(client.put("/fixed-income/999/wallet", json={"wallet_id": None})) == (
        404,
        "FIXED_INCOME_NOT_FOUND",
    )


# --- import -------------------------------------------------------------------------


def test_import_conflict_row(client):
    wallet = new_wallet(client)
    client.post("/operations", json=op(qty="60", day="2026-01-05", wallet_id=wallet))
    file = statement(
        trade(day="05/01/2026", qty=100, price=30), trade(day="06/01/2026", qty=10, price=30)
    )
    preview = client.post("/imports/b3/preview", content=file, headers=XLSX).json()
    assert [r["status"] for r in preview["rows"]] == ["CONFLICT", "NEW"]
    assert (preview["new"], preview["conflicts"]) == (1, 1)

    done = client.post("/imports/b3", params={"wallet": wallet}, content=file, headers=XLSX)
    assert [r["status"] for r in done.json()["rows"]] == ["CONFLICT", "IMPORTED"]
    assert [(o["quantity"], o["wallet_id"]) for o in client.get("/operations").json()] == [
        ("60", wallet),
        ("10", wallet),  # into the wallet asked for
    ]


# --- tax and export -------------------------------------------------------------------


def test_tax_ignores_wallets(shared_engine):
    """The same trades, all in Geral or spread over wallets: the same tax.

    The wallet's own average is 30, but the Receita's is the average over
    everything, 34: a gain of 600 x (50 - 34) = 9,600.
    """

    def trade_all(c, wallet=None):
        c.post("/operations", json=op(qty="600", price="30", day="2026-01-02", wallet_id=wallet))
        c.post("/operations", json=op(qty="400", price="40", day="2026-01-03"))
        sale = op("SELL", qty="600", price="50", day="2026-01-10", wallet_id=wallet)
        assert c.post("/operations", json=sale).status_code == 201

    with api_client(engine=shared_engine) as ana:
        trade_all(ana)
        with api_client(engine=shared_engine) as bia:
            log_in(bia, "bia@example.com")
            trade_all(bia, new_wallet(bia))
            for c in (ana, bia):
                fix_today(c, date(2026, 3, 15))
            assert bia.get("/tax/2026").json() == ana.get("/tax/2026").json()
            jan = bia.get("/tax/2026").json()["months"][0]
            assert jan["comum_result"] == "9600.00"
            assert bia.get("/tax/2026/1").json() == ana.get("/tax/2026/1").json()


def test_export_carries_the_wallets(client):
    wallet = new_wallet(client, goal_amount="1000", goal_month="2027-12-01")
    client.post("/operations", json=op(wallet_id=wallet))
    client.post("/income", json=income("10", day="2026-01-07", wallet_id=wallet))
    client.post("/fixed-income", json=fixed())
    body = client.get("/auth/export").json()
    assert body["wallets"] == [
        {"id": wallet, "name": "Viagem", "goal_amount": "1000", "goal_month": "2027-12-01"}
    ]
    assert [o["wallet_id"] for o in body["operations"]] == [wallet]
    assert [i["wallet_id"] for i in body["incomes"]] == [wallet]
    assert [f["wallet_id"] for f in body["fixed_income"]] == [None]
