from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock
from launcher_engine import Runtime

class WorkerSupervisionTest(TestCase):
    def client(self):
        t=TemporaryDirectory(); self.addCleanup(t.cleanup)
        root=Path(t.name); (root/'config').mkdir()
        (root/'config'/'launcher.json').write_text('{}')
        r=Runtime(root)
        r._worker_release='seed-0.3.24'
        r.server=Mock(); r.server.poll.return_value=None
        r.worker=Mock(); r.worker.poll.return_value=1
        return r

    def test_crash_restarts_only_worker_with_delay_and_no_double_spawn(self):
        r=self.client()
        live_worker=Mock(); live_worker.poll.return_value=None
        r._spawn_worker=Mock(return_value=live_worker)
        self.assertFalse(r.supervise_worker(at=10))
        self.assertFalse(r.supervise_worker(at=12.99))
        self.assertTrue(r.supervise_worker(at=13))
        self.assertFalse(r.supervise_worker(at=14))
        self.assertFalse(r.supervise_worker(at=104))
        self.assertEqual(r._worker_failures,0)
        r._spawn_worker.assert_called_once_with('seed-0.3.24')

    def test_backoff_is_bounded_and_wont_restart_after_stop_or_demo(self):
        r=self.client()
        r._spawn_worker=Mock(side_effect=OSError)
        at=123
        for d in (3,10,30,60,120):
            self.assertFalse(r.supervise_worker(at=at))
            at+=d
            self.assertFalse(r.supervise_worker(at=at))
        self.assertFalse(r.supervise_worker(at=at+500))
        self.assertEqual(r._spawn_worker.call_count,5)
        r._worker_release=None
        self.assertFalse(r.supervise_worker(at=at+1000))
