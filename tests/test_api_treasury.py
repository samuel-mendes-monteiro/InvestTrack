"""Tesouro Direto over the API: purchases, sales, titles for the form, wallets."""

from datetime import date
from decimal import Decimal

import pytest

from investtrack.core.treasury import Title, TitleKind
from investtrack.sources.tesouro import TreasuryPriceRow
from investtrack.storage.market_data import StaticMarketData
from tests.test_api import api_client, log_in

MON, TUE, WED = date(2026, 3, 2), date(2026, 3, 3), date(2026, 3, 4)
PRE = Title(TitleKind.PREFIXADO, date(2031, 1, 1))
SELIC = Title(TitleKind.SELIC, date(2029, 3, 1))


def rows(title, prices, rate="13.65"):
    """pu_sell by day; pu_buy a little above it, as on the Tesouro's site."""
    return {
        day: TreasuryPriceRow(title, day, Decimal(rate), None, Decimal(p) + 2, Decimal(p))
        for day, p in prices.items()
    }


MARKET = StaticMarketData(
    series={
        "CDI": {MON: Decimal("0.05"), TUE: Decimal("0.05")},
        "IBOV": {MON: Decimal("100"), TUE: Decimal("100"), WED: Decimal("100")},
    },
    treasury={
        PRE: rows(PRE, {MON: "580", TUE: "585", WED: "590"}),
        SELIC: rows(SELIC, {MON: "17000", TUE: "17005", WED: "17010"}, rate="0.05"),
    },
    last_day=WED,
)


def purchase(kind="PREFIXADO", maturity="2031-01-01", start="2026-03-02", **extra):
    return {
        "kind": kind,
        "maturity": maturity,
        "start": start,
        "quantity": "2",
        "unit_price": "582",
        **extra,
    }


@pytest.fixture
def client():
    with api_client(market_data=MARKET) as c:
        yield c


def test_create_treasury_and_value_it(client):
    r = client.post("/treasury", json=purchase())
    assert r.status_code == 201
    body = r.json()
    assert body["label"] == "Tesouro Prefixado 2031"
    assert body["status"] == "ACTIVE"
    assert body["held"] == "2"
    assert body["as_of"] == "2026-03-04"
    assert body["gross"] == "1180.00"  # 2 x 590
    assert Decimal(body["iof"]) > 0  # sold within 30 days
    assert Decimal(body["net"]) < Decimal("1180")
    assert body["rate"] == "13.65"  # the file's rate on the purchase day
    assert body["maturity_value"] == "2000.00"
    assert body["sales"] == [] and body["coupons"] == []
    assert client.get("/treasury").json() == [body]


def test_titles_for_the_form(client):
    titles = client.get("/treasury/titles", params={"day": "2026-03-03"}).json()
    assert [t["label"] for t in titles] == ["Tesouro Prefixado 2031", "Tesouro Selic 2029"]
    assert titles[0]["pu_buy"] == "587.00"
    assert titles[0]["rate_buy"] == "13.65"


def test_invalid_purchase_is_rejected(client):
    r = client.post("/treasury", json=purchase(quantity="0.005"))
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "INVALID_TREASURY")
    r = client.post("/treasury", json=purchase(start="2031-02-01"))
    assert r.status_code == 422  # future, and after the maturity


def test_sell_part_then_too_much(client):
    created = client.post("/treasury", json=purchase()).json()
    sold = client.post(
        f"/treasury/{created['id']}/sales",
        json={"date": "2026-03-03", "quantity": "1.5", "unit_price": "585"},
    )
    assert sold.status_code == 201
    body = sold.json()
    assert body["held"] == "0.5"
    [sale] = body["sales"]
    assert sale["gross"] == "877.50"
    assert sale["net"] is not None

    too_much = client.post(
        f"/treasury/{created['id']}/sales",
        json={"date": "2026-03-04", "quantity": "1", "unit_price": "590"},
    )
    assert (too_much.status_code, too_much.json()["detail"]["code"]) == (422, "SALE_TOO_LARGE")
    assert too_much.json()["detail"]["available"] == "0.5"
    assert client.get("/treasury").json()[0]["held"] == "0.5"

    removed = client.delete(f"/treasury/{created['id']}/sales/{sale['id']}")
    assert removed.status_code == 200 and removed.json()["held"] == "2"
    missing = client.delete(f"/treasury/{created['id']}/sales/999")
    assert missing.json()["detail"]["code"] == "TREASURY_SALE_NOT_FOUND"


