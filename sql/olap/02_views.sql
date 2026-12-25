-- BI və analitik sorğular bu view-lardan oxuyur: FINAL dublikat versiyaları gizlədir.
CREATE VIEW dwh.v_transactions AS
SELECT
    f.transaction_id AS transaction_id, f.reference_no AS reference_no, f.transaction_at AS transaction_at, f.date_key AS date_key,
    f.channel AS channel, f.status AS status, f.currency_code AS currency_code,
    f.amount AS amount, f.fee AS fee, f.amount_azn AS amount_azn, f.fee_azn AS fee_azn,
    if(t.direction = 'C', f.amount_azn, -f.amount_azn) AS signed_amount_azn,
    t.code AS transaction_type, t.name AS transaction_type_name, t.direction AS direction,
    a.account_id AS account_id, a.account_type AS account_type,
    c.customer_id AS customer_id, c.segment AS customer_segment, c.city AS customer_city, c.gender AS customer_gender, c.birth_year AS customer_birth_year,
    b.branch_id AS branch_id, b.name AS branch_name, b.city AS branch_city, b.region AS branch_region,
    m.name AS merchant_name, m.category AS merchant_category
FROM (SELECT * FROM dwh.fact_transactions FINAL) AS f
LEFT JOIN (SELECT * FROM dwh.dim_transaction_type FINAL) AS t ON f.transaction_type_id = t.transaction_type_id
LEFT JOIN (SELECT * FROM dwh.dim_account FINAL) AS a ON f.account_sk = a.account_sk
LEFT JOIN (SELECT * FROM dwh.dim_customer FINAL) AS c ON f.customer_sk = c.customer_sk
LEFT JOIN (SELECT * FROM dwh.dim_branch FINAL) AS b ON f.branch_id = b.branch_id
LEFT JOIN (SELECT * FROM dwh.dim_merchant FINAL) AS m ON f.merchant_id = m.merchant_id;

-- days_late: ödənilibsə faktiki gecikmə, ödənilməyibsə bu günə qədər olan gecikmə
CREATE VIEW dwh.v_loan_payments AS
SELECT
    p.payment_id AS payment_id, p.loan_id AS loan_id, p.installment_no AS installment_no,
    p.due_date AS due_date, p.paid_date AS paid_date,
    p.scheduled_amount AS scheduled_amount, p.paid_amount AS paid_amount,
    toInt32(greatest(0, dateDiff('day', p.due_date, coalesce(p.paid_date, toDate(now('Asia/Baku')))))) AS days_late,
    multiIf(p.paid_date IS NOT NULL AND p.paid_date <= p.due_date, 'vaxtında',
            p.paid_date IS NOT NULL, 'gec ödənilib',
            p.due_date < toDate(now('Asia/Baku')), 'gecikmədə', 'gözlənilir') AS payment_status,
    l.loan_type AS loan_type, l.principal AS principal, l.interest_rate AS interest_rate,
    c.customer_id AS customer_id, c.segment AS customer_segment, b.name AS branch_name, b.city AS branch_city
FROM (SELECT * FROM dwh.fact_loan_payments FINAL) AS p
LEFT JOIN (SELECT * FROM dwh.dim_loan FINAL) AS l ON p.loan_id = l.loan_id
LEFT JOIN (SELECT * FROM dwh.dim_customer FINAL) AS c ON p.customer_sk = c.customer_sk
LEFT JOIN (SELECT * FROM dwh.dim_branch FINAL) AS b ON p.branch_id = b.branch_id;
