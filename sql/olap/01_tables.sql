CREATE DATABASE IF NOT EXISTS staging;
CREATE DATABASE IF NOT EXISTS dwh;
CREATE DATABASE IF NOT EXISTS etl;

-- ============ STAGING: hər run-da təmizlənir, PII buraya artıq maskalanmış gəlir ============
CREATE TABLE staging.currencies (currency_code String, name String) ENGINE = MergeTree ORDER BY currency_code;
CREATE TABLE staging.exchange_rates (rate_date Date, currency_code String, rate_to_azn Decimal(12,6)) ENGINE = MergeTree ORDER BY (currency_code, rate_date);
CREATE TABLE staging.branches (branch_id UInt32, branch_code String, name String, city String, region String, opened_date Date, status String) ENGINE = MergeTree ORDER BY branch_id;
CREATE TABLE staging.customers (
    customer_id UInt64, branch_id UInt32, name_masked String, fin_hash String, birth_year UInt16, gender String,
    email_hash String, phone_masked String, city String, segment String, status String,
    registered_at DateTime64(6, 'Asia/Baku'), updated_at DateTime64(6, 'Asia/Baku')
) ENGINE = MergeTree ORDER BY customer_id;
CREATE TABLE staging.accounts (
    account_id UInt64, customer_id UInt64, branch_id UInt32, account_number_masked String, account_type String,
    currency_code String, status String, opened_at DateTime64(6, 'Asia/Baku'), updated_at DateTime64(6, 'Asia/Baku')
) ENGINE = MergeTree ORDER BY account_id;
CREATE TABLE staging.cards (card_id UInt64, account_id UInt64, card_number_masked String, card_type String, network String, expiry_date Date, status String) ENGINE = MergeTree ORDER BY card_id;
CREATE TABLE staging.merchants (merchant_id UInt32, name String, category String, city String) ENGINE = MergeTree ORDER BY merchant_id;
CREATE TABLE staging.transaction_types (transaction_type_id UInt32, code String, name String, direction String) ENGINE = MergeTree ORDER BY transaction_type_id;
CREATE TABLE staging.transactions (
    transaction_id UInt64, reference_no String, account_id UInt64, card_id UInt64, merchant_id UInt32,
    transaction_type_id UInt32, currency_code String, amount Decimal(18,2), fee Decimal(18,2),
    channel String, status String, transaction_at DateTime64(6, 'Asia/Baku')
) ENGINE = MergeTree ORDER BY transaction_id;
CREATE TABLE staging.loans (
    loan_id UInt64, customer_id UInt64, branch_id UInt32, loan_type String, currency_code String, principal Decimal(18,2),
    interest_rate Decimal(5,2), term_months UInt16, disbursed_date Date, status String
) ENGINE = MergeTree ORDER BY loan_id;
CREATE TABLE staging.loan_payments (
    payment_id UInt64, loan_id UInt64, installment_no UInt16, due_date Date,
    scheduled_amount Decimal(18,2), paid_amount Decimal(18,2), paid_date Nullable(Date)
) ENGINE = MergeTree ORDER BY payment_id;

-- ============ DIMENSIONS ============
-- ReplacingMergeTree(row_version): eyni açarın ən son yazılan versiyası qalır.

-- SCD Type 2
CREATE TABLE dwh.dim_customer (
    customer_sk UInt64, customer_id UInt64, name_masked String, fin_hash String, email_hash String, phone_masked String,
    birth_year UInt16, gender LowCardinality(String), city LowCardinality(String), segment LowCardinality(String),
    status LowCardinality(String), home_branch_id UInt32, registered_date Date,
    attr_hash UInt64, valid_from DateTime64(6, 'Asia/Baku'), valid_to DateTime64(6, 'Asia/Baku'), is_current UInt8, row_version UInt64
) ENGINE = ReplacingMergeTree(row_version) ORDER BY (customer_id, valid_from);
CREATE TABLE dwh.dim_account (
    account_sk UInt64, account_id UInt64, customer_id UInt64, branch_id UInt32, account_number_masked String,
    account_type LowCardinality(String), currency_code LowCardinality(String), status LowCardinality(String), opened_date Date,
    attr_hash UInt64, valid_from DateTime64(6, 'Asia/Baku'), valid_to DateTime64(6, 'Asia/Baku'), is_current UInt8, row_version UInt64
) ENGINE = ReplacingMergeTree(row_version) ORDER BY (account_id, valid_from);

