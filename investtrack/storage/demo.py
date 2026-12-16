"""Demo: an account that shows every feature, for presentations.

Run with:  python -m investtrack.storage.demo
Against the deployed site, point DATABASE_URL at its database first:

    DATABASE_URL='postgresql://...' DEMO_EMAIL=demo@investtrack.online \\
        python -m investtrack.storage.demo

The password comes from DEMO_PASSWORD; without it a random one is made and
printed once (only its hash is stored). Running it again on an account that
already has data changes nothing.

What it covers, from 2025 to 2026:
- stocks, FIIs, ETFs, BDRs, a unit and a fixed-income ETF (tax class corrections)
- sales with profit and loss: an exempt month (stock sales under R$ 20,000), a
  taxable month with a paid DARF, an FII sale and an ETF sale with DARFs to pay
- an opening balance with a loss carried from before the app
- manual BDR dividends (B3's income is computed by the API on its own)
- CDB, LCI and LCA on CDI, fixed rate and IPCA: running, matured, redeemed
  early, and one with a partial withdrawal; issuer CNPJs for the IRPF report
- Tesouro Selic, Prefixado and IPCA+, one with a sale
- three goal wallets besides Geral, one of them without a goal
FII/ETF CNPJs are left out on purpose: B3 doesn't publish them, so the IRPF
report lists them as missing, which is part of what the demo shows.
"""

import os
import secrets
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from investtrack.core.fixed_income import FixedIncome, Indexer, Product
from investtrack.core.income import Income, IncomeType
from investtrack.core.portfolio import AssetType, Operation, OpType
from investtrack.core.tax import OpeningBalance, TaxClass
from investtrack.core.treasury import Sale, Title, TitleKind, Treasury
from investtrack.storage.auth import Auth
from investtrack.storage.db import create_db_engine, init_db
from investtrack.storage.events import StaticEvents
from investtrack.storage.models import OperationRecord, PartialRedemptionRecord, User
from investtrack.storage.repository import (
    add_fixed_income,
    add_income,
    add_operation,
    get_monthly_tax,
    get_portfolio,
    list_operations,
    mark_darf_paid,
    set_issuer_cnpj,
    set_opening_balance,
    set_tax_class,
)
from investtrack.storage.treasury import add_treasury, add_treasury_sale, set_broker_cnpj
from investtrack.storage.wallets import create_wallet

DEMO_EMAIL = os.getenv("DEMO_EMAIL", "demo@investtrack.local")

RESERVA = "Reserva de emergência"

# Goal wallets; everything not placed in one stays in Geral.
WALLETS = {
    "Aposentadoria": (Decimal("300000"), date(2040, 12, 1)),
    "Viagem": (Decimal("15000"), date(2027, 7, 1)),
    RESERVA: (None, None),  # a wallet doesn't need a goal
}


def _op(ticker, op_type, day, qty, price, fees="0"):
    return Operation(ticker, op_type, day, Decimal(qty), Decimal(price), Decimal(fees))


B, S = OpType.BUY, OpType.SELL

# (operation, asset type, wallet). A ticker stays in one wallet: income goes
# where the shares are, and a wallet can't sell what another one bought.
OPERATIONS = [
    # 2025
    (_op("ITSA4", B, date(2025, 2, 10), "500", "9.80", "5"), AssetType.STOCK, "Aposentadoria"),
    (_op("BBAS3", B, date(2025, 3, 12), "300", "27.50", "5"), AssetType.STOCK, None),
    (_op("VALE3", B, date(2025, 4, 7), "400", "55.00", "5"), AssetType.STOCK, None),
    (_op("MXRF11", B, date(2025, 5, 5), "1000", "9.90", "5"), AssetType.FII, RESERVA),
    (_op("HGLG11", B, date(2025, 1, 20), "40", "158.40", "5"), AssetType.FII, "Aposentadoria"),
    # TAEE11 is a unit (shares of one company), not an FII: corrected below
    (_op("TAEE11", B, date(2025, 6, 2), "100", "34.50", "5"), AssetType.STOCK, "Aposentadoria"),
    # A loss (comum), offset later
    (_op("BBAS3", S, date(2025, 8, 14), "300", "24.00", "5"), AssetType.STOCK, None),
    # R$ 24,800 of stock sales in October: over R$ 20,000, so the gain is taxed
    (_op("VALE3", S, date(2025, 10, 15), "400", "62.00", "5"), AssetType.STOCK, None),
    # 2026
    (_op("PETR4", B, date(2026, 1, 5), "100", "30", "10"), AssetType.STOCK, "Aposentadoria"),
    (_op("PETR4", B, date(2026, 2, 3), "100", "40", "10"), AssetType.STOCK, "Aposentadoria"),
    # Under R$ 20,000 in the month: the gain is exempt
    (_op("PETR4", S, date(2026, 3, 10), "50", "50", "10"), AssetType.STOCK, "Aposentadoria"),
    (_op("AAPL34", B, date(2026, 3, 2), "20", "62.40", "4.90"), AssetType.BDR, "Viagem"),
    (_op("IVVB11", B, date(2026, 4, 2), "5", "352.15", "4.90"), AssetType.ETF, "Viagem"),
    # B5P211 holds Treasury bonds: taxed at the source, out of the monthly tax
    (_op("B5P211", B, date(2026, 5, 4), "30", "75.00", "4.90"), AssetType.ETF, RESERVA),
    # FII gain: 20%, never exempt
    (_op("HGLG11", S, date(2026, 6, 10), "20", "172.00", "5"), AssetType.FII, "Aposentadoria"),
    # ETF gain: 15%, never exempt
    (_op("IVVB11", S, date(2026, 9, 15), "2", "395.00", "4.90"), AssetType.ETF, "Viagem"),
]

