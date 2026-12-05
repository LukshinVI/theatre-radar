import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from theatre_radar import sales_calendar as cal, sales_reminders as rem
from theatre_radar.bot_commands import Target
from theatre_radar.button_bot import ButtonBot, Update
from theatre_radar.demo_runner import DemoRunner
from theatre_radar.enrollment import Enrollment
from theatre_radar.storage import Store


class EnrollmentTests(unittest.TestCase):
    now = datetime(2026,12,5,tzinfo=timezone.utc)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"enrollment.db"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.close())
        self.policy = Enrollment(self.store,123,101)

    def issue(self):
        return self.policy.issue(101,self.policy.state().revision,self.now)

    def join(self,code,owner=202,now=None,chat=None,kind="private"):
        return self.policy.redeem(Update(1,owner,owner if chat is None else chat,kind,
                                         text="/join "+code),now or self.now)

    def test_rotation_expiry_and_private_identity(self):
        old = self.issue()
        code = self.issue()
        self.assertNotEqual(old,code)
        self.assertFalse(self.join(old))
        self.assertFalse(self.join(code,owner=101))
        self.assertFalse(self.join(code,chat=303))
        self.assertFalse(self.join(code,kind="group"))
        self.assertFalse(self.join(code,now=self.now+timedelta(minutes=30)))
        self.assertFalse(self.join("x"*32))
        self.assertTrue(self.join(code))
        self.assertEqual(self.policy.state().recipient,202)
        self.assertIsNone(self.policy.state().invitation_expires)
        self.assertFalse(self.join(code,owner=303))
        with self.assertRaises(ValueError):
            self.issue()

    def test_restart_digest_and_revision(self):
        code = self.issue()
        row = self.store.db.execute("SELECT digest FROM demo_enrollment").fetchone()[0]
        self.assertNotEqual(code,row)
        self.assertEqual(len(row),64)
        self.store.close()
        self.store = Store(self.path)
        self.policy = Enrollment(self.store,123,101)
        self.assertTrue(self.join(code))
        with self.assertRaises(ValueError):
            Enrollment(self.store,456,101)
        with self.assertRaises(ValueError):
            Enrollment(self.store,123,303)
        with self.assertRaises(PermissionError):
            self.policy.revoke(202,self.policy.state().revision)
        with self.assertRaises(ValueError):
            self.policy.revoke(101,1)

    def test_revocation_disables_old_reminders_and_screens(self):
        self.assertTrue(self.join(self.issue()))
        sale = cal.create(self.store,"202","show","Demo",self.now+timedelta(days=2),
                          "Period",None,self.now)
        rem.set_enabled(self.store,"202",sale.id,sale.revision,True,self.now)
        bot = ButtonBot(self.store,(Target("show","Demo","production_id","mock"),),202)
        bot.handle(Update(10,202,202,"private",text="/start"),self.now)
        self.policy.revoke(101,self.policy.state().revision)
        self.assertIsNone(self.policy.state().recipient)
        self.assertFalse(rem.active(self.store,"202",sale.id,sale.revision))
        self.assertIsNone(self.store.db.execute("SELECT 1 FROM bot_sessions WHERE owner='202'").fetchone())
        self.assertTrue(self.join(self.issue(),owner=303))
        self.assertEqual(self.policy.state().recipient,303)
        self.assertEqual(self.policy.calendar_owner,"calendar:101")
        self.assertEqual(cal.entries(self.store,"303"),())

    def test_legacy_runner_incompatible_and_cancel_invite(self):
        code = self.issue()
        self.policy.revoke(101,self.policy.state().revision)
        self.assertFalse(self.join(code))
        bot = ButtonBot(self.store,(),101)
        with self.assertRaises(ValueError):
            DemoRunner(bot,123,None)
        other = Store(":memory:")
        self.addCleanup(other.close)
        DemoRunner(ButtonBot(other,(),101),123,None)
        with self.assertRaises(ValueError):
            Enrollment(other,123,101)
