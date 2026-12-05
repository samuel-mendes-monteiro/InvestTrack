from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from investtrack.core.buckets import BucketPositionError
from investtrack.core.fixed_income import FixedIncome, Indexer, Product
from investtrack.core.income import Income, IncomeType, IncomeWithoutPositionError
from investtrack.core.portfolio import Operation, OpType
from investtrack.core.statement_import import StatementRow, Status
from investtrack.storage.db import init_db
from investtrack.storage.models import User
from investtrack.storage.repository import (
    IncomeNotFoundError,
    OperationNotFoundError,
    add_fixed_income,
    add_income,
    add_operation,
    import_statement,
    list_fixed_income,
    list_incomes,
    list_operations,
    move_fixed_income,
    move_income,
    move_operations,
    plan_statement_import,
)
from investtrack.storage.wallets import (
    InvalidGoalError,
    WalletNameTakenError,
    WalletNotFoundError,
    create_wallet,
    delete_wallet,
    get_wallet,
    list_wallets,
    update_wallet,
)
from tests.conftest import fresh_engine

USER = 1


@pytest.fixture
def session():
    engine = fresh_engine()
    init_db(engine)
    with Session(engine) as s:
        s.add(User(email="ana@example.com", password_hash="-", created_at=datetime.now(UTC)))
        s.commit()
        yield s
    engine.dispose()


def other_user(session) -> int:
    other = User(email="bia@example.com", password_hash="-", created_at=datetime.now(UTC))
    session.add(other)
    session.commit()
    return other.id


def wallet(session, name="Viagem", user=USER) -> int:
    return create_wallet(session, user, name, None, None).id


def buy(day, qty, ticker="PETR4", price="30"):
    return Operation(ticker, OpType.BUY, date(2026, 1, day), Decimal(qty), Decimal(price))


def sell(day, qty, ticker="PETR4", price="35"):
    return Operation(ticker, OpType.SELL, date(2026, 1, day), Decimal(qty), Decimal(price))


def dividend(day, ticker="PETR4"):
    return Income(ticker, IncomeType.DIVIDEND, date(2026, 1, day), Decimal("10"), Decimal("0"))


def cdb():
    return FixedIncome(
        "CDB",
        Product.CDB,
        Indexer.CDI,
        Decimal("100"),
        date(2026, 1, 5),
        date(2027, 1, 5),
        Decimal("1000"),
    )


def buckets_of(session):
    return [r.wallet_id for r in list_operations(session, USER)]


# --- CRUD --------------------------------------------------------------------


def test_name_is_trimmed_and_unique_case_insensitively(session):
    record = create_wallet(session, USER, " Viagem ", None, None)
    assert record.name == "Viagem"
    with pytest.raises(WalletNameTakenError):
        create_wallet(session, USER, "viagem", None, None)
    # Renaming to its own name, in another case, is fine.
    assert update_wallet(session, USER, record.id, "VIAGEM", None, None).name == "VIAGEM"
    other = wallet(session, "Casa")
    with pytest.raises(WalletNameTakenError):
        update_wallet(session, USER, other, "viagem ", None, None)
    # Another user may use the same name.
    create_wallet(session, other_user(session), "Viagem", None, None)
    with pytest.raises(ValueError):
        create_wallet(session, USER, "   ", None, None)
    with pytest.raises(ValueError):
        create_wallet(session, USER, "x" * 41, None, None)
    assert [w.name for w in list_wallets(session, USER)] == ["VIAGEM", "Casa"]


def test_geral_is_a_reserved_name(session):
    for name in ("GERAL", " geral "):
        with pytest.raises(WalletNameTakenError):
            create_wallet(session, USER, name, None, None)
    with pytest.raises(WalletNameTakenError):
        update_wallet(session, USER, wallet(session), "Geral", None, None)


def test_goal_needs_amount_and_month_together(session):
    for amount, month in [
        (Decimal("1000"), None),
        (None, date(2030, 12, 1)),
        (Decimal("0"), date(2030, 12, 1)),
        (Decimal("-5"), date(2030, 12, 1)),
    ]:
        with pytest.raises(InvalidGoalError):
            create_wallet(session, USER, "Casa", amount, month)
    record = create_wallet(session, USER, "Casa", Decimal("100000"), date(2030, 12, 17))
    assert (record.goal_amount, record.goal_date) == (Decimal("100000"), date(2030, 12, 1))
    record = update_wallet(session, USER, record.id, "Casa", None, None)
    assert (record.goal_amount, record.goal_date) == (None, None)


def test_other_users_wallet_is_not_found(session):
    foreign = wallet(session, user=other_user(session))
    with pytest.raises(WalletNotFoundError):
        get_wallet(session, USER, foreign)
    with pytest.raises(WalletNotFoundError):
        get_wallet(session, USER, 999)
    with pytest.raises(WalletNotFoundError):
        update_wallet(session, USER, foreign, "Mine", None, None)
    with pytest.raises(WalletNotFoundError):
        delete_wallet(session, USER, foreign)
    assert list_wallets(session, USER) == []


