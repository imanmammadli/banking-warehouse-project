"""Sintetik data yaradır. "Trigger" düyməsində tranzaksiya sayını özün yazırsan."""
from datetime import datetime

from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import Param, dag, get_current_context, task


@dag(
    dag_id="banking_generate_data",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    params={
        "mode": Param("simulate", enum=["seed", "simulate"], title="Rejim",
                      description="seed: boş bazanı doldurur. simulate: mövcud bazaya yeni fəaliyyət əlavə edir."),
        "transactions": Param(5000, type="integer", minimum=10, title="Tranzaksiya sayı"),
        "customers": Param(None, type=["null", "integer"], minimum=10, title="Müştəri sayı (yalnız seed)",
                           description="Boş qalsa: tranzaksiya sayı / 100"),
        "reset": Param(False, type="boolean", title="Mövcud datanı sil (yalnız seed)",
                       description="DİQQƏT: OLTP-dəki bütün data silinir və yenidən yaradılır."),
        "run_etl": Param(True, type="boolean", title="Sonda banking_etl-i işə sal"),
    },
    doc_md=__doc__,
    tags=["banking"],
)
def banking_generate_data():
    @task
    def generate():
        from generator.seed import seed
        from generator.simulate import simulate

        p = get_current_context()["params"]
        try:
            if p["mode"] == "seed":
                seed(p["transactions"], customers=p["customers"], reset=p["reset"])
            else:
                simulate(p["transactions"])
        except SystemExit as e:  # generatorun istifadəçi xətaları task-ı uğursuz etsin
            raise RuntimeError(str(e)) from None

    @task.short_circuit
    def etl_wanted():
        return get_current_context()["params"]["run_etl"]

    generate() >> etl_wanted() >> TriggerDagRunOperator(task_id="trigger_etl", trigger_dag_id="banking_etl")


banking_generate_data()
