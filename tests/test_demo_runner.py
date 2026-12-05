import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot
from theatre_radar.delivery import Outcome
from theatre_radar.demo_runner import DemoRunner
from theatre_radar.storage import Store
from tests.test_telegram import callback, message, reply, success
from theatre_radar.telegram import Reply


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"demo.db"
        self.now = datetime(2026,12,5,tzinfo=timezone.utc)
        self.transport = Mock()
        self.targets = (Target("anna","Анна","production_id","mock"),)
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.close())
        self.open_runner()

    def open_runner(self):
        self.bot = ButtonBot(self.store,self.targets,101)
        self.runner = DemoRunner(self.bot,123,self.transport,clock=lambda:self.now)

    def restart(self):
        self.store.close()
        self.store = Store(self.path)
        self.open_runner()

    def batch(self,*updates):
        return reply({"ok":True,"result":list(updates)})

    def rate_limit(self,delay):
        return reply({"ok":False,"error_code":429,"parameters":{"retry_after":delay}},429)

    def menu(self):
        self.transport.side_effect = [self.batch(message(10)),success()]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.DELIVERED)
        request = self.transport.call_args.args[1]
        return request["reply_markup"]["inline_keyboard"][0][0]["callback_data"]

    def test_cursor_survives_restart_and_empty_confirmation_clears(self):
        self.menu()
        self.assertEqual(self.runner.status()[0],11)
        self.restart()
        self.transport.side_effect = [self.batch()]
        self.assertEqual(self.runner.step(),())
        params = self.transport.call_args.args[1]
        self.assertEqual(params["offset"],11)
        self.assertEqual(params["timeout"],10)
        self.assertIsNone(self.runner.status()[0])
        self.transport.side_effect = [self.batch(message(12)),success()]
        self.runner.step()
        self.assertNotIn("offset",self.transport.call_args_list[-2].args[1])

    def test_partial_batch_checkpoint_before_failed_send(self):
        self.transport.side_effect = [self.batch(message(1),message(2)),TimeoutError()]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.UNCERTAIN)
        self.assertEqual(self.runner.status()[0],2)
        self.restart()
        calls = self.transport.call_count
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.transport.call_count,calls)
        self.now += timedelta(seconds=60)
        self.transport.side_effect = [self.batch(message(2)),success()]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.DELIVERED)
        self.assertEqual(self.runner.status()[0],3)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM bot_updates").fetchone()[0],2)

    def test_rate_limit_on_poll_and_send(self):
        self.transport.side_effect = [self.rate_limit(120)]
        self.runner.step()
        self.restart()
        self.now += timedelta(seconds=119)
        calls = self.transport.call_count
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.transport.call_count,calls)
        self.now += timedelta(seconds=1)
        self.transport.side_effect = [self.batch(message(1)),self.rate_limit(180)]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.RATE_LIMITED)
        self.assertEqual(self.runner.status()[0],2)
        self.now += timedelta(seconds=179)
        self.assertEqual(self.runner.step(),())
        self.now += timedelta(seconds=1)
        self.transport.side_effect = [self.batch()]
        self.assertEqual(self.runner.step(),())

    def test_callback_rate_limit_stops_following_send(self):
        data = self.menu()
        self.transport.reset_mock()
        self.transport.side_effect = [self.batch(callback(data,11)),self.rate_limit(90)]
        self.runner.step()
        self.assertEqual(self.runner.status()[0],12)
        self.assertEqual([x.args[0] for x in self.transport.call_args_list],
                         ["getUpdates","answerCallbackQuery"])
        self.restart()
        self.assertEqual(self.runner.step(),())
        self.now += timedelta(seconds=90)
        self.transport.side_effect = [self.batch()]
        self.runner.step()
        self.assertIsNone(self.runner.status()[0])

    def test_interruption_and_wrong_identity_fail_closed(self):
        self.transport.side_effect = RuntimeError("interrupted")
        with self.assertRaises(RuntimeError):
            self.runner.step()
        self.restart()
        self.assertEqual(self.runner.status()[2],"inflight")
        calls = self.transport.call_count
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.transport.call_count,calls)
        with self.assertRaises(ValueError):
            DemoRunner(self.bot,124,self.transport)
        with self.assertRaises(ValueError):
            DemoRunner(ButtonBot(self.store,self.targets,202),123,self.transport)

    def test_stale_offset_and_protocol_error(self):
        self.menu()
        self.now += timedelta(days=2)
        self.transport.side_effect = [self.batch(message(2)),success()]
        self.runner.step()
        self.assertNotIn("offset",self.transport.call_args_list[-2].args[1])
        self.assertEqual(self.runner.status()[0],3)
        self.transport.side_effect = [reply({"ok":True,"result":[{}]})]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.UNCERTAIN)
        self.assertIsNotNone(self.runner.status()[3])

    def test_denial_and_malformed_rate_limit_hold(self):
        for bad in (reply({"ok":False,"error_code":409},409),
                    reply({"ok":False,"error_code":429},429)):
            self.store.db.execute("UPDATE demo_runtime SET phase='ready',not_before=NULL")
            self.transport.side_effect = [bad]
            self.runner.step()
            self.assertEqual(self.runner.status()[2],"held")
            calls = self.transport.call_count
            self.assertEqual(self.runner.step(),())
            self.assertEqual(self.transport.call_count,calls)

    def test_service_batch_bound_and_invalid_limits(self):
        for limit in (0,21,True):
            with self.assertRaises(ValueError):
                DemoRunner(self.bot,123,self.transport,batch_limit=limit)
        self.runner = DemoRunner(self.bot,123,self.transport,clock=lambda:self.now,batch_limit=1)
        self.transport.side_effect = [self.batch(message(1),message(2))]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.UNCERTAIN)
        self.assertEqual(self.transport.call_args.args[1]["limit"],1)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM bot_updates").fetchone()[0],0)
        self.now += timedelta(seconds=60)
        self.transport.side_effect = [self.batch(message(1)),success()]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.DELIVERED)
        self.assertEqual(self.runner.status()[0],2)

    def test_unparseable_denial_holds_after_restart(self):
        for code in (401,403,409,429):
            self.store.db.execute("UPDATE demo_runtime SET phase='ready',not_before=NULL")
            self.transport.side_effect = [Reply(code,b"not JSON")]
            self.assertEqual(self.runner.step()[0].outcome,Outcome.UNCERTAIN)
            self.restart()
            self.assertEqual(self.runner.status()[2],"held")
            calls = self.transport.call_count
            self.assertEqual(self.runner.step(),())
            self.assertEqual(self.transport.call_count,calls)