def test_delete_wallet_moves_everything_to_geral(session):
    target = wallet(session)
    add_operation(session, USER, buy(1, "50"))
    add_operation(session, USER, buy(2, "100"), bucket=target)
    add_operation(session, USER, sell(3, "40"), bucket=target)
    add_income(session, USER, dividend(5), bucket=target)
    add_fixed_income(session, USER, cdb(), bucket=target)

    delete_wallet(session, USER, target)
    session.expire_all()

    assert buckets_of(session) == [None, None, None]
    assert [r.wallet_id for r in list_incomes(session, USER)] == [None]
    assert [r.wallet_id for r in list_fixed_income(session, USER)] == [None]
    assert list_wallets(session, USER) == []


# --- moves -------------------------------------------------------------------


def test_move_that_breaks_the_source_is_refused_atomically(session):
    target = wallet(session)
    first = add_operation(session, USER, buy(1, "100"))
    lone = add_operation(session, USER, buy(1, "10", ticker="VALE3"))
    add_operation(session, USER, sell(2, "80"))

    with pytest.raises(BucketPositionError) as error:
        move_operations(session, USER, [lone.id, first.id], target)
    assert error.value.bucket is None
    session.expire_all()
    assert buckets_of(session) == [None, None, None]

    with pytest.raises(OperationNotFoundError):
        move_operations(session, USER, [lone.id, 999], target)
    foreign = add_operation(session, other_user(session), buy(1, "5"))
    with pytest.raises(OperationNotFoundError):
        move_operations(session, USER, [lone.id, foreign.id], target)
    with pytest.raises(ValueError):
        move_operations(session, USER, [], target)
    session.expire_all()
    assert buckets_of(session) == [None, None, None]


def test_move_carries_manual_income_when_the_whole_ticker_moves(session):
    target = wallet(session)
    first = add_operation(session, USER, buy(1, "100"))
    second = add_operation(session, USER, buy(3, "50"))
    add_income(session, USER, dividend(5))

    # Part of the ticker: the income stays in Geral, where the first buy stays.
    move_operations(session, USER, [second.id], target)
    assert [r.wallet_id for r in list_incomes(session, USER)] == [None]

    # The rest of it: the income follows.
    move_operations(session, USER, [first.id], target)
    session.expire_all()
    assert buckets_of(session) == [target, target]
    assert [r.wallet_id for r in list_incomes(session, USER)] == [target]


def test_move_that_leaves_income_before_its_first_buy_is_refused(session):
    target = wallet(session)
    first = add_operation(session, USER, buy(1, "100"))
    add_operation(session, USER, buy(9, "50"))
    add_income(session, USER, dividend(5))
    with pytest.raises(IncomeWithoutPositionError):
        move_operations(session, USER, [first.id], target)
    session.expire_all()
    assert buckets_of(session) == [None, None]


def test_move_income_checks_the_target_bucket(session):
    target = wallet(session)
    add_operation(session, USER, buy(1, "100"))
    income = add_income(session, USER, dividend(5))
    with pytest.raises(IncomeWithoutPositionError):
        move_income(session, USER, income.id, target)
    add_operation(session, USER, buy(2, "10"), bucket=target)
    move_income(session, USER, income.id, target)
    assert income.wallet_id == target
    with pytest.raises(IncomeNotFoundError):
        move_income(session, other_user(session), income.id, None)


def test_move_fixed_income(session):
    target = wallet(session)
    record = add_fixed_income(session, USER, cdb())
    move_fixed_income(session, USER, record.id, target)
    assert record.wallet_id == target
    move_fixed_income(session, USER, record.id, None)
    assert record.wallet_id is None


# --- import ------------------------------------------------------------------


def row(line, kind=OpType.BUY, qty="100", day=5, price="30"):
    return StatementRow(line, date(2026, 1, day), kind, "PETR4", Decimal(qty), Decimal(price))


def test_import_into_a_wallet_saves_there_and_sees_duplicates_elsewhere(session):
    target = wallet(session)
    add_operation(session, USER, buy(5, "100"))  # in Geral

    rows = [row(2), row(3, OpType.SELL, qty="30", day=6, price="35")]
    # The sale is checked in the wallet, where nothing was bought: rejected.
    plan = plan_statement_import(session, USER, rows, bucket=target)
    assert [p.status for p in plan] == [Status.DUPLICATE, Status.REJECTED]

    rows = [row(2), row(3, day=6, qty="20"), row(4, OpType.SELL, qty="5", day=7, price="35")]
    plan = import_statement(session, USER, rows, bucket=target)
    assert [p.status for p in plan] == [Status.DUPLICATE, Status.NEW, Status.NEW]
    session.expire_all()
    assert buckets_of(session) == [None, target, target]
