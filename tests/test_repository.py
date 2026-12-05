from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from investtrack.core.buckets import BucketPositionError
from investtrack.core.fixed_income import FixedIncome, Indexer, Product
from investtrack.core.income import (
    Income,
    IncomeEvent,
    IncomeType,
    IncomeWithoutPositionError,
    TickerEvents,
)
from investtrack.core.portfolio import (
    AssetType,
    InsufficientPositionError,
    Operation,
    OpType,
    StockEvent,
    StockEventType,
)
from investtrack.core.tax import OpeningBalance, TaxClass
from investtrack.storage.db import init_db
from investtrack.storage.events import NO_EVENTS, StaticEvents
from investtrack.storage.models import Asset, EventSync, OperationRecord, User, Wallet
from investtrack.storage.repository import (
    FixedIncomeNotFoundError,
    IncomeNotFoundError,
    OperationNotFoundError,
    add_fixed_income,
    add_income,
    add_operation,
    bonus_costs,
    cnpjs,
    computed_incomes,
    darf_payments,
    delete_bonus_cost,
    delete_cnpj_override,
    delete_income,
    delete_operation,
    first_synced,
    get_applied_stock_events,
    get_monthly_tax,
    get_opening_balance,
    get_portfolio,
    list_fixed_income,
    list_incomes,
    list_operations,
    mark_darf_paid,
    set_bonus_cost,
    set_cnpj_override,
    set_issuer_cnpj,
    set_opening_balance,
    set_tax_class,
    tax_classes,
    unmark_darf_paid,
    update_operation,
)
from tests.conftest import TEST_DATABASE_URL, fresh_engine

USER = 1  # the first account of a fresh database


@pytest.fixture
def session():
    """A fresh in-memory SQLite database for each test, with one account."""
    engine = fresh_engine()
    init_db(engine)
    with Session(engine) as s:
        s.add(User(email="ana@example.com", password_hash="-", created_at=datetime.now(UTC)))
        s.commit()
        yield s
    engine.dispose()


def buy(day: int, qty: str, price: str, fees: str = "0", ticker: str = "PETR4"):
    return Operation(
        ticker, OpType.BUY, date(2026, 1, day), Decimal(qty), Decimal(price), Decimal(fees)
    )


def sell(day: int, qty: str, price: str, fees: str = "0", ticker: str = "PETR4"):
    return Operation(
        ticker, OpType.SELL, date(2026, 1, day), Decimal(qty), Decimal(price), Decimal(fees)
    )


def test_decimal_round_trip_is_exact(session):
    add_operation(session, USER, buy(1, "0.1", "35.123456789", fees="0.2"))
    session.expire_all()  # force a real read from the database

    record = list_operations(session, USER)[0]
    assert isinstance(record.price, Decimal)
    assert record.price == Decimal("35.123456789")
    assert record.quantity + record.fees == Decimal("0.3")  # would fail with float


def test_asset_is_created_once_per_ticker(session):
    add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, buy(2, "100", "40"))
    assert len(session.scalars(select(Asset)).all()) == 1


def test_asset_type_is_saved(session):
    add_operation(session, USER, buy(1, "10", "158", ticker="HGLG11"), AssetType.FII)
    asset = session.scalar(select(Asset))
    assert asset.asset_type is AssetType.FII