TAX_CLASSES = {"TAEE11": TaxClass.UNIT, "B5P211": TaxClass.FIXED_INCOME_ETF}

# A loss from before the app, offset against the first taxable gains.
OPENING = OpeningBalance(date(2025, 1, 1), comum_loss=Decimal("500"), fii_loss=Decimal("0"))

# DARF months marked as paid; the others show as due.
PAID_DARFS = {date(2025, 10, 1): date(2025, 11, 28)}


def _inc(ticker, income_type, day, amount, tax="0"):
    return Income(ticker, income_type, day, Decimal(amount), Decimal(tax))


# Manual income only: the API computes the other tickers' income from B3's
# events, so entering it here would count it twice. B3 doesn't publish BDR
# dividends, which is what manual entries are for.
INCOME = [
    (_inc("AAPL34", IncomeType.DIVIDEND, date(2026, 5, 18), "1.12", "0.34"), "Viagem"),
    (_inc("AAPL34", IncomeType.DIVIDEND, date(2026, 8, 17), "1.15", "0.35"), "Viagem"),
    (_inc("AAPL34", IncomeType.DIVIDEND, date(2026, 11, 16), "1.18", "0.35"), "Viagem"),
]

# Fictitious issuers with valid check digits, for the IRPF report.
BANK_CNPJ = "12.345.678/0001-95"
OTHER_BANK_CNPJ = "98.765.432/0001-98"
BROKER_CNPJ = "45.612.378/0001-84"

# (investment, wallet, issuer CNPJ, partial withdrawals)
FIXED_INCOME = [
    (
        FixedIncome(
            "CDB Banco Demo",
            Product.CDB,
            Indexer.CDI,
            Decimal("110"),
            date(2026, 2, 2),
            date(2028, 2, 2),
            Decimal("5000"),
        ),
        "Aposentadoria",
        BANK_CNPJ,
        [],
    ),
    (
        FixedIncome(
            "LCI Banco Demo",
            Product.LCI,
            Indexer.PRE,
            Decimal("12.5"),
            date(2026, 4, 6),
            date(2027, 4, 6),
            Decimal("3000"),
        ),
        "Viagem",
        BANK_CNPJ,
        [],
    ),
    (
        FixedIncome(
            "LCA Agro Demo",
            Product.LCA,
            Indexer.IPCA,
            Decimal("6"),
            date(2025, 3, 10),
            date(2029, 3, 12),
            Decimal("4000"),
        ),
        "Aposentadoria",
        OTHER_BANK_CNPJ,
        [],
    ),
    # Daily liquidity reserve, with one withdrawal well under its value
    (
        FixedIncome(
            "CDB Liquidez Diária",
            Product.CDB,
            Indexer.CDI,
            Decimal("100"),
            date(2025, 1, 15),
            date(2027, 1, 15),
            Decimal("10000"),
        ),
        RESERVA,
        OTHER_BANK_CNPJ,
        [(date(2025, 9, 15), Decimal("2000"))],
    ),
    # Redeemed before maturity
    (
        FixedIncome(
            "CDB Resgatado",
            Product.CDB,
            Indexer.CDI,
            Decimal("105"),
            date(2025, 2, 3),
            date(2027, 2, 1),
            Decimal("2000"),
            redeemed_on=date(2026, 5, 4),
        ),
        None,
        BANK_CNPJ,
        [],
    ),
    # Already matured
    (
        FixedIncome(
            "CDB Prefixado 2026",
            Product.CDB,
            Indexer.PRE,
            Decimal("13"),
            date(2025, 1, 6),
            date(2026, 1, 6),
            Decimal("1500"),
        ),
        None,
        BANK_CNPJ,
        [],
    ),
]

