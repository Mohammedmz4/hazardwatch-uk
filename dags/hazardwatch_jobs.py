"""Static DAG definitions. No database or network access during discovery."""
from datetime import timedelta
import pendulum
from airflow.sdk import DAG
from airflow.providers.standard.operators.bash import BashOperator


def pipeline(name, cron, steps, minutes):
    with DAG(
        dag_id='hw_' + name,
        schedule=cron,
        start_date=pendulum.datetime(2025, 1, 1, tz='Europe/London'),
        catchup=False,
        is_paused_upon_creation=True,
        max_active_runs=1,
        dagrun_timeout=timedelta(minutes=minutes),
        tags=['hazardwatch', 'phase1'],
    ) as dag:
        previous = None
        for task_id, command in steps:
            task = BashOperator(
                task_id=task_id,
                bash_command='exec /opt/hw/job ' + command,
                do_xcom_push=False,
                retries=1,
                retry_delay=timedelta(minutes=2),
                execution_timeout=timedelta(minutes=min(30,minutes-3)),
            )
            if previous is not None:
                previous >> task
            previous = task
    return dag


historical = pipeline('historical', '17 4 12 * *', [
    ('extract_transform', 'etl'), ('classify_and_map', 'analysis'),
    ('validate', 'quality'), ('publish_postgis', 'postgis')], 90)
floods = pipeline('floods', '*/15 * * * *', [
    ('collect_warnings', 'floods'), ('check_freshness', 'ops fresh')], 12)
quality = pipeline('quality', '30 7 * * *', [
    ('check_postgis', 'ops database'), ('check_warnings', 'ops fresh')], 20)
maintenance = pipeline('maintenance', '15 3 * * *', [
    ('check_space', 'ops space'), ('backup_postgis', 'ops dump'),
    ('verify_archive', 'ops verify')], 45)
