"""PostgreSQL qoşulması və DataFrame → COPY köməkçisi."""
import io
import os

import psycopg

LOCK_ID = 741001  # eyni anda yalnız bir generator işləsin


def connect():
    return psycopg.connect(
        host=os.environ["OLTP_HOST"],
        dbname=os.environ["OLTP_DB"],
        user=os.environ["OLTP_USER"],
        password=os.environ["OLTP_PASSWORD"],
        options="-c timezone=UTC",
    )


def acquire_lock(conn):
    """Sessiya kilidi: qoşulma bağlananda özü açılır."""
    got = conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_ID,)).fetchone()[0]
    conn.commit()
    if not got:
        raise SystemExit("Başqa generator prosesi artıq işləyir.")


def copy_df(cur, table, df):
    buf = io.StringIO()
    df.to_csv(buf, index=False, header=False)
    with cur.copy(f"COPY {table} ({', '.join(df.columns)}) FROM STDIN WITH (FORMAT csv)") as cp:
        cp.write(buf.getvalue())


def sync_sequence(cur, table, pk):
    cur.execute(
        f"SELECT setval(pg_get_serial_sequence('{table}', '{pk}'), (SELECT coalesce(max({pk}), 1) FROM {table}))"
    )
