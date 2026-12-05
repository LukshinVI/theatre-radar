import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

from theatre_radar import sales_calendar as cal, sales_reminders as rem
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot, Update
from theatre_radar.delivery import Outcome
from theatre_radar.demo_runner import DemoRunner
from theatre_radar.storage import Store
from tests.test_telegram import reply, success


class ReminderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/"reminders.sqlite"
        self.now = datetime(2026,12,5,tzinfo=timezone.utc)
        self.opens = self.now+timedelta(days=2)
        self.store = Store(self.path)
        self.addCleanup(lambda:self.store.close())
        self.sale = cal.create(self.store,"101","show","Спектакль",self.opens,
                               "Январь",None,self.now)
        self.transport = Mock()
        self.open_runner()

    def open_runner(self):
        self.bot = ButtonBot(self.store,(Target("show","Спектакль","production_id","mock"),),101)
        self.runner = DemoRunner(self.bot,123,self.transport,clock=lambda:self.now)

    def restart(self):
        self.store.close()
        self.store = Store(self.path)
        self.open_runner()

    def enable(self,value=True):
        rem.set_enabled(self.store,"101",self.sale.id,self.sale.revision,value,self.now)

    def batch(self):
        return reply({"ok":True,"result":[]})

    def test_windows_and_restart_no_duplicate(self):
        self.now = self.opens-timedelta(hours=24)
        self.assertIsNone(rem.claim(self.store,"101",self.now))
        self.enable()
        self.assertIsNone(rem.claim(self.store,"202",self.now))
        self.transport.side_effect = [self.batch(),success()]
        self.assertEqual(self.runner.step()[-1].outcome,Outcome.DELIVERED)
        self.assertIn("Наличие билетов не проверено",self.transport.call_args.args[1]["text"])
        self.restart()
        self.transport.side_effect = [self.batch()]
        self.assertEqual(self.runner.step(),())
        self.now = self.opens-timedelta(minutes=15)
        self.transport.side_effect = [self.batch(),success()]
        self.assertEqual(self.runner.step()[-1].outcome,Outcome.DELIVERED)
        self.assertIsNone(rem.claim(self.store,"101",self.now))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM sale_reminders WHERE phase='sent'").fetchone()[0],2)

    def test_late_opt_in_and_expiration(self):
        self.now = self.opens-timedelta(minutes=10)
        self.enable()
        item = rem.claim(self.store,"101",self.now)
        self.assertEqual(item.minutes,15)
        self.assertTrue(rem.finish(self.store,"101",item,Outcome.DELIVERED))
        self.now = self.opens
        self.assertIsNone(rem.claim(self.store,"101",self.now))
        with self.assertRaises(ValueError):
            self.enable()

    def test_disable_and_edit_and_remove(self):
        self.enable()
        self.enable(False)
        self.now = self.opens-timedelta(hours=24)
        self.assertIsNone(rem.claim(self.store,"101",self.now))
        self.enable()
        item = rem.claim(self.store,"101",self.now)
        rem.finish(self.store,"101",item,Outcome.DELIVERED)
        self.enable(False)
        self.enable()
        self.assertIsNone(rem.claim(self.store,"101",self.now))
        self.sale = cal.edit(self.store,"101",self.sale.id,1,self.opens+timedelta(days=1),"New",None,self.now)
        self.assertFalse(rem.active(self.store,"101",self.sale.id,self.sale.revision))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM sale_reminders").fetchone()[0],0)
        self.enable()
        cal.remove(self.store,"101",self.sale.id,self.sale.revision)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM sale_reminders").fetchone()[0],0)

    def test_rate_limit_and_uncertainty(self):
        self.enable()
        self.now = self.opens-timedelta(hours=24)
        limited = reply({"ok":False,"error_code":429,"parameters":{"retry_after":120}},429)
        self.transport.side_effect = [self.batch(),limited]
        self.assertEqual(self.runner.step()[-1].outcome,Outcome.RATE_LIMITED)
        self.restart()
        calls = self.transport.call_count
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.transport.call_count,calls)
        self.now += timedelta(seconds=120)
        self.transport.side_effect = [self.batch(),TimeoutError()]
        self.assertEqual(self.runner.step()[-1].outcome,Outcome.UNCERTAIN)
        self.restart()
        self.now += timedelta(seconds=60)
        self.transport.side_effect = [self.batch()]
        self.assertEqual(self.runner.step(),())
        self.enable(False)
        self.enable()
        self.assertIsNone(rem.claim(self.store,"101",self.now))

    def test_interrupted_send_is_not_replayed(self):
        self.enable()
        self.now = self.opens-timedelta(hours=24)
        item = rem.claim(self.store,"101",self.now)
        self.assertIsNotNone(item)
        self.restart()
        self.assertIsNone(rem.claim(self.store,"101",self.now))
        self.assertFalse(rem.finish(self.store,"101",item,Outcome.DELIVERED))

    def test_ui_opt_in(self):
        self.counter = 0

        def send(text=None,callback=None):
            self.counter += 1
            return self.bot.handle(Update(self.counter,101,101,"private",text,callback),self.now)

        def click(panel,label):
            return send(callback=next(b.data for b in panel.buttons if b.label==label))

        panel = click(send("/start"),"📅 Календарь продаж")
        panel = click(panel,self.sale.opens_at.strftime("%d.%m %H:%M")+" · Спектакль")
        panel = click(panel,"Включить напоминания")
        self.assertIn("Отключить напоминания",[b.label for b in panel.buttons])
        panel = click(panel,"Отключить напоминания")
        self.assertIn("Включить напоминания",[b.label for b in panel.buttons])
