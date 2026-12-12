"""Seed a promo-video account: a portfolio that shows every scene of video/STORYBOARD.md.

Run from the repository root, against a database of its own (never the dev one):

    DATABASE_URL=sqlite:///video/promo.db .venv/bin/python video/seed/promo_seed.py

What it guarantees, scene by scene:
- Carteira: stocks, FIIs, ETFs and fixed income (CDB, LCI, LCA).
- Rentabilidade: trades since January 2025, so the "1A" period has data.
- Proventos: monthly FIIs, so B3 has payments announced but not paid yet.
- Imposto: a November 2026 month selling more than R$ 20 mil in stocks at a
  profit, so there is a DARF still to pay (due at the end of December).
- Carteiras por objetivo: "Aposentadoria" and "Viagem", each with a goal and a
  deadline; "Viagem" is close to its goal.
- Importação: also writes video/seed/extrato-b3-demo.xlsx, a made-up B3 trade
  statement with December trades that are NOT in the seed, to import on camera.

Trades use B3's real closing price of the day (COTAHIST), so every number on
screen is plausible. Amounts are in reais; quantities are derived from them.
The account is a test account: its email and password below are not secrets.
"""

from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from investtrack.core.fixed_income import FixedIncome, Indexer, Product
from investtrack.core.portfolio import AssetType, Operation, OpType
from investtrack.sources.history import CotahistClient, NotPublishedError
from investtrack.storage.auth import Auth
from investtrack.storage.db import create_db_engine, init_db
from investtrack.storage.models import User
from investtrack.storage.repository import add_fixed_income, add_operation, list_operations
from investtrack.storage.wallets import create_wallet

PROMO_EMAIL = "promo@investtrack.local"
PROMO_PASSWORD = "promo-password"

STATEMENT_PATH = Path(__file__).with_name("extrato-b3-demo.xlsx")

S, F, E = AssetType.STOCK, AssetType.FII, AssetType.ETF

# (trade day, ticker, asset type, amount in R$). Trade days are Mondays that
# were trading days; if one wasn't, the next day with a quote is used.
BUYS = [
    (date(2025, 1, 6), "ITSA4", S, 8000),
    (date(2025, 1, 6), "WEGE3", S, 3000),
    (date(2025, 1, 6), "HGLG11", F, 3000),
    (date(2025, 1, 6), "MXRF11", F, 2000),
    (date(2025, 3, 10), "VALE3", S, 5000),
    (date(2025, 3, 10), "IVVB11", E, 7000),
    (date(2025, 5, 12), "PETR4", S, 9000),
    (date(2025, 5, 12), "KNRI11", F, 3000),
    (date(2025, 8, 11), "ITSA4", S, 4000),
    (date(2025, 8, 11), "XPML11", F, 3000),
    (date(2025, 8, 11), "BOVA11", E, 6000),
    (date(2026, 2, 9), "IVVB11", E, 3000),
    (date(2026, 2, 9), "MXRF11", F, 2000),
    (date(2026, 2, 9), "VALE3", S, 2000),
]

# Sold in November 2026: stocks with the largest gain, until this much is sold.
# Above R$ 20 mil, so the month's stock profit is taxed (15%) and has a DARF.
SALE_DAY = date(2026, 11, 16)
SALE_TARGET = Decimal("21500")

FIXED_INCOME = [
    FixedIncome(
        "CDB Banco Demo",
        Product.CDB,
        Indexer.CDI,
        Decimal("110"),
        date(2025, 1, 6),
        date(2028, 1, 6),
        Decimal("5000"),
    ),
    FixedIncome(
        "LCI Banco Demo",
        Product.LCI,
        Indexer.PRE,
        Decimal("12.5"),
        date(2025, 5, 12),
        date(2027, 5, 12),
        Decimal("3000"),
    ),
    FixedIncome(
        "LCA Banco Demo",
        Product.LCA,
        Indexer.IPCA,
        Decimal("6.5"),
        date(2026, 2, 9),
        date(2029, 2, 9),
        Decimal("4000"),
    ),
]