def test_ticker_must_be_unique(session):
    session.add_all(
        [
            Asset(ticker="PETR4", asset_type=AssetType.STOCK),
            Asset(ticker="PETR4", asset_type=AssetType.STOCK),
        ]
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_foreign_keys_are_enforced(session):
    session.add(
        OperationRecord(
            asset_id=999,
            op_type=OpType.BUY,
            date=date(2026, 1, 1),
            quantity=Decimal("1"),
            price=Decimal("1"),
            fees=Decimal("0"),
        )
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_list_is_ordered_by_date_and_filterable(session):
    add_operation(session, USER, buy(5, "1", "10", ticker="VALE3"))
    add_operation(session, USER, buy(1, "1", "10"))
    add_operation(session, USER, buy(3, "1", "10"))

    assert [r.date.day for r in list_operations(session, USER)] == [1, 3, 5]
    assert [r.asset.ticker for r in list_operations(session, USER, "vale3")] == ["VALE3"]


def test_selling_more_than_owned_is_refused_and_not_saved(session):
    add_operation(session, USER, buy(1, "100", "30"))
    with pytest.raises(InsufficientPositionError):
        add_operation(session, USER, sell(2, "101", "35"))
    assert len(list_operations(session, USER)) == 1


def test_backdated_sale_is_checked_against_history(session):
    add_operation(session, USER, buy(10, "100", "30"))
    with pytest.raises(InsufficientPositionError):
        add_operation(session, USER, sell(5, "10", "35"))  # before the buy existed


def test_delete_operation(session):
    record = add_operation(session, USER, buy(1, "100", "30"))
    delete_operation(session, USER, record.id)
    assert list_operations(session, USER) == []


def test_delete_that_breaks_a_later_sale_is_refused(session):
    first_buy = add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, sell(2, "80", "35"))

    with pytest.raises(InsufficientPositionError):
        delete_operation(session, USER, first_buy.id)
    assert len(list_operations(session, USER)) == 2


def test_delete_unknown_operation(session):
    with pytest.raises(OperationNotFoundError):
        delete_operation(session, USER, 42)


def test_update_operation_keeps_id_and_changes_fields(session):
    record = add_operation(session, USER, buy(1, "100", "30"))
    updated = update_operation(session, USER, record.id, buy(2, "100", "30", fees="4.90"))
    session.expire_all()

    [saved] = list_operations(session, USER)
    assert saved.id == updated.id == record.id
    assert (saved.date, saved.fees) == (date(2026, 1, 2), Decimal("4.90"))


def test_update_that_breaks_a_later_sale_is_refused_and_not_saved(session):
    first_buy = add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, sell(2, "80", "35"))

    with pytest.raises(InsufficientPositionError):
        update_operation(session, USER, first_buy.id, buy(1, "50", "30"))
    with pytest.raises(InsufficientPositionError):  # moved after the sale
        update_operation(session, USER, first_buy.id, buy(3, "100", "30"))
    session.expire_all()
    assert list_operations(session, USER)[0].quantity == Decimal("100")


def test_update_to_another_ticker_checks_the_old_one(session):
    first_buy = add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, sell(2, "80", "35"))
    with pytest.raises(InsufficientPositionError):
        update_operation(session, USER, first_buy.id, buy(1, "100", "30", ticker="VALE3"))

    lone = add_operation(session, USER, buy(1, "10", "20", ticker="ITSA4"))
    update_operation(session, USER, lone.id, buy(1, "10", "20", ticker="ITSA3"))
    assert set(get_portfolio(session, USER)) == {"PETR4", "ITSA3"}


def test_update_keeps_same_day_order(session):
    # Same day: buy 100 (id 1), sell 100 (id 2). Editing the buy must still
    # check it before the sale, as the database orders by (date, id).
    first_buy = add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, sell(1, "100", "35"))
    update_operation(session, USER, first_buy.id, buy(1, "100", "30", fees="5"))
    assert get_portfolio(session, USER)["PETR4"].quantity == 0


def test_update_that_orphans_income_is_refused(session):
    first_buy = add_operation(session, USER, buy(1, "100", "30"))
    add_income(session, USER, dividend(5, "10"))
    with pytest.raises(IncomeWithoutPositionError):
        update_operation(session, USER, first_buy.id, buy(10, "100", "30"))


def test_update_unknown_or_other_users_operation(session):
    session.add(User(email="bia@example.com", password_hash="-", created_at=datetime.now(UTC)))
    session.commit()
    record = add_operation(session, USER, buy(1, "100", "30"))
    with pytest.raises(OperationNotFoundError):
        update_operation(session, USER, 42, buy(1, "100", "30"))
    with pytest.raises(OperationNotFoundError):
        update_operation(session, 2, record.id, buy(1, "1", "30"))


