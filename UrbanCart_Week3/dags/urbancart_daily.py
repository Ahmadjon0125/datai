"""
UrbanCart daily sales pipeline (Week 3).

Every day at 06:00 Tashkent time, load yesterday's POS files into the warehouse, check the data
quality, publish the mart and write the daily report. Requirements: TASKS.md, T8-T10.

Tasks:   [wait_for_sales, create_tables] >> load_sales >> check_quality >> build_daily_summary >> write_report

Useful imports (Airflow 3):
    import pendulum
    from airflow.sdk import DAG, task, Variable
    from airflow.exceptions import AirflowFailException
    from airflow.providers.standard.sensors.python import PythonSensor
    from airflow.providers.postgres.hooks.postgres import PostgresHook

Your pipeline code is the `urbancart` package in include/ (it's on PYTHONPATH):
    from urbancart import files, transform, warehouse, report
"""
from __future__ import annotations

import datetime as dt

import pendulum
from airflow.providers.standard.sensors.python import PythonSensor
from airflow.sdk import DAG, task

TZ = "Asia/Tashkent"


# ---------------------------------------------------------------- helpers (called only inside tasks)
def business_date_for(logical_date) -> dt.date:
    """The run of 6 December 06:00 (Tashkent) loads business day 5 December."""
    return logical_date.astimezone(pendulum.timezone(TZ)).date() - dt.timedelta(days=1)


def landing_dir() -> str:
    from airflow.sdk import Variable
    return Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")


def warehouse_connection():
    """A warehouse connection that is closed at the end of the `with` block."""
    from contextlib import closing

    from airflow.providers.postgres.hooks.postgres import PostgresHook
    return closing(PostgresHook(postgres_conn_id="urbancart_dw").get_conn())


def enough_files_arrived(logical_date) -> bool:
    from airflow.sdk import Variable
    from urbancart import files

    min_share = float(Variable.get("urbancart_min_store_share", default="0.8"))
    return files.sales_ready(landing_dir(), business_date_for(logical_date), min_share)


# ---------------------------------------------------------------- the DAG
with DAG(
    dag_id="urbancart_daily",
    description="Load yesterday's POS files, check them, publish the mart and the report",
    schedule="0 6 * * *",                       # Tashkent time, because start_date is in Tashkent time
    start_date=pendulum.datetime(2026, 12, 2, tz=TZ),
    end_date=pendulum.datetime(2026, 12, 15, 6, tz=TZ),
    catchup=True,
    max_active_runs=1,
    default_args={
        "owner": "data-team",
        "retries": 2,
        "retry_delay": dt.timedelta(minutes=5),
    },
    tags=["urbancart"],
):
    wait_for_sales = PythonSensor(
        task_id="wait_for_sales",
        python_callable=enough_files_arrived,
        mode="reschedule",                      # free the worker slot between two checks
        poke_interval=10 * 60,
        timeout=3 * 60 * 60,
    )

    @task
    def create_tables():
        from urbancart import warehouse

        with warehouse_connection() as conn:
            warehouse.create_tables(conn)

    @task
    def load_sales(logical_date=None) -> dict:
        from urbancart import files, transform, warehouse

        day = business_date_for(logical_date)
        landing = landing_dir()
        expected = files.expected_stores(landing, day)
        catalog = transform.load_catalog(landing)
        batches = {
            store_id: transform.read_sales_file(path, day, catalog)
            for store_id, path in files.list_sales_files(landing, day).items()
            if store_id in expected
        }
        with warehouse_connection() as conn:
            warehouse.load_sales(conn, day, batches)
        # Only a small summary: the return value is saved in the metadata database (XCom).
        return {
            "business_date": day.isoformat(),
            "stores": len(batches),
            "rows_loaded": sum(len(batch.rows) for batch in batches.values()),
        }

    @task
    def check_quality(logical_date=None):
        from airflow.exceptions import AirflowFailException
        from airflow.sdk import Variable
        from urbancart import warehouse

        day = business_date_for(logical_date)
        max_reject_rate = float(Variable.get("urbancart_max_reject_rate", default="0.05"))
        with warehouse_connection() as conn:
            problems = warehouse.check_quality(conn, day, max_reject_rate)
        if problems:
            # Fails at once, without retries: a retry can't fix bad data.
            raise AirflowFailException(f"Quality check failed for {day}: {', '.join(problems)}")

    @task
    def build_daily_summary(logical_date=None):
        from urbancart import warehouse

        with warehouse_connection() as conn:
            warehouse.build_daily_summary(conn, business_date_for(logical_date))

    @task
    def write_report(logical_date=None):
        import json
        from pathlib import Path

        from airflow.sdk import Variable
        from urbancart import files, report

        day = business_date_for(logical_date)
        landing = landing_dir()
        with warehouse_connection() as conn:
            result = report.build_report(
                conn, day, files.expected_stores(landing, day), files.list_sales_files(landing, day))
        reports_dir = Path(Variable.get("urbancart_reports_dir", default="/opt/airflow/reports"))
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / f"{day.isoformat()}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")

    (
        [wait_for_sales, create_tables()]
        >> load_sales()
        >> check_quality()
        >> build_daily_summary()
        >> write_report()
    )
