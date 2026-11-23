"""Guard installed resources and legacy command entry points."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest


class PackageLayoutTests(unittest.TestCase):
    def test_sql_available_outside_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run([sys.executable, '-c',
                'from chicago_air_quality.analysis import SQL_DIR; '
                'assert (SQL_DIR / "scope.sql").is_file()'], cwd=directory, check=True,
                capture_output=True)

    def test_legacy_clean_cli_exports_results(self):
        root=Path(__file__).resolve().parents[1]
        snapshot=root/'data/samples/2025-12-01_2026-02-28'
        env=dict(os.environ, OPENAQ_API_KEY='')
        with tempfile.TemporaryDirectory() as directory:
            database=Path(directory)/'winter.sqlite3'
            common=['--sensors','2933','2070','2934','3277','2087664',
                    '--date-from','2025-12-01','--date-to','2026-02-28']
            subprocess.run([sys.executable,str(root/'scripts/load_database.py'),
                '--measurements',str(snapshot/'daily_pm25.csv'),
                '--metadata',str(snapshot/'selected_stations.csv'),'--database',str(database),
                '--source-reference','package CLI test',*common],check=True,capture_output=True,env=env)
            output=Path(directory)/'cleaning'
            subprocess.run([sys.executable,str(root/'scripts/clean_measurements.py'),
                '--database',str(database),'--snapshot',str(snapshot),'--min-coverage','75',
                '--output-dir',str(output),*common],check=True,capture_output=True,env=env)
            self.assertEqual(len(list(output.glob('*/analysis_ready.csv'))),1)