-- SCD Type 1
CREATE TABLE dwh.dim_branch (branch_id UInt32, branch_code String, name String, city LowCardinality(String), region LowCardinality(String), opened_date Date, status LowCardinality(String), row_version UInt64) ENGINE = ReplacingMergeTree(row_version) ORDER BY branch_id;
CREATE TABLE dwh.dim_card (card_id UInt64, account_id UInt64, card_number_masked String, card_type LowCardinality(String), network LowCardinality(String), expiry_date Date, status LowCardinality(String), row_version UInt64) ENGINE = ReplacingMergeTree(row_version) ORDER BY card_id;
CREATE TABLE dwh.dim_merchant (merchant_id UInt32, name String, category LowCardinality(String), city LowCardinality(String), row_version UInt64) ENGINE = ReplacingMergeTree(row_version) ORDER BY merchant_id;
CREATE TABLE dwh.dim_transaction_type (transaction_type_id UInt32, code String, name String, direction LowCardinality(String), row_version UInt64) ENGINE = ReplacingMergeTree(row_version) ORDER BY transaction_type_id;
CREATE TABLE dwh.dim_currency (currency_code String, name String, row_version UInt64) ENGINE = ReplacingMergeTree(row_version) ORDER BY currency_code;
CREATE TABLE dwh.dim_loan (
    loan_id UInt64, customer_id UInt64, branch_id UInt32, loan_type LowCardinality(String), currency_code LowCardinality(String),
    principal Decimal(18,2), interest_rate Decimal(5,2), term_months UInt16, disbursed_date Date, status LowCardinality(String), row_version UInt64
) ENGINE = ReplacingMergeTree(row_version) ORDER BY loan_id;
-- AZN ekvivalentini hesablamaq üçün köməkçi cədvəl
CREATE TABLE dwh.ref_exchange_rate (currency_code String, rate_date Date, rate_to_azn Decimal(12,6), row_version UInt64) ENGINE = ReplacingMergeTree(row_version) ORDER BY (currency_code, rate_date);

-- Statik təqvim: 2015-2050
CREATE TABLE dwh.dim_date (
    date_key UInt32, full_date Date, year UInt16, quarter UInt8, month UInt8, month_name String,
    day UInt8, day_of_week UInt8, day_name String, is_weekend UInt8
) ENGINE = MergeTree ORDER BY date_key;
INSERT INTO dwh.dim_date
SELECT toYYYYMMDD(d), d, toYear(d), toQuarter(d), toMonth(d),
       ['Yanvar','Fevral','Mart','Aprel','May','İyun','İyul','Avqust','Sentyabr','Oktyabr','Noyabr','Dekabr'][toMonth(d)],
       toDayOfMonth(d), toDayOfWeek(d),
       ['Bazar ertəsi','Çərşənbə axşamı','Çərşənbə','Cümə axşamı','Cümə','Şənbə','Bazar'][toDayOfWeek(d)],
       toDayOfWeek(d) >= 6
FROM (SELECT toDate('2015-01-01') + number AS d FROM numbers(dateDiff('day', toDate('2015-01-01'), toDate('2051-01-01'))));

-- ============ FACTS ============
-- Sıralama açarı dəyişməyən sahələrdəndir, ona görə təkrar yükləmə dublikat yaratmır.
CREATE TABLE dwh.fact_transactions (
    transaction_id UInt64, reference_no String, date_key UInt32, transaction_at DateTime64(6, 'Asia/Baku'),
    account_sk UInt64, customer_sk UInt64, branch_id UInt32, card_id UInt64, merchant_id UInt32,
    transaction_type_id UInt32, currency_code LowCardinality(String),
    channel LowCardinality(String), status LowCardinality(String),
    amount Decimal(18,2), fee Decimal(18,2), amount_azn Decimal(18,2), fee_azn Decimal(18,2), row_version UInt64
) ENGINE = ReplacingMergeTree(row_version) PARTITION BY intDiv(date_key, 100) ORDER BY (date_key, transaction_id);

CREATE TABLE dwh.fact_loan_payments (
    payment_id UInt64, loan_id UInt64, customer_sk UInt64, branch_id UInt32, installment_no UInt16,
    due_date_key UInt32, due_date Date, paid_date Nullable(Date), currency_code LowCardinality(String),
    scheduled_amount Decimal(18,2), paid_amount Decimal(18,2), row_version UInt64
) ENGINE = ReplacingMergeTree(row_version) PARTITION BY intDiv(due_date_key, 10000) ORDER BY (due_date_key, payment_id);

-- ============ ETL METADATA ============
CREATE TABLE etl.watermarks (pipeline String, watermark DateTime64(6, 'UTC'), source_batch_id String, run_id String, mode String, committed_at DateTime64(6, 'UTC') DEFAULT now64(6)) ENGINE = MergeTree ORDER BY (pipeline, committed_at);
CREATE TABLE etl.load_log (run_id String, table_name String, rows UInt64, loaded_at DateTime DEFAULT now()) ENGINE = MergeTree ORDER BY (loaded_at, table_name);
CREATE TABLE etl.dq_results (run_id String, check_name String, passed UInt8, expected String, actual String, checked_at DateTime DEFAULT now()) ENGINE = MergeTree ORDER BY (checked_at, check_name);
