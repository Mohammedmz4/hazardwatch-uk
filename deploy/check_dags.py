"""Run inside the Airflow image using its real SDK and provider."""
import runpy
import subprocess

namespace = runpy.run_path('/opt/airflow/dags/hazardwatch_jobs.py')
expected = {
    'historical': ['extract_transform','classify_and_map','validate','publish_postgis'],
    'floods': ['collect_warnings','check_freshness'],
    'quality': ['check_postgis','check_warnings'],
    'maintenance': ['check_space','backup_postgis','verify_archive'],
}
for name, steps in expected.items():
    dag = namespace[name]
    assert dag.dag_id == 'hw_'+name and dag.max_active_runs == 1
    assert not dag.catchup and dag.is_paused_upon_creation
    assert set(dag.task_ids) == set(steps)
    for idx, step in enumerate(steps):
        task = dag.get_task(step)
        assert task.upstream_task_ids == set(steps[max(0,idx-1):idx])
    print('Validated',dag.dag_id)
version = subprocess.check_output(['pg_dump','--version'],text=True).split()[2]
assert int(version.split('.')[0]) >= 16, version