# (purchase, rate on the purchase day, wallet). The API takes the rate from
# the Tesouro's file; here it is typed, close to the real one on those days.
TREASURY = [
    (
        Treasury(
            Title(TitleKind.IPCA, date(2035, 5, 15)),
            date(2025, 6, 2),
            Decimal("1.5"),
            Decimal("2300"),
        ),
        Decimal("7.30"),
        "Aposentadoria",
    ),
    (
        Treasury(
            Title(TitleKind.SELIC, date(2029, 3, 1)),
            date(2025, 2, 3),
            Decimal("0.5"),
            Decimal("15900"),
            sales=(Sale(date(2026, 3, 2), Decimal("0.2"), Decimal("17350")),),
        ),
        Decimal("0.10"),
        RESERVA,
    ),
    (
        Treasury(
            Title(TitleKind.PREFIXADO, date(2029, 1, 1)),
            date(2025, 8, 4),
            Decimal("2"),
            Decimal("650"),
        ),
        Decimal("13.80"),
        "Viagem",
    ),
]


def money(value: Decimal) -> str:
    """Round only for display, never during calculations."""
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"R$ {rounded:>10,.2f}"


def populate(session: Session, user_id: int) -> None:
    ids = {
        name: create_wallet(session, user_id, name, amount, month).id
        for name, (amount, month) in WALLETS.items()
    }
    set_opening_balance(session, user_id, OPENING)

    for op, asset_type, wallet in OPERATIONS:
        add_operation(session, user_id, op, asset_type, bucket=ids.get(wallet))
    for ticker, tax_class in TAX_CLASSES.items():
        set_tax_class(session, user_id, ticker, tax_class)
    for income, wallet in INCOME:
        add_income(session, user_id, income, bucket=ids.get(wallet))

    for investment, wallet, cnpj, withdrawals in FIXED_INCOME:
        record = add_fixed_income(session, user_id, investment, bucket=ids.get(wallet))
        set_issuer_cnpj(session, user_id, record.id, cnpj)
        # Written directly: the API checks each one against the value that
        # day, which needs the CDI history. These are far below that value.
        for day, gross in withdrawals:
            record.partial_redemptions.append(PartialRedemptionRecord(date=day, gross=gross))
        session.commit()

    for purchase, rate, wallet in TREASURY:
        sales, purchase = (
            purchase.sales,
            Treasury(purchase.title, purchase.start, purchase.quantity, purchase.unit_price),
        )
        record = add_treasury(session, user_id, purchase, rate, bucket=ids.get(wallet))
        for sale in sales:
            add_treasury_sale(session, user_id, record.id, sale)
        set_broker_cnpj(session, user_id, record.id, BROKER_CNPJ)

    # Mark the DARF as paid with the amount the app itself computes. None of
    # these tickers had a split or bonus in the period, so no events needed.
    months = get_monthly_tax(session, user_id, StaticEvents(), date.today())
    due = {m.month: m.darf for m in months}
    for month, paid_on in PAID_DARFS.items():
        mark_darf_paid(session, user_id, month, paid_on, due[month])


def main() -> None:
    engine = create_db_engine()
    init_db(engine)
    password = os.getenv("DEMO_PASSWORD")
    created = False

    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == DEMO_EMAIL))
        if user is None:
            if session.scalar(select(OperationRecord).where(OperationRecord.user_id.is_(None))):
                # The first account adopts data without an owner: a demo account
                # must never take someone's real portfolio.
                print("This database already has data from before accounts existed.")
                print("Create your own account in the web interface instead.")
                return
            password = password or secrets.token_urlsafe(12)
            user = Auth().register(session, DEMO_EMAIL, password)
            created = True

        if list_operations(session, user.id):
            print(f"{DEMO_EMAIL} already has data: nothing changed.")
        else:
            populate(session, user.id)
            print(
                f"Inserted {len(OPERATIONS)} operations, {len(INCOME)} manual income, "
                f"{len(FIXED_INCOME)} fixed income and {len(TREASURY)} Tesouro purchases "
                f"in {len(WALLETS)} wallets\n"
            )
            print(f"{'Ticker':<8} {'Qty':>8} {'Avg price':>13} {'Realized':>13}")
            for pos in get_portfolio(session, user.id).values():
                avg, realized = money(pos.avg_price), money(pos.realized_profit)
                print(f"{pos.ticker:<8} {pos.quantity:>8} {avg} {realized}")
            print()
            for m in get_monthly_tax(session, user.id, StaticEvents(), date.today()):
                if m.darf:
                    paid = "paid" if m.month in PAID_DARFS else f"due {m.due_date}"
                    print(f"DARF {m.month:%m/%Y}: {money(m.darf)} ({paid})")

        if created:
            print(f"\nLog in with {DEMO_EMAIL} / {password}")
        else:
            print(f"\nAccount: {DEMO_EMAIL} (password unchanged)")

    engine.dispose()  # close pooled connections before the program exits


if __name__ == "__main__":
    main()
