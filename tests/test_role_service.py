import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from theatre_radar.demo_service import load_config
from theatre_radar.role_service import build_runner, main
from theatre_radar.storage import Store
from theatre_radar.telegram import _document
from tests.test_demo_service import TOKEN
from tests.test_role_routing import accepted, batch
from tests.test_telegram import message


class RoleServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.config = self.directory/"demo-config.json"
        self.data = {"token":TOKEN,"admin":101,"targets":[
            {"id":"test","label":"Test","field":"production_id","value":"mock"}]}
        self.write(self.data)

    def write(self,data):
        self.config.write_text(json.dumps(data),encoding="utf-8")
        self.config.chmod(0o600)

    def test_explicit_admin_configuration_and_actual_runner(self):
        config = load_config(self.config,identity_key="admin")
        with self.assertRaises(ValueError):
            load_config(self.config)
        store = Store(":memory:")
        self.addCleanup(store.close)
        with patch("theatre_radar.role_service.EnrolledTransport") as transport:
            runner = build_runner(store,config)
            self.assertEqual(runner.policy.admin,101)
            self.assertIsNone(runner.policy.state().recipient)
            transport.return_value.assert_not_called()
            transport.return_value.side_effect = [batch(message(1)),accepted(101)]
            runner.step()
            self.assertEqual(transport.return_value.call_args.args[1]["chat_id"],101)
            self.assertIn("Администратор",transport.return_value.call_args.args[1]["text"])
            self.assertEqual(_document(accepted(101))["result"]["chat"]["id"],101)

    def test_cli_check_and_run_and_binding(self):
        argv = ["--config",str(self.config),"--state-dir",str(self.directory)]
        with patch("theatre_radar.enrolled_runner.TelegramHTTPS") as https, \
             patch("sys.stdout",new_callable=io.StringIO) as output:
            if os.geteuid() == 0:
                self.assertEqual(main(argv+["--check"]),2)
                https.assert_not_called()
                return
            self.assertEqual(main(argv+["--check"]),0)
            https.return_value.assert_not_called()
            self.assertIn("ticket polling disabled",output.getvalue())
            self.write(dict(self.data,admin=202))
            self.assertEqual(main(argv+["--check"]),2)
            self.write({"owner":101,"token":TOKEN,"targets":self.data["targets"]})
            self.assertEqual(main(argv+["--check"]),2)
            self.write(self.data)
            with patch("theatre_radar.role_service.run_loop",return_value=0) as loop:
                self.assertEqual(main(argv+["--run-telegram-demo"]),0)
                self.assertEqual(loop.call_args.args[0].policy.admin,101)
            https.return_value.assert_not_called()
            self.assertNotIn(TOKEN,output.getvalue())
            self.assertNotIn(str(self.directory),output.getvalue())
