import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from theatre_radar.demo_service import load_config, locked_state, main, run_loop, shutdown_event

TOKEN = "12345:" + "x"*35


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        self.config = self.directory/"demo-config.json"
        self.data = {"token":TOKEN,"owner":101,"targets":[
            {"id":"test","label":"Test","field":"production_id","value":"mock"}]}
        self.write(self.data)

    def write(self, data):
        self.config.write_text(json.dumps(data),encoding="utf-8")
        self.config.chmod(0o600)

    def test_config_private_and_bounded(self):
        value = load_config(self.config)
        self.assertEqual(value.bot_id,12345)
        self.assertNotIn(TOKEN,repr(value))
        self.config.chmod(0o644)
        with self.assertRaises(ValueError):
            load_config(self.config)
        self.config.chmod(0o600)
        link = self.directory/"link"
        link.symlink_to(self.config)
        with self.assertRaises(ValueError):
            load_config(link)
        self.config.write_bytes(b"x"*65537)
        with self.assertRaises(ValueError):
            load_config(self.config)

    def test_invalid_configuration(self):
        for data in ({},dict(self.data,owner=True),dict(self.data,token="bad"),
                     dict(self.data,targets=[]),dict(self.data,targets=self.data["targets"]*2),
                     dict(self.data,targets=[{"id":None}]),dict(self.data,extra=True),
                     dict(self.data,targets=[dict(self.data["targets"][0],role="director")])):
            self.write(data)
            with self.assertRaisesRegex(ValueError,"invalid private demo configuration"):
                load_config(self.config)
        self.config.write_text('{"owner":1,"owner":2}')
        with self.assertRaises(ValueError):
            load_config(self.config)

    def test_lock_contention_and_unsafe_files(self):
        with locked_state(self.directory) as path:
            self.assertEqual(path.name,"demo.sqlite")
            with self.assertRaises(RuntimeError):
                with locked_state(self.directory):
                    self.fail("duplicate lock")
        db = self.directory/"demo.sqlite"
        db.symlink_to(self.config)
        with self.assertRaises(ValueError):
            with locked_state(self.directory):
                self.fail("symlink accepted")
        db.unlink()
        self.directory.chmod(0o755)
        try:
            with self.assertRaises(ValueError):
                with locked_state(self.directory):
                    self.fail("public directory accepted")
        finally:
            self.directory.chmod(0o700)

    def test_loop_pacing_and_hold(self):
        runner = Mock()
        runner.status.return_value = (None,None,"ready",None)
        stop = Mock()
        stop.is_set.side_effect = [False,False,True]
        self.assertEqual(run_loop(runner,stop),0)
        self.assertEqual(runner.step.call_count,2)
        self.assertEqual(stop.wait.call_count,2)
        runner.status.return_value = (None,None,"held",None)
        stop.is_set.side_effect = None
        stop.is_set.return_value = False
        runner.step.reset_mock()
        self.assertEqual(run_loop(runner,stop),2)
        runner.step.assert_not_called()
        runner.status.side_effect = [(None,None,"ready",None),(None,None,"inflight",None)]
        self.assertEqual(run_loop(runner,stop),2)

    def test_shutdown_handler_restored(self):
        import signal
        before = signal.getsignal(signal.SIGTERM)
        with shutdown_event() as stop:
            self.assertIsInstance(stop,threading.Event)
            signal.getsignal(signal.SIGTERM)(signal.SIGTERM,None)
            self.assertTrue(stop.is_set())
        self.assertEqual(signal.getsignal(signal.SIGTERM),before)

    def test_cli_no_network_and_sanitized_error(self):
        argv = ["--config",str(self.config),"--state-dir",str(self.directory)]
        # Avoid pretending CI is a real dedicated deployment account.
        # The ownership check uses the real effective uid outside the root guard.
        with patch("theatre_radar.demo_service.TelegramHTTPS") as https, \
             patch("sys.stdout",new_callable=io.StringIO) as output:
            if os.geteuid() == 0:
                self.assertEqual(main(argv+["--check"]),2)
                https.assert_not_called()
                return
            self.assertEqual(main(argv+["--check"]),0)
            https.return_value.assert_not_called()
            self.assertIn("ticket polling disabled",output.getvalue())
            self.write(dict(self.data,owner=202))
            self.assertEqual(main(argv+["--check"]),2)
            self.assertNotIn(TOKEN,output.getvalue())
            self.assertNotIn(str(self.directory),output.getvalue())
            self.write(self.data)
            with patch("theatre_radar.demo_service.run_loop",return_value=0) as loop:
                self.assertEqual(main(argv+["--run-telegram-demo"]),0)
                loop.assert_called_once()
            https.return_value.assert_not_called()
