"""Boş bazanı sintetik data ilə doldurur."""
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from . import entities as en
from . import reference as ref
from . import transactions as tx
from .db import acquire_lock, connect, copy_df, sync_sequence

HISTORY_DAYS = 730
CHUNK = 200_000
TABLES = ["loan_payments", "loans", "transactions", "cards", "accounts", "customers", "merchants",
          "transaction_types", "branches", "exchange_rates", "currencies", "generation_log"]


def seed(transactions, customers=None, accounts=None, loans=None, reset=False, rng_seed=42):
    if transactions < 100:
        raise SystemExit("seed üçün ən azı 100 tranzaksiya lazımdır.")
    n_cust = customers or max(50, transactions // 100)
    if n_cust < 10:
        raise SystemExit("Ən azı 10 müştəri lazımdır.")
    n_acc = max(accounts or n_cust * 2, n_cust)
    n_loans = loans if loans is not None else max(5, n_cust * 15 // 100)
    n_merch = min(2000, max(50, transactions // 2000))
    rng = np.random.default_rng(rng_seed)
    now = datetime.now(timezone.utc)
    now_us = int(now.timestamp() * 1e6)
    start_us = now_us - HISTORY_DAYS * en.DAY_US
    today = (now + timedelta(hours=4)).date()
    t0 = time.time()

    # Hər şey bir tranzaksiyadadır: xəta olsa baza əvvəlki vəziyyətində qalır
    with connect() as conn, conn.cursor() as cur:
        acquire_lock(conn)
        if cur.execute("SELECT EXISTS (SELECT 1 FROM customers)").fetchone()[0]:
            if not reset:
                raise SystemExit("Baza boş deyil. Yeni data əlavə etmək üçün 'simulate', "
                                 "hamısını silib yenidən doldurmaq üçün '--reset' istifadə et.")
            print("Mövcud data silinir (--reset)...")
        cur.execute(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY")

        copy_df(cur, "currencies", pd.DataFrame(ref.CURRENCIES, columns=["currency_code", "name"]))
        copy_df(cur, "transaction_types",
                pd.DataFrame(ref.TRANSACTION_TYPES, columns=["transaction_type_id", "code", "name", "direction"]))
        copy_df(cur, "exchange_rates", en.make_rates(rng, today - timedelta(days=HISTORY_DAYS + 2), today))
        copy_df(cur, "branches", en.make_branches(today))
        copy_df(cur, "merchants", en.make_merchants(rng, n_merch, rng_seed))

        # 70% müştəri tarixçədən əvvəl, 30% tarixçə ərzində qeydiyyatdan keçib
        old = max(10, int(n_cust * 0.7))
        registered = np.sort(np.concatenate([
            rng.integers(start_us - 1500 * en.DAY_US, start_us - 130 * en.DAY_US, old),
            rng.integers(start_us, now_us - en.DAY_US, n_cust - old),
        ]))
        cust = en.make_customers(rng, 1, registered, rng_seed)
        copy_df(cur, "customers", cust)
        # İlk 9 hesab: hər valyutada tarixçədən əvvəl açılmış 3 hesab olsun
        acc_df = en.make_accounts(rng, 1, cust, n_acc, forced_currencies=ref.CODES * 3)
        copy_df(cur, "accounts", acc_df)
        cards = en.make_cards(rng, 1, acc_df, today)
        copy_df(cur, "cards", cards)
        loans_df, pays = en.make_loans(rng, cust, n_loans, today)
        copy_df(cur, "loans", loans_df)
        copy_df(cur, "loan_payments", pays)
        print(f"{len(cust)} müştəri, {len(acc_df)} hesab, {len(cards)} kart, {len(loans_df)} kredit yazıldı")

        segments = acc_df.customer_id.map(dict(zip(cust.customer_id, cust.segment)))
        acc = tx.Accounts.build(rng, acc_df, cards, segments)
        types = tx.event_types(rng, transactions)
        times = tx.event_times(rng, types, start_us, now_us)
        order = np.argsort(times, kind="stable")
        types, times = types[order], times[order]
        bal = tx.RunningBalance(len(acc.ids))
        rates = np.array([ref.BASE_RATES[c] for c in ref.CODES])
        next_id = 1
        for i in range(0, len(types), CHUNK):
            rows = tx.build_rows(rng, types[i:i + CHUNK], times[i:i + CHUNK], acc, n_merch, next_id, rates,
                                 pending_after=now_us - en.DAY_US)
            bal.add(rows["pos"], tx.effects(rows))
            copy_df(cur, "transactions", tx.to_frame(rows, acc))
            next_id += len(rows["pos"])
            print(f"tranzaksiyalar: {next_id - 1:,} / {transactions:,}", flush=True)

        # İlkin balans elə seçilir ki, hesab heç vaxt mənfiyə düşməsin
        opening = -bal.low + rng.integers(0, 500_00, len(bal.low))
        cur.execute("CREATE TEMP TABLE tmp_bal (account_id bigint, opening numeric(18,2), balance numeric(18,2)) ON COMMIT DROP")
        copy_df(cur, "tmp_bal", pd.DataFrame(dict(
            account_id=acc.ids, opening=tx.money(opening), balance=tx.money(opening + bal.total))))
        cur.execute("""UPDATE accounts a SET opening_balance = t.opening, balance = t.balance
                       FROM tmp_bal t WHERE a.account_id = t.account_id""")
        for t, pk in [("branches", "branch_id"), ("customers", "customer_id"), ("accounts", "account_id"),
                      ("cards", "card_id"), ("merchants", "merchant_id"), ("transactions", "transaction_id"),
                      ("loans", "loan_id"), ("loan_payments", "payment_id")]:
            sync_sequence(cur, t, pk)
        cur.execute("INSERT INTO generation_log (kind, transactions) VALUES ('seed', %s)", (transactions,))
        conn.commit()
        conn.autocommit = True
        cur.execute("ANALYZE")
    print(f"Hazırdır: {next_id - 1:,} tranzaksiya, {time.time() - t0:.1f} san.")
