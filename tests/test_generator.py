import numpy as np
import pytest

from generator import entities as en
from generator import reference as ref
from generator import transactions as tx

NOW = 1_780_000_000_000_000


def make_accounts(rng, n_customers=60):
    reg = np.sort(rng.integers(NOW - 900 * en.DAY_US, NOW - 800 * en.DAY_US, n_customers))
    cust = en.make_customers(rng, 1, reg, 1)
    acc = en.make_accounts(rng, 1, cust, n_customers * 2, forced_currencies=ref.CODES * 3)
    cards = en.make_cards(rng, 1, acc, en.ts(NOW).date())
    segments = acc.customer_id.map(dict(zip(cust.customer_id, cust.segment)))
    return cust, acc, cards, tx.Accounts.build(rng, acc, cards, segments)


def make_rows(n, seed=0):
    rng = np.random.default_rng(seed)
    *_, acc = make_accounts(rng)
    types = tx.event_types(rng, n)
    times = np.sort(tx.event_times(rng, types, NOW - 700 * en.DAY_US, NOW))
    rates = np.array([ref.BASE_RATES[c] for c in ref.CODES])
    return acc, tx.build_rows(rng, types, times, acc, 50, 1, rates, NOW - en.DAY_US)


@pytest.mark.parametrize("n", [100, 101, 9_999, 50_000])
def test_exact_row_count(n):
    _, rows = make_rows(n)
    assert len(rows["pos"]) == n
    assert rows["transaction_id"].tolist() == list(range(1, n + 1))


def test_transfers_are_balanced_pairs():
    acc, rows = make_rows(20_000)
    out, inc = rows["type"] == ref.TRANSFER_OUT, rows["type"] == ref.TRANSFER_IN
    assert out.sum() == inc.sum() > 0
    for k in ("ref_id", "amount", "currency", "status", "time"):
        assert (rows[k][out] == rows[k][inc]).all()
    assert (rows["pos"][out] == rows["other"][inc]).all()
    assert (rows["pos"][out] != rows["pos"][inc]).all()
    assert (acc.currency[rows["pos"]] == rows["currency"]).all()


def test_card_only_on_card_operations():
    acc, rows = make_rows(20_000)
    uses = np.isin(rows["type"], (ref.CARD_PURCHASE, ref.ATM))
    assert (rows["card_id"][uses] == acc.card[rows["pos"][uses]]).all() and (rows["card_id"][uses] > 0).all()
    assert (rows["card_id"][~uses] == 0).all()


def test_running_balance_matches_naive_calculation():
    rng = np.random.default_rng(3)
    bal = tx.RunningBalance(5)
    total, low = [0] * 5, [0] * 5
    for _ in range(4):  # hissələr arasında vəziyyət qorunmalıdır
        pos, eff = rng.integers(0, 4, 200), rng.integers(-100, 90, 200)
        bal.add(pos, eff)
        for p, e in zip(pos, eff):
            total[p] += e
            low[p] = min(low[p], total[p])
    assert bal.total.tolist() == total and bal.low.tolist() == low


def test_money_has_no_float_error():
    assert tx.money([5, 1999, 123456789012345678]) == ["0.05", "19.99", "1234567890123456.78"]


def test_customer_uniqueness_and_card_luhn():
    cust, _, cards, _ = make_accounts(np.random.default_rng(1), 500)
    assert cust.fin_code.is_unique and cust.email.is_unique and cards.card_number.is_unique
    assert cust.email.str.fullmatch(r"[a-z.]+\d+@example\.com").all()
    for num in cards.card_number:
        digits = [int(d) for d in reversed(num)]
        assert sum(d if i % 2 == 0 else (d * 2 - 9 if d > 4 else d * 2) for i, d in enumerate(digits)) % 10 == 0


def test_same_seed_same_data():
    assert (make_rows(1000, 7)[1]["amount"] == make_rows(1000, 7)[1]["amount"]).all()
