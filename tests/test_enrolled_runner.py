import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, Mock

from theatre_radar import sales_calendar as cal, sales_reminders as rem
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import Panel
from theatre_radar.delivery import Outcome
from theatre_radar.enrolled_runner import EnrolledRunner, EnrolledTransport
from theatre_radar.storage import Store
from theatre_radar.telegram import Reply
from tests.test_role_routing import accepted, batch
from tests.test_telegram import message, callback, reply


class EnrollmentFlowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"enrolled.db"
        self.store = Store(self.path)
        self.addCleanup(lambda:self.store.close())
        self.now = datetime(2026,12,5,tzinfo=timezone.utc)
        self.targets = (Target("show","Учебный спектакль","production_id","mock"),)
        self.transport = Mock()
        self.identity = 0
        self.open()

    def open(self):
        self.runner = EnrolledRunner(self.store,self.targets,123,101,self.transport,
                                      clock=lambda:self.now)

    def restart(self):
        self.store.close()
        self.store = Store(self.path)
        self.open()

    def send(self, owner, text=None, data=None, expect=True):
        self.identity += 1
        if text is not None:
            raw = message(self.identity,owner,owner)
            raw["message"]["text"] = text
            responses = [batch(raw)]
        else:
            raw = callback(data,self.identity)
            raw["callback_query"]["from"]["id"] = owner
            raw["callback_query"]["message"]["chat"]["id"] = owner
            responses = [batch(raw),reply({"ok":True,"result":True})]
        if expect:
            responses.append(accepted(owner))
        self.transport.side_effect = responses
        result = self.runner.step()
        if not expect:
            self.assertEqual(result,())
            return None
        self.assertEqual([x.outcome for x in result],[Outcome.DELIVERED])
        self.assertEqual(self.transport.call_args.args[1]["chat_id"],owner)
        return self.transport.call_args.args[1]

    def click(self, owner, panel, label):
        rows = panel["reply_markup"]["inline_keyboard"]
        data = next(b["callback_data"] for row in rows for b in row if b["text"]==label)
        return self.send(owner,data=data)

    def access(self):
        return self.click(101,self.send(101,"/start"),"👤 Управление доступом")

    def issue(self):
        panel = self.click(101,self.access(),"Создать приглашение")
        code = next(line for line in panel["text"].splitlines() if line.startswith("/join "))
        self.assertNotIn(code,self.store.db.execute("SELECT payload FROM bot_sessions WHERE owner='101'").fetchone()[0])
        return code

    def test_invite_calendar_revoke_replace(self):
        sale = cal.create(self.store,self.runner.policy.calendar_owner,"show","Учебный спектакль",
                          self.now+timedelta(days=2),"Учебный период",None,self.now)
        self.send(202,"/start",expect=False)
        code = self.issue()
        self.restart()
        p = self.send(202,code)
        self.assertIn("Администратор видит",p["text"])
        self.assertEqual(self.runner.policy.state().recipient,202)
        self.send(303,code,expect=False)
        p = self.click(202,p,"📅 Календарь продаж")
        p = self.click(202,p,sale.opens_at.strftime("%d.%m %H:%M")+" · Учебный спектакль")
        p = self.click(202,p,"Включить напоминания")
        calendar = self.runner.policy.calendar_owner
        self.assertTrue(rem.active(self.store,"202",sale.id,sale.revision,calendar_owner=calendar))
        p = self.click(101,self.access(),"Отозвать доступ")
        p = self.click(101,p,"Подтвердить отзыв")
        self.assertIsNone(self.runner.policy.state().recipient)
        self.assertFalse(rem.active(self.store,"202",sale.id,sale.revision,calendar_owner=calendar))
        self.restart()
        self.send(202,"/start",expect=False)
        self.now = sale.opens_at-timedelta(days=1)
        self.transport.side_effect = [batch()]
        self.assertEqual(self.runner.step(),())
        with self.assertRaises(ValueError):
            self.runner.api.send(Panel("denied"),owner=202)
        p = self.send(303,self.issue())
        p = self.click(303,p,"📅 Календарь продаж")
        p = self.click(303,p,sale.opens_at.strftime("%d.%m %H:%M")+" · Учебный спектакль")
        labels = [b["text"] for row in p["reply_markup"]["inline_keyboard"] for b in row]
        self.assertIn("Включить напоминания",labels)
        self.assertEqual(cal.entries(self.store,calendar),(sale,))
        self.assertFalse(rem.active(self.store,"303",sale.id,sale.revision,calendar_owner=calendar))

    def test_current_recipient_reminder_and_shared_hold(self):
        self.send(202,self.issue())
        calendar = self.runner.policy.calendar_owner
        sale = cal.create(self.store,calendar,"show","Учебный спектакль",
                          self.now+timedelta(days=1),"Учебный период",None,self.now)
        rem.set_enabled(self.store,"202",sale.id,sale.revision,True,self.now,calendar_owner=calendar)
        self.transport.side_effect = [batch(),reply({"ok":False,"error_code":429,
                                      "parameters":{"retry_after":120}},429)]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.RATE_LIMITED)
        self.restart()
        calls = self.transport.call_count
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.transport.call_count,calls)
        self.now += timedelta(seconds=120)
        self.transport.side_effect = [batch(),accepted(202)]
        self.assertEqual(self.runner.step()[0].outcome,Outcome.DELIVERED)
        self.assertEqual(self.transport.call_args.args[1]["chat_id"],202)
        self.assertIn("Напоминание",self.transport.call_args.args[1]["text"])
        self.transport.side_effect = [batch()]
        self.assertEqual(self.runner.step(),())
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM sale_reminders WHERE phase='sent'").fetchone()[0],1)

    def test_transport_rechecks_current_membership(self):
        with patch("theatre_radar.enrolled_runner.TelegramHTTPS") as factory:
            factory.return_value.return_value = Reply(200,b"{}")
            api = EnrolledTransport("synthetic",self.runner.policy)
            api("getUpdates",{})
            with self.assertRaises(ValueError):
                api("sendMessage",{"chat_id":202})
            code = self.issue()
            self.send(202,code)
            api("sendMessage",{"chat_id":202})
            factory.assert_called_with("synthetic",202)
            policy = self.runner.policy
            policy.revoke(101,policy.state().revision)
            with self.assertRaises(ValueError):
                api("sendMessage",{"chat_id":202})

    def test_calendar_edit_invalidates_all_recipient_preferences(self):
        calendar = self.runner.policy.calendar_owner
        sale = cal.create(self.store,calendar,"show","Учебный спектакль",
                          self.now+timedelta(days=2),"Учебный период",None,self.now)
        for owner in ("202","303"):
            rem.set_enabled(self.store,owner,sale.id,sale.revision,True,self.now,calendar_owner=calendar)
        updated = cal.edit(self.store,calendar,sale.id,sale.revision,sale.opens_at,
                           "New",None,self.now)
        for owner in ("202","303"):
            self.assertFalse(rem.active(self.store,owner,updated.id,updated.revision,calendar_owner=calendar))
        cal.remove(self.store,calendar,updated.id,updated.revision)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM sale_reminders").fetchone()[0],0)
