"""Migrations: old databases keep their data, new ones get the full schema."""

from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from investtrack.storage.db import MIGRATIONS, init_db
from tests.conftest import fresh_engine


def alembic(engine, action: str, revision: str) -> None:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        getattr(command, action)(config, revision)


@pytest.fixture
def engine():
    e = fresh_engine()
    yield e
    e.dispose()


@pytest.fixture
def v04(engine):
    """A database as v0.4 left it: tables made by create_all, no Alembic history."""
    alembic(engine, "upgrade", "0001")
    with engine.begin() as c:
        c.execute(text("DROP TABLE alembic_version"))
        # left behind by v0.2, superseded by event_sync in v0.2.1
        c.execute(
            text(
                "CREATE TABLE income_event_sync "
                "(ticker VARCHAR(12) PRIMARY KEY, synced_at TIMESTAMP)"
            )
        )
        c.execute(text("INSERT INTO assets (id, ticker, asset_type) VALUES (1, 'PETR4', 'STOCK')"))
        c.execute(
            text(
                "INSERT INTO operations (asset_id, op_type, date, quantity, price, fees) "
                "VALUES (1, 'BUY', '2026-01-05', '100', '30', '0')"
            )
        )
        c.execute(
            text(
                "INSERT INTO bonus_costs (ticker, record_date, unit_cost) "
                "VALUES ('PETR4', '2026-02-01', '4.5')"
            )
        )
    return engine


def columns(engine, table):
    return {c["name"] for c in inspect(engine).get_columns(table)}


def test_new_database_gets_every_table(engine):
    init_db(engine)
    assert {"users", "auth_sessions", "operations", "fixed_income"} <= set(
        inspect(engine).get_table_names()
    )
    assert "user_id" in columns(engine, "operations")


def test_v04_database_keeps_its_data_and_gets_owners(v04):
    engine = v04
    init_db(engine)
    with engine.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0009"
        quantity, owner = c.execute(text("SELECT quantity, user_id FROM operations")).one()
        assert (Decimal(quantity), owner) == (Decimal("100"), None)
        ticker, unit_cost = c.execute(text("SELECT ticker, unit_cost FROM bonus_costs")).one()
        assert (ticker, Decimal(unit_cost)) == ("PETR4", Decimal("4.5"))
    assert {"id", "user_id"} <= columns(engine, "bonus_costs")
    assert "income_event_sync" not in inspect(engine).get_table_names()


def test_running_twice_changes_nothing(v04):
    engine = v04
    init_db(engine)
    init_db(engine)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM operations")).scalar() == 1


def test_downgrade_restores_v04_shape_and_data(v04):
    engine = v04
    init_db(engine)
    alembic(engine, "downgrade", "0001")
    assert "users" not in inspect(engine).get_table_names()
    assert "user_id" not in columns(engine, "operations")
    with engine.connect() as c:
        # text on SQLite, NUMERIC on PostgreSQL: the same number either way
        assert Decimal(c.execute(text("SELECT unit_cost FROM bonus_costs")).scalar()) == Decimal(
            "4.5"
        )


TAX_TABLES = {"tax_settings", "darf_payments", "asset_type_overrides"}


def test_income_tax_tables_come_and_go_with_0006(engine):
    alembic(engine, "upgrade", "0005")
    assert not TAX_TABLES & set(inspect(engine).get_table_names())
    alembic(engine, "upgrade", "0006")
    assert TAX_TABLES <= set(inspect(engine).get_table_names())
    assert {"user_id", "month", "paid_on", "amount"} <= columns(engine, "darf_payments")
    alembic(engine, "downgrade", "0005")
    assert not TAX_TABLES & set(inspect(engine).get_table_names())


