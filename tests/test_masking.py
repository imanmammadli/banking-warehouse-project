import re

import pytest

from etl import masking
from etl.quality import PII_REGEX


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("PII_HMAC_KEY", "test-key")


def test_hash_is_stable_and_normalized():
    assert masking.hash_pii("5ABC123") == masking.hash_pii(" 5abc123 ")
    assert masking.hash_pii("5ABC123") != masking.hash_pii("5ABC124")
    assert re.fullmatch(r"[0-9a-f]{64}", masking.hash_pii("5ABC123"))


def test_hash_depends_on_key(monkeypatch):
    a = masking.hash_pii("5ABC123")
    monkeypatch.setenv("PII_HMAC_KEY", "other")
    assert masking.hash_pii("5ABC123") != a


def test_empty_key_is_rejected(monkeypatch):
    monkeypatch.setenv("PII_HMAC_KEY", "")
    with pytest.raises(RuntimeError):
        masking.hash_pii("5ABC123")


def test_masks():
    assert masking.mask_name("İman", "Məmmədov") == "İ*** M***"
    assert masking.mask_tail("+994501234567") == "**** 4567"
    assert masking.mask_tail("123") == "****"


def test_customer_row_has_no_raw_pii():
    raw = (1, 2, "Əli", "Quliyev", "5ABC123", 1990, "M", "ali.quliyev1@example.com", "+994501234567", "Bakı", "mass", "active", None, None)
    out = masking.mask_customer(raw)
    assert len(out) == len(raw) - 1  # ad və soyad bir sütunda birləşir
    text = " ".join(map(str, out))
    for secret in ("Əli", "Quliyev", "5ABC123", "ali.quliyev", "501234567"):
        assert secret not in text


@pytest.mark.parametrize("value", ["a@b.com", "+994501234567", "4000001234567899", "AZ05BANK00000000000000000005"])
def test_dq_regex_detects_leaks(value):
    assert re.search(PII_REGEX, value)


@pytest.mark.parametrize("value", ["**** 4567", "TRX000000000001", "Bakı Mərkəz filialı", "İ*** M***"])
def test_dq_regex_ignores_safe_values(value):
    assert not re.search(PII_REGEX, value)
