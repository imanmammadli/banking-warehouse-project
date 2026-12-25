"""Yükləmədən sonrakı keyfiyyət yoxlamaları. Nəticələr etl.dq_results cədvəlinə yazılır."""
from .clients import clickhouse, postgres

# ad: (PostgreSQL sorğusu, ClickHouse sorğusu); nəticələr tam bərabər olmalıdır
RECONCILE = {
    "transactions: say, məbləğ, komissiya, vaxt": (
        """SELECT count(*), sum(amount), sum(fee), (extract(epoch FROM max(transaction_at)) * 1000000)::bigint
           FROM transactions WHERE created_at < %s""",
        "SELECT count(), sum(amount), sum(fee), toUnixTimestamp64Micro(max(transaction_at)) FROM dwh.fact_transactions FINAL"),
    "loan_payments: say, plan məbləği": (
        "SELECT count(*), sum(scheduled_amount) FROM loan_payments WHERE created_at < %s",
        "SELECT count(), sum(scheduled_amount) FROM dwh.fact_loan_payments FINAL"),
}
# Dimension-lar yuxarı sərhədsiz oxunur, ona görə OLAP-da ən azı sərhədə qədərki sətirlər olmalıdır
DIM_COUNTS = {"customers": "dim_customer", "accounts": "dim_account", "branches": "dim_branch", "cards": "dim_card",
              "merchants": "dim_merchant", "loans": "dim_loan", "transaction_types": "dim_transaction_type", "currencies": "dim_currency"}
DIM_KEYS = {"dim_customer": "customer_id", "dim_account": "account_id", "dim_branch": "branch_id", "dim_card": "card_id",
            "dim_merchant": "merchant_id", "dim_loan": "loan_id", "dim_transaction_type": "transaction_type_id",
            "dim_currency": "currency_code"}

# Pozuntu sayını qaytarır, 0 olmalıdır
_CHAIN = """SELECT countIf(currents <> 1 OR gaps > 0) FROM (
    SELECT {key}, sum(is_current) AS currents, sum(valid_to <> next_from) AS gaps FROM (
        SELECT {key}, is_current, valid_to, leadInFrame(valid_from, 1, toDateTime64('2100-01-01 00:00:00', 6, 'Asia/Baku')) OVER
            (PARTITION BY {key} ORDER BY valid_from ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS next_from
        FROM dwh.{dim} FINAL) GROUP BY {key})"""
ZERO = {
    "fact_transactions: transaction_id unikaldır": "SELECT count() - uniqExact(transaction_id) FROM dwh.fact_transactions FINAL",
    "fact_loan_payments: payment_id unikaldır": "SELECT count() - uniqExact(payment_id) FROM dwh.fact_loan_payments FINAL",
    "fact_transactions: bütün dimension-lar tapılır": """SELECT countIf(
            account_sk NOT IN (SELECT account_sk FROM dwh.dim_account FINAL)
            OR customer_sk NOT IN (SELECT customer_sk FROM dwh.dim_customer FINAL)
            OR branch_id NOT IN (SELECT branch_id FROM dwh.dim_branch FINAL)
            OR card_id NOT IN (SELECT card_id FROM dwh.dim_card FINAL)
            OR merchant_id NOT IN (SELECT merchant_id FROM dwh.dim_merchant FINAL)
            OR transaction_type_id NOT IN (SELECT transaction_type_id FROM dwh.dim_transaction_type FINAL)
            OR date_key NOT IN (SELECT date_key FROM dwh.dim_date)) FROM dwh.fact_transactions FINAL""",
    "fact_loan_payments: bütün dimension-lar tapılır": """SELECT countIf(
            customer_sk NOT IN (SELECT customer_sk FROM dwh.dim_customer FINAL)
            OR loan_id NOT IN (SELECT loan_id FROM dwh.dim_loan FINAL)
            OR branch_id NOT IN (SELECT branch_id FROM dwh.dim_branch FINAL)
            OR due_date_key NOT IN (SELECT date_key FROM dwh.dim_date)) FROM dwh.fact_loan_payments FINAL""",
    "fact_transactions: AZN məbləği hesablanıb": "SELECT countIf(amount_azn <= 0) FROM dwh.fact_transactions FINAL",
    "dim_customer: bir aktiv versiya, fasiləsiz tarixçə": _CHAIN.format(key="customer_id", dim="dim_customer"),
    "dim_account: bir aktiv versiya, fasiləsiz tarixçə": _CHAIN.format(key="account_id", dim="dim_account"),
}
# Email, +994 telefon, 16 rəqəmli kart, IBAN
PII_REGEX = r"@|\+?994\d{9}|\d{16}|AZ\d{2}[A-Z]{4}\d{20}"


