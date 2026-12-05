"""HTTP client for B3's public listing pages (income and stock events).

B3 publishes every dividend, JCP and FII distribution on its website. There
is no official API: these are the JSON endpoints the website itself calls,
undocumented and without guarantees. That is why only this module knows
their URLs and format. If B3 changes them, this is the one file to fix, and
events already stored in the database keep working meanwhile.

Quirks handled here:
- The request parameters go base64-encoded JSON inside the URL path.
- Companies and funds (FIIs, ETFs) use different endpoints.
- An unknown issuer returns 200 with an empty body, not 404.
- One issuer lists events for all its securities (ON and PN shares,
  subscription receipts...), identified by ISIN, not by ticker.
- The CNPJ comes from the company search, not from the events endpoint, and
  may lose its leading zero (a number serialized as text).
- Numbers and dates are Brazilian text: "0,1024", "11/09/2026".
"""

import base64
import json
import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import requests

from investtrack.core.cnpj import Issuer, normalize_cnpj
from investtrack.core.income import IncomeEvent, IncomeType, TickerEvents
from investtrack.core.portfolio import ONE, StockEvent, StockEventType

log = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://sistemaswebb3-listados.b3.com.br"
COMPANY_PATH = "/listedCompaniesProxy/CompanyCall/GetListedSupplementCompany/"
FUND_PATH = "/fundsProxy/fundsCall/GetListedSupplementFunds/"
COMPANY_SEARCH_PATH = "/listedCompaniesProxy/CompanyCall/GetInitialCompanies/"

# Only labels that are income. Anything else (e.g. an FII "AMORTIZACAO",
# which returns invested capital) is ignored on purpose.
COMPANY_LABELS = {
    "DIVIDENDO": IncomeType.DIVIDEND,
    "JRS CAP PROPRIO": IncomeType.JCP,
    # A company "rendimento" is usually the monetary correction of a late
    # payment. Treated as a dividend: no withholding tax is computed.
    "RENDIMENTO": IncomeType.DIVIDEND,
}
FUND_LABELS = {"RENDIMENTO": IncomeType.DISTRIBUTION}

# Other stock events (spin-offs, capital reductions, redemptions...) need
# more than a factor to be handled correctly, so they are left out.
STOCK_LABELS = {
    "DESDOBRAMENTO": StockEventType.SPLIT,
    "GRUPAMENTO": StockEventType.REVERSE_SPLIT,
    "BONIFICACAO": StockEventType.BONUS,
}

# The ISIN of a B3 security encodes its kind right after the issuer code:
# BRBBASACNOR3 = BBAS + ACNOR (common share), BRPETRACNPR6 = PETR + ACNPR (preferred).
SHARE_KINDS = {"3": "ACNOR", "4": "ACNPR", "5": "ACNPA", "6": "ACNPB", "7": "ACNPC", "8": "ACNPD"}


class EventsUnavailableError(Exception):
    """Events for this ticker could not be fetched (e.g. unexpected format)."""


class SourceDownError(EventsUnavailableError):
    """B3's website is unreachable or failing (network, timeout, 5xx)."""


def isin_matches(isin: str, ticker: str) -> bool:
    """Does this ISIN belong to this ticker? 'BRBBASACNOR3' -> BBAS3."""
    issuer, suffix = ticker[:4], ticker[4:]
    if len(isin) != 12 or isin[2:6] != issuer:
        return False
    kind = isin[6:11]
    if suffix in SHARE_KINDS:
        return kind == SHARE_KINDS[suffix]
    if suffix == "11":  # fund quota (CTF) or unit (certificate of deposit, CDA)
        return kind.startswith(("CTF", "CDA"))
    return False


def _br_decimal(text: str) -> Decimal:
    try:
        return Decimal(text.strip().replace(".", "").replace(",", "."))
    except InvalidOperation:
        raise ValueError(f"not a number: {text!r}") from None


def _br_date(text: str) -> date | None:
    text = (text or "").strip()
    return datetime.strptime(text, "%d/%m/%Y").date() if text else None


def is_fund_isin(isin: str) -> bool:
    """FII and ETF quotas: 'BRHGLGCTF004'."""
    return isin[6:9] == "CTF"


def parse_events(ticker: str, payload: dict) -> list[IncomeEvent]:
    """Turn one issuer's JSON into the events of a single ticker.

    Whether it's a fund comes from the ISIN, not from the endpoint that
    answered: the company endpoint also answers for some funds.
    """
    events = []
    for item in payload.get("cashDividends") or []:
        isin = item.get("isinCode", "")
        if not isin_matches(isin, ticker):
            continue
        labels = FUND_LABELS if is_fund_isin(isin) else COMPANY_LABELS
        income_type = labels.get(item.get("label", "").strip())
        if income_type is None:
            log.info("Ignoring %s event of %s", item.get("label"), ticker)
            continue
        try:
            record_date = _br_date(item["lastDatePrior"])
            payment_date = _br_date(item.get("paymentDate", ""))
            rate = _br_decimal(item["rate"])
        except (KeyError, ValueError, TypeError) as e:
            raise EventsUnavailableError(f"{ticker}: unexpected event format: {e}") from e
        if record_date is None:  # without a record date, entitlement can't be computed
            continue
        events.append(IncomeEvent(ticker, income_type, record_date, payment_date, rate))
    return events


