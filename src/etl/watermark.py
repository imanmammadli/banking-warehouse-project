"""Yükləmə pəncərəsi: hansı sətirlərin oxunacağını təyin edir və uğurlu run-dan sonra yadda saxlayır."""
from datetime import datetime, timedelta, timezone

from .clients import clickhouse, postgres

PIPELINE = "banking"
LOOKBACK = timedelta(minutes=5)
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
DWH_TABLES = ["dim_customer", "dim_account", "dim_branch", "dim_card", "dim_merchant", "dim_loan",
              "dim_transaction_type", "dim_currency", "ref_exchange_rate", "fact_transactions", "fact_loan_payments"]


def begin(full_refresh: bool = False):
    """Pəncərəni qaytarır; mənbə boşdursa None.

    high: bu andan əvvəl yaradılmış bütün sətirlər artıq commit olunub. updated_at tranzaksiyanın *başlama* vaxtıdır,
    ona görə hələ açıq olan yazma tranzaksiyası varsa, sərhəd onun başlanğıcına çəkilir, yoxsa onun sətirləri itərdi.
    """
    with postgres() as pg:
        # Ardıcıllıq vacibdir: əvvəl sərhəd, sonra batch
        high = pg.execute("""SELECT least(clock_timestamp(), min(xact_start)) FROM pg_stat_activity
                             WHERE datname = current_database() AND pid <> pg_backend_pid()
                               AND backend_xid IS NOT NULL""").fetchone()[0]
        row = pg.execute("SELECT batch_id::text FROM generation_log WHERE kind = 'seed' AND created_at < %s", (high,)).fetchone()
    if row is None:
        return None
    batch = row[0]

    ch = clickhouse()
    last = ch.query("""SELECT toUnixTimestamp64Micro(watermark), source_batch_id FROM etl.watermarks
                       WHERE pipeline = {p:String} ORDER BY committed_at DESC LIMIT 1""", parameters={"p": PIPELINE}).result_rows
    same_source = bool(last) and last[0][1] == batch
    if not same_source:
        # Mənbə baza sıfırlanıb yenidən doldurulub: köhnə id-lər artıq başqa müştərilərə aiddir
        print("Yeni mənbə datası aşkarlandı, DWH cədvəlləri təmizlənir")
        for t in DWH_TABLES:
            ch.command(f"TRUNCATE TABLE dwh.{t}")
    incremental = same_source and not full_refresh
    low = EPOCH + timedelta(microseconds=last[0][0]) - LOOKBACK if incremental else EPOCH
    window = {"mode": "incremental" if incremental else "full", "low": low.isoformat(), "high": high.isoformat(), "batch": batch}
    print(window)
    return window


def commit(window, run_id):
    clickhouse().insert(
        "etl.watermarks",
        [[PIPELINE, datetime.fromisoformat(window["high"]), window["batch"], run_id, window["mode"]]],
        column_names=["pipeline", "watermark", "source_batch_id", "run_id", "mode"],
    )
