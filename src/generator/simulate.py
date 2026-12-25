"""Mövcud bazada yeni fəaliyyət: yeni tranzaksiyalar, yeni müştərilər və dəyişən atributlar."""
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from . import entities as en
from . import reference as ref
from . import transactions as tx
from .db import acquire_lock, connect, copy_df, sync_sequence


def _now_us():
    return int(datetime.now(timezone.utc).timestamp() * 1e6)


def _frame(cur, sql):
    cur.execute(sql)
    return pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])


def _add_rates(cur, rng, today):
    last_day, last_eur = cur.execute(
        "SELECT rate_date, rate_to_azn FROM exchange_rates WHERE currency_code = 'EUR' ORDER BY rate_date DESC LIMIT 1"
    ).fetchone()
    if last_day < today:
        copy_df(cur, "exchange_rates", en.make_rates(rng, last_day + timedelta(days=1), today, last_eur))


def _change_attributes(cur, rng, today):
    """Müştəri seqmenti/şəhəri, hesab statusu və kredit ödənişi dəyişiklikləri."""
    cust = _frame(cur, "SELECT customer_id, city, segment FROM customers ORDER BY customer_id")
    changed = cust.iloc[rng.choice(len(cust), max(5, len(cust) // 50), replace=False)]
    cities = [c for c, _, _ in ref.CITIES]
    updates = []
    for r in changed.itertuples():
        if rng.random() < 0.6:
            updates.append((r.city, str(rng.choice([s for s in ref.SEGMENTS if s != r.segment])), r.customer_id))
        else:
            updates.append((str(rng.choice([c for c in cities if c != r.city])), r.segment, r.customer_id))
    cur.executemany("UPDATE customers SET city = %s, segment = %s WHERE customer_id = %s", updates)

    # İlk 9 hesaba toxunulmur: hər valyutada köçürmə üçün aktiv hesab qalmalıdır
    cur.execute("""UPDATE accounts SET status = CASE status WHEN 'active' THEN 'blocked' ELSE 'active' END
                   WHERE account_id IN (SELECT account_id FROM accounts WHERE status <> 'closed' AND account_id > 9
                                        ORDER BY random() LIMIT greatest(1, (SELECT count(*) / 200 FROM accounts)))""")
    n_acc = cur.rowcount
    # Vaxtı çatmış ödənişlərin yarısı bu gün ödənilir
    cur.execute("""UPDATE loan_payments SET paid_amount = scheduled_amount, paid_date = %s
                   WHERE paid_date IS NULL AND due_date <= %s AND random() < 0.5""", (today, today))
    n_pay = cur.rowcount
    cur.execute("""UPDATE loans l SET status = 'closed' WHERE status = 'active'
                   AND NOT EXISTS (SELECT 1 FROM loan_payments p WHERE p.loan_id = l.loan_id AND p.paid_date IS NULL)""")
    print(f"Dəyişdi: {len(updates)} müştəri, {n_acc} hesab, {n_pay} kredit ödənişi")
    return len(cust)


def _add_customers(cur, rng, n, today):
    keys = (("customers", "customer_id"), ("accounts", "account_id"), ("cards", "card_id"))
    nxt = {t: cur.execute(f"SELECT coalesce(max({pk}), 0) + 1 FROM {t}").fetchone()[0] for t, pk in keys}
    fins = {r[0] for r in cur.execute("SELECT fin_code FROM customers").fetchall()}
    new = en.make_customers(rng, nxt["customers"], np.full(n, _now_us()), int(rng.integers(1 << 31)), fins)
    copy_df(cur, "customers", new)
    acc = en.make_accounts(rng, nxt["accounts"], new, n)
    copy_df(cur, "accounts", acc)
    copy_df(cur, "cards", en.make_cards(rng, nxt["cards"], acc, today))
    for t, pk in keys:
        sync_sequence(cur, t, pk)
    print(f"Yeni müştəri: {n}")


def _settle_pending(cur, rng, balance):
    """Gözləyən tranzaksiyaları yekunlaşdırır; vəsait çatmasa uğursuz sayılır."""
    cur.execute("""SELECT transaction_id, reference_no, account_id, transaction_type_id, (amount * 100)::bigint, (fee * 100)::bigint
                   FROM transactions WHERE status = 'pending' ORDER BY transaction_id""")
    groups = {}
    for tid, refno, aid, typ, amt, fee in cur.fetchall():
        groups.setdefault(refno, []).append((tid, aid, amt if typ in ref.CREDIT_TYPES else -(amt + fee)))
    result = []
    for legs in groups.values():
        ok = rng.random() < 0.95 and all(balance[a] + e >= 0 for _, a, e in legs)
        if ok:
            for _, a, e in legs:
                balance[a] += e
        result += [("completed" if ok else "failed", tid) for tid, _, _ in legs]
    if result:
        cur.executemany("UPDATE transactions SET status = %s WHERE transaction_id = %s", result)
    return len(result)


def _apply_funds(rows, ids, balance):
    """Vəsait çatmayan əməliyyat uğursuz olur (köçürmənin hər iki tərəfi birlikdə)."""
    eff, refs, status = tx.effects(rows).tolist(), rows["ref_id"].tolist(), rows["status"]
    i = 0
    while i < len(eff):
        j = i + 2 if i + 1 < len(eff) and refs[i + 1] == refs[i] else i + 1
        if status[i] == "completed":
            if all(balance[ids[k]] + eff[k] >= 0 for k in range(i, j)):
                for k in range(i, j):
                    balance[ids[k]] += eff[k]
            else:
                status[i:j] = "failed"
        i = j


def simulate(transactions, rng_seed=None):
    if transactions < 10:
        raise SystemExit("simulate üçün ən azı 10 tranzaksiya lazımdır.")
    rng = np.random.default_rng(rng_seed)
    t0 = time.time()
    with connect() as conn, conn.cursor() as cur:
        acquire_lock(conn)
        last_at, last_id = cur.execute("SELECT max(transaction_at), max(transaction_id) FROM transactions").fetchone()
        if last_at is None:
            raise SystemExit("Baza boşdur, əvvəlcə 'seed' işə sal.")
        last_us = int(last_at.timestamp() * 1e6)
        today = (datetime.now(timezone.utc) + timedelta(hours=4)).date()
        _add_rates(cur, rng, today)
        n_cust = _change_attributes(cur, rng, today)
        _add_customers(cur, rng, max(2, n_cust // 200), today)
        conn.commit()
        changed_us = _now_us()

        acc_df = _frame(cur, """SELECT a.account_id, a.opened_at, a.currency_code, a.account_type, c.segment
                                FROM accounts a JOIN customers c USING (customer_id)
                                WHERE a.status = 'active' ORDER BY a.opened_at, a.account_id""")
        acc_df["opened_at"] = pd.to_datetime(acc_df.opened_at, utc=True)
        cards = _frame(cur, "SELECT account_id, card_id FROM cards WHERE status = 'active'")
        n_merch = cur.execute("SELECT max(merchant_id) FROM merchants").fetchone()[0]
        balance = {a: int(b) for a, b in cur.execute("SELECT account_id, (balance * 100)::bigint FROM accounts").fetchall()}
        before = dict(balance)
        settled = _settle_pending(cur, rng, balance)

        acc = tx.Accounts.build(rng, acc_df, cards, acc_df.segment)
        types = tx.event_types(rng, transactions)
        # 70% atribut dəyişikliyindən əvvəl, 30% sonra: SCD2-də hər iki versiya istifadə olunsun
        now_us = max(_now_us(), changed_us + 1000)
        late = rng.random(len(types)) < 0.3
        times = np.empty(len(types), dtype="int64")
        times[~late] = tx.event_times(rng, types[~late], min(last_us, changed_us - 1000), changed_us)
        times[late] = rng.integers(changed_us, now_us, late.sum())
        order = np.argsort(times, kind="stable")
        rates = np.array([ref.BASE_RATES[c] for c in ref.CODES])
        rows = tx.build_rows(rng, types[order], times[order], acc, n_merch, last_id + 1, rates, pending_after=changed_us)
        _apply_funds(rows, acc.ids[rows["pos"]].tolist(), balance)
        copy_df(cur, "transactions", tx.to_frame(rows, acc))
        sync_sequence(cur, "transactions", "transaction_id")

        diff = [a for a in balance if balance[a] != before[a]]
        cur.execute("CREATE TEMP TABLE tmp_bal (account_id bigint, balance numeric(18,2)) ON COMMIT DROP")
        copy_df(cur, "tmp_bal", pd.DataFrame(dict(account_id=diff, balance=tx.money([balance[a] for a in diff]))))
        cur.execute("UPDATE accounts a SET balance = t.balance FROM tmp_bal t WHERE a.account_id = t.account_id")
        cur.execute("INSERT INTO generation_log (kind, transactions) VALUES ('simulate', %s)", (transactions,))
        conn.commit()
    print(f"Hazırdır: {transactions:,} yeni tranzaksiya, {settled} gözləyən yekunlaşdı, {time.time() - t0:.1f} san.")