def multiplier(event_type: StockEventType, factor: Decimal) -> Decimal:
    """B3's factor means different things per event type.

    Split and bonus: percentage of new shares ("100" = +100%, so 1 becomes 2).
    Reverse split: the multiplier itself ("0,1" = 10 shares become 1).
    """
    if event_type is StockEventType.REVERSE_SPLIT:
        return factor
    return ONE + factor / 100


def parse_stock_events(ticker: str, payload: dict) -> list[StockEvent]:
    events = []
    for item in payload.get("stockDividends") or []:
        if not isin_matches(item.get("isinCode", ""), ticker):
            continue
        event_type = STOCK_LABELS.get(item.get("label", "").strip())
        if event_type is None:
            log.info("Ignoring %s stock event of %s", item.get("label"), ticker)
            continue
        try:
            record_date = _br_date(item["lastDatePrior"])
            factor = _br_decimal(item["factor"])
        except (KeyError, ValueError, TypeError) as e:
            raise EventsUnavailableError(f"{ticker}: unexpected stock event format: {e}") from e
        if record_date is None or factor <= 0:
            continue
        events.append(StockEvent(ticker, event_type, record_date, multiplier(event_type, factor)))
    return events


class B3Client:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 10.0,
        session: requests.Session | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or requests.Session()

    def fetch_events(self, ticker: str, is_fund: bool) -> TickerEvents:
        """Income events (about the last 12 months) and stock events (full history).

        is_fund says which endpoint to try first. If the issuer isn't found
        there, the other one is tried: an FII registered as a stock by
        mistake still gets its income.
        """
        ticker = ticker.strip().upper()
        for fund in (is_fund, not is_fund):
            payload = self._get_issuer(ticker, fund)
            if payload is not None:
                return TickerEvents(
                    parse_events(ticker, payload), parse_stock_events(ticker, payload)
                )
        log.info("%s not found at B3", ticker)
        return TickerEvents([], [])

    def fetch_issuer(self, ticker: str, is_fund: bool) -> Issuer | None:
        """The CNPJ and legal name of whoever issues this ticker, None if unknown.

        Only companies for now: B3's JSON for funds (GetListedSupplementFunds,
        the SIG endpoints) carries no CNPJ, so a fund answers None and the
        caller falls back to asking the user. An invalid CNPJ from B3 counts
        as not found rather than being trusted.
        """
        ticker = ticker.strip().upper()
        if is_fund:
            return None
        code = ticker[:4]
        params = {"language": "pt-br", "pageNumber": 1, "pageSize": 20, "company": code}
        response = self._get(COMPANY_SEARCH_PATH, params, ticker)
        try:
            results = response.json().get("results") or []
        except (ValueError, AttributeError) as e:
            raise EventsUnavailableError(f"{ticker}: unexpected response format") from e
        for company in results:
            if not isinstance(company, dict) or company.get("issuingCompany") != code:
                continue
            try:
                cnpj = normalize_cnpj(str(company["cnpj"]).strip().zfill(14))
            except (KeyError, ValueError):
                log.info("%s: B3 returned no valid CNPJ", ticker)
                return None
            return Issuer(cnpj, (company.get("companyName") or "").strip())
        return None

    def _get(self, path: str, params: dict, ticker: str) -> requests.Response:
        """GET with B3's base64 parameters; failures become our exceptions."""
        encoded = base64.b64encode(json.dumps(params).encode()).decode()
        try:
            response = self.session.get(self.base_url + path + encoded, timeout=self.timeout)
            response.raise_for_status()
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code >= 500:
                raise SourceDownError(f"{ticker}: {e}") from e
            raise EventsUnavailableError(f"{ticker}: {e}") from e
        except requests.RequestException as e:
            # Network, timeout, and the rarer ones (a body cut short, too
            # many redirects, a bad encoding): all mean B3 can't be read now.
            raise SourceDownError(f"{ticker}: {e}") from e
        return response

    def _get_issuer(self, ticker: str, fund: bool) -> dict | None:
        """The issuer's JSON, or None if B3 doesn't know it."""
        issuer = ticker[:4]
        if fund:
            path, params = FUND_PATH, {"cnpj": "0", "identifierFund": issuer, "typeFund": 7}
        else:
            path, params = COMPANY_PATH, {"issuingCompany": issuer, "language": "pt-br"}
        response = self._get(path, params, ticker)

        if not response.text.strip():
            return None  # B3's way of saying "unknown issuer"
        try:
            data = response.json()
        except ValueError as e:
            raise EventsUnavailableError(f"{ticker}: response is not JSON") from e
        if isinstance(data, list):  # companies come wrapped in a list
            data = data[0] if data else None
        if data is not None and not isinstance(data, dict):
            raise EventsUnavailableError(f"{ticker}: unexpected response format")
        return data