def test_portfolio_from_database(session):
    add_operation(session, USER, buy(1, "100", "30", fees="10"))
    add_operation(session, USER, buy(2, "100", "40", fees="10"))
    add_operation(session, USER, sell(3, "50", "50", fees="10"))
    add_operation(session, USER, buy(1, "10", "158.40", ticker="HGLG11"), AssetType.FII)

    portfolio = get_portfolio(session, USER)
    assert portfolio["PETR4"].quantity == Decimal("150")
    assert portfolio["PETR4"].avg_price == Decimal("35.10")
    assert portfolio["PETR4"].realized_profit == Decimal("735")
    assert portfolio["HGLG11"].avg_price == Decimal("158.40")


@pytest.mark.skipif(bool(TEST_DATABASE_URL), reason="SQLite only")
def test_values_are_stored_as_text_on_sqlite(session):
    add_operation(session, USER, buy(1, "100", "30.10"))
    stored_type = session.execute(text("SELECT typeof(price) FROM operations")).scalar()
    assert stored_type == "text"  # not "real", i.e. never a float


# --- income ------------------------------------------------------------------


def dividend(day: int, amount: str, tax: str = "0", ticker: str = "PETR4"):
    return Income(ticker, IncomeType.DIVIDEND, date(2026, 1, day), Decimal(amount), Decimal(tax))


def test_add_and_list_income(session):
    add_operation(session, USER, buy(1, "100", "30"))
    add_income(session, USER, dividend(5, "45.10"))
    session.expire_all()

    record = list_incomes(session, USER)[0]
    assert record.asset.ticker == "PETR4"
    assert record.amount == Decimal("45.10")


def test_income_before_first_buy_is_refused_and_not_saved(session):
    add_operation(session, USER, buy(10, "100", "30"))
    with pytest.raises(IncomeWithoutPositionError):
        add_income(session, USER, dividend(5, "10"))
    assert list_incomes(session, USER) == []


def test_income_for_unknown_ticker_does_not_create_asset(session):
    with pytest.raises(IncomeWithoutPositionError):
        add_income(session, USER, dividend(5, "10", ticker="PETR3"))
    assert session.scalars(select(Asset)).all() == []


def test_list_income_filters_by_ticker_and_year(session):
    add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, buy(1, "10", "158", ticker="HGLG11"), AssetType.FII)
    add_income(session, USER, dividend(5, "10"))
    add_income(session, USER, dividend(6, "1", ticker="HGLG11"))

    assert [r.asset.ticker for r in list_incomes(session, USER, "hglg11")] == ["HGLG11"]
    assert len(list_incomes(session, USER, year=2026)) == 2
    assert list_incomes(session, USER, year=2025) == []


def test_delete_income(session):
    add_operation(session, USER, buy(1, "100", "30"))
    record = add_income(session, USER, dividend(5, "10"))
    delete_income(session, USER, record.id)
    assert list_incomes(session, USER) == []


def test_delete_unknown_income(session):
    with pytest.raises(IncomeNotFoundError):
        delete_income(session, USER, 42)


def test_deleting_the_buy_behind_an_income_is_refused(session):
    first_buy = add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, buy(10, "100", "30"))
    add_income(session, USER, dividend(5, "10"))

    with pytest.raises(IncomeWithoutPositionError):
        delete_operation(session, USER, first_buy.id)
    assert len(list_operations(session, USER)) == 2


def test_deleting_a_later_buy_keeps_income_valid(session):
    add_operation(session, USER, buy(1, "100", "30"))
    later = add_operation(session, USER, buy(10, "100", "30"))
    add_income(session, USER, dividend(5, "10"))
    delete_operation(session, USER, later.id)  # first buy still covers the income


def test_computed_incomes_use_each_asset_type(session):
    add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, buy(1, "10", "158", ticker="HGLG11"), AssetType.FII)
    asked = []

    class Events:
        def events_for(self, ticker, asset_type):
            asked.append((ticker, asset_type))
            rate = Decimal("1.10") if ticker == "HGLG11" else Decimal("0.50")
            income = IncomeEvent(
                ticker, IncomeType.DIVIDEND, date(2026, 1, 2), date(2026, 1, 9), rate
            )
            return TickerEvents([income], [])

    incomes = computed_incomes(session, USER, Events())
    assert sorted(asked) == [("HGLG11", AssetType.FII), ("PETR4", AssetType.STOCK)]
    assert {i.ticker: i.amount for i in incomes} == {
        "PETR4": Decimal("50"),
        "HGLG11": Decimal("11"),
    }


