"""CNPJ rules. IN RFB 2.229/2024: alphanumeric CNPJ; each char is worth
ord(c) - 48, weights and modulus 11 unchanged."""

import pytest

from investtrack.core.cnpj import format_cnpj, is_valid_cnpj, normalize_cnpj


def test_numeric_cnpj_is_valid():
    assert normalize_cnpj("33.000.167/0001-01") == "33000167000101"


def test_alphanumeric_cnpj_is_valid():
    assert normalize_cnpj("12.abc.345/01de-35") == "12ABC34501DE35"


def test_wrong_check_digit_is_rejected():
    assert not is_valid_cnpj("33.000.167/0001-02")
    with pytest.raises(ValueError):
        normalize_cnpj("33000167000102")


def test_repeated_digits_are_rejected():
    assert not is_valid_cnpj("00000000000000")


@pytest.mark.parametrize("text", ["", "3300016700010", "330001670001011", "12ABC34501DEXX"])
def test_wrong_length_or_letters_in_check_digits_are_rejected(text):
    assert not is_valid_cnpj(text)


def test_format():
    assert format_cnpj("12ABC34501DE35") == "12.ABC.345/01DE-35"
    assert format_cnpj("33000167000101") == "33.000.167/0001-01"
