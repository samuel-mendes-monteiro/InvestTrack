"""Tesouro Direto price file: parser and client. No real HTTP."""

from datetime import date
from decimal import Decimal
from unittest.mock import Mock

import pytest
import requests

from investtrack.core.treasury import Title, TitleKind
from investtrack.sources.history import HistoryUnavailableError
from investtrack.sources.tesouro import fetch_treasury_prices, parse_treasury_csv

HEADER = (
    "Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha;"
    "PU Compra Manha;PU Venda Manha;PU Base Manha\n"
)
SAMPLE = (
    HEADER
    + "Tesouro Selic;01/03/2029;11/12/2026;0,05;0,06;20476,77;20461,75;20461,75\n"
    + "Tesouro IPCA+ com Juros Semestrais;15/05/2035;11/12/2026;"
    + "7,44;7,56;4412,06;4376,93;4376,93\n"
    + "Tesouro Prefixado com Juros Semestrais;01/01/2023;29/12/2022;"
    + "14,08;14,20;0,00;1047,70;1047,70\n"
    + "Tesouro IGPM+ com Juros Semestrais;01/01/2031;11/12/2026;7,61;7,73;8247,14;8207,97;8207,97\n"
).encode()


def test_parses_rows_with_decimal_comma_and_br_dates():
    rows = parse_treasury_csv(SAMPLE)
    selic = rows[0]
    assert selic.title == Title(TitleKind.SELIC, date(2029, 3, 1))
    assert selic.day == date(2026, 12, 11)
    assert selic.pu_sell == Decimal("20461.75")
    assert selic.pu_buy == Decimal("20476.77")
    assert selic.rate_buy == Decimal("0.05")
    assert selic.rate_sell == Decimal("0.06")
    assert rows[1].title.kind is TitleKind.IPCA_JS


def test_zero_price_means_no_price():
    row = parse_treasury_csv(SAMPLE)[2]
    assert row.pu_buy is None
    assert row.pu_sell == Decimal("1047.70")


def test_igpm_titles_are_skipped():
    assert len(parse_treasury_csv(SAMPLE)) == 3


def test_every_title_name_on_sale_is_known():
    names = [
        ("Tesouro Prefixado", TitleKind.PREFIXADO),
        ("Tesouro IPCA+", TitleKind.IPCA),
        ("Tesouro Renda+ Aposentadoria Extra", TitleKind.RENDA),
        ("Tesouro Educa+", TitleKind.EDUCA),
    ]
    data = HEADER + "".join(f"{n};01/01/2031;11/12/2026;1;1;1;1;1\n" for n, _ in names)
    assert [r.title.kind for r in parse_treasury_csv(data.encode())] == [k for _, k in names]


def test_unreadable_row_raises():
    with pytest.raises(HistoryUnavailableError):
        parse_treasury_csv((HEADER + "Tesouro Selic;xx;11/12/2026;1;1;1;1;1\n").encode())


@pytest.mark.parametrize(
    ("kind", "maturity", "label"),
    [
        (TitleKind.IPCA, date(2035, 5, 15), "Tesouro IPCA+ 2035"),
        (TitleKind.PREFIXADO_JS, date(2029, 1, 1), "Tesouro Prefixado com Juros Semestrais 2029"),
        (TitleKind.RENDA, date(2049, 12, 15), "Tesouro Renda+ 2030"),
        (TitleKind.EDUCA, date(2030, 12, 15), "Tesouro Educa+ 2026"),
        (TitleKind.SELIC, date(2029, 3, 1), "Tesouro Selic 2029"),
    ],
)
def test_label(kind, maturity, label):
    assert Title(kind, maturity).label == label


def test_fetch_failure_raises_history_unavailable():
    session = Mock()
    session.get.side_effect = requests.ConnectionError("down")
    with pytest.raises(HistoryUnavailableError):
        fetch_treasury_prices(session=session)


def test_fetch_http_error_raises_history_unavailable():
    session = Mock()
    session.get.return_value = Mock(ok=False, status_code=503)
    with pytest.raises(HistoryUnavailableError):
        fetch_treasury_prices(session=session)


def test_fetch_parses_the_body():
    session = Mock()
    session.get.return_value = Mock(ok=True, status_code=200, content=SAMPLE)
    assert len(fetch_treasury_prices(session=session)) == 3


def test_rows_up_to_a_day_are_skipped():
    # The daily refresh only needs the new days: older ones aren't even built.
    rows = parse_treasury_csv(SAMPLE, after=date(2026, 12, 10))
    assert [r.day for r in rows] == [date(2026, 12, 11), date(2026, 12, 11)]
    assert parse_treasury_csv(SAMPLE, after=date(2026, 12, 11)) == []