def test_bonus_cost_lowercase_ticker_and_delete_missing(session):
    bonus = StockEvent("PETR4", StockEventType.BONUS, date(2026, 1, 5), Decimal("1.1"))
    events = StaticEvents(stock=[bonus])
    add_operation(session, USER, buy(1, "100", "30"), events=events)

    set_bonus_cost(session, USER, "petr4", date(2026, 1, 5), Decimal("7.82"), events)
    assert bonus_costs(session, USER) == {("PETR4", date(2026, 1, 5)): Decimal("7.82")}
    assert get_portfolio(session, USER, events)["PETR4"].avg_price == Decimal("3078.2") / 110

    delete_bonus_cost(session, USER, "PETR4", date(2026, 1, 6))  # nothing there: no error
    delete_bonus_cost(session, USER, "PETR4", date(2026, 1, 5))
    assert bonus_costs(session, USER) == {}


# --- monthly income tax: what the user tells the app -------------------------


def second_user(session) -> int:
    other = User(email="bia@example.com", password_hash="-", created_at=datetime.now(UTC))
    session.add(other)
    session.commit()
    return other.id


def test_tax_classes_default_to_the_asset_type_and_apply_overrides(session):
    add_operation(session, USER, buy(2, "10", "100", ticker="PETR4"))
    add_operation(session, USER, buy(2, "10", "100", ticker="HGLG11"), AssetType.FII)
    assert tax_classes(session, USER) == {"PETR4": TaxClass.STOCK, "HGLG11": TaxClass.FII}

    set_tax_class(session, USER, "hglg11", TaxClass.ETF)
    assert tax_classes(session, USER)["HGLG11"] is TaxClass.ETF
    # The shared asset keeps its type: the correction is only for the tax.
    assert session.scalar(select(Asset.asset_type).where(Asset.ticker == "HGLG11")) is AssetType.FII


def test_a_unit_correction_is_stored(session):
    # UNIT came after migration 0006, whose column has no CHECK on the values.
    add_operation(session, USER, buy(2, "10", "100", ticker="TAEE11"), AssetType.FII)
    set_tax_class(session, USER, "TAEE11", TaxClass.UNIT)
    session.expire_all()
    assert tax_classes(session, USER)["TAEE11"] is TaxClass.UNIT


def test_override_equal_to_default_is_removed(session):
    add_operation(session, USER, buy(2, "10", "100", ticker="HGLG11"), AssetType.FII)
    set_tax_class(session, USER, "HGLG11", TaxClass.ETF)
    set_tax_class(session, USER, "HGLG11", TaxClass.ETF)  # again: updates, no duplicate
    set_tax_class(session, USER, "HGLG11", TaxClass.FII)
    assert tax_classes(session, USER) == {"HGLG11": TaxClass.FII}
    count = session.scalar(text("SELECT count(*) FROM asset_type_overrides"))
    assert count == 0


def test_override_is_per_user(session):
    other = second_user(session)
    add_operation(session, USER, buy(2, "10", "100", ticker="HGLG11"), AssetType.FII)
    add_operation(session, other, buy(2, "10", "100", ticker="HGLG11"), AssetType.FII)
    set_tax_class(session, USER, "HGLG11", TaxClass.ETF)
    assert tax_classes(session, USER)["HGLG11"] is TaxClass.ETF
    assert tax_classes(session, other)["HGLG11"] is TaxClass.FII


def test_mark_darf_paid_twice_keeps_the_last(session):
    month = date(2026, 1, 1)
    mark_darf_paid(session, USER, month, date(2026, 2, 27), Decimal("100"))
    mark_darf_paid(session, USER, month, date(2026, 2, 28), Decimal("120.50"))
    [(key, paid)] = darf_payments(session, USER).items()
    assert key == month
    assert (paid.paid_on, paid.amount) == (date(2026, 2, 28), Decimal("120.50"))

    unmark_darf_paid(session, USER, month)
    unmark_darf_paid(session, USER, month)  # nothing there: no error
    assert darf_payments(session, USER) == {}


