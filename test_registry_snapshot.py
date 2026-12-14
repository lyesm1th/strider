import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from core import connect, init, now
from edessb import archive_filename_period
from worker import registry_tick


class RegistrySnapshotTest(unittest.TestCase):
    def test_filename_period_is_not_invented(self):
        self.assertEqual(archive_filename_period('https://data.gov.ua/public_data_2026-01-01_2026-11-01.zip'),
                         {'from':'2026-01-01', 'to':'2026-11-01'})
        for name in ['public_data_2026.zip','public_data_2026-01-01_2026-11-31.zip',
                     'public_data_2026-11-01_2026-01-01.zip']:
            self.assertIsNone(archive_filename_period('https://data.gov.ua/'+name))

    def test_period_persists_for_empty_search_and_cache_hit(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / 'test.sqlite3'
            c = connect(db)
            try:
                init(c)
                period = {'from':'2026-01-01', 'to':'2026-11-01'}
                with patch('worker.DB', db), patch('edessb.archive', return_value=(db, 'checksum', period)), \
                     patch('edessb.process', return_value={'matched':1}) as process:
                    for expected in [{'matched':1}, {'cached':True}]:
                        c.execute("INSERT INTO registry_runs(regions,state,requested,updated) VALUES('[]','queued',?,?)",
                                  (now(), now()))
                        c.commit()
                        registry_tick(c, False, history=False)
                        state, stats = c.execute('SELECT state,stats FROM registry_runs ORDER BY id DESC LIMIT 1').fetchone()
                        self.assertEqual(state, 'done')
                        actual=json.loads(stats)
                        self.assertEqual(actual.pop('report')['count'],0)
                        self.assertEqual(actual, expected | {'archive_period':period})
                    process.assert_called_once()
            finally:
                c.close()
