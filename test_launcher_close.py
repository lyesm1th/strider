import queue
import unittest
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock, patch

from launcher_ui import Window


class LauncherCloseTest(unittest.TestCase):
    def setUp(self):
        self.window = w = Window.__new__(Window)
        w.root = Mock()
        w.status = Mock()
        w.actions = [Mock()]
        w.open_btn, w.update_btn = Mock(), Mock()
        w.runtime = SimpleNamespace(stop=Mock())
        w.pool = Mock()
        w.events = queue.Queue()
        w.busy = w.close_requested = w.closing = w.restart = False
        self.future = Future()
        w.pool.submit.return_value = self.future

    @patch('launcher_ui.messagebox.askyesno', return_value=False)
    def test_cancel_keeps_launcher_running(self, confirm):
        w = self.window
        w.close()
        confirm.assert_called_once()
        self.assertFalse(w.closing or w.close_requested)
        w.pool.submit.assert_not_called()

    @patch('launcher_ui.messagebox.askyesno', return_value=True)
    def test_exit_waits_without_blocking_window(self, confirm):
        w = self.window
        w.close()
        w.close()
        confirm.assert_called_once()
        w.pool.submit.assert_called_once_with(w.runtime.stop)
        callback = w.root.after.call_args.args[1]
        callback()
        self.assertEqual(w.root.after.call_args.args[0], 100)
        w.root.destroy.assert_not_called()
        self.future.set_result(None)
        callback()
        w.root.destroy.assert_called_once_with()
        w.pool.shutdown.assert_called_once_with(wait=False)

    @patch('launcher_ui.messagebox.askyesno', return_value=True)
    def test_busy_exit_waits_for_operation_and_does_not_restart_after_update(self, _):
        w = self.window
        w.busy = True
        w.close()
        self.assertTrue(w.close_requested)
        self.assertFalse(w.closing)
        w.pool.submit.assert_not_called()
        w.events.put(('apply', None, None))
        w.drain()
        self.assertFalse(w.busy or w.restart)
        self.assertTrue(w.closing)
        w.pool.submit.assert_called_once_with(w.runtime.stop)

    @patch('launcher_ui.messagebox.askyesno')
    def test_normal_update_restart_still_exits_without_prompt(self, confirm):
        w = self.window
        w.restart = True
        w.close()
        confirm.assert_not_called()
        w.pool.submit.assert_called_once_with(w.runtime.stop)
