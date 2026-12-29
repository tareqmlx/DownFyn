"""Deterministic shutdown races in the local proof controller."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, call, patch
from tempfile import TemporaryDirectory
import json

from tools.helper import Child, Refused, exclusive, rpc_result


class StartupTests(TestCase):
    def test_second_owner_is_refused_until_release(self):
        with TemporaryDirectory() as folder:
            profile = Path(folder)
            with exclusive(profile):
                with self.assertRaises(OSError), exclusive(profile):
                    self.fail("duplicate owner")
            with exclusive(profile):
                pass

    def test_failed_spawn_removes_private_configuration(self):
        with TemporaryDirectory() as folder:
            profile = Path(folder)
            helper = Child(Path(__file__), "", profile, profile / "fixture.pem")
            helper.port = 49999
            helper.token = "token:synthetic"
            with patch("tools.helper.subprocess.Popen", side_effect=OSError), self.assertRaises(OSError):
                helper.launch()
            self.assertEqual(list(profile.iterdir()), [])

    def test_envelope_requires_one_result_and_a_matching_request(self):
        envelope = {"id": "1", "jsonrpc": "2.0", "result": "OK"}
        self.assertEqual(rpc_result(json.dumps(envelope), "1", 200), "OK")
        for invalid in [[], None, {}, {**envelope, "id": 1}, {**envelope, "id": "2"},
                        {**envelope, "error": {"code": 1}}, {"id": "1", "jsonrpc": "2.0"}]:
            with self.assertRaises(RuntimeError):
                rpc_result(json.dumps(invalid), "1", 200)
        with self.assertRaises(RuntimeError):
            rpc_result(json.dumps(envelope), "1", 500)
        error = {"id": "1", "jsonrpc": "2.0", "error": {"code": 1, "message": "private"}}
        with self.assertRaises(Refused) as caught:
            rpc_result(json.dumps(error), "1", 400)
        self.assertNotIn("private", str(caught.exception))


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