def _pii_queries(ch):
    """staging və dwh-dakı bütün mətn sütunları (view-lar istisna), yeni sütun əlavə olunsa avtomatik yoxlanır."""
    cols = ch.query("""SELECT c.database, c.table, groupArray(c.name) FROM system.columns c
                       JOIN system.tables t ON t.database = c.database AND t.name = c.table
                       WHERE c.database IN ('staging', 'dwh') AND t.engine <> 'View' AND c.type LIKE '%String%'
                         AND c.name NOT IN ('fin_hash', 'email_hash')
                       GROUP BY 1, 2 ORDER BY 1, 2""").result_rows
    for db, table, names in cols:
        yield f"{db}.{table}", "SELECT countIf(" + " OR ".join(f"match({n}, {{re:String}})" for n in names) + f") FROM {db}.{table}"


def run_checks(window, run_id):
    ch = clickhouse()
    results = []  # (ad, keçdi, gözlənilən, faktiki)

    with postgres() as pg:
        for name, (pg_sql, ch_sql) in RECONCILE.items():
            exp = pg.execute(pg_sql, (window["high"],)).fetchone()
            act = ch.query(ch_sql).result_rows[0]
            results.append((name, tuple(exp) == tuple(act), str([str(v) for v in exp]), str([str(v) for v in act])))
        for table, dim in DIM_COUNTS.items():
            act = ch.query(f"SELECT uniqExact({DIM_KEYS[dim]}) FROM dwh.{dim} FINAL WHERE toString({DIM_KEYS[dim]}) <> '0'").result_rows[0][0]
            lo, hi = pg.execute(f"SELECT count(*) FILTER (WHERE created_at < %s), count(*) FROM {table}", (window["high"],)).fetchone()
            results.append((f"{dim}: sətir sayı", lo <= act <= hi, str(lo) if lo == hi else f"{lo}..{hi}", str(act)))

    for name, sql in ZERO.items():
        bad = ch.query(sql).result_rows[0][0]
        results.append((name, bad == 0, "0", str(bad)))

    leaks = {t: n for t, sql in _pii_queries(ch) if (n := ch.query(sql, parameters={"re": PII_REGEX}).result_rows[0][0])}
    results.append(("PII: açıq email, telefon, kart, IBAN yoxdur", not leaks, "{}", str(leaks)))
    bad = ch.query("SELECT countIf(NOT match(fin_hash, '^[0-9a-f]{64}$') OR NOT match(email_hash, '^[0-9a-f]{64}$')) FROM dwh.dim_customer").result_rows[0][0]
    results.append(("PII: FIN və email yalnız hash formasındadır", bad == 0, "0", str(bad)))

    ch.insert("etl.dq_results", [[run_id, n, int(ok), e, a] for n, ok, e, a in results],
              column_names=["run_id", "check_name", "passed", "expected", "actual"])
    for n, ok, e, a in results:
        print(f"{'OK  ' if ok else 'XƏTA'} {n}" + ("" if ok else f" | gözlənilən {e}, faktiki {a}"))
    failed = [n for n, ok, *_ in results if not ok]
    if failed:
        raise RuntimeError(f"{len(failed)} keyfiyyət yoxlaması uğursuz oldu: {failed}")