def test_opening_balance_round_trip_and_update(session):
    assert get_opening_balance(session, USER) is None
    set_opening_balance(session, USER, OpeningBalance(date(2026, 1, 1), Decimal("10.5")))
    set_opening_balance(session, USER, OpeningBalance(date(2026, 2, 1), Decimal("0"), Decimal("7")))
    assert get_opening_balance(session, USER) == OpeningBalance(
        date(2026, 2, 1), Decimal("0"), Decimal("7")
    )
    assert get_opening_balance(session, second_user(session)) is None


def test_opening_balance_rejects_a_day_that_is_not_the_first(session):
    with pytest.raises(ValueError, match="first day"):
        set_opening_balance(session, USER, OpeningBalance(date(2026, 1, 15)))
    with pytest.raises(ValueError, match="negative"):
        set_opening_balance(session, USER, OpeningBalance(date(2026, 1, 1), Decimal("-1")))
    assert get_opening_balance(session, USER) is None


def test_get_monthly_tax_uses_overrides(session):
    add_operation(session, USER, buy(2, "10", "100", ticker="HGLG11"), AssetType.FII)
    add_operation(session, USER, sell(10, "10", "150", ticker="HGLG11"), AssetType.FII)
    until = date(2026, 1, 31)
    [jan] = get_monthly_tax(session, USER, NO_EVENTS, until)
    assert jan.fii.tax == Decimal("100")  # 500 x 20%

    set_tax_class(session, USER, "HGLG11", TaxClass.ETF)
    [jan] = get_monthly_tax(session, USER, NO_EVENTS, until)
    assert (jan.fii.tax, jan.comum.tax) == (Decimal("0"), Decimal("75"))  # 500 x 15%


PETROBRAS = "33000167000101"
VALE = "33592510000154"


def test_override_wins_and_is_per_user(session):
    other = second_user(session)
    add_operation(session, USER, buy(2, "10", "100", ticker="PETR4"))
    add_operation(session, other, buy(2, "10", "100", ticker="PETR4"))
    add_operation(session, USER, buy(2, "10", "100", ticker="HGLG11"), AssetType.FII)
    session.scalar(select(Asset).where(Asset.ticker == "PETR4")).cnpj = PETROBRAS
    session.commit()
    assert cnpjs(session, USER) == {"PETR4": PETROBRAS, "HGLG11": None}  # B3's, or unknown

    set_cnpj_override(session, USER, "petr4", "33.592.510/0001-54")  # punctuation is stripped
    set_cnpj_override(session, USER, "PETR4", VALE)  # again: updates, no duplicate
    assert cnpjs(session, USER)["PETR4"] == VALE
    assert cnpjs(session, other)["PETR4"] == PETROBRAS  # one person's typo, only theirs
    assert session.scalar(text("SELECT count(*) FROM cnpj_overrides")) == 1

    delete_cnpj_override(session, USER, "PETR4")
    delete_cnpj_override(session, USER, "PETR4")  # nothing left to delete: fine
    assert cnpjs(session, USER)["PETR4"] == PETROBRAS


def test_set_cnpj_override_rejects_invalid(session):
    with pytest.raises(ValueError):
        set_cnpj_override(session, USER, "PETR4", "33000167000102")  # wrong check digit
    assert session.scalar(text("SELECT count(*) FROM cnpj_overrides")) == 0


def test_issuer_cnpj_of_a_fixed_income_is_set_and_cleared(session):
    record = add_fixed_income(
        session,
        USER,
        FixedIncome(
            "CDB Banco X",
            Product.CDB,
            Indexer.CDI,
            Decimal("100"),
            date(2026, 1, 5),
            date(2027, 1, 5),
            Decimal("1000"),
        ),
    )
    set_issuer_cnpj(session, USER, record.id, "33.000.167/0001-01")
    assert record.issuer_cnpj == PETROBRAS
    with pytest.raises(ValueError):
        set_issuer_cnpj(session, USER, record.id, "123")
    set_issuer_cnpj(session, USER, record.id, None)
    assert record.issuer_cnpj is None
    with pytest.raises(FixedIncomeNotFoundError):
        set_issuer_cnpj(session, second_user(session), record.id, PETROBRAS)