# Goal wallets (scene "Carteiras por objetivo"): name -> (goal in R$, deadline).
# "Viagem" is close to its goal, so its progress bar looks good on camera.
# A ticker's trades all go to one wallet (sales too, since a wallet can only
# sell what it bought); anything not listed stays in Geral.
WALLETS = {
    "Aposentadoria": (Decimal("500000"), date(2050, 1, 1)),
    "Viagem": (Decimal("15000"), date(2027, 7, 1)),
}
WALLET_OF_TICKER = {
    "ITSA4": "Aposentadoria",
    "WEGE3": "Aposentadoria",
    "VALE3": "Aposentadoria",
    "PETR4": "Aposentadoria",
    "IVVB11": "Aposentadoria",
    "BOVA11": "Aposentadoria",
    "KNRI11": "Viagem",
    "XPML11": "Viagem",
}
WALLET_OF_FIXED_INCOME = {
    "CDB Banco Demo": "Aposentadoria",
    "LCI Banco Demo": "Viagem",
    "LCA Banco Demo": "Viagem",
}

# The made-up statement imported on camera: (day, ticker, quantity).
STATEMENT_TRADES = [
    (date(2026, 12, 1), "KNRI11", 5),
    (date(2026, 12, 3), "ITSA4", 100),
    (date(2026, 12, 8), "MXRF11", 50),
]


class Closes:
    """B3 closing prices, one COTAHIST download per month (cached)."""

    def __init__(self) -> None:
        self.client = CotahistClient()
        self.by_month: dict[tuple[int, int], dict[tuple[str, date], Decimal]] = {}

    def _month(self, year: int, month: int) -> dict[tuple[str, date], Decimal]:
        key = (year, month)
        if key not in self.by_month:
            print(f"  downloading COTAHIST {month:02d}/{year}...")
            try:
                rows = self.client.fetch_month(year, month)
            except NotPublishedError:
                # The current month only exists as daily files.
                rows = []
                day = date(year, month, 1)
                while day.month == month and day <= date.today():
                    try:
                        rows += self.client.fetch_day(day)
                    except NotPublishedError:
                        pass  # weekend or holiday
                    day += timedelta(days=1)
            self.by_month[key] = {(t, d): close for t, d, close in rows}
        return self.by_month[key]

    def on_or_after(self, ticker: str, day: date) -> tuple[date, Decimal]:
        """The first trading day from `day` on, and its close."""
        for offset in range(7):
            d = day + timedelta(days=offset)
            close = self._month(d.year, d.month).get((ticker, d))
            if close is not None:
                return d, close
        raise LookupError(f"no close for {ticker} within a week of {day}")


def shares_for(amount: Decimal, price: Decimal) -> Decimal:
    """Whole shares that `amount` buys (B3's fractional market)."""
    return (amount / price).to_integral_value(rounding=ROUND_DOWN)


def b3_fees(value: Decimal) -> Decimal:
    """B3's trading and settlement fees (~0.03%). With zero fees the tax page
    warns that the trades look imported without fees, which is noise on camera."""
    return max(Decimal("0.01"), (value * Decimal("0.0003")).quantize(Decimal("0.01")))


