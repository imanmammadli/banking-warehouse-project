"""SCD2 və fact yükləməsi real ClickHouse-da, ayrıca müvəqqəti bazalarda yoxlanır (əsas dwh-a toxunmur)."""
import pytest

from etl import dimensions, facts
from etl.clients import clickhouse

T1, T2, T3 = "2026-03-01 10:00:00", "2026-04-01 10:00:00", "2026-05-01 10:00:00"


class TestDb:
    """dwh. və staging. adlarını test bazalarına yönləndirir."""
    __test__ = False

    def __init__(self):
        self.ch = clickhouse()
        self.fail_after = None

    def command(self, sql):
        if self.fail_after is not None:
            if self.fail_after == 0:
                raise ConnectionError("süni kəsilmə")
            self.fail_after -= 1
        return self.ch.command(sql.replace("dwh.", "test_dwh.").replace("staging.", "test_staging."))

    def rows(self, sql):
        return self.ch.query(sql).result_rows

    def stage_customer(self, *customers):
        self.ch.command("TRUNCATE TABLE test_staging.customers")
        for cid, city, segment, updated in customers:
            self.ch.command(f"INSERT INTO test_staging.customers (customer_id, city, segment, updated_at) VALUES ({cid}, '{city}', '{segment}', '{updated}')")

    def versions(self, cid=1):
        return self.rows(f"SELECT segment, toString(toDateTime(valid_from)), toString(toDateTime(valid_to)), is_current "
                         f"FROM test_dwh.dim_customer FINAL WHERE customer_id = {cid} ORDER BY valid_from")


@pytest.fixture
def db(monkeypatch):
    t = TestDb()
    for d in ("dwh", "staging"):
        t.ch.command(f"DROP DATABASE IF EXISTS test_{d}")
        t.ch.command(f"CREATE DATABASE test_{d}")
        for (name,) in t.rows(f"SELECT name FROM system.tables WHERE database = '{d}' AND engine <> 'View'"):
            t.ch.command(f"CREATE TABLE test_{d}.{name} AS {d}.{name}")
    monkeypatch.setattr(dimensions, "clickhouse", lambda: t)
    monkeypatch.setattr(facts, "clickhouse", lambda: t)
    yield t
    for d in ("dwh", "staging"):
        t.ch.command(f"DROP DATABASE test_{d}")


def test_versions(db):
    db.stage_customer((1, "Bakı", "mass", T1), (2, "Quba", "mass", T1))
    dimensions.load_scd2("dim_customer")
    assert db.versions() == [("mass", "2000-01-01 00:00:00", "2100-01-01 00:00:00", 1)]

    dimensions.load_scd2("dim_customer")  # eyni data: dəyişiklik yoxdur
    db.stage_customer((1, "Bakı", "mass", T2))  # yalnız updated_at dəyişib
    dimensions.load_scd2("dim_customer")
    assert len(db.versions()) == 1

    db.stage_customer((1, "Bakı", "premium", T2))
    dimensions.load_scd2("dim_customer")
    db.stage_customer((1, "Bakı", "mass", T3))  # köhnə dəyərə qayıtmaq da yeni versiyadır
    dimensions.load_scd2("dim_customer")
    assert db.versions() == [
        ("mass", "2000-01-01 00:00:00", T2, 0), ("premium", T2, T3, 0), ("mass", T3, "2100-01-01 00:00:00", 1)]
    assert len(db.versions(2)) == 1


def test_recovers_after_crash_between_steps(db):
    db.stage_customer((1, "Bakı", "mass", T1))
    dimensions.load_scd2("dim_customer")
    db.stage_customer((1, "Bakı", "premium", T2))
    db.fail_after = 1  # yeni versiya yazılır, köhnəni bağlamağa çatmır
    with pytest.raises(ConnectionError):
        dimensions.load_scd2("dim_customer")
    assert [v[3] for v in db.versions()] == [1, 1]
    db.fail_after = None
    dimensions.load_scd2("dim_customer")
    assert db.versions() == [("mass", "2000-01-01 00:00:00", T2, 0), ("premium", T2, "2100-01-01 00:00:00", 1)]


def test_fact_uses_version_valid_at_transaction_time(db):
    db.stage_customer((1, "Bakı", "mass", T1))
    dimensions.load_scd2("dim_customer")
    db.stage_customer((1, "Bakı", "premium", T2))
    dimensions.load_scd2("dim_customer")
    db.ch.command(f"INSERT INTO test_staging.accounts (account_id, customer_id, branch_id, currency_code, updated_at) VALUES (10, 1, 3, 'USD', '{T1}')")
    dimensions.load_scd2("dim_account")
    db.ch.command("INSERT INTO test_staging.exchange_rates VALUES ('2026-01-01', 'USD', 1.7), ('2026-04-15', 'USD', 1.8)")
    dimensions.load_scd1("ref_exchange_rate")
    insert = "INSERT INTO test_staging.transactions (transaction_id, account_id, currency_code, amount, status, transaction_at) VALUES "
    db.ch.command(insert + f"(1, 10, 'USD', 100, 'pending', '2026-03-31 23:59:59'), (2, 10, 'USD', 100, 'completed', '{T2}'), (3, 10, 'USD', 100, 'completed', '{T3}')")
    facts.load_fact("fact_transactions")

    sql = """SELECT f.transaction_id, c.segment, f.branch_id, toString(f.amount_azn), f.status
             FROM (SELECT * FROM test_dwh.fact_transactions FINAL) f JOIN (SELECT * FROM test_dwh.dim_customer FINAL) c
             ON f.customer_sk = c.customer_sk ORDER BY 1"""
    assert db.rows(sql) == [(1, "mass", 3, "170", "pending"), (2, "premium", 3, "170", "completed"), (3, "premium", 3, "180", "completed")]

    # Status yeniləndi, sətir təkrar yükləndi: dublikat yox, son vəziyyət var
    db.ch.command("TRUNCATE TABLE test_staging.transactions")
    db.ch.command(insert + "(1, 10, 'USD', 100, 'completed', '2026-03-31 23:59:59')")
    facts.load_fact("fact_transactions")
    assert [(r[0], r[4]) for r in db.rows(sql)] == [(1, "completed"), (2, "completed"), (3, "completed")]
