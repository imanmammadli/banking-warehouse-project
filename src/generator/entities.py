"""Müştəri, hesab, kart, merchant və kreditlərin yaradılması (DataFrame-lər)."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
from faker import Faker

from . import reference as ref

DAY_US = 86_400_000_000
FIN_ALPHABET = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # I və O istifadə olunmur
_TRANSLIT = str.maketrans("əıöüğşçƏIİÖÜĞŞÇ", "eiougsceiiougsc")


def ts(us):
    """Epoch mikrosaniyə → UTC timestamp."""
    return pd.to_datetime(us, unit="us", utc=True)


def to_us(series):
    """UTC timestamp sütunu → epoch mikrosaniyə (int64)."""
    return series.dt.tz_convert(None).to_numpy().astype("datetime64[us]").astype("int64")


def luhn_digit(body: str) -> str:
    total = 0
    for i, ch in enumerate(reversed(body)):
        d = int(ch)
        if i % 2 == 0:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return str((10 - total % 10) % 10)


def fin_codes(rng, n, existing=()):
    seen, out = set(existing), []
    while len(out) < n:
        for row in rng.integers(0, len(FIN_ALPHABET), (n - len(out), 7)):
            code = "".join(FIN_ALPHABET[i] for i in row)
            if code not in seen:
                seen.add(code)
                out.append(code)
    return out


def make_branches(today):
    region = {c: r for c, r, _ in ref.CITIES}
    return pd.DataFrame([
        dict(branch_id=i, branch_code=f"BR{i:03d}", name=n, city=c, region=region[c],
             opened_date=today - timedelta(days=3650 - i * 120))
        for i, (n, c) in enumerate(ref.BRANCHES, 1)
    ])


def make_rates(rng, start: date, end: date, last=None):
    """Gündəlik məzənnə. USD sabitdir, EUR təsadüfi gəzinti ilə dəyişir."""
    days = (end - start).days + 1
    eur0 = float(last or ref.BASE_RATES["EUR"])
    eur = np.clip(eur0 + np.cumsum(rng.normal(0, 0.005, days)), 1.70, 2.05)
    rows = []
    for d in range(days):
        day = start + timedelta(days=d)
        rows += [(day, "AZN", 1.0), (day, "USD", 1.7), (day, "EUR", round(eur[d], 4))]
    return pd.DataFrame(rows, columns=["rate_date", "currency_code", "rate_to_azn"])


def make_merchants(rng, n, seed):
    fake = Faker("az_AZ")
    fake.seed_instance(seed)
    cities, _, p = zip(*ref.CITIES)
    cats = rng.choice(ref.MERCHANT_CATEGORIES, n)
    return pd.DataFrame(dict(
        merchant_id=np.arange(1, n + 1),
        name=[f"{fake.last_name()} {c}" for c in cats],
        category=cats, city=rng.choice(cities, n, p=p),
    ))


def make_customers(rng, first_id, registered_us, seed, existing_fins=()):
    """registered_us artan sırada olmalıdır."""
    n = len(registered_us)
    fake = Faker("az_AZ")
    fake.seed_instance(seed)
    pool = min(n, 500)
    first = {"M": [fake.first_name_male() for _ in range(pool)],
             "F": [fake.first_name_female() for _ in range(pool)]}
    last = [fake.last_name() for _ in range(pool)]
    streets = [fake.street_name() for _ in range(pool)]

    ids = np.arange(first_id, first_id + n)
    gender = rng.choice(["M", "F"], n)
    fn = [first[g][i] for g, i in zip(gender, rng.integers(0, pool, n))]
    ln = [last[i] for i in rng.integers(0, pool, n)]
    cities, _, p = zip(*ref.CITIES)
    city = rng.choice(cities, n, p=p)
    by_city = {}
    for bid, (_, c) in enumerate(ref.BRANCHES, 1):
        by_city.setdefault(c, []).append(bid)
    reg = ts(registered_us)

    def email(f, l, i):
        raw = f"{f}.{l}".translate(_TRANSLIT).lower()
        local = "".join(ch for ch in raw if ch.isascii() and (ch.isalnum() or ch == "."))
        # example.com test üçün ayrılmış domendir, real ünvana düşə bilməz
        return f"{local}{i}@example.com"

    return pd.DataFrame(dict(
        customer_id=ids,
        branch_id=[int(rng.choice(by_city[c])) for c in city],
        first_name=fn, last_name=ln,
        fin_code=fin_codes(rng, n, existing_fins),
        # qeydiyyat anında 18-75 yaş
        birth_date=[(d - pd.Timedelta(days=int(a))).date() for d, a in zip(reg, rng.integers(18 * 366, 75 * 365, n))],
        gender=gender,
        email=[email(f, l, i) for f, l, i in zip(fn, ln, ids)],
        phone=[f"+994{op}{num:07d}" for op, num in
               zip(rng.choice(["50", "51", "55", "70", "77"], n), rng.integers(2_000_000, 9_999_999, n))],
        address=[f"{streets[i]}, ev {h}, mənzil {m}" for i, h, m in
                 zip(rng.integers(0, pool, n), rng.integers(1, 150, n), rng.integers(1, 120, n))],
        city=city, segment=rng.choice(ref.SEGMENTS, n, p=ref.SEGMENT_P),
        registered_at=reg,
    ))


def make_accounts(rng, first_id, customers, n, forced_currencies=()):
    """Hər müştəriyə ən azı bir hesab; nəticə opened_at üzrə sıralıdır."""
    nc = len(customers)
    n = max(n, nc)
    owner = np.concatenate([np.arange(nc), rng.integers(0, nc, n - nc)])
    is_first = np.arange(n) < nc
    reg = to_us(customers.registered_at)
    # İlk hesab qeydiyyatla birgə, əlavə hesablar ən çox 120 gün sonra açılır
    extra = np.minimum(reg[owner] + rng.integers(0, 120 * DAY_US, n), reg.max())
    opened = np.where(is_first, reg[owner], extra)
    order = np.argsort(opened, kind="stable")
    owner, opened, is_first = owner[order], opened[order], is_first[order]
    cur = np.where(is_first, "AZN", rng.choice(ref.CODES, n, p=[0.6, 0.25, 0.15]))
    k = min(n, len(forced_currencies))
    cur[:k] = list(forced_currencies)[:k]
    ids = np.arange(first_id, first_id + n)
    return pd.DataFrame(dict(
        account_id=ids, customer_id=customers.customer_id.to_numpy()[owner],
        branch_id=customers.branch_id.to_numpy()[owner],
        account_number=[f"AZ{i % 97:02d}BANK{i:020d}" for i in ids],
        account_type=np.where(is_first, "current", rng.choice(["current", "savings"], n)),
        currency_code=cur, opened_at=ts(opened),
    ))


def make_cards(rng, first_id, accounts, today):
    acc = accounts[(accounts.account_type == "current") & (rng.random(len(accounts)) < 0.85)]
    n = len(acc)
    ids = np.arange(first_id, first_id + n)
    net = rng.choice(["Visa", "Mastercard"], n, p=[0.6, 0.4])
    numbers = []
    for i, nw in zip(ids, net):
        body = ("400000" if nw == "Visa" else "555555") + f"{i:09d}"
        numbers.append(body + luhn_digit(body))
    return pd.DataFrame(dict(
        card_id=ids, account_id=acc.account_id.to_numpy(), card_number=numbers,
        card_type=rng.choice(["debit", "credit"], n, p=[0.85, 0.15]), network=net,
        expiry_date=[today + timedelta(days=int(d)) for d in rng.integers(60, 1460, n)],
    ))


LOAN_KINDS = {  # min, max məbləğ, müddətlər (ay), illik faiz
    "consumer": (500, 20_000, (12, 24, 36), 17),
    "auto": (10_000, 50_000, (36, 48, 60), 13),
    "mortgage": (40_000, 150_000, (120, 180, 240), 7),
}


def make_loans(rng, customers, n, today):
    """Annuitet cədvəli ilə kreditlər: ödənişlərin çoxu vaxtında, bir hissəsi gec və ya ödənilməmiş."""
    pick = rng.choice(len(customers), min(n, len(customers)), replace=False)
    loans, pays = [], []
    for lid, ci in enumerate(pick, 1):
        c = customers.iloc[ci]
        kind = str(rng.choice(list(LOAN_KINDS), p=[0.75, 0.17, 0.08]))
        lo, hi, terms, base_rate = LOAN_KINDS[kind]
        principal = int(rng.integers(lo // 100, hi // 100 + 1)) * 100
        term = int(rng.choice(terms))
        rate = round(base_rate + float(rng.uniform(-2, 4)), 2)
        reg_day = c.registered_at.date()
        start = reg_day + timedelta(days=int(rng.integers(0, max(1, (today - reg_day).days))))
        r = rate / 1200
        monthly = round(principal * r / (1 - (1 + r) ** -term), 2)
        late_p = float(rng.choice([0.03, 0.15, 0.5], p=[0.8, 0.15, 0.05]))  # intizamlı / orta / riskli
        stop_after = int(rng.integers(1, term + 1)) if late_p == 0.5 else term + 1
        closed = True
        for k in range(1, term + 1):
            due = (pd.Timestamp(start) + pd.DateOffset(months=k)).date()
            paid = None
            if k < stop_after:
                delay = int(rng.integers(1, 45)) if rng.random() < late_p else -int(rng.integers(0, 4))
                if due + timedelta(days=delay) <= today:
                    paid = due + timedelta(days=delay)
            closed &= paid is not None
            pays.append((len(pays) + 1, lid, k, due, monthly, monthly if paid else 0, paid))
        loans.append((lid, c.customer_id, c.branch_id, kind, "AZN", principal, rate, term, start,
                      "closed" if closed else "active"))
    return (
        pd.DataFrame(loans, columns=["loan_id", "customer_id", "branch_id", "loan_type", "currency_code", "principal",
                                     "interest_rate", "term_months", "disbursed_date", "status"]),
        pd.DataFrame(pays, columns=["payment_id", "loan_id", "installment_no", "due_date", "scheduled_amount",
                                    "paid_amount", "paid_date"]),
    )
