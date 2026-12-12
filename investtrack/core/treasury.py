"""Pure Tesouro Direto calculations.

Like fixed_income.py, this module has no database, HTTP or I/O.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class TitleKind(StrEnum):
    SELIC = "SELIC"  # LFT
    PREFIXADO = "PREFIXADO"  # LTN
    PREFIXADO_JS = "PREFIXADO_JS"  # NTN-F: semiannual coupons
    IPCA = "IPCA"  # NTN-B Principal
    IPCA_JS = "IPCA_JS"  # NTN-B: semiannual coupons
    RENDA = "RENDA"  # Renda+ Aposentadoria Extra
    EDUCA = "EDUCA"  # Educa+


_NAMES = {
    TitleKind.SELIC: "Tesouro Selic",
    TitleKind.PREFIXADO: "Tesouro Prefixado",
    TitleKind.PREFIXADO_JS: "Tesouro Prefixado com Juros Semestrais",
    TitleKind.IPCA: "Tesouro IPCA+",
    TitleKind.IPCA_JS: "Tesouro IPCA+ com Juros Semestrais",
    TitleKind.RENDA: "Tesouro Renda+",
    TitleKind.EDUCA: "Tesouro Educa+",
}


@dataclass(frozen=True, order=True)
class Title:
    """A Tesouro title: its kind and maturity identify it (as on the Tesouro's site)."""

    kind: TitleKind
    maturity: date

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", TitleKind(self.kind))

    @property
    def label(self) -> str:
        return f"{_NAMES[self.kind]} {self.maturity.year}"