def test_first_synced_returns_only_known_tickers(session):
    first = datetime(2026, 11, 1, tzinfo=UTC)
    session.add(EventSync(ticker="PETR4", synced_at=first, first_synced_at=first))
    session.commit()
    assert first_synced(session, ["PETR4", "VALE3"]) == {"PETR4": first}


# --- wallets -----------------------------------------------------------------


def new_wallet(session, name: str = "Aposentadoria") -> int:
    record = Wallet(user_id=USER, name=name, created_at=datetime.now(UTC))
    session.add(record)
    session.commit()
    return record.id


def cdb(name: str = "CDB Banco X") -> FixedIncome:
    return FixedIncome(
        name,
        Product.CDB,
        Indexer.CDI,
        Decimal("100"),
        date(2026, 1, 5),
        date(2027, 1, 5),
        Decimal("1000"),
    )


BONUS = StockEvent("PETR4", StockEventType.BONUS, date(2026, 1, 10), Decimal("1.1"))


def test_portfolio_of_a_wallet_has_only_its_operations(session):
    wallet = new_wallet(session)
    add_operation(session, USER, buy(1, "40", "30"))
    add_operation(session, USER, buy(2, "60", "40"), bucket=wallet)
    add_operation(session, USER, buy(1, "10", "60", ticker="VALE3"))
    add_fixed_income(session, USER, cdb("Geral"))
    add_fixed_income(session, USER, cdb("Wallet"), bucket=wallet)

    portfolio = get_portfolio(session, USER, wallet_id=wallet)
    assert set(portfolio) == {"PETR4"}
    assert (portfolio["PETR4"].quantity, portfolio["PETR4"].avg_price) == (
        Decimal("60"),
        Decimal("40"),
    )
    [record] = list_operations(session, USER, wallet_id=wallet)
    assert (record.wallet_id, record.quantity) == (wallet, Decimal("60"))
    assert [r.name for r in list_fixed_income(session, USER, wallet_id=wallet)] == ["Wallet"]


def test_no_wallet_means_everything(session):
    wallet = new_wallet(session)
    add_operation(session, USER, buy(1, "40", "30"))
    add_operation(session, USER, buy(2, "60", "40"), bucket=wallet)
    add_income(session, USER, dividend(5, "10"))
    add_income(session, USER, dividend(6, "15"), bucket=wallet)
    add_fixed_income(session, USER, cdb("Geral"))
    add_fixed_income(session, USER, cdb("Wallet"), bucket=wallet)

    assert get_portfolio(session, USER)["PETR4"].quantity == Decimal("100")
    assert [r.wallet_id for r in list_operations(session, USER)] == [None, wallet]
    assert [r.wallet_id for r in list_incomes(session, USER)] == [None, wallet]
    assert [r.wallet_id for r in list_incomes(session, USER, wallet_id=wallet)] == [wallet]
    assert len(list_fixed_income(session, USER)) == 2


def test_sale_is_checked_in_its_own_bucket(session):
    wallet = new_wallet(session)
    add_operation(session, USER, buy(1, "40", "30"))
    add_operation(session, USER, buy(1, "60", "30"), bucket=wallet)

    with pytest.raises(BucketPositionError) as error:
        add_operation(session, USER, sell(2, "100", "35"))
    assert error.value.bucket is None
    assert error.value.elsewhere == {wallet: Decimal("60")}
    assert len(list_operations(session, USER)) == 2

    add_operation(session, USER, sell(2, "60", "35"), bucket=wallet)  # its own 60: fine


