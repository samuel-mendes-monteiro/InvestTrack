"""CNPJ rules: normalization, check digits and the issuer value object.

Since July 2026 the CNPJ may be alphanumeric (IN RFB 2.229/2024): the 12
base characters can be digits or letters, the last two (check digits) are
always digits. The check-digit algorithm is the old modulus 11 with the
same weights; each character is worth ord(c) - 48, so digits keep their
value and "A" is 17.
"""

from dataclasses import dataclass

LENGTH = 14
_WEIGHTS_FIRST = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
_WEIGHTS_SECOND = (6, *_WEIGHTS_FIRST)
_STRIPPED = ".-/ "


@dataclass(frozen=True)
class Issuer:
    """Who issues an asset (or pays an income): its CNPJ and legal name."""

    cnpj: str
    name: str


def _check_digit(chars: str, weights: tuple[int, ...]) -> str:
    total = sum((ord(c) - 48) * w for c, w in zip(chars, weights, strict=True))
    remainder = total % 11
    return "0" if remainder < 2 else str(11 - remainder)


def normalize_cnpj(text: str) -> str:
    """Strip punctuation, uppercase and check the digits; ValueError if invalid."""
    cnpj = "".join(c for c in text if c not in _STRIPPED).upper()
    if len(cnpj) != LENGTH or not cnpj.isascii() or not cnpj.isalnum():
        raise ValueError(f"CNPJ must have {LENGTH} letters or digits: {text!r}")
    if not cnpj[12:].isdigit():
        raise ValueError(f"CNPJ check digits must be numbers: {text!r}")
    if len(set(cnpj)) == 1:  # 00000000000000, 11111111111111...: pass the maths, never issued
        raise ValueError(f"CNPJ with a single repeated character: {text!r}")
    first = _check_digit(cnpj[:12], _WEIGHTS_FIRST)
    second = _check_digit(cnpj[:12] + first, _WEIGHTS_SECOND)
    if cnpj[12:] != first + second:
        raise ValueError(f"CNPJ check digits do not match: {text!r}")
    return cnpj


def is_valid_cnpj(text: str) -> bool:
    try:
        normalize_cnpj(text)
    except ValueError:
        return False
    return True


def format_cnpj(cnpj: str) -> str:
    """'33000167000101' -> '33.000.167/0001-01'."""
    return f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}"
