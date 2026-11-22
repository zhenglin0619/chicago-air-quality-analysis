import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from scripts import fetch_measurements as fetch
from scripts import discover_stations as discover


class FetchSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        previous = os.getcwd()
        os.chdir(self.temp.name)
        self.addCleanup(os.chdir, previous)
        Path('data/raw').mkdir(parents=True)
        Path('logs').mkdir()
        Path('data/daily_measurements.csv').write_text('existing output')

    @patch.object(fetch, 'request_with_retry', return_value={'unexpected': []})
    def test_bad_response_is_not_empty_success(self, request):
        with self.assertRaisesRegex(ValueError, 'results list'):
            fetch.fetch_sensor(1, '2026-01-01', '2026-01-02', {}, 'test')
        self.assertEqual(Path('data/daily_measurements.csv').read_text(), 'existing output')

    @patch.object(fetch.time, 'sleep')
    @patch.object(fetch, 'PAGE_LIMIT', 1)
    @patch.object(fetch, 'request_with_retry', return_value={'results': [{}]})
    def test_measurement_page_limit_fails(self, request, sleep):
        with self.assertRaisesRegex(RuntimeError, 'Pagination'):
            fetch.fetch_sensor(1, '2026-01-01', '2026-01-02', {}, 'test')
        self.assertEqual(request.call_count, 100)

    @patch.dict(os.environ, {'OPENAQ_API_KEY': ''})
    def test_discovery_requires_key(self):
        with self.assertRaisesRegex(ValueError, 'OPENAQ_API_KEY'):
            discover.get_station_data('test')

    @patch.dict(os.environ, {'OPENAQ_API_KEY': 'test-only'})
    @patch.object(discover.time, 'sleep')
    @patch.object(discover, 'request_with_retry', return_value={'results': [{'sensors': []}] * 100})
    def test_discovery_page_limit_fails(self, request, sleep):
        with self.assertRaisesRegex(RuntimeError, 'Pagination'):
            discover.get_station_data('test')
        self.assertFalse(Path('data/candidate_stations.csv').exists())
