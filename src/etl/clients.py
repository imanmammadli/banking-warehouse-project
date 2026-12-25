"""Baza qoşulmaları. ETL PostgreSQL-ə yalnız oxuma hüquqlu istifadəçi ilə qoşulur."""
import os

import clickhouse_connect
import psycopg


def postgres():
    return psycopg.connect(
        host=os.environ["OLTP_HOST"],
        dbname=os.environ["OLTP_DB"],
        user=os.environ["OLTP_READER_USER"],
        password=os.environ["OLTP_READER_PASSWORD"],
        options="-c timezone=UTC",
    )


def clickhouse():
    return clickhouse_connect.get_client(
        host=os.environ["CLICKHOUSE_HOST"],
        username=os.environ["CLICKHOUSE_USER"],
        password=os.environ["CLICKHOUSE_PASSWORD"],
    )