def test_write_that_steals_a_leftover_share_is_refused(session):
    # Geral 15 and B 7 make 16.5 and 7.7 after a 10% bonus: the total's
    # leftover share goes to B (8), and B sells those 8 after the bonus.
    events = StaticEvents(stock=[BONUS])
    b = new_wallet(session, "B")
    add_operation(session, USER, buy(1, "15", "30"), events=events)
    add_operation(session, USER, buy(1, "7", "30"), events=events, bucket=b)
    add_operation(session, USER, sell(20, "8", "35"), events=events, bucket=b)

    # A buy of 2 in Geral before the bonus makes 18.7 and 7.7: a tie, so the
    # leftover goes to Geral and B is left with 7, less than its sale.
    with pytest.raises(BucketPositionError) as error:
        add_operation(session, USER, buy(5, "2", "30"), events=events)
    assert error.value.bucket == b
    assert len(list_operations(session, USER)) == 3


def test_wallet_positions_add_up_to_geral_after_a_bonus(session):
    events = StaticEvents(stock=[BONUS])
    a = new_wallet(session, "A")
    b = new_wallet(session, "B")
    add_operation(session, USER, buy(1, "15", "30"), events=events, bucket=a)
    add_operation(session, USER, buy(1, "7", "30"), events=events, bucket=b)

    total = get_portfolio(session, USER, events)["PETR4"].quantity
    in_a = get_portfolio(session, USER, events, wallet_id=a)["PETR4"].quantity
    in_b = get_portfolio(session, USER, events, wallet_id=b)["PETR4"].quantity
    assert (total, in_a, in_b) == (Decimal("24"), Decimal("16"), Decimal("8"))
    [applied] = get_applied_stock_events(session, USER, events, wallet_id=b)
    assert applied.quantity_after - applied.quantity_before == Decimal("1")


def test_computed_income_of_a_wallet_uses_its_quantity(session):
    wallet = new_wallet(session)
    add_operation(session, USER, buy(1, "40", "30"))
    add_operation(session, USER, buy(1, "60", "30"), bucket=wallet)
    add_operation(session, USER, buy(1, "10", "60", ticker="VALE3"))
    event = IncomeEvent(
        "PETR4", IncomeType.DIVIDEND, date(2026, 1, 2), date(2026, 1, 9), Decimal(1)
    )
    events = StaticEvents(income=[event])

    [income] = computed_incomes(session, USER, events, wallet_id=wallet)
    assert income.amount == Decimal("60")
    [total] = computed_incomes(session, USER, events)
    assert total.amount == Decimal("100")


def test_manual_income_needs_a_position_in_its_bucket(session):
    wallet = new_wallet(session)
    add_operation(session, USER, buy(1, "60", "30"), bucket=wallet)

    with pytest.raises(IncomeWithoutPositionError):
        add_income(session, USER, dividend(5, "10"))  # Geral's own has no PETR4
    record = add_income(session, USER, dividend(5, "10"), bucket=wallet)
    assert record.wallet_id == wallet


def test_update_keeps_the_bucket_unless_moved_and_checks_both(session):
    wallet = new_wallet(session)
    first = add_operation(session, USER, buy(1, "100", "30"), bucket=wallet)
    update_operation(session, USER, first.id, buy(1, "100", "31"))
    assert first.wallet_id == wallet

    add_operation(session, USER, sell(2, "50", "35"), bucket=wallet)
    with pytest.raises(BucketPositionError) as error:  # the wallet's sale would lose its buy
        update_operation(session, USER, first.id, buy(1, "100", "31"), bucket=None)
    assert error.value.bucket == wallet
    session.expire_all()
    assert first.wallet_id == wallet

    lone = add_operation(session, USER, buy(1, "10", "20", ticker="ITSA4"), bucket=wallet)
    update_operation(session, USER, lone.id, buy(1, "10", "20", ticker="ITSA4"), bucket=None)
    assert lone.wallet_id is None


def test_delete_checks_the_operations_bucket(session):
    wallet = new_wallet(session)
    geral_buy = add_operation(session, USER, buy(1, "100", "30"))
    add_operation(session, USER, buy(1, "100", "30"), bucket=wallet)
    add_operation(session, USER, sell(2, "50", "35"))

    with pytest.raises(BucketPositionError) as error:  # the wallet's 100 don't cover it
        delete_operation(session, USER, geral_buy.id)
    assert (error.value.bucket, error.value.elsewhere) == (None, {wallet: Decimal("100")})
