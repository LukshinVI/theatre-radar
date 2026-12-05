import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from theatre_radar import reminder_history as history, sales_calendar as cal, sales_reminders as rem
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import Update
from theatre_radar.delivery import Outcome
from theatre_radar.enrolled_runner import EnrolledRunner
from theatre_radar.role_bot import EnrolledBot
from theatre_radar.storage import Store
from tests.test_role_routing import accepted, batch
from tests.test_telegram import reply


class HistoryTests(unittest.TestCase):
    now = datetime(2026,12,5,tzinfo=timezone.utc)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"history.db"
        self.store = Store(self.path)
        self.addCleanup(lambda:self.store.close())
        self.targets = (Target("show","Учебный спектакль","production_id","mock"),)
        self.transport = Mock()
        self.open()
        policy = self.runner.policy
        code = policy.issue(101,policy.state().revision,self.now)
        self.assertTrue(policy.redeem(Update(1,202,202,"private",text="/join "+code),self.now))
        self.calendar = policy.calendar_owner
        self.sale = cal.create(self.store,self.calendar,"show","Учебный спектакль",
                               self.now+timedelta(days=1),"Учебный период",None,self.now)
        rem.set_enabled(self.store,"202",self.sale.id,self.sale.revision,True,self.now,
                        calendar_owner=self.calendar)

    def open(self):
        self.runner = EnrolledRunner(self.store,self.targets,123,101,self.transport,
                                     clock=lambda:self.now)

    def restart(self):
        self.store.close()
        self.store = Store(self.path)
        self.open()

    def test_rate_limit_and_delivery_survive_calendar_delete(self):
        self.transport.side_effect = [batch(),reply({"ok":False,"error_code":429,
                                     "parameters":{"retry_after":120}},429)]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.RATE_LIMITED)
        self.now += timedelta(seconds=120)
        self.restart()
        self.transport.side_effect = [batch(),accepted(202)]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.DELIVERED)
        cal.remove(self.store,self.calendar,self.sale.id,self.sale.revision)
        self.restart()
        self.assertEqual([x[-1] for x in history.recent(self.store,"202")],
                         ["delivered","rate_limited"])
        admin = EnrolledBot(self.runner.policy,self.targets,101)
        p = admin.handle(Update(10,101,101,"private",text="/start"),self.now)
        data = next(b.data for b in p.buttons if b.label=="🔔 История уведомлений")
        p = admin.handle(Update(11,101,101,"private",callback=data),self.now)
        self.assertIn("Учебный спектакль",p.text)
        self.assertIn("Принято Telegram",p.text)
        self.assertIn("не означает прочтение",p.text)
        policy = self.runner.policy
        policy.revoke(101,policy.state().revision)
        code = policy.issue(101,policy.state().revision,self.now)
        self.assertTrue(policy.redeem(Update(12,303,303,"private",text="/join "+code),self.now))
        admin = EnrolledBot(policy,self.targets,101)
        p = admin._action(self.now,["history"],{})
        self.assertIn("Нет записей",p.text)
        with self.assertRaises(ValueError):
            EnrolledBot(policy,self.targets,303)._action(self.now,["history"],{})
        self.assertEqual(len(history.recent(self.store,"202")),2)

    def test_interruption_remains_uncertain_no_replay(self):
        self.transport.side_effect = [batch(),RuntimeError("interrupted")]
        with self.assertRaises(RuntimeError):
            self.runner.step()
        self.restart()
        self.assertEqual(history.recent(self.store,"202")[0][-1],"uncertain")
        self.assertEqual(self.store.db.execute(
            "SELECT phase FROM sale_reminders WHERE minutes=1440").fetchone()[0],"uncertain")
        calls = self.transport.call_count
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.transport.call_count,calls)
        self.assertEqual(self.runner.status()[2],"inflight")

    def test_global_retention_and_invalid_limit(self):
        reminder = rem.Reminder(self.sale,1440)
        with self.store.transaction(), patch("theatre_radar.reminder_history.LIMIT",3):
            for i in range(5):
                history.begin(self.store,str(200+i),reminder,self.now)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM reminder_history").fetchone()[0],3)
        self.assertEqual(history.recent(self.store,"200"),())
        with self.assertRaises(ValueError):
            history.recent(self.store,"202",0)
