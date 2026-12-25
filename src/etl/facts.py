"""staging → dwh fact cədvəlləri.

ASOF JOIN hər hadisəni onun baş verdiyi anda keçərli olan SCD2 versiyasına bağlayır.
Dimension tapılmasa surrogate açar 0 olur və bunu keyfiyyət yoxlaması tutur.
"""
from .clients import clickhouse
from .dimensions import VERSION

TRANSACTIONS = f"""
INSERT INTO dwh.fact_transactions
    (transaction_id, reference_no, date_key, transaction_at, account_sk, customer_sk, branch_id, card_id, merchant_id,
     transaction_type_id, currency_code, channel, status, amount, fee, amount_azn, fee_azn, row_version)
SELECT s.transaction_id, s.reference_no, toYYYYMMDD(s.transaction_at), s.transaction_at, s.account_sk, c.customer_sk,
       s.branch_id, s.card_id, s.merchant_id, s.transaction_type_id, s.currency_code, s.channel, s.status, s.amount, s.fee,
       toDecimal64(round(s.amount * r.rate_to_azn, 2), 2), toDecimal64(round(s.fee * r.rate_to_azn, 2), 2), {VERSION}
FROM (
    SELECT t.*, toDate(t.transaction_at) AS tx_date, a.account_sk AS account_sk, a.customer_id AS customer_id, a.branch_id AS branch_id
    FROM staging.transactions AS t
    ASOF LEFT JOIN (SELECT * FROM dwh.dim_account FINAL) AS a ON t.account_id = a.account_id AND t.transaction_at >= a.valid_from
) AS s
ASOF LEFT JOIN (SELECT * FROM dwh.dim_customer FINAL) AS c ON s.customer_id = c.customer_id AND s.transaction_at >= c.valid_from
ASOF LEFT JOIN (SELECT * FROM dwh.ref_exchange_rate FINAL) AS r ON s.currency_code = r.currency_code AND s.tx_date >= r.rate_date
"""

# Kredit ödənişi ödəniş günündəki (ödənilməyibsə son ödəniş tarixindəki) müştəri versiyasına bağlanır
LOAN_PAYMENTS = f"""
INSERT INTO dwh.fact_loan_payments
    (payment_id, loan_id, customer_sk, branch_id, installment_no, due_date_key, due_date, paid_date, currency_code,
     scheduled_amount, paid_amount, row_version)
SELECT p.payment_id, p.loan_id, c.customer_sk, p.branch_id, p.installment_no, toYYYYMMDD(p.due_date), p.due_date, p.paid_date,
       p.currency_code, p.scheduled_amount, p.paid_amount, {VERSION}
FROM (
    SELECT lp.*, l.customer_id AS customer_id, l.branch_id AS branch_id, l.currency_code AS currency_code,
           toDateTime64(coalesce(lp.paid_date, lp.due_date), 6, 'Asia/Baku') + INTERVAL 1 DAY AS event_at
    FROM staging.loan_payments AS lp
    LEFT JOIN (SELECT * FROM dwh.dim_loan FINAL) AS l ON lp.loan_id = l.loan_id
) AS p
ASOF LEFT JOIN (SELECT * FROM dwh.dim_customer FINAL) AS c ON p.customer_id = c.customer_id AND p.event_at >= c.valid_from
"""

FACTS = {"fact_transactions": TRANSACTIONS, "fact_loan_payments": LOAN_PAYMENTS}


def load_fact(name):
    clickhouse().command(FACTS[name])
