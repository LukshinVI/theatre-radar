import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from theatre_radar import sales_calendar as cal, sales_reminders as rem
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot, Panel
from theatre_radar.delivery import Outcome
from theatre_radar.demo_runner import DemoRunner
from theatre_radar.role_bot import RoleBot
from theatre_radar.role_transport import RoleTransport
from theatre_radar.storage import Store
from tests.test_telegram import callback, message, reply


def accepted(owner):
    return reply({"ok": True, "result": {"message_id": 1,
                  "chat": {"id": owner, "type": "private"}}})


def batch(*updates):
    return reply({"ok": True, "result": list(updates)})


class RoutingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"roles.db"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.close())
        self.now = datetime(2026,12,5,tzinfo=timezone.utc)
        self.targets = (Target("show","Учебный спектакль","production_id","mock"),)
        self.transport = Mock()
        self.open_runner()

    def open_runner(self):
        self.admin = RoleBot(self.store,self.targets,admin=101,recipient=202,actor=101)
        self.user = RoleBot(self.store,self.targets,admin=101,recipient=202,actor=202)
        self.runner = DemoRunner(self.user,123,self.transport,admin_bot=self.admin,
                                 clock=lambda:self.now,batch_limit=1)

    def restart(self):
        self.store.close()
        self.store = Store(self.path)
        self.open_runner()

    def test_interleaved_updates_and_cross_role_callback(self):
        self.transport.side_effect = [batch(message(1)),accepted(101)]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.DELIVERED)
        admin_panel = self.transport.call_args.args[1]
        self.assertEqual(admin_panel["chat_id"],101)
        self.assertIn("Администратор",admin_panel["text"])
        token = admin_panel["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        self.restart()
        self.transport.side_effect = [batch(message(2,202,202)),accepted(202)]
        self.runner.step()
        user_panel = self.transport.call_args.args[1]
        self.assertEqual(user_panel["chat_id"],202)
        self.assertIn("Администратор видит",user_panel["text"])
        forged = callback(token,3)
        forged["callback_query"]["from"]["id"] = 202
        forged["callback_query"]["message"]["chat"]["id"] = 202
        self.transport.side_effect = [batch(forged),reply({"ok":True,"result":True}),accepted(202)]
        self.runner.step()
        self.assertIn("устарело",self.transport.call_args.args[1]["text"])
        self.assertEqual(self.transport.call_args.args[1]["chat_id"],202)
        self.transport.side_effect = [batch(message(4,303,303))]
        calls = self.transport.call_count
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.transport.call_count,calls+1)
        self.assertEqual(self.runner.status()[0],5)
        with self.assertRaises(ValueError):
            self.runner.api.send(Panel("denied"),owner=303)

    def test_recipient_only_reminders_and_shared_cooldown(self):
        sale = cal.create(self.store,"202","show","Учебный спектакль",
                          self.now+timedelta(days=1),"Учебный период",None,self.now)
        rem.set_enabled(self.store,"202",sale.id,sale.revision,True,self.now)
        self.transport.side_effect = [batch(message(1)),reply({"ok":False,"error_code":429,
                                      "parameters":{"retry_after":120}},429)]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.RATE_LIMITED)
        self.restart()
        calls = self.transport.call_count
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.transport.call_count,calls)
        self.now += timedelta(seconds=120)
        self.transport.side_effect = [batch(message(2)),accepted(101),accepted(202)]
        results = self.runner.step()
        self.assertEqual([x.outcome for x in results],[Outcome.DELIVERED]*2)
        sends = [x.args[1] for x in self.transport.call_args_list if x.args[0]=="sendMessage"]
        self.assertEqual([x["chat_id"] for x in sends],[101,101,202])
        self.assertIn("Напоминание",sends[-1]["text"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM sale_reminders WHERE phase='sent'").fetchone()[0],1)

    def test_runtime_identity_binding(self):
        self.restart()
        with self.assertRaises(ValueError):
            DemoRunner(ButtonBot(self.store,self.targets,202),123,self.transport)
        for admin,recipient,bot_id in ((303,202,123),(101,303,123),(101,202,456)):
            a = RoleBot(self.store,self.targets,admin=admin,recipient=recipient,actor=admin)
            u = RoleBot(self.store,self.targets,admin=admin,recipient=recipient,actor=recipient)
            with self.assertRaises(ValueError):
                DemoRunner(u,bot_id,self.transport,admin_bot=a)
        other = Store(":memory:")
        self.addCleanup(other.close)
        DemoRunner(ButtonBot(other,self.targets,202),123,self.transport)
        a = RoleBot(other,self.targets,admin=101,recipient=202,actor=101)
        u = RoleBot(other,self.targets,admin=101,recipient=202,actor=202)
        with self.assertRaises(ValueError):
            DemoRunner(u,123,self.transport,admin_bot=a)

    def test_fixed_transport_routing(self):
        with patch("theatre_radar.role_transport.TelegramHTTPS") as factory:
            a,u = Mock(),Mock()
            factory.side_effect = [a,u]
            api = RoleTransport("synthetic",101,202)
            api("getUpdates",{})
            a.assert_called_once_with("getUpdates",{})
            api("sendMessage",{"chat_id":202})
            u.assert_called_once_with("sendMessage",{"chat_id":202})
            for method,params in (("sendMessage",{"chat_id":303}),("sendMessage",{"chat_id":True}),
                                  ("getMe",{})):
                with self.assertRaises(ValueError):
                    api(method,params)
            with self.assertRaises(ValueError):
                RoleTransport("synthetic",101,101)
