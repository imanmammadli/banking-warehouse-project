"""Şəxsi məlumatların (PII) ClickHouse-a yazılmazdan əvvəl çevrilməsi."""
import hashlib
import hmac
import os


def hash_pii(value: str) -> str:
    """Geri açılmayan HMAC-SHA256. Eyni dəyər həmişə eyni hash verir, ona görə unikal saymaq və birləşdirmək olur.

    Sadə SHA-256 kifayət deyil: FIN cəmi 7 simvoldur və bütün variantları yoxlamaq mümkündür. Gizli açar bunun qarşısını alır.
    """
    key = os.environ["PII_HMAC_KEY"].encode()
    if not key:
        raise RuntimeError("PII_HMAC_KEY boşdur")
    return hmac.new(key, value.strip().lower().encode(), hashlib.sha256).hexdigest()


def mask_name(first: str, last: str) -> str:
    """İman Məmmədov → İ*** M***"""
    return " ".join(f"{p[0]}***" for p in (first.strip(), last.strip()) if p)


def mask_tail(value: str) -> str:
    """+994501234567 → **** 4567"""
    value = value.strip()
    return f"**** {value[-4:]}" if len(value) >= 8 else "****"


def mask_customer(row):
    """extract.TABLES['customers'] sorğusunun sətri → staging.customers sətri."""
    (cid, branch, first, last, fin, birth_year, gender, email, phone, *rest) = row
    return (cid, branch, mask_name(first, last), hash_pii(fin), birth_year, gender, hash_pii(email), mask_tail(phone), *rest)


def mask_account(row):
    return (*row[:3], mask_tail(row[3]), *row[4:])


def mask_card(row):
    return (*row[:2], mask_tail(row[2]), *row[3:])
