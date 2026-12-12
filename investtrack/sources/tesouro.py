"""Tesouro Direto daily prices, from Tesouro Transparente's open data.

One CSV holds every title's prices and rates since 2002, one row per title
and business day, and is updated each business day with the previous one.
Format: semicolon-separated, decimal comma, dates as dd/mm/yyyy:

    Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;
    PU Compra Manha;PU Venda Manha;PU Base Manha

"Compra" is what the investor pays to buy; "Venda" is what the Tesouro pays
to buy it back, i.e. what a title held is worth. A price of 0,00 means the
title wasn't on sale (or buy-back) that day. IGP-M+ titles are skipped: no
longer sold, and the app has no IGP-M series to value their coupons.

Only this module knows the URL and the format.
"""

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import requests

from investtrack.core.treasury import Title, TitleKind
from investtrack.sources.history import HistoryUnavailableError

PRICES_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/"
    "df56aa42-484a-4a59-8184-7676580c81e3/resource/"
    "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/PrecoTaxaTesouroDireto.csv"
)

KINDS = {
    "Tesouro Selic": TitleKind.SELIC,
    "Tesouro Prefixado": TitleKind.PREFIXADO,
    "Tesouro Prefixado com Juros Semestrais": TitleKind.PREFIXADO_JS,
    "Tesouro IPCA+": TitleKind.IPCA,
    "Tesouro IPCA+ com Juros Semestrais": TitleKind.IPCA_JS,
    "Tesouro Renda+ Aposentadoria Extra": TitleKind.RENDA,
    "Tesouro Educa+": TitleKind.EDUCA,
}


@dataclass(frozen=True)
class TreasuryPriceRow:
    title: Title
    day: date
    rate_buy: Decimal | None  # % a year (above IPCA or Selic, for those titles)
    rate_sell: Decimal | None
    pu_buy: Decimal | None  # price per unit to buy
    pu_sell: Decimal | None  # price per unit the Tesouro pays back


def _day(text: str) -> date:
    return datetime.strptime(text.strip(), "%d/%m/%Y").date()


def _number(text: str) -> Decimal | None:
    value = Decimal(text.strip().replace(".", "").replace(",", "."))
    return value or None  # 0,00 = no price that day


def parse_treasury_csv(data: bytes, after: date | None = None) -> list[TreasuryPriceRow]:
    """Every row, or only those dated after `after` (the daily refresh): the
    older ones are skipped before any number is parsed, which is most of the
    work on a 15 MB file."""
    # latin-1 never fails to decode; the file is plain ASCII today anyway.
    reader = csv.reader(io.StringIO(data.decode("latin-1")), delimiter=";")
    next(reader, None)  # header
    rows = []
    for line, fields in enumerate(reader, start=2):
        if not fields or fields[0].strip() not in KINDS:
            continue
        try:
            name, maturity, day, rate_buy, rate_sell, pu_buy, pu_sell = fields[:7]
            on = _day(day)
            if after is not None and on <= after:
                continue
            rows.append(
                TreasuryPriceRow(
                    title=Title(KINDS[name.strip()], _day(maturity)),
                    day=on,
                    rate_buy=_number(rate_buy),
                    rate_sell=_number(rate_sell),
                    pu_buy=_number(pu_buy),
                    pu_sell=_number(pu_sell),
                )
            )
        except (ValueError, InvalidOperation) as e:
            raise HistoryUnavailableError(f"Tesouro prices, line {line}: {fields!r}") from e
    return rows


def fetch_treasury_prices(
    after: date | None = None, session: requests.Session | None = None, timeout: float = 120.0
) -> list[TreasuryPriceRow]:
    """The prices after `after` (None: the whole history). The file is ~15 MB
    either way: call it from a background sync, never a request."""
    try:
        response = (session or requests.Session()).get(PRICES_URL, timeout=timeout)
    except requests.RequestException as e:
        raise HistoryUnavailableError(f"Tesouro prices: {e}") from e
    if not response.ok:
        raise HistoryUnavailableError(f"Tesouro prices: HTTP {response.status_code}")
    return parse_treasury_csv(response.content, after)
