"""PostgreSQL → ClickHouse staging. Data hissə-hissə oxunur, PII yaddaşda maskalanır."""
from dataclasses import dataclass
from typing import Callable, Optional

from .clients import clickhouse, postgres
from .masking import mask_account, mask_card, mask_customer

BATCH = 50_000


@dataclass(frozen=True)
class Table:
    select: str       # mənbə sütunları
    columns: str      # staging sütunları (eyni sırada)
    transform: Optional[Callable] = None
    fact: bool = False


def _same(cols, **kw):
    return Table(cols, cols, **kw)


TABLES = {
    "currencies": _same("currency_code, name"),
    "exchange_rates": _same("rate_date, currency_code, rate_to_azn"),
    "branches": _same("branch_id, branch_code, name, city, region, opened_date, status"),
    "customers": Table(
        "customer_id, branch_id, first_name, last_name, fin_code, extract(year FROM birth_date)::int, gender, email, phone, "
        "city, segment, status, registered_at, updated_at",
        "customer_id, branch_id, name_masked, fin_hash, birth_year, gender, email_hash, phone_masked, "
        "city, segment, status, registered_at, updated_at",
        transform=mask_customer),
    "accounts": Table(
        "account_id, customer_id, branch_id, account_number, account_type, currency_code, status, opened_at, updated_at",
        "account_id, customer_id, branch_id, account_number_masked, account_type, currency_code, status, opened_at, updated_at",
        transform=mask_account),
    "cards": Table(
        "card_id, account_id, card_number, card_type, network, expiry_date, status",
        "card_id, account_id, card_number_masked, card_type, network, expiry_date, status",
        transform=mask_card),
    "merchants": _same("merchant_id, name, category, city"),
    "transaction_types": _same("transaction_type_id, code, name, direction"),
    "loans": _same("loan_id, customer_id, branch_id, loan_type, currency_code, principal, interest_rate, term_months, "
                   "disbursed_date, status"),
    "transactions": Table(
        "transaction_id, reference_no, account_id, coalesce(card_id, 0), coalesce(merchant_id, 0), transaction_type_id, "
        "currency_code, amount, fee, channel, status, transaction_at",
        "transaction_id, reference_no, account_id, card_id, merchant_id, transaction_type_id, "
        "currency_code, amount, fee, channel, status, transaction_at", fact=True),
    "loan_payments": _same("payment_id, loan_id, installment_no, due_date, scheduled_amount, paid_amount, paid_date", fact=True),
}


def extract(table, window, run_id):
    """Staging əvvəlcə təmizlənir, ona görə task-ı təkrar salmaq təhlükəsizdir."""
    spec = TABLES[table]
    sql = f"SELECT {spec.select} FROM {table} WHERE updated_at >= %(low)s"
    if spec.fact:
        # Dimension-larda yuxarı sərhəd yoxdur, fact-larda var: yüklənən hər fact-ın dimension-u mütləq oxunmuş olur
        sql += " AND created_at < %(high)s"
    ch = clickhouse()
    ch.command(f"TRUNCATE TABLE staging.{table}")
    total = 0
    with postgres() as pg, pg.cursor(name=f"etl_{table}") as cur:
        cur.execute(sql, {"low": window["low"], "high": window["high"]})
        while rows := cur.fetchmany(BATCH):
            if spec.transform:
                rows = [spec.transform(r) for r in rows]
            ch.insert(f"staging.{table}", rows, column_names=spec.columns.split(", "))
            total += len(rows)
    ch.insert("etl.load_log", [[run_id, table, total]], column_names=["run_id", "table_name", "rows"])
    print(f"{table}: {total:,} sətir")
    return total
