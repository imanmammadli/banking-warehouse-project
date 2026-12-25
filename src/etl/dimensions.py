"""staging → dwh dimension-ları."""
from .clients import clickhouse

VERSION = "toUnixTimestamp64Micro(now64(6))"
# İlk versiya bütün tarixçəni əhatə edir: mənbə dəyişikliklərdən əvvəlki vəziyyəti saxlamır
BEGIN = "toDateTime64('2000-01-01 00:00:00', 6, 'Asia/Baku')"
FOREVER = "toDateTime64('2100-01-01 00:00:00', 6, 'Asia/Baku')"

SCD1 = {
    "dim_branch": ("branches", "branch_id, branch_code, name, city, region, opened_date, status"),
    "dim_card": ("cards", "card_id, account_id, card_number_masked, card_type, network, expiry_date, status"),
    "dim_merchant": ("merchants", "merchant_id, name, category, city"),
    "dim_transaction_type": ("transaction_types", "transaction_type_id, code, name, direction"),
    "dim_currency": ("currencies", "currency_code, name"),
    "dim_loan": ("loans", "loan_id, customer_id, branch_id, loan_type, currency_code, principal, interest_rate, "
                          "term_months, disbursed_date, status"),
    "ref_exchange_rate": ("exchange_rates", "currency_code, rate_date, rate_to_azn"),
}
# dim: (staging cədvəli, açar, surrogate açar, izlənən atributlar {dim sütunu: staging ifadəsi})
SCD2 = {
    "dim_customer": ("customers", "customer_id", "customer_sk", {
        "name_masked": "name_masked", "fin_hash": "fin_hash", "email_hash": "email_hash", "phone_masked": "phone_masked",
        "birth_year": "birth_year", "gender": "gender", "city": "city", "segment": "segment", "status": "status",
        "home_branch_id": "branch_id", "registered_date": "toDate(registered_at)"}),
    "dim_account": ("accounts", "account_id", "account_sk", {
        "customer_id": "customer_id", "branch_id": "branch_id", "account_number_masked": "account_number_masked",
        "account_type": "account_type", "currency_code": "currency_code", "status": "status",
        "opened_date": "toDate(opened_at)"}),
}


def load_scd1(dim):
    table, cols = SCD1[dim]
    clickhouse().command(f"INSERT INTO dwh.{dim} ({cols}, row_version) SELECT {cols}, {VERSION} FROM staging.{table}")


def load_unknown_members():
    """Kartı və ya merchant-ı olmayan tranzaksiyalar 0 açarına bağlanır."""
    ch = clickhouse()
    ch.command(f"INSERT INTO dwh.dim_merchant (merchant_id, name, category, city, row_version) SELECT 0, 'Yoxdur', 'Yoxdur', 'Yoxdur', {VERSION}")
    ch.command(f"INSERT INTO dwh.dim_card (card_id, card_number_masked, card_type, network, status, row_version) "
               f"SELECT 0, 'Yoxdur', 'Yoxdur', 'Yoxdur', 'Yoxdur', {VERSION}")


def load_scd2(dim):
    """İki addım, hər ikisi təkrar salına bilər.

    1) Atributları son versiyadan fərqlənən (və ya yeni) açarlar üçün yeni versiya yazılır.
    2) Versiya zənciri düzəldilir: sonrakı versiyası olan hər sətir həmin versiyanın başlanğıcında bağlanır.
       Proses 1-dən sonra dayansa belə, növbəti run zənciri özü tamamlayır.
    """
    table, key, sk, attrs = SCD2[dim]
    names, exprs = ", ".join(attrs), ", ".join(attrs.values())
    ch = clickhouse()
    ch.command(f"""
        INSERT INTO dwh.{dim} ({sk}, {key}, {names}, attr_hash, valid_from, valid_to, is_current, row_version)
        SELECT cityHash64(n.k, vf), n.k, {", ".join(f"n.a{i}" for i in range(len(attrs)))}, n.h,
               if(cur.k = 0, {BEGIN}, n.updated_at) AS vf, {FOREVER}, 1, {VERSION}
        FROM (SELECT {key} AS k, {", ".join(f"{e} AS a{i}" for i, e in enumerate(attrs.values()))},
                     cityHash64({exprs}) AS h, updated_at FROM staging.{table}) AS n
        LEFT JOIN (SELECT {key} AS k, argMax(attr_hash, valid_from) AS h FROM dwh.{dim} FINAL GROUP BY {key}) AS cur ON n.k = cur.k
        WHERE cur.k = 0 OR cur.h <> n.h""")
    ch.command(f"""
        INSERT INTO dwh.{dim} ({sk}, {key}, {names}, attr_hash, valid_from, valid_to, is_current, row_version)
        SELECT {sk}, {key}, {names}, attr_hash, valid_from, next_from, 0, {VERSION}
        FROM (SELECT *, leadInFrame(valid_from, 1, {FOREVER}) OVER
                     (PARTITION BY {key} ORDER BY valid_from ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS next_from
              FROM dwh.{dim} FINAL)
        WHERE valid_to <> next_from""")
