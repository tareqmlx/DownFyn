"""Deterministic shutdown races in the local proof controller."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, call

from tools.helper import Child


class ShutdownTests(TestCase):
    def test_failure_during_pause_is_accounted_for_before_shutdown(self):
        for code in (22, 99):
            with self.subTest(exit_code=code):
                helper = Child(Path(__file__), "", Path.cwd(), None)
                helper.process = Mock()
                helper.process.poll.side_effect = [None, code]
                helper.process.wait.return_value = code
                helper.reader = Mock()
                helper.call = Mock(side_effect=[
                    {"numActive": "1", "numStopped": "0"},
                    "OK",
                    {"numActive": "0", "numStopped": "1"},
                    [{"status": "error", "errorCode": "22"}],
                    "OK",
                ])
                if code == 22:
                    helper.stop()
                else:
                    with self.assertRaisesRegex(RuntimeError, "unclean helper shutdown"):
                        helper.stop()
                self.assertEqual(helper.call.call_args_list, [
                    call("getGlobalStat"), call("pauseAll"), call("getGlobalStat"),
                    call("tellStopped", 0, 1000, ["status", "errorCode"]), call("shutdown"),
                ])
                self.assertIsNone(helper.process)