def test_selling_everything_marks_it_sold(client):
    created = client.post("/treasury", json=purchase()).json()
    body = client.post(
        f"/treasury/{created['id']}/sales",
        json={"date": "2026-03-04", "quantity": "2", "unit_price": "590"},
    ).json()
    assert body["status"] == "SOLD"
    assert body["held"] == "0"
    assert body["gross_return"] is None


def test_edit_keeps_sales_and_refuses_if_they_no_longer_fit(client):
    created = client.post("/treasury", json=purchase()).json()
    client.post(
        f"/treasury/{created['id']}/sales",
        json={"date": "2026-03-03", "quantity": "1.5", "unit_price": "585"},
    )
    edited = client.put(f"/treasury/{created['id']}", json=purchase(quantity="3"))
    assert edited.status_code == 200 and edited.json()["held"] == "1.5"
    refused = client.put(f"/treasury/{created['id']}", json=purchase(quantity="1"))
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "SALE_TOO_LARGE")
    assert client.get("/treasury").json()[0]["quantity"] == "3"


def test_other_users_treasury_is_404(client):
    created = client.post("/treasury", json=purchase()).json()
    log_in(client, "bia@example.com")
    assert client.get("/treasury").json() == []
    r = client.delete(f"/treasury/{created['id']}")
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "TREASURY_NOT_FOUND")


def test_delete(client):
    created = client.post("/treasury", json=purchase()).json()
    assert client.delete(f"/treasury/{created['id']}").status_code == 204
    assert client.get("/treasury").json() == []


def test_broker_cnpj(client):
    created = client.post("/treasury", json=purchase()).json()
    r = client.put(f"/treasury/{created['id']}/cnpj", json={"cnpj": "02.332.886/0001-04"})
    assert r.status_code == 200 and r.json()["broker_cnpj"] == "02332886000104"
    bad = client.put(f"/treasury/{created['id']}/cnpj", json={"cnpj": "123"})
    assert bad.json()["detail"]["code"] == "INVALID_CNPJ"


def test_wallet_filter_and_move(client):
    wallet = client.post("/wallets", json={"name": "Aposentadoria"}).json()
    client.post("/treasury", json=purchase(wallet_id=wallet["id"]))
    geral = client.post("/treasury", json=purchase(kind="SELIC", maturity="2029-03-01")).json()
    assert len(client.get("/treasury").json()) == 2
    assert len(client.get("/treasury", params={"wallet": wallet["id"]}).json()) == 1
    moved = client.put(f"/treasury/{geral['id']}/wallet", json={"wallet_id": wallet["id"]})
    assert moved.json()["wallet_id"] == wallet["id"]
    assert len(client.get("/treasury", params={"wallet": wallet["id"]}).json()) == 2


def test_deleting_wallet_moves_treasury_to_geral(client):
    wallet = client.post("/wallets", json={"name": "Viagem"}).json()
    client.post("/treasury", json=purchase(wallet_id=wallet["id"]))
    assert client.delete(f"/wallets/{wallet['id']}").status_code == 204
    assert client.get("/treasury").json()[0]["wallet_id"] is None


def test_deleting_account_deletes_treasury(client):
    created = client.post("/treasury", json=purchase()).json()
    client.post(
        f"/treasury/{created['id']}/sales",
        json={"date": "2026-03-03", "quantity": "1", "unit_price": "585"},
    )
    gone = client.post("/auth/delete-account", json={"password": "long enough"})
    assert gone.status_code == 204
    log_in(client)
    assert client.get("/treasury").json() == []


def test_export_includes_treasury(client):
    created = client.post("/treasury", json=purchase()).json()
    client.post(
        f"/treasury/{created['id']}/sales",
        json={"date": "2026-03-03", "quantity": "1", "unit_price": "585"},
    )
    [exported] = client.get("/auth/export").json()["treasury"]
    assert exported["kind"] == "PREFIXADO" and exported["quantity"] == "2"
    assert exported["sales"] == [{"date": "2026-03-03", "quantity": "1", "unit_price": "585"}]
