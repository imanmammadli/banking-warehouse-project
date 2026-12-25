"""Tranzaksiya hadisələrinin vektorlaşdırılmış yaradılması. Məbləğlər qəpiklə (int64) hesablanır."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import reference as ref
from .entities import DAY_US, to_us, ts

BAKU_US = 4 * 3_600_000_000
TRANSFER_SHARE = 0.08
_TYPES = np.array([ref.SALARY, ref.CASH_DEPOSIT, ref.CARD_PURCHASE, ref.ATM, ref.CASH_WITHDRAWAL, ref.UTILITY], dtype="int8")
_TYPE_P = [0.06, 0.07, 0.58, 0.12, 0.04, 0.13]
_HOUR_W = np.array([1, .5, .3, .2, .2, .4, 1, 2, 4, 6, 7, 8, 9, 9, 8, 8, 8, 9, 10, 10, 9, 7, 5, 2.5])


@dataclass
class Accounts:
    """opened üzrə sıralı paralel massivlər; indeks = mövqe."""
    ids: np.ndarray
    opened: np.ndarray    # epoch mikrosaniyə
    currency: np.ndarray  # ref.CODES indeksi
    card: np.ndarray      # kart id, yoxdursa 0
    current: np.ndarray   # bool: cari hesab
    mult: np.ndarray      # seqmentə görə xərc əmsalı
    salary: np.ndarray    # aylıq maaş, AZN

    @classmethod
    def build(cls, rng, accounts, cards, segments):
        ids = accounts.account_id.to_numpy()
        card = accounts.account_id.map(dict(zip(cards.account_id, cards.card_id))).fillna(0).astype("int64").to_numpy()
        mult = segments.map(ref.SEGMENT_MULT).to_numpy(dtype=float)
        return cls(ids, to_us(accounts.opened_at), accounts.currency_code.map(ref.CODES.index).to_numpy(), card,
                   (accounts.account_type == "current").to_numpy(), mult,
                   np.round(rng.lognormal(np.log(800), 0.35, len(ids)) * mult))


def event_types(rng, n_rows):
    """Hadisə növləri. Köçürmə 2 sətir yaradır, ona görə hadisə sayı = n_rows - köçürmə sayı."""
    pairs = int(n_rows * TRANSFER_SHARE)
    n = n_rows - pairs
    types = rng.choice(_TYPES, n, p=_TYPE_P)
    types[rng.choice(n, pairs, replace=False)] = ref.TRANSFER_OUT
    return types


def event_times(rng, types, start, end):
    """Həftəsonu kartla ödəniş artır, maaş ayın 1-5-i iş günlərində gəlir, gecə aktivlik azdır."""
    n = len(types)
    if end - start < 3 * DAY_US:
        return rng.integers(start, end, n)
    day0 = (start + BAKU_US) // DAY_US
    ndays = int((end + BAKU_US) // DAY_US - day0 + 1)
    days = pd.DatetimeIndex((np.arange(ndays) + day0).astype("datetime64[D]"))
    weekend = days.dayofweek.to_numpy() >= 5
    growth = np.linspace(1, 1.6, ndays)
    other = np.where(weekend, 0.6, 1.0) * growth
    salary = np.where((days.day.to_numpy() <= 5) & ~weekend, 1.0, 0.0)
    if salary.sum() == 0:
        salary = other
    is_salary, is_card = types == ref.SALARY, types == ref.CARD_PURCHASE
    d = np.empty(n, dtype="int64")
    for mask, w in ((is_salary, salary), (is_card, np.where(weekend, 1.4, 1.0) * growth), (~(is_salary | is_card), other)):
        d[mask] = rng.choice(ndays, mask.sum(), p=w / w.sum())
    hours = rng.choice(24, n, p=_HOUR_W / _HOUR_W.sum())
    t = (d + day0) * DAY_US + hours * 3_600_000_000 + rng.integers(0, 3_600_000_000, n) - BAKU_US
    out = (t < start) | (t >= end)
    t[out] = rng.integers(start, end, out.sum())
    return t


def build_rows(rng, types, times, acc: Accounts, n_merchants, first_id, rates, pending_after):
    """Vaxta görə sıralı hadisələrdən tranzaksiya sətirləri (massivlər lüğəti)."""
    n = len(types)
    types = types.astype("int64")
    eligible = np.searchsorted(acc.opened, times, side="right")
    pos = (rng.random(n) ** 1.2 * eligible).astype("int64")

    # Hesaba uyğun gəlməyən növləri əvəz et
    cur = acc.currency[pos]
    azn_current = (cur == 0) & acc.current[pos]
    types[(types == ref.SALARY) & ~azn_current] = ref.CASH_DEPOSIT
    no_card = acc.card[pos] == 0
    types[((types == ref.CARD_PURCHASE) | (types == ref.ATM)) & no_card] = ref.UTILITY
    types[(types == ref.UTILITY) & (cur != 0)] = ref.CASH_WITHDRAWAL

    # Köçürmə yalnız eyni valyutalı başqa hesaba
    transfer = types == ref.TRANSFER_OUT
    partner = np.full(n, -1, dtype="int64")
    for c in range(len(ref.CODES)):
        m = np.flatnonzero(transfer & (cur == c))
        if not len(m):
            continue
        peers = np.flatnonzero(acc.currency == c)
        k = np.searchsorted(acc.opened[peers], times[m], side="right")
        if k.min() < 2:
            raise ValueError(f"{ref.CODES[c]} üzrə köçürmə üçün ən azı 2 açıq hesab lazımdır")
        j = (rng.random(len(m)) * k).astype("int64")
        j = np.where(peers[j] == pos[m], (j + 1) % k, j)
        partner[m] = peers[j]

    azn = np.zeros(n)
    for t, (median, sigma) in ref.AMOUNTS.items():
        m = types == t
        azn[m] = rng.lognormal(np.log(median), sigma, m.sum()) * acc.mult[pos[m]]
    m = types == ref.SALARY
    azn[m] = acc.salary[pos[m]]
    amount = azn / rates[cur]
    cash = np.isin(types, (ref.ATM, ref.CASH_WITHDRAWAL, ref.CASH_DEPOSIT))
    amount[cash] = np.maximum(10, np.round(amount[cash] / 10) * 10)
    amount = np.maximum(10, np.round(amount * 100)).astype("int64")
    fee = np.zeros(n, dtype="int64")
    fee[transfer] = np.minimum(1000, amount[transfer] * 3 // 1000)
    m = (types == ref.ATM) & (rng.random(n) < 0.3)  # başqa bankın bankomatı
    fee[m] = amount[m] // 100

    u = rng.random(n)
    status = np.where(u < 0.03, "failed", "completed").astype(object)
    status[(times >= pending_after) & (u > 0.8)] = "pending"

    ev = np.repeat(np.arange(n), np.where(transfer, 2, 1))
    incoming = np.zeros(len(ev), dtype=bool)
    incoming[1:] = ev[1:] == ev[:-1]
    ids = np.arange(first_id, first_id + len(ev))
    row_type = np.where(incoming, ref.TRANSFER_IN, types[ev])
    row_pos = np.where(incoming, partner[ev], pos[ev])
    uses_card = np.isin(row_type, (ref.CARD_PURCHASE, ref.ATM))
    return dict(
        transaction_id=ids, ref_id=ids - incoming, pos=row_pos,
        other=np.where(transfer[ev], np.where(incoming, pos[ev], partner[ev]), -1),
        card_id=np.where(uses_card, acc.card[row_pos], 0),
        merchant_id=np.where(row_type == ref.CARD_PURCHASE, rng.integers(1, n_merchants + 1, len(ev)), 0),
        type=row_type, currency=cur[ev], amount=amount[ev], fee=np.where(incoming, 0, fee[ev]),
        status=status[ev], time=times[ev],
    )


def effects(rows):
    """Hər sətrin balansa təsiri (qəpik); yalnız tamamlanmış sətirlər sayılır."""
    credit = np.isin(rows["type"], ref.CREDIT_TYPES)
    e = np.where(credit, rows["amount"], -(rows["amount"] + rows["fee"]))
    return np.where(rows["status"] == "completed", e, 0)


def money(cents):
    """Qəpik → '12.34' (float yuvarlaqlaşdırması olmadan)."""
    return [f"{c // 100}.{c % 100:02d}" for c in np.asarray(cents).tolist()]


def to_frame(rows, acc: Accounts):
    def nullable(a, missing):
        return pd.Series(a, dtype="Int64").mask(a == missing)

    other = rows["other"]
    codes = np.array(ref.CODES, dtype=object)
    channel = np.array([None] + [ref.CHANNELS[t] for t in range(1, 9)], dtype=object)
    return pd.DataFrame(dict(
        transaction_id=rows["transaction_id"],
        reference_no=[f"TRX{i:012d}" for i in rows["ref_id"].tolist()],
        account_id=acc.ids[rows["pos"]],
        counterparty_account_id=nullable(np.where(other >= 0, acc.ids[other], -1), -1),
        card_id=nullable(rows["card_id"], 0), merchant_id=nullable(rows["merchant_id"], 0),
        transaction_type_id=rows["type"], currency_code=codes[rows["currency"]],
        amount=money(rows["amount"]), fee=money(rows["fee"]),
        channel=channel[rows["type"]], status=rows["status"], transaction_at=ts(rows["time"]),
    ))


class RunningBalance:
    """Hissə-hissə gələn sətirlər üzrə hər hesabın cari və minimal balansı."""

    def __init__(self, n):
        self.total = np.zeros(n, dtype="int64")
        self.low = np.zeros(n, dtype="int64")

    def add(self, pos, eff):
        order = np.argsort(pos, kind="stable")
        p, cs = pos[order], np.cumsum(eff[order])
        starts = np.flatnonzero(np.r_[True, p[1:] != p[:-1]])
        ends = np.r_[starts[1:], len(p)] - 1
        before = np.where(starts > 0, cs[starts - 1], 0)
        acc = p[starts]
        self.low[acc] = np.minimum(self.low[acc], self.total[acc] + np.minimum.reduceat(cs, starts) - before)
        self.total[acc] += cs[ends] - before