def build_operations(closes: Closes) -> list[tuple[Operation, AssetType]]:
    ops: list[tuple[Operation, AssetType]] = []
    held: dict[str, tuple[Decimal, Decimal, AssetType]] = {}  # ticker -> qty, cost, type
    for day, ticker, asset_type, amount in BUYS:
        trade_day, price = closes.on_or_after(ticker, day)
        qty = shares_for(Decimal(amount), price)
        ops.append(
            (Operation(ticker, OpType.BUY, trade_day, qty, price, b3_fees(qty * price)), asset_type)
        )
        q, cost, _ = held.get(ticker, (Decimal(0), Decimal(0), asset_type))
        held[ticker] = (q + qty, cost + qty * price, asset_type)

    # Sell the stocks that gained most, so the month ends with a profit.
    gains = []
    for ticker, (qty, cost, asset_type) in held.items():
        if asset_type is not S:
            continue
        sale_day, price = closes.on_or_after(ticker, SALE_DAY)
        gains.append((price / (cost / qty), ticker, qty, sale_day, price))
    gains.sort(reverse=True)

    sold = Decimal(0)
    for ratio, ticker, qty, sale_day, price in gains:
        if sold >= SALE_TARGET or ratio <= 1:
            break
        # Keep part of the position, so the stock still shows in the portfolio.
        qty_to_sell = min(qty - qty // 4, shares_for(SALE_TARGET - sold, price) + 1)
        ops.append(
            (
                Operation(
                    ticker, OpType.SELL, sale_day, qty_to_sell, price, b3_fees(qty_to_sell * price)
                ),
                S,
            )
        )
        sold += qty_to_sell * price
        print(f"  sell {qty_to_sell} {ticker} at {price} on {sale_day} (gain {ratio - 1:+.1%})")
    if sold < SALE_TARGET:
        print(f"  WARNING: only R$ {sold:.2f} of stocks sold at a profit: no DARF this month")
    return ops


def write_statement(closes: Closes) -> None:
    """A made-up B3 trade statement, in the layout of the real one."""
    wb = Workbook()
    sheet = wb.active
    sheet.title = "Negociação"
    sheet.append(
        [
            "Data do Negócio",
            "Tipo de Movimentação",
            "Mercado",
            "Prazo/Vencimento",
            "Instituição",
            "Código de Negociação",
            "Quantidade",
            "Preço",
            "Valor",
        ]
    )
    for day, ticker, qty in STATEMENT_TRADES:
        trade_day, price = closes.on_or_after(ticker, day)
        sheet.append(
            [
                f"{trade_day:%d/%m/%Y}",
                "Compra",
                "Mercado à Vista",
                "-",
                "CORRETORA DEMO S.A.",
                ticker,
                qty,
                float(price),
                float(price * qty),
            ]
        )
    wb.save(STATEMENT_PATH)
    print(f"Wrote {STATEMENT_PATH}")


def main() -> None:
    engine = create_db_engine()
    if not str(engine.url).endswith("promo.db"):
        # The promo account must never land in a database with real people.
        raise SystemExit(
            f"Refusing to seed {engine.url}: use DATABASE_URL=sqlite:///video/promo.db"
        )
    init_db(engine)
    closes = Closes()

    with Session(engine) as session:
        user = session.scalar(select(User).where(User.email == PROMO_EMAIL))
        if user is None:
            user = Auth().register(session, PROMO_EMAIL, PROMO_PASSWORD)
        if list_operations(session, user.id):
            print("Promo account already has operations: delete video/promo.db to reseed.")
        else:
            ids = {
                name: create_wallet(session, user.id, name, goal, deadline).id
                for name, (goal, deadline) in WALLETS.items()
            }
            ops = build_operations(closes)
            for op, asset_type in ops:
                bucket = ids.get(WALLET_OF_TICKER.get(op.ticker, ""))
                add_operation(session, user.id, op, asset_type, bucket=bucket)
            for investment in FIXED_INCOME:
                bucket = ids.get(WALLET_OF_FIXED_INCOME.get(investment.name, ""))
                add_fixed_income(session, user.id, investment, bucket=bucket)
            counts = f"{len(ops)} operations and {len(FIXED_INCOME)} fixed income"
            print(f"Inserted {counts} into {engine.url}")

    write_statement(closes)
    engine.dispose()
    print(f"Log in with {PROMO_EMAIL} / {PROMO_PASSWORD}")


if __name__ == "__main__":
    main()
