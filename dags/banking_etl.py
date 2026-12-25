"""OLTP → OLAP: pəncərə → extract → dimension-lar → fact-lar → keyfiyyət → watermark."""
import os
from datetime import datetime, timedelta

from airflow.exceptions import AirflowSkipException
from airflow.sdk import Param, dag, get_current_context, task

from etl.dimensions import SCD1, SCD2
from etl.extract import TABLES
from etl.facts import FACTS


@dag(
    dag_id="banking_etl",
    schedule=os.environ.get("ETL_SCHEDULE") or "@hourly",  # .env faylından dəyişdirilir
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(seconds=30)},
    params={"full_refresh": Param(False, type="boolean", title="Tam yenidən yükləmə",
                                  description="Bütün sətirləri mənbədən yenidən oxu. SCD2 tarixçəsi qorunur.")},
    doc_md=__doc__,
    tags=["banking"],
)
def banking_etl():
    @task
    def begin():
        from etl.watermark import begin as start

        window = start(get_current_context()["params"]["full_refresh"])
        if window is None:
            raise AirflowSkipException("OLTP bazası boşdur, əvvəlcə data yarat (banking_generate_data)")
        return window

    @task
    def extract(table, window):
        from etl.extract import extract as run

        run(table, window, get_current_context()["run_id"])

    @task
    def load_dimension(dim):
        from etl import dimensions

        (dimensions.load_scd2 if dim in SCD2 else dimensions.load_scd1)(dim)

    @task
    def load_unknown_members():
        from etl.dimensions import load_unknown_members as run

        run()

    @task
    def load_fact(name):
        from etl.facts import load_fact as run

        run(name)

    @task
    def quality(window):
        from etl.quality import run_checks

        run_checks(window, get_current_context()["run_id"])

    @task
    def commit(window):
        from etl.watermark import commit as run

        run(window, get_current_context()["run_id"])

    window = begin()
    extracts = {t: extract.override(task_id=f"extract_{t}")(t, window) for t, spec in TABLES.items()}
    check = quality(window)
    facts = [load_fact.override(task_id=f"load_{f}")(f) for f in FACTS]
    for dim, (table, *_) in {**SCD1, **SCD2}.items():
        loaded = load_dimension.override(task_id=f"load_{dim}")(dim)
        extracts[table] >> loaded >> facts
    window >> load_unknown_members() >> facts
    extracts["transactions"] >> facts[0]
    extracts["loan_payments"] >> facts[1]
    facts >> check >> commit(window)


banking_etl()