def test_irpf_columns_and_table_come_and_go_with_0007(engine):
    alembic(engine, "upgrade", "0006")
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO event_sync (ticker, synced_at) VALUES ('PETR4', '2026-11-20 10:00:00')"
            )
        )
    alembic(engine, "upgrade", "0007")

    assert {"cnpj", "cnpj_checked_on"} <= columns(engine, "assets")
    assert "issuer_cnpj" in columns(engine, "fixed_income")
    assert {"user_id", "ticker", "cnpj"} <= columns(engine, "cnpj_overrides")
    with engine.connect() as c:
        # the first sync of a row that already existed is the only one we know of
        synced, first = c.execute(text("SELECT synced_at, first_synced_at FROM event_sync")).one()
        assert first == synced

    alembic(engine, "downgrade", "0006")
    assert not {"cnpj", "cnpj_checked_on"} & columns(engine, "assets")
    assert "issuer_cnpj" not in columns(engine, "fixed_income")
    assert "first_synced_at" not in columns(engine, "event_sync")
    assert "cnpj_overrides" not in inspect(engine).get_table_names()


WALLET_TABLES = ("operations", "incomes", "fixed_income")


def test_wallets_come_and_go_with_0008(engine):
    alembic(engine, "upgrade", "0007")
    with engine.begin() as c:
        c.execute(text("INSERT INTO assets (id, ticker, asset_type) VALUES (1, 'PETR4', 'STOCK')"))
        c.execute(
            text(
                "INSERT INTO operations (asset_id, op_type, date, quantity, price, fees) "
                "VALUES (1, 'BUY', '2026-01-05', '100', '30', '0')"
            )
        )
        c.execute(
            text(
                "INSERT INTO incomes (asset_id, income_type, date, amount, tax) "
                "VALUES (1, 'DIVIDEND', '2026-02-05', '45', '0')"
            )
        )
        c.execute(
            text(
                "INSERT INTO fixed_income "
                "(id, name, product, indexer, rate, start, maturity, amount) "
                "VALUES (1, 'CDB', 'CDB', 'CDI', '100', '2026-01-02', '2027-01-04', '1000')"
            )
        )
        # fixed_income is referenced: its rows' children must survive both ways
        c.execute(
            text(
                "INSERT INTO partial_redemptions (fixed_income_id, date, gross) "
                "VALUES (1, '2026-03-02', '100')"
            )
        )

    alembic(engine, "upgrade", "0008")
    assert {"id", "user_id", "name", "goal_amount", "goal_date", "created_at"} <= columns(
        engine, "wallets"
    )
    with engine.connect() as c:
        for table in WALLET_TABLES:
            assert "wallet_id" in columns(engine, table)
            # every existing row is in Geral
            assert c.execute(text(f"SELECT wallet_id FROM {table}")).scalars().all() == [None]
    for table in WALLET_TABLES:
        [fk] = [
            fk
            for fk in inspect(engine).get_foreign_keys(table)
            if fk["constrained_columns"] == ["wallet_id"]
        ]
        assert fk["referred_table"] == "wallets"

    alembic(engine, "downgrade", "0007")
    assert "wallets" not in inspect(engine).get_table_names()
    with engine.connect() as c:
        for table in WALLET_TABLES:
            assert "wallet_id" not in columns(engine, table)
            assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 1
        assert c.execute(text("SELECT count(*) FROM partial_redemptions")).scalar() == 1


def test_treasury_tables_come_and_go_with_0009(engine):
    alembic(engine, "upgrade", "0009")
    assert {"kind", "maturity", "date", "pu_buy", "pu_sell", "rate_buy", "rate_sell"} <= columns(
        engine, "treasury_prices"
    )
    assert {
        "id", "user_id", "wallet_id", "kind", "maturity", "start",
        "quantity", "unit_price", "rate", "broker_cnpj",
    } <= columns(engine, "treasury")  # fmt: skip
    assert {"id", "treasury_id", "date", "quantity", "unit_price"} <= columns(
        engine, "treasury_sales"
    )
    alembic(engine, "downgrade", "0008")
    tables = set(inspect(engine).get_table_names())
    assert not {"treasury", "treasury_sales", "treasury_prices"} & tables
