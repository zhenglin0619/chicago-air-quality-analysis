"""Airflow DAG: collect OpenAQ PM2.5 data, load it into SQLite, clean it, verify it, and time every step."""

import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from airflow.sdk import Param, dag, get_current_context, task


PROJECT_DIR = Path(os.environ.get("PROJECT_DIR", "/opt/airflow/project"))
SAVED_SNAPSHOT = "data/samples/2025-12-01_2026-02-28"

# The scripts support exactly this agreed winter configuration, so only the data source is selectable.
START = "2025-12-01"
END = "2026-02-28"
SENSORS = ["2933", "2070", "2934", "3277", "2087664"]
MIN_COVERAGE = "75"
SCOPE_ARGS = ["--sensors", *SENSORS, "--date-from", START, "--date-to", END]


def workspace():
    """Each DAG run gets its own folder, so runs never overwrite each other."""
    run_id = get_current_context()["dag_run"].run_id
    readable = re.sub(r"[^A-Za-z0-9_-]", "_", run_id)
    digest = hashlib.sha256(run_id.encode("utf-8")).hexdigest()[:12]
    return Path("data/airflow_runs") / f"{readable}_{digest}"


def run_step(name, args):
    """Run one project script, record how long it took, and fail the task if the script fails."""
    folder = workspace()
    (PROJECT_DIR / folder).mkdir(parents=True, exist_ok=True)
    command = [sys.executable, *args]
    print("Running: " + " ".join(command))

    started = time.monotonic()
    result = subprocess.run(command, cwd=PROJECT_DIR, capture_output=True, text=True)
    seconds = round(time.monotonic() - started, 2)

    print(result.stdout)
    print(result.stderr)
    with open(PROJECT_DIR / folder / "timings.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"step": name, "seconds": seconds, "exit_code": result.returncode}) + "\n")

    if result.returncode != 0:
        raise RuntimeError(f"{name} failed with exit code {result.returncode}")
    return result.stdout


@dag(
    dag_id="pm25_pipeline",
    schedule=None,
    start_date=datetime(2026, 11, 1),
    catchup=False,
    tags=["pm25", "openaq"],
    params={
        "source": Param("api", enum=["api", "snapshot"],
                        description="api = download from OpenAQ (needs OPENAQ_API_KEY); "
                                    "snapshot = replay the saved API responses offline"),
    },
)
def pm25_pipeline():

    @task
    def collect_data():
        source = get_current_context()["params"]["source"]
        output = workspace() / "snapshot"
        shutil.rmtree(PROJECT_DIR / output, ignore_errors=True)  # allow a clean retry

        args = ["scripts/collect_three_months.py",
                "--start", START, "--end", END,
                "--sensors", *SENSORS,
                "--output-dir", str(output)]
        if source == "snapshot":
            args += ["--replay", SAVED_SNAPSHOT]
        else:
            args += ["--candidates", SAVED_SNAPSHOT + "/selected_stations.csv"]
        run_step("collect_data", args)

    @task
    def check_completeness():
        snapshot = workspace() / "snapshot"
        run_step("check_completeness", [
            "scripts/check_completeness.py",
            "--input", str(snapshot / "daily_measurements.csv"),
            "--stations", str(snapshot / "selected_stations.csv"),
            *SCOPE_ARGS,
            "--min-coverage", MIN_COVERAGE,
            "--output-dir", str(workspace() / "completeness"),
        ])

    @task
    def load_database():
        folder = workspace()
        run_step("load_database", [
            "scripts/load_database.py",
            "--measurements", str(folder / "snapshot" / "daily_pm25.csv"),
            "--metadata", str(folder / "snapshot" / "selected_stations.csv"),
            "--database", str(folder / "air_quality.sqlite3"),
            *SCOPE_ARGS,
            "--source-reference", "airflow:" + folder.name,
            "--report", str(folder / "load_report.json"),
        ])

    @task
    def clean_data():
        folder = workspace()
        output = run_step("clean_data", [
            "scripts/clean_measurements.py",
            "--database", str(folder / "air_quality.sqlite3"),
            "--snapshot", str(folder / "snapshot"),
            *SCOPE_ARGS,
            "--min-coverage", MIN_COVERAGE,
            "--output-dir", str(folder / "cleaning"),
        ])
        return json.loads(output)["run_id"]  # passed to the next task through XCom

    @task
    def verify_cleaning(cleaning_run_id):
        folder = workspace()
        run_step("verify_cleaning", [
            "scripts/verify_cleaning.py",
            "--database", str(folder / "air_quality.sqlite3"),
            "--snapshot", str(folder / "snapshot"),
            "--run-id", cleaning_run_id,
        ])

    @task
    def analyze(cleaning_run_id):
        folder = workspace()
        shutil.rmtree(PROJECT_DIR / folder / "analysis", ignore_errors=True)  # allow a clean retry
        run_step("analyze", [
            "scripts/analyze_basic.py",
            "--database", str(folder / "air_quality.sqlite3"),
            "--snapshot", str(folder / "snapshot"),
            "--run-id", cleaning_run_id,
            "--output-dir", str(folder / "analysis"),
        ])

    @task
    def verify_analysis(cleaning_run_id):
        folder = workspace()
        run_step("verify_analysis", [
            "scripts/verify_basic_analysis.py",
            "--database", str(folder / "air_quality.sqlite3"),
            "--snapshot", str(folder / "snapshot"),
            "--run-id", cleaning_run_id,
            "--output-dir", str(folder / "analysis"),
        ])

    @task
    def summarize(cleaning_run_id):
        folder = PROJECT_DIR / workspace()
        with open(folder / "timings.jsonl", encoding="utf-8") as f:
            steps = [json.loads(line) for line in f]
        with open(folder / "cleaning" / cleaning_run_id / "analysis_ready.csv", newline="", encoding="utf-8") as f:
            analysis_rows = sum(1 for _ in csv.DictReader(f))

        summary = {
            "dag_run": workspace().name,
            "steps": steps,
            "total_step_seconds": round(sum(s["seconds"] for s in steps), 2),
            "analysis_ready_rows": analysis_rows,
            "report": str(workspace() / "analysis" / "report.html"),
        }
        (folder / "pipeline_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

        for s in steps:
            print(f"{s['step']:<20} {s['seconds']:>8.2f} s")
        print(f"{'TOTAL':<20} {summary['total_step_seconds']:>8.2f} s")
        print(f"Analysis-ready rows: {analysis_rows}")
        print(f"Report: {summary['report']}")

    collected = collect_data()
    completeness = check_completeness()
    loaded = load_database()
    cleaning_run_id = clean_data()
    cleaning_checked = verify_cleaning(cleaning_run_id)
    analyzed = analyze(cleaning_run_id)
    analysis_checked = verify_analysis(cleaning_run_id)
    summary = summarize(cleaning_run_id)

    collected >> [completeness, loaded]
    loaded >> cleaning_run_id
    cleaning_checked >> analyzed >> analysis_checked
    [completeness, analysis_checked] >> summary


pm25_pipeline()