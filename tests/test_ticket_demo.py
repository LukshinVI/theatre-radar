import json
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot, Update
from theatre_radar.demo_runner import DemoRunner
from theatre_radar.delivery import Outcome
from theatre_radar.storage import Store
from theatre_radar.ticket_demo import run
from theatre_radar import sales_calendar as cal
from theatre_radar.catalog import Subscription
from theatre_radar.matching import TicketFilter
from tests.test_telegram import callback, message, reply, success


class TicketDemoTests(unittest.TestCase):
    now = datetime(2026,12,5,tzinfo=timezone.utc)

    def test_isolated_repeatable_scenario(self):
        text = run(self.now)
        self.assertEqual(text,run(self.now))
        for expected in ("ВСЕ ДАННЫЕ ВЫМЫШЛЕНЫ","A-1 и A-2","6500 ₽",
                         "7500 ₽","14000 ₽","повторного уведомления нет",
                         "Покупка недоступна"):
            self.assertIn(expected,text)
        self.assertNotIn("https://",text)
        with self.assertRaises(ValueError):
            run(self.now.replace(tzinfo=None))
        with patch("theatre_radar.ticket_demo.build_graph",return_value=None):
            with self.assertRaises(RuntimeError):
                run(self.now)

    def test_real_ui_protocol_with_synthetic_transport(self):
        store = Store(":memory:")
        self.addCleanup(store.close)
        bot = ButtonBot(store,(Target("show","Спектакль","production_id","example"),),101)
        saved = store.create("101",Subscription("existing",production_id="example"),
                             TicketFilter(1),now=self.now)
        transport = Mock()
        runner = DemoRunner(bot,123,transport,clock=lambda:self.now)
        transport.side_effect = [reply({"ok":True,"result":[message(1)]}),success()]
        self.assertEqual(runner.step()[0].outcome,Outcome.DELIVERED)
        buttons = transport.call_args.args[1]["reply_markup"]["inline_keyboard"]
        demo = next(b["callback_data"] for row in buttons for b in row
                    if b["text"]=="🧪 Демонстрация")
        self.assertIsNone(bot.handle(Update(99,202,202,"private",callback=demo),self.now))
        transport.reset_mock()
        transport.side_effect = [reply({"ok":True,"result":[callback(demo,2)]}),
                                 reply({"ok":True,"result":True}),success()]
        self.assertEqual(runner.step()[0].outcome,Outcome.DELIVERED)
        self.assertEqual([x.args[0] for x in transport.call_args_list],
                         ["getUpdates","answerCallbackQuery","sendMessage"])
        data = transport.call_args.args[1]
        self.assertIn("ВСЕ ДАННЫЕ ВЫМЫШЛЕНЫ",data["text"])
        self.assertNotIn("https://",json.dumps(data,ensure_ascii=False))
        self.assertEqual(store.list("101"),(saved,))
        self.assertEqual(cal.entries(store,"101"),())
        for table in ("events","eligibility","outbox","delivery"):
            self.assertEqual(store.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0],0)
        self.assertIn("устарело",bot.handle(Update(3,101,101,"private",callback=demo),self.now).text)
